"""Check the files that make up the organization profile."""
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

from markdown_it import MarkdownIt
import yaml


root = Path.cwd()
urls = set()
asset_prefix = "https://raw.githubusercontent.com/Sentrix-Group/.github/main/"
for name in subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0"):
    if not name:
        continue
    path = Path(name)
    if path.stat().st_size > 1024 * 1024:
        raise ValueError(f"File exceeds 1 MiB: {path}")
    if path.suffix not in {".md", ".svg", ".yml", ".py"}:
        continue
    source = path.read_text()
    if path.name != "CODE_OF_CONDUCT.md" and chr(8212) in source:
        raise ValueError(f"Unexpected em dash in {path}")
    if re.search(r"-----BEGIN [A-Z ]*PRIVATE KEY-----|github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{20,}", source):
        raise ValueError(f"Possible credential in {path}")
    if path.suffix == ".svg":
        for element in ET.fromstring(source).iter():
            if element.tag.split("}")[-1] not in {"svg", "desc", "title", "g", "path"}:
                raise ValueError(f"Unexpected SVG element in {path}")
            if set(element.attrib) - {"viewBox", "role", "aria-labelledby", "id", "fill", "transform", "d"}:
                raise ValueError(f"Unexpected SVG attribute in {path}")
        if "url(" in source.lower():
            raise ValueError(f"Unexpected SVG resource in {path}")
    if path.suffix == ".yml":
        data = yaml.safe_load(source)
        if path.parent.name == "ISSUE_TEMPLATE":
            if path.name == "config.yml":
                urls.update(link["url"] for link in data["contact_links"])
            else:
                assert data["name"] and data["description"] and data["body"], path
                ids = set()
                for field in data["body"]:
                    if field["type"] == "markdown":
                        assert field["attributes"]["value"], path
                    else:
                        assert field["type"] in {"input", "textarea"}, path
                        assert field["attributes"]["label"] and field["id"] not in ids, path
                        ids.add(field["id"])
    if path.suffix == ".md":
        html = MarkdownIt("commonmark", {"html": True}).render(source)
        assert html.strip() and source.endswith("\n"), path
        for target in re.findall(r'(?:href|src|srcset)="([^"]+)"', html):
            if target.startswith(asset_prefix):
                assert (root / target.removeprefix(asset_prefix)).is_file(), target
            elif target.startswith("https://"):
                urls.add(target)
            elif not target.startswith(("mailto:", "#")):
                assert (path.parent / target).is_file(), target

for url in sorted(urls):
    result = subprocess.run(
        ["curl", "--proto", "=https", "--location", "--silent", "--output", "/dev/null",
         "--max-time", "12", "--retry", "1", "--retry-max-time", "20", "--write-out", "%{http_code}", url],
        capture_output=True, text=True,
    )
    status = result.stdout
    if result.returncode or status in {"429", "408"} or status.startswith("5"):
        print(f"::warning::Link check inconclusive ({status}): {url}")
    elif status != "200":
        raise ValueError(f"Link returned {status}: {url}")
