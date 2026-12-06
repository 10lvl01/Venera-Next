#!/usr/bin/env python3
"""Create an idempotent GitHub Release with both ARM64 assets, then verify it."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path


def gh(argv: list[str]) -> tuple[int, str, str]:
    p = subprocess.run(["gh", *argv], text=True, capture_output=True)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def remote_assets(repo: str, tag: str) -> dict[str, dict]:
    rc, out, _ = gh(
        ["api", f"repos/{repo}/releases/tags/{tag}", "--jq",
         '.assets[] | {name: .name, size: .size, digest: .digest}']
    )
    if rc != 0:
        return {}
    items = []
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            items.append(json.loads(line))
        except json.JSONDecodeError:
            return {}
    return {item["name"]: item for item in items}


def collect_assets(args) -> list[Path]:
    """Collect ARM64 assets from explicit paths and/or scanned directories.

    Scanning happens inside Python on purpose: shell arrays fed by `find`
    process substitution silently came back empty in CI, which made the
    release step fail with "the following arguments are required: --asset".
    """
    found: list[Path] = []
    for raw in args.asset:
        p = Path(raw).resolve()
        if not p.is_file():
            raise SystemExit(f"asset missing: {p}")
        found.append(p)
    for raw in args.asset_dir:
        root = Path(raw).resolve()
        if not root.is_dir():
            raise SystemExit(f"asset dir missing: {root}")
        for p in sorted(root.rglob("*")):
            if p.is_file() and (
                p.name.endswith("-windows-arm64.zip")
                or p.name.endswith("-windows-arm64-installer.exe")
            ):
                found.append(p.resolve())

    by_name: dict[str, Path] = {}
    for p in found:
        by_name.setdefault(p.name, p)
    zips = [n for n in by_name if n.endswith("-windows-arm64.zip")]
    installers = [n for n in by_name if n.endswith("-windows-arm64-installer.exe")]
    if len(zips) != 1:
        raise SystemExit(f"expected exactly one portable zip asset, got {len(zips)}: {sorted(by_name)}")
    if len(installers) != 1:
        raise SystemExit(f"expected exactly one installer asset, got {len(installers)}: {sorted(by_name)}")
    print(json.dumps({"assets": sorted(by_name)}, ensure_ascii=False))
    return [by_name[n] for n in sorted(by_name)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default="10lvl01/Venera-Next")
    ap.add_argument("--tag", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--notes-file", required=True)
    ap.add_argument("--target", default="build/windows-arm64")
    ap.add_argument("--asset", action="append", default=[], help="local asset path")
    ap.add_argument("--asset-dir", action="append", default=[], help="directory scanned for ARM64 assets")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    assets = collect_assets(args)
    names = [p.name for p in assets]
    local = {p.name: {"size": p.stat().st_size, "sha256": sha256(p)} for p in assets}

    rc, _, _ = gh(["api", f"repos/{args.repo}/releases/tags/{args.tag}", "--jq", ".tag_name"])
    exists = rc == 0

    if args.dry_run:
        print(json.dumps({"status": "dry-run", "tag": args.tag, "exists": exists,
                          "assets": local}, ensure_ascii=False, indent=2))
        return 0

    if exists:
        remote = remote_assets(args.repo, args.tag)
        problems = []
        for name, info in local.items():
            item = remote.get(name)
            if not item:
                problems.append(f"missing remote asset: {name}")
                continue
            if int(item.get("size", -1)) != info["size"]:
                problems.append(f"size mismatch: {name}")
            digest = (item.get("digest") or "").removeprefix("sha256:")
            if digest and digest != info["sha256"]:
                problems.append(f"digest mismatch: {name}")
        if problems:
            raise SystemExit("existing release is inconsistent: " + "; ".join(problems))
        print(json.dumps({"status": "already_published", "tag": args.tag,
                          "assets": sorted(remote)}, ensure_ascii=False))
        return 0

    cmd = ["release", "create", args.tag, "--repo", args.repo, "--title", args.title,
           "--target", args.target, "--notes-file", args.notes_file, *[str(p) for p in assets]]
    rc, out, err = gh(cmd)
    if rc != 0:
        raise SystemExit(f"gh release create failed: {err or out}")

    remote = remote_assets(args.repo, args.tag)
    problems = []
    for name, info in local.items():
        item = remote.get(name)
        if not item or int(item.get("size", -1)) != info["size"]:
            problems.append(f"size mismatch after upload: {name}")
        digest = (item.get("digest") or "").removeprefix("sha256:") if item else ""
        if digest and digest != info["sha256"]:
            problems.append(f"digest mismatch after upload: {name}")
    if problems:
        raise SystemExit("post-upload verification failed: " + "; ".join(problems))

    _, html_url, _ = gh(
        ["api", f"repos/{args.repo}/releases/tags/{args.tag}", "--jq", ".html_url"]
    )
    print(json.dumps({"status": "published", "tag": args.tag, "url": html_url,
                      "assets": sorted(remote)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
