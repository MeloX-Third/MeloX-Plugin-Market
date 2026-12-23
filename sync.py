"""Mirror newer stable releases for reviewed repositories only. Never execute plugin code."""
import hashlib
import io
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote
from zipfile import ZipFile

root = Path(__file__).parent
path = root / "index.json"


def api(endpoint, raw=False):
    cmd = ["gh", "api", endpoint]
    if raw:
        cmd += ["-H", "Accept: application/octet-stream"]
    result = subprocess.check_output(cmd, timeout=60)
    return result if raw else json.loads(result)


def version(value):
    if len(value) > 80 or not re.fullmatch(r"(?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*)){2}", value, re.ASCII):
        raise ValueError("expected a stable version")
    return tuple(map(int, value.split(".")))


def update(row):
    slug = row.get("project", row["id"].removeprefix("org.melox."))
    if not re.fullmatch("[a-z0-9-]{1,60}", slug):
        raise ValueError("invalid repository")
    repo = "MeloX-Third/melox-" + slug
    base = "repos/" + repo
    release = api(base + "/releases/latest")
    if release["draft"] or release["prerelease"]:
        return
    assets = [a for a in release["assets"] if a["name"].endswith(".melox-plugin")]
    if len(assets) != 1 or not 0 < assets[0]["size"] <= 4194304:
        raise ValueError("expected one plugin package under 4 MiB")
    asset = assets[0]
    if asset.get("digest") == "sha256:" + row["sha256"]:
        return
    data = api(base + "/releases/assets/" + str(int(asset["id"])), raw=True)
    digest = hashlib.sha256(data).hexdigest()
    if len(data) != asset["size"] or asset.get("digest") != "sha256:" + digest:
        raise ValueError("release digest mismatch")
    with ZipFile(io.BytesIO(data)) as package:
        if package.namelist().count("manifest.json") != 1 or package.getinfo("manifest.json").file_size > 131072:
            raise ValueError("invalid manifest")
        manifest = json.loads(package.read("manifest.json"))
    if manifest["apiVersion"] != 1 or manifest["id"] != row["id"] or manifest["name"] != row["name"]:
        raise ValueError("identity or API changed; manual review required")
    new, old = version(manifest["version"]), version(row["version"])
    if new < old:
        return
    if new == old:
        raise ValueError("same version with different contents")
    tag = release["tag_name"]
    if tag.lstrip("v") not in (manifest["version"], manifest["version"] + ".0"):
        raise ValueError("tag does not match manifest")
    sha = api(base + "/commits/" + quote(tag, safe=""))["sha"]
    if not re.fullmatch("[a-f0-9]{40}", sha):
        raise ValueError("invalid commit")
    (root / "packages" / (digest + ".melox-plugin")).write_bytes(data)
    row.update(version=manifest["version"], bytes=len(data), sha256=digest,
               source=f"https://github.com/{repo}/tree/{sha}")
    print("Updated", slug, row["version"])


if __name__ == "__main__":
    index = json.loads(path.read_text(encoding="utf8"))
    failed = False
    for entry in index["plugins"] + index.get("extensions", []):
        try:
            update(entry)
        except Exception as error:
            failed = True
            print("Skipped", entry["id"], error, file=sys.stderr)
    path.write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    sys.exit(int(failed))
