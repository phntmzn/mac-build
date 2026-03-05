#!/usr/bin/env python3
"""Build a macOS .app bundle from Swift sources or an existing executable.

Examples:
  python3 build_macos_app.py \
    --app-name MusicalTypingReplica \
    --bundle-id com.example.musicaltyping \
    --sources MusicalTypingApp.swift \
    --framework SwiftUI --framework AppKit --framework AVFoundation

  python3 build_macos_app.py \
    --app-name MyTool \
    --bundle-id com.example.mytool \
    --executable ./my_binary
"""

from __future__ import annotations

import argparse
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path


def run_command(command: list[str]) -> None:
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        if result.stdout:
            print(result.stdout, file=sys.stderr)
        if result.stderr:
            print(result.stderr, file=sys.stderr)
        raise SystemExit(result.returncode)


def build_executable_from_swift(
    app_name: str,
    sources: list[Path],
    frameworks: list[str],
    work_dir: Path,
) -> Path:
    build_dir = work_dir / ".build"
    module_cache = build_dir / "module-cache"
    build_dir.mkdir(parents=True, exist_ok=True)
    module_cache.mkdir(parents=True, exist_ok=True)

    executable_path = build_dir / app_name
    command = [
        "swiftc",
        *(str(path) for path in sources),
        "-o",
        str(executable_path),
        "-parse-as-library",
        "-module-cache-path",
        str(module_cache),
    ]

    for framework in frameworks:
        command.extend(["-framework", framework])

    run_command(command)
    return executable_path


def write_info_plist(
    plist_path: Path,
    app_name: str,
    bundle_id: str,
    version: str,
    min_macos: str,
    icon_file_name: str | None,
) -> None:
    plist_data: dict[str, object] = {
        "CFBundleDevelopmentRegion": "en",
        "CFBundleExecutable": app_name,
        "CFBundleIdentifier": bundle_id,
        "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleName": app_name,
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": version,
        "CFBundleVersion": version,
        "LSMinimumSystemVersion": min_macos,
        "NSHighResolutionCapable": True,
    }
    if icon_file_name:
        plist_data["CFBundleIconFile"] = icon_file_name

    with plist_path.open("wb") as file_obj:
        plistlib.dump(plist_data, file_obj)


def copy_resource(path: Path, resources_dir: Path) -> None:
    destination = resources_dir / path.name
    if path.is_dir():
        shutil.copytree(path, destination, dirs_exist_ok=True)
    else:
        shutil.copy2(path, destination)


def package_app_bundle(
    app_name: str,
    bundle_id: str,
    executable_path: Path,
    output_dir: Path,
    resources: list[Path],
    icon_path: Path | None,
    version: str,
    min_macos: str,
    codesign_identity: str | None,
) -> Path:
    bundle_root = output_dir / f"{app_name}.app"
    contents_dir = bundle_root / "Contents"
    macos_dir = contents_dir / "MacOS"
    resources_dir = contents_dir / "Resources"

    if bundle_root.exists():
        shutil.rmtree(bundle_root)

    macos_dir.mkdir(parents=True, exist_ok=True)
    resources_dir.mkdir(parents=True, exist_ok=True)

    bundle_executable = macos_dir / app_name
    shutil.copy2(executable_path, bundle_executable)
    bundle_executable.chmod(bundle_executable.stat().st_mode | 0o111)

    icon_file_name = None
    if icon_path:
        icon_file_name = icon_path.name
        shutil.copy2(icon_path, resources_dir / icon_path.name)

    for resource in resources:
        copy_resource(resource, resources_dir)

    write_info_plist(
        plist_path=contents_dir / "Info.plist",
        app_name=app_name,
        bundle_id=bundle_id,
        version=version,
        min_macos=min_macos,
        icon_file_name=icon_file_name,
    )

    if codesign_identity is not None:
        run_command(
            [
                "codesign",
                "--force",
                "--deep",
                "--sign",
                codesign_identity,
                str(bundle_root),
            ]
        )

    return bundle_root


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a macOS .app bundle from Swift sources or an executable."
    )
    parser.add_argument("--app-name", required=True, help="App name and executable name.")
    parser.add_argument("--bundle-id", required=True, help="Bundle identifier.")
    parser.add_argument(
        "--sources",
        nargs="+",
        help="Swift source files to compile (use this or --executable).",
    )
    parser.add_argument(
        "--executable",
        help="Path to an already-built executable (use this or --sources).",
    )
    parser.add_argument(
        "--framework",
        action="append",
        default=[],
        help="Framework to link when compiling Swift sources. Repeat as needed.",
    )
    parser.add_argument(
        "--resource",
        action="append",
        default=[],
        help="Extra file/folder copied into .app/Contents/Resources.",
    )
    parser.add_argument("--icon", help="Optional .icns file.")
    parser.add_argument("--output-dir", default=".", help="Output directory for the .app.")
    parser.add_argument("--version", default="1.0", help="CFBundle version string.")
    parser.add_argument(
        "--min-macos",
        default="13.0",
        help="LSMinimumSystemVersion value (default: 13.0).",
    )
    parser.add_argument(
        "--codesign",
        default=None,
        help="Optional codesign identity (use '-' for ad-hoc signing).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if bool(args.sources) == bool(args.executable):
        raise SystemExit("Pass exactly one of --sources or --executable.")

    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    resources = [Path(path).expanduser().resolve() for path in args.resource]
    for resource in resources:
        if not resource.exists():
            raise SystemExit(f"Resource not found: {resource}")

    icon_path = Path(args.icon).expanduser().resolve() if args.icon else None
    if icon_path and not icon_path.exists():
        raise SystemExit(f"Icon file not found: {icon_path}")

    if args.sources:
        sources = [Path(path).expanduser().resolve() for path in args.sources]
        for source in sources:
            if not source.exists():
                raise SystemExit(f"Source file not found: {source}")
        frameworks = args.framework or ["SwiftUI", "AppKit"]
        executable_path = build_executable_from_swift(
            app_name=args.app_name,
            sources=sources,
            frameworks=frameworks,
            work_dir=output_dir,
        )
    else:
        executable_path = Path(args.executable).expanduser().resolve()
        if not executable_path.exists():
            raise SystemExit(f"Executable not found: {executable_path}")

    bundle_path = package_app_bundle(
        app_name=args.app_name,
        bundle_id=args.bundle_id,
        executable_path=executable_path,
        output_dir=output_dir,
        resources=resources,
        icon_path=icon_path,
        version=args.version,
        min_macos=args.min_macos,
        codesign_identity=args.codesign,
    )

    print(f"Created: {bundle_path}")


if __name__ == "__main__":
    main()
