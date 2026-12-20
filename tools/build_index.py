#!/usr/bin/env python3
"""Builds index-official.json and index-community.json for the plugin catalog.

Layout (one directory per catalog entry):

    official/<id>/<file>.zip          protocol pack (manifest.json inside the archive)
    official/<id>/<file>.apk          APK plugin
    official/<id>/meta.json           required for APK plugins, optional for packs
    community/<id>/...                same rules

For protocol packs the entry id, name, version, author and description come from the
manifest.json inside the archive. For APK plugins version, package name and signer
certificate SHA-256 are read from the APK itself (aapt2 + apksigner from Android
build-tools), while the display metadata comes from meta.json.

Usage:
    python3 tools/build_index.py

Environment:
    ANDROID_HOME / ANDROID_SDK_ROOT   Android SDK location (used to locate aapt2/apksigner)
    APKSIGNER / AAPT2                 explicit tool paths (optional)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TIERS = ("official", "community")
REQUIRED_META = ("name", "description")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def find_tool(env_name: str, binary: str) -> str:
    explicit = os.environ.get(env_name)
    if explicit:
        if not os.path.exists(explicit):
            sys.exit(f"{env_name} points to a missing file: {explicit}")
        return explicit
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    candidates = []
    if sdk:
        candidates.append(Path(sdk) / "build-tools")
    candidates.append(Path.home() / "Android" / "Sdk" / "build-tools")
    for build_tools in candidates:
        if not build_tools.is_dir():
            continue
        for version_dir in sorted(build_tools.iterdir(), reverse=True):
            candidate = version_dir / binary
            if candidate.exists():
                return str(candidate)
    found = shutil.which(binary)
    if found:
        return found
    sys.exit(f"Cannot find {binary}; set {env_name} or ANDROID_HOME")


def apk_metadata(apk: Path, aapt2: str, apksigner: str) -> dict:
    badging = subprocess.run(
        [aapt2, "dump", "badging", str(apk)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    first_line = badging.splitlines()[0] if badging else ""
    package_match = re.search(r"name='([^']+)'", first_line)
    version_match = re.search(r"versionName='([^']+)'", first_line)
    if not package_match or not version_match:
        sys.exit(f"Cannot read package/version from {apk}")
    signer_output = subprocess.run(
        [apksigner, "verify", "--print-certs", str(apk)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    signers = re.findall(r"certificate SHA-256 digest:\s*([0-9a-fA-F]{64})", signer_output)
    if not signers:
        sys.exit(f"Cannot read signing certificate from {apk}")
    return {
        "package": package_match.group(1),
        "version": version_match.group(1),
        "signerSha256": signers[0].lower(),
    }


def read_meta(entry_dir: Path) -> dict:
    meta_path = entry_dir / "meta.json"
    if not meta_path.is_file():
        return {}
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        sys.exit(f"Invalid JSON in {meta_path}: {error}")
    if not isinstance(meta, dict):
        sys.exit(f"{meta_path} must contain a JSON object")
    return meta


def add_preview(item: dict, entry_dir: Path) -> None:
    """Adds the optional relative preview image path from meta.json (default preview.png)."""
    meta_path = entry_dir / "meta.json"
    meta = read_meta(entry_dir) if meta_path.is_file() else {}
    preview = str(meta.get("preview", "")).strip()
    if not preview:
        default = entry_dir / "preview.png"
        if default.is_file():
            item["preview"] = default.relative_to(ROOT).as_posix()
        return
    preview_path = (ROOT / preview).resolve()
    try:
        preview_path.relative_to(ROOT.resolve())
    except ValueError:
        sys.exit(f"{entry_dir}: preview '{preview}' must stay inside the repository")
    if not preview_path.is_file():
        sys.exit(f"{entry_dir}: preview '{preview}' does not exist")
    item["preview"] = preview_path.relative_to(ROOT).as_posix()


def pack_item(entry_dir: Path, archive: Path, rel_url: str) -> dict:
    try:
        with zipfile.ZipFile(archive) as zf:
            manifest_raw = zf.read("manifest.json")
    except (zipfile.BadZipFile, KeyError) as error:
        sys.exit(f"{archive}: missing manifest.json ({error})")
    manifest = json.loads(manifest_raw.decode("utf-8"))
    if manifest.get("schema", 1) != 1:
        sys.exit(f"{archive}: unsupported manifest schema {manifest.get('schema')}")
    entry_id = entry_dir.name
    if manifest.get("id") != entry_id:
        sys.exit(f"{archive}: manifest id '{manifest.get('id')}' must match directory '{entry_id}'")
    name = str(manifest.get("name", "")).strip()
    if not entry_id or not name:
        sys.exit(f"{archive}: manifest needs id and name")
    meta = read_meta(entry_dir)
    data = archive.read_bytes()
    return {
        "id": entry_id,
        "kind": "protocol_pack",
        "name": name,
        "version": str(manifest.get("version", "1.0.0")),
        "author": str(manifest.get("author", "")),
        "description": str(manifest.get("description", "")),
        "minAppVersion": str(meta.get("minAppVersion", "1.0.0")),
        "size": len(data),
        "sha256": sha256_hex(data),
        "url": rel_url,
    }


def apk_item(entry_dir: Path, apk: Path, rel_url: str, aapt2: str, apksigner: str) -> dict:
    meta = read_meta(entry_dir)
    missing = [key for key in REQUIRED_META if not str(meta.get(key, "")).strip()]
    if missing:
        sys.exit(f"{entry_dir}: meta.json must define {', '.join(missing)}")
    info = apk_metadata(apk, aapt2, apksigner)
    data = apk.read_bytes()
    return {
        "id": entry_dir.name,
        "kind": "apk_plugin",
        "name": str(meta["name"]).strip(),
        "version": info["version"],
        "author": str(meta.get("author", "")),
        "description": str(meta["description"]).strip(),
        "package": info["package"],
        "sdkVersion": int(meta.get("sdkVersion", 1)),
        "minAppVersion": str(meta.get("minAppVersion", "1.0.0")),
        "size": len(data),
        "sha256": sha256_hex(data),
        "url": rel_url,
        "signerSha256": info["signerSha256"],
    }


def collect_tier(tier: str, aapt2: str | None, apksigner: str | None) -> list[dict]:
    tier_dir = ROOT / tier
    if not tier_dir.is_dir():
        return []
    items: list[dict] = []
    seen: set[str] = set()
    for entry_dir in sorted(p for p in tier_dir.iterdir() if p.is_dir()):
        if entry_dir.name.startswith("."):
            continue
        archives = sorted(entry_dir.glob("*.zip"))
        apks = sorted(entry_dir.glob("*.apk"))
        artifacts = archives + apks
        if len(artifacts) != 1:
            sys.exit(
                f"{entry_dir}: expected exactly one .zip or .apk artifact, found {len(artifacts)}"
            )
        artifact = artifacts[0]
        rel_url = artifact.relative_to(ROOT).as_posix()
        if archives:
            item = pack_item(entry_dir, artifact, rel_url)
        else:
            if aapt2 is None or apksigner is None:
                sys.exit("aapt2 and apksigner are required while APK plugins are present")
            item = apk_item(entry_dir, artifact, rel_url, aapt2, apksigner)
        add_preview(item, entry_dir)
        if item["id"] in seen:
            sys.exit(f"{tier}: duplicate entry id '{item['id']}'")
        seen.add(item["id"])
        items.append(item)
    return sorted(items, key=lambda item: item["id"])


def write_index(path: Path, tier: str, items: list[dict]) -> None:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    generated_at = now
    if path.is_file():
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
            if old.get("schema") == 1 and old.get("tier") == tier and old.get("items") == items:
                generated_at = old.get("generatedAt", now)
        except json.JSONDecodeError:
            pass
    payload = {
        "schema": 1,
        "tier": tier,
        "generatedAt": generated_at,
        "items": items,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    has_apk = any(ROOT.glob("*/*/*.apk"))
    aapt2 = find_tool("AAPT2", "aapt2") if has_apk else None
    apksigner = find_tool("APKSIGNER", "apksigner") if has_apk else None
    for tier in TIERS:
        items = collect_tier(tier, aapt2, apksigner)
        write_index(ROOT / f"index-{tier}.json", tier, items)
        print(f"index-{tier}.json: {len(items)} item(s)")


if __name__ == "__main__":
    main()
