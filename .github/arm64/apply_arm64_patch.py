#!/usr/bin/env python3
"""Apply the minimal, idempotent Windows ARM64 patch to an upstream checkout.

Designed for the auto-release Action: checks out an upstream ref, runs this
script, commits the result to a fork branch, then reuses the proven ARM64
build workflow. Fails loudly when upstream structure no longer matches.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path


def read_exact(path: Path) -> str:
    with path.open("r", encoding="utf-8", newline="") as f:
        return f.read()


def write_exact(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        f.write(text)


def patch_pubspec(root: Path, flutter_version: str) -> str:
    path = root / "pubspec.yaml"
    text = read_exact(path)
    m = re.search(r"(?ms)^environment:\r?\n(.*?)(?=^[a-zA-Z])", text)
    if not m:
        raise RuntimeError("pubspec.yaml: environment section not found")
    section = m.group(1)
    new_section, count = re.subn(
        r"(?m)^([ \t]*)flutter:[ \t]*\S+[ \t]*$",
        rf"\1flutter: {flutter_version}", section, count=1
    )
    if count != 1:
        raise RuntimeError("pubspec.yaml: flutter constraint not found")
    write_exact(path, text[: m.start(1)] + new_section + text[m.end(1) :])
    return f"flutter {flutter_version}"


def patch_build_py(root: Path) -> str:
    path = root / "windows" / "build.py"
    text = read_exact(path)
    nl = "\r\n" if "\r\n" in text else "\n"
    old = nl.join([
        '    if arch == "arm64":',
        '        command += ["--target-platform", "windows-arm64"]',
        "",
    ])
    new = nl.join([
        "    # Flutter selects the Windows target from the host ABI; there is no",
        "    # --target-platform flag for `flutter build windows`. On an ARM64 host this",
        "    # produces the ARM64 runner, which is exactly what the arm64 package flow",
        "    # needs. Cross-compiling from x64 is not supported by Flutter.",
        "",
    ])
    if old in text:
        write_exact(path, text.replace(old, new, 1))
        return "removed --target-platform"
    if new in text:
        return "already patched"
    raise RuntimeError("windows/build.py: expected --target-platform block not found")


def patch_target_dart(root: Path) -> str:
    path = root / "packages/rhttp/cargokit/build_tool/lib/src/target.dart"
    text = read_exact(path)
    nl = "\r\n" if "\r\n" in text else "\n"
    line = "    Target(rust: 'x86_64-pc-windows-msvc', flutter: 'windows-x64')," + nl
    add = "    Target(rust: 'aarch64-pc-windows-msvc', flutter: 'windows-arm64')," + nl
    if add in text:
        return "already patched"
    if line not in text:
        raise RuntimeError("target.dart: windows-x64 target anchor not found")
    write_exact(path, text.replace(line, line + add, 1))
    return "added windows-arm64 target"


def patch_test_compat(root: Path) -> str:
    """Flutter 3.44 made ReorderableListView.onReorder nullable."""
    path = root / "test/features/favorites/favorite_hierarchy_management_test.dart"
    if not path.exists():
        return "test file absent, skipped"
    text = read_exact(path)
    old = "rootList.onReorder(0, roots.length);"
    new = "rootList.onReorder?.call(0, roots.length);"
    if new in text:
        return "already patched"
    if old not in text:
        return "anchor absent, skipped"
    write_exact(path, text.replace(old, new, 1))
    return "nullable onReorder fixed"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path.cwd())
    ap.add_argument("--flutter-version", default="3.44.0")
    ap.add_argument("--workflow-template", type=Path, default=None)
    args = ap.parse_args()

    root = args.root.resolve()
    applied = {
        "pubspec": patch_pubspec(root, args.flutter_version),
        "build_py": patch_build_py(root),
        "target_dart": patch_target_dart(root),
        "test_compat": patch_test_compat(root),
    }
    if args.workflow_template:
        dest = root / ".github" / "workflows" / "build_windows_arm64.yml"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(args.workflow_template.resolve(), dest)
        applied["workflow"] = str(dest.relative_to(root))
    print(json.dumps(applied, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
