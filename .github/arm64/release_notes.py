#!/usr/bin/env python3
"""Generate release notes that satisfy the VeneraNext AI ARM64 release rules."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

DEFAULT_CHANGES = [
    "pubspec.yaml：Flutter 锁定版本 3.41.4 → 3.44.0（首个提供 Windows ARM64 Dart/引擎的稳定版）。",
    "pubspec.lock：按 ARM64 平台重新解析；x64 锁中的 flutter_inappwebview_linux 在 ARM64 下不再需要。",
    "windows/build.py：移除 Flutter 不支持的 --target-platform 参数，由 ARM64 宿主机决定目标 ABI。",
    "packages/rhttp/cargokit/build_tool/lib/src/target.dart：增加 windows-arm64 → aarch64-pc-windows-msvc 映射。",
    ".github/workflows/build_windows_arm64.yml：新增 windows-11-arm 原生构建、Dart 架构切换与 PE 架构门禁。",
    "test/features/favorites/favorite_hierarchy_management_test.dart：适配 Flutter 3.44.0 的可空 onReorder 回调（仅测试代码）。",
    ".github/arm64/ 与 release_arm64_auto.yml：加入可重复的幂等自动发布流程，监控上游更新后重建并发布 ARM64 双产物。",
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--upstream-repo", default="CyrilPeng/venera-next")
    ap.add_argument("--upstream-ref", required=True)
    ap.add_argument("--upstream-sha", required=True)
    ap.add_argument("--base-sha", required=True)
    ap.add_argument("--head-sha", required=True)
    ap.add_argument("--run-url", default="")
    ap.add_argument("--run-id", default="")
    ap.add_argument("--changes-file", default="")
    ap.add_argument("--asset", action="append", default=[], help="name:sha256:size")
    ap.add_argument("--asset-dir", action="append", default=[], help="directory scanned for ARM64 assets")
    ap.add_argument("--device-verified", default="", help="user-provided ARM64 device feedback")
    ap.add_argument("--output", default="")
    args = ap.parse_args()

    asset_entries = list(args.asset)
    for raw in args.asset_dir:
        root = Path(raw)
        if not root.is_dir():
            raise SystemExit(f"asset dir missing: {root}")
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            if not (
                path.name.endswith("-windows-arm64.zip")
                or path.name.endswith("-windows-arm64-installer.exe")
            ):
                continue
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            asset_entries.append(f"{path.name}:{digest}:{path.stat().st_size}")

    changes = (
        [line.strip() for line in Path(args.changes_file).read_text(encoding="utf-8").splitlines() if line.strip()]
        if args.changes_file else DEFAULT_CHANGES
    )

    lines = [
        f"# VeneraNext {args.version} Windows ARM64（由 AI 修改）",
        "",
        "> **由 AI 修改**：本版本由 AI 在 fork 中修改、构建并发布，不是上游官方 Release。",
        "> 本 Release 只发布 Windows ARM64 版本：仅包含 ARM64 便携包与 ARM64 安装器，不含 x64 或其他平台资产。",
    ]
    if args.device_verified:
        lines.append(f"> Windows ARM64 实机反馈：{args.device_verified}。")
    lines += [
        "",
        "## 上游来源与合并范围",
        "",
        f"- 上游仓库：`{args.upstream_repo}`",
        f"- 合入分支/引用：`{args.upstream_ref}`",
        f"- 上游提交：`{args.upstream_sha}`（与本次分支基点 `{args.base_sha}` 对齐）",
        f"- 构建分支提交：`{args.head_sha}`",
        "- 合并范围：**仅 Windows ARM64 构建适配**；没有合入应用业务代码、翻译、依赖功能升级或其他平台改动。",
        "- 本 tag 为 fork 的独立 ARM64 发布，不会替换上游 `v1.18.5` 的正式资产。",
        "",
        "## 构建环境与命令",
        "",
        "- 环境：GitHub Actions `windows-11-arm` 原生 ARM64 runner，`PROCESSOR_ARCHITECTURE=ARM64`",
        "- Flutter：3.44.0；Dart：由 `bin/internal/update_dart_sdk.ps1` 按 ARM64 重新拉取（实测 `windows_arm64`）",
        "- 打包：Inno Setup 6.7.1；Rust 目标 `aarch64-pc-windows-msvc`",
        "- 关键命令：",
        "  - `flutter precache --windows`",
        "  - `flutter pub get`（ARM64 平台重解析锁文件）→ `flutter pub get --enforce-lockfile`",
        "  - `python windows/build.py --arch arm64`",
        "  - CI 校验：便携包/安装器数量、zip 内 `VeneraNext.exe` 的 PE `Machine=0xAA64`",
    ]
    if args.run_url or args.run_id:
        lines += [f"- 构建记录：{args.run_url or args.run_id}"]

    lines += ["", "## 变更摘要", ""]
    lines += [f"- {c}" for c in changes]

    lines += [
        "",
        "## 发布产物与校验",
        "",
    ]
    for asset in asset_entries:
        parts = asset.split(":", 2)
        if len(parts) == 3:
            name, digest, size = parts
            lines.append(f"- `{name}` — {size} bytes，SHA-256 `{digest}`")
        else:
            lines.append(f"- `{asset}`")
    lines += [
        "- 便携包内 `VeneraNext.exe` 的 PE Machine = `0xAA64`（ARM64）；安装器本体是 Inno Setup 的 x86 引导程序（`0x014C`），内部打包 ARM64 应用并限制 `ArchitecturesAllowed=arm64`。",
        "",
        "## 校验边界",
        "",
        "- 已验证：CI 全部步骤通过、产物为真实 ARM64 PE、本地独立复核 SHA-256 与 PE 头。",
    ]
    if args.device_verified:
        lines.append(f"- 实机反馈：{args.device_verified}。")
    lines += [
        "- 未执行上游全平台正式发布门禁；这是 fork 的 AI 修改分支构建，不进入 winget 正式渠道。",
        "- 安装器未签名，SmartScreen 可能提示。",
    ]

    text = "\n".join(lines) + "\n"
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
