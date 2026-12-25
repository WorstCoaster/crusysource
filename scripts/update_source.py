#!/usr/bin/env python3
"""Update source.json from an .ipa file and its download URL."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import plistlib
import zipfile


def read_ipa_metadata(ipa_path: Path) -> dict[str, str]:
    with zipfile.ZipFile(ipa_path) as zf:
        plist_name = next(
            (
                name
                for name in zf.namelist()
                if name.startswith("Payload/")
                and name.endswith(".app/Info.plist")
                and name.count("/") == 2
            ),
            None,
        )
        if not plist_name:
            raise SystemExit(f"No Payload/*.app/Info.plist found in {ipa_path}")
        info = plistlib.loads(zf.read(plist_name))
    return {
        "bundleIdentifier": str(info.get("CFBundleIdentifier", "")),
        "name": str(info.get("CFBundleDisplayName") or info.get("CFBundleName") or "App"),
        "version": str(info.get("CFBundleShortVersionString", "")),
        "buildVersion": str(info.get("CFBundleVersion", "1")),
        "minOSVersion": str(info.get("MinimumOSVersion", "15.0")),
    }


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="Update AltStore source.json from an IPA.")
    parser.add_argument("--source", type=Path, default=Path("source.json"))
    parser.add_argument("--ipa", type=Path, required=True)
    parser.add_argument("--download-url", required=True)
    parser.add_argument("--date", default=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    parser.add_argument("--description", default="")
    args = parser.parse_args()

    meta = read_ipa_metadata(args.ipa)
    if not meta["bundleIdentifier"] or not meta["version"]:
        raise SystemExit(f"Missing bundleIdentifier or version in {args.ipa}: {meta}")

    source = json.loads(args.source.read_text(encoding="utf-8"))
    app = next(
        (a for a in source.get("apps", []) if a.get("bundleIdentifier") == meta["bundleIdentifier"]),
        None,
    )
    if app is None:
        app = {
            "name": meta["name"],
            "bundleIdentifier": meta["bundleIdentifier"],
            "developerName": "SudoSaturn",
            "subtitle": "",
            "localizedDescription": "",
            "tintColor": "#4A7C59",
            "category": "utilities",
            "versions": [],
            "appPermissions": {"entitlements": [], "privacy": {}},
        }
        source.setdefault("apps", []).append(app)

    entry: dict[str, object] = {
        "version": meta["version"],
        "buildVersion": meta["buildVersion"],
        "date": args.date,
        "downloadURL": args.download_url,
        "size": args.ipa.stat().st_size,
        "sha256": file_sha256(args.ipa),
        "minOSVersion": meta["minOSVersion"],
    }
    if args.description.strip():
        entry["localizedDescription"] = args.description.strip()

    versions = [
        v
        for v in app.get("versions", [])
        if not (
            v.get("version") == entry["version"]
            and str(v.get("buildVersion", "")) == str(entry["buildVersion"])
        )
    ]
    versions.insert(0, entry)
    app["versions"] = versions

    args.source.write_text(json.dumps(source, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Updated {args.source}: {meta['bundleIdentifier']} {meta['version']} ({meta['buildVersion']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
