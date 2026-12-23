import hashlib
import json
import re
from pathlib import Path
from zipfile import ZipFile

root = Path(__file__).parent
index = json.loads((root / "index.json").read_text(encoding="utf8"))
if index["schema"] != 1 or not 1 <= len(index["plugins"]) <= 100:
    raise ValueError("Invalid index")
seen = set()
for item in index["plugins"]:
    key, digest = item["id"], item["sha256"]
    if key in seen or not re.fullmatch(r"org\.melox\.[a-z0-9-]{1,60}", key) or not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError(key)
    seen.add(key)
    path = root / "packages" / (digest + ".melox-plugin")
    if not 0 < path.stat().st_size == item["bytes"] <= 4194304 or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(key)
    with ZipFile(path) as package:
        if package.namelist().count("manifest.json") != 1 or package.getinfo("manifest.json").file_size > 131072:
            raise ValueError(key)
        manifest = json.loads(package.read("manifest.json"))
        if manifest["apiVersion"] != 1 or any(manifest[k] != item[k] for k in ("id", "name", "version")):
            raise ValueError(key)
print("Verified", len(seen), "packages")
