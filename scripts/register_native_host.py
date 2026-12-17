#!/usr/bin/env python3
"""Register the PanelFlow Browser Bridge Native Messaging Host.

Windows: registry keys + %LOCALAPPDATA%\\PanelFlow Studio\\native_messaging\\com.panelflow.studio.bridge.json
macOS:   ~/Library/Application Support/{Google/Chrome,Microsoft Edge,Chromium}/NativeMessagingHosts/com.panelflow.studio.bridge.json
Linux:   ~/.config/{google-chrome,chromium}/NativeMessagingHosts/com.panelflow.studio.bridge.json

The extension ID is deterministic: the manifest in apps/browser-extension carries a fixed
`key`, so the unpacked extension always gets ID bdamdampopknfcfmgogieplbmfoglgke.
"""

import json
import os
import stat
import sys
from pathlib import Path

HOST_NAME = "com.panelflow.studio.bridge"
HOST_DESCRIPTION = "PanelFlow Studio Universal Browser Bridge Native Host"

PROJECT_ROOT = Path(__file__).resolve().parent.parent
NATIVE_HOST_PY = PROJECT_ROOT / "engine" / "browser_bridge" / "native_host.py"

_venv_candidates = [
    PROJECT_ROOT / ".venv" / "Scripts" / "python.exe",  # Windows
    PROJECT_ROOT / ".venv" / "bin" / "python",          # macOS/Linux
]
PYTHON_EXE = next((p for p in _venv_candidates if p.exists()), Path(sys.executable))

# Deterministic extension id from apps/browser-extension/manifest.json "key" (first), others are legacy candidates.
ALLOWED_ORIGINS = [
    "chrome-extension://bdamdampopknfcfmgogieplbmfoglgke/",
    "chrome-extension://padcbffcbkcmomcimnfibjcenfnfdgjm/",
    "chrome-extension://mapllghbkffhindhjbolmocikdlhmeie/",
    "chrome-extension://hkckcocfjbbbophpgnaihnopidmiklpb/",
]


def _host_dir() -> Path:
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
        return Path(local) / "PanelFlow Studio" / "native_messaging"
    if sys.platform == "darwin":
        return Path.home() / ".panelflow" / "native_messaging"
    return Path.home() / ".local" / "share" / "panelflow" / "native_messaging"


HOST_DIR = _host_dir()
HOST_DIR.mkdir(parents=True, exist_ok=True)


def _launcher() -> Path:
    if sys.platform == "win32":
        bat = HOST_DIR / "panelflow_bridge_host.bat"
        bat.write_text(f"@echo off\r\n\"{PYTHON_EXE}\" -u \"{NATIVE_HOST_PY}\"\r\n", encoding="utf-8")
        print(f"Created Native Host launcher script: {bat}")
        return bat
    sh = HOST_DIR / "panelflow_bridge_host.sh"
    sh.write_text(f'#!/bin/sh\nexec "{PYTHON_EXE}" -u "{NATIVE_HOST_PY}"\n', encoding="utf-8")
    sh.chmod(sh.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    print(f"Created Native Host launcher script: {sh}")
    return sh


def _manifest_data(launcher: Path) -> dict:
    return {
        "name": HOST_NAME,
        "description": HOST_DESCRIPTION,
        "path": str(launcher),
        "type": "stdio",
        "allowed_origins": ALLOWED_ORIGINS,
    }


def _register_windows(launcher: Path) -> None:
    import winreg

    manifest_path = HOST_DIR / f"{HOST_NAME}.json"
    manifest_path.write_text(json.dumps(_manifest_data(launcher), indent=2), encoding="utf-8")
    print(f"Created Native Host manifest: {manifest_path}")
    for reg_path in (r"Software\Google\Chrome\NativeMessagingHosts", r"Software\Microsoft\Edge\NativeMessagingHosts"):
        full_key_path = f"{reg_path}\\{HOST_NAME}"
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, full_key_path) as key:
                winreg.SetValue(key, "", winreg.REG_SZ, str(manifest_path))
            print(f"Registered in Registry: HKCU\\{full_key_path} -> {manifest_path}")
        except Exception as exc:
            print(f"Warning: Failed to register HKCU\\{full_key_path}: {exc}")


def _register_posix(launcher: Path) -> None:
    data = json.dumps(_manifest_data(launcher), indent=2)
    if sys.platform == "darwin":
        support = Path.home() / "Library" / "Application Support"
        targets = [
            support / "Google" / "Chrome" / "NativeMessagingHosts",
            support / "Microsoft Edge" / "NativeMessagingHosts",
            support / "Chromium" / "NativeMessagingHosts",
        ]
    else:  # linux
        config = Path.home() / ".config"
        targets = [
            config / "google-chrome" / "NativeMessagingHosts",
            config / "chromium" / "NativeMessagingHosts",
        ]
    for target_dir in targets:
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            manifest_path = target_dir / f"{HOST_NAME}.json"
            manifest_path.write_text(data, encoding="utf-8")
            print(f"Installed Native Host manifest: {manifest_path} -> {launcher}")
        except OSError as exc:
            print(f"Warning: skipped {target_dir} ({exc}). Install that browser first, then re-run this script.")


def main() -> None:
    print(f"Configuring PanelFlow Native Messaging Host ({HOST_NAME})...")
    print(f"Python: {PYTHON_EXE}")
    launcher = _launcher()
    if sys.platform == "win32":
        _register_windows(launcher)
    else:
        _register_posix(launcher)
    print("Native Messaging Host registration complete.")
    print("Now load the unpacked extension in Chrome: chrome://extensions -> Developer mode -> Load unpacked -> apps/browser-extension")


if __name__ == "__main__":
    main()
