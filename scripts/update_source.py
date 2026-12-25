#!/usr/bin/env python3
"""Update source.json from an .ipa file and its download URL."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import plistlib
import re
import zipfile


def read_ipa_metadata(ipa_path: Path) -> tuple[dict[str, object], bytes | None]:
    with zipfile.ZipFile(ipa_path) as zf:
        plist_name = next(
            (
                name
                for name in zf.namelist()
                if re.match(r"^(?:\./)?Payload/[^/]+\.app/Info\.plist$", name, re.I)
            ),
            None,
        )
        if not plist_name:
            raise SystemExit(f"No Payload/*.app/Info.plist found in {ipa_path}")
        info = plistlib.loads(zf.read(plist_name))

        app_dir = plist_name.rsplit("/", 1)[0] + "/"
        icon_candidates = [
            name
            for name in zf.namelist()
            if name.startswith(app_dir)
            and name.lower().endswith(".png")
            and ("appicon" in name.lower() or "icon" in Path(name).name.lower())
            and name.count("/") == app_dir.count("/")
        ]
        icon_bytes = None
        if icon_candidates:
            best = max(icon_candidates, key=lambda n: zf.getinfo(n).file_size)
            icon_bytes = zf.read(best)

    privacy = {
        k: str(v)
        for k, v in info.items()
        if isinstance(k, str) and k.startswith("NS") and k.endswith("UsageDescription") and isinstance(v, str)
    }
    meta = {
        "bundleIdentifier": str(info.get("CFBundleIdentifier", "")),
        "name": str(info.get("CFBundleDisplayName") or info.get("CFBundleName") or "App"),
        "version": str(info.get("CFBundleShortVersionString", "")),
        "buildVersion": str(info.get("CFBundleVersion", "1")),
        "minOSVersion": str(info.get("MinimumOSVersion", "15.0")),
        "privacy": privacy,
    }
    return meta, icon_bytes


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

    meta, icon_bytes = read_ipa_metadata(args.ipa)
    bundle_id = str(meta["bundleIdentifier"])
    name = str(meta["name"])
    if not bundle_id or not meta["version"]:
        raise SystemExit(f"Missing bundleIdentifier or version in {args.ipa}: {meta}")

    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "app"
    source = json.loads(args.source.read_text(encoding="utf-8"))
    app = next(
        (a for a in source.get("apps", []) if a.get("bundleIdentifier") == bundle_id),
        None,
    )
    if app is None:
        app = {
            "name": name,
            "bundleIdentifier": bundle_id,
            "developerName": "SudoSaturn",
            "subtitle": f"{name} for iOS",
            "localizedDescription": args.description.strip() or f"{name} iOS release",
            "tintColor": "#4A7C59",
            "category": "utilities",
            "versions": [],
            "appPermissions": {"entitlements": [], "privacy": meta["privacy"]},
        }
        source.setdefault("apps", []).append(app)

    if not app.get("subtitle"):
        app["subtitle"] = f"{name} for iOS"
    if not app.get("localizedDescription"):
        app["localizedDescription"] = args.description.strip() or f"{name} iOS release"
    if not app.get("appPermissions", {}).get("privacy") and meta["privacy"]:
        app.setdefault("appPermissions", {"entitlements": []})["privacy"] = meta["privacy"]

    if not app.get("iconURL"):
        if icon_bytes:
            icon_name = f"{slug}-icon.png"
            (args.source.parent / icon_name).write_bytes(icon_bytes)
            app["iconURL"] = f"https://github.com/WorstCoaster/crusysource/blob/main/{icon_name}?raw=true"
        else:
            app["iconURL"] = "https://github.com/WorstCoaster/crusysource/blob/main/Sandwich.png?raw=true"

    size = args.ipa.stat().st_size
    entry: dict[str, object] = {
        "version": meta["version"],
        "buildVersion": meta["buildVersion"],
        "date": args.date,
        "downloadURL": args.download_url,
        "size": size,
        "sha256": file_sha256(args.ipa),
        "minOSVersion": meta["minOSVersion"],
    }
    if args.description.strip():
        entry["localizedDescription"] = args.description.strip()

    # Populate top-level app fields for classic AltStore / signer compatibility
    app["version"] = meta["version"]
    app["versionDate"] = args.date
    app["size"] = size
    app["downloadURL"] = args.download_url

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
    print(f"Updated {args.source}: {bundle_id} {meta['version']} ({meta['buildVersion']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
