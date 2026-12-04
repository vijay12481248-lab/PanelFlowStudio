#!/usr/bin/env python3
"""Register the PanelFlow Browser Bridge Native Messaging Host in Windows Registry."""

import json
import os
import sys
import winreg
from pathlib import Path

HOST_NAME = "com.panelflow.studio.bridge"
HOST_DESCRIPTION = "PanelFlow Studio Universal Browser Bridge Native Host"

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PYTHON_EXE = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
if not PYTHON_EXE.exists():
    PYTHON_EXE = Path(sys.executable)

LOCAL_APPDATA = os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
TARGET_DIR = Path(LOCAL_APPDATA) / "PanelFlow Studio" / "native_messaging"
TARGET_DIR.mkdir(parents=True, exist_ok=True)

BAT_PATH = TARGET_DIR / "panelflow_bridge_host.bat"
MANIFEST_PATH = TARGET_DIR / f"{HOST_NAME}.json"


def write_launcher_bat() -> None:
    content = f"@echo off\r\n\"{PYTHON_EXE}\" -u \"{PROJECT_ROOT / 'engine' / 'browser_bridge' / 'native_host.py'}\"\r\n"
    BAT_PATH.write_text(content, encoding="utf-8")
    print(f"Created Native Host launcher script: {BAT_PATH}")


def write_manifest(allowed_origins: list[str] | None = None) -> None:
    if not allowed_origins:
        allowed_origins = [
            "chrome-extension://bdamdampopknfcfmgogieplbmfoglgke/",
            "chrome-extension://padcbffcbkcmomcimnfibjcenfnfdgjm/",
            "chrome-extension://mapllghbkffhindhjbolmocikdlhmeie/",
            "chrome-extension://hkckcocfjbbbophpgnaihnopidmiklpb/",
        ]

    manifest_data = {
        "name": HOST_NAME,
        "description": HOST_DESCRIPTION,
        "path": str(BAT_PATH),
        "type": "stdio",
        "allowed_origins": allowed_origins,
    }

    MANIFEST_PATH.write_text(json.dumps(manifest_data, indent=2), encoding="utf-8")
    print(f"Created Native Host manifest: {MANIFEST_PATH}")


def register_in_windows_registry() -> None:
    keys_to_register = [
        r"Software\Google\Chrome\NativeMessagingHosts",
        r"Software\Microsoft\Edge\NativeMessagingHosts",
    ]

    for reg_path in keys_to_register:
        full_key_path = f"{reg_path}\\{HOST_NAME}"
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, full_key_path) as key:
                winreg.SetValue(key, "", winreg.REG_SZ, str(MANIFEST_PATH))
            print(f"Registered in Registry: HKCU\\{full_key_path} -> {MANIFEST_PATH}")
        except Exception as exc:
            print(f"Warning: Failed to register HKCU\\{full_key_path}: {exc}")


def main() -> None:
    print(f"Configuring PanelFlow Native Messaging Host ({HOST_NAME})...")
    write_launcher_bat()
    write_manifest()
    register_in_windows_registry()
    print("Native Messaging Host registration complete.")


if __name__ == "__main__":
    main()
