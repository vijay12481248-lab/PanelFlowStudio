"""Encrypted API-key store for the Studio Team (Windows DPAPI, current-user scope).

One JSON file maps ``ref -> base64(DPAPI blob)``. A blob can only be opened by the same Windows
user on the same machine, so the file is useless if copied elsewhere. Values never appear in the
file, in ``repr``, in exceptions or in logs. (Named ``secret_store`` and not ``secrets`` because
that would shadow the standard library module for scripts run from this folder.)
"""
from __future__ import annotations

import base64
import binascii
import ctypes
import json
import os
import sys
import tempfile
import threading
from ctypes import wintypes
from pathlib import Path
from typing import Optional

_IS_WINDOWS = sys.platform == "win32"

# Scopes the blobs to this application on top of the user scope.
_ENTROPY = b"PanelFlow.StudioTeam.SecretStore.v1"
_CRYPTPROTECT_UI_FORBIDDEN = 0x1

# One lock for every store in the process: set/delete are read-modify-write on a shared file.
_LOCK = threading.RLock()


class SecretStoreError(RuntimeError):
    """A secret could not be read or written. Messages never contain secret material."""


if _IS_WINDOWS:

    class _DataBlob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DataBlob),  # pDataIn
        wintypes.LPCWSTR,  # szDataDescr
        ctypes.POINTER(_DataBlob),  # pOptionalEntropy
        ctypes.c_void_p,  # pvReserved
        ctypes.c_void_p,  # pPromptStruct
        wintypes.DWORD,  # dwFlags
        ctypes.POINTER(_DataBlob),  # pDataOut
    ]
    _crypt32.CryptProtectData.restype = wintypes.BOOL
    _crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DataBlob),  # pDataIn
        ctypes.POINTER(wintypes.LPWSTR),  # ppszDataDescr
        ctypes.POINTER(_DataBlob),  # pOptionalEntropy
        ctypes.c_void_p,  # pvReserved
        ctypes.c_void_p,  # pPromptStruct
        wintypes.DWORD,  # dwFlags
        ctypes.POINTER(_DataBlob),  # pDataOut
    ]
    _crypt32.CryptUnprotectData.restype = wintypes.BOOL
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p

    def _blob_in(data: bytes) -> tuple[_DataBlob, "ctypes.Array"]:
        buf = ctypes.create_string_buffer(data, len(data))  # keep alive while the blob is used
        return _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf

    def _take_output(blob: _DataBlob) -> bytes:
        try:
            return ctypes.string_at(blob.pbData, blob.cbData)
        finally:
            _kernel32.LocalFree(ctypes.cast(blob.pbData, ctypes.c_void_p))

    def _protect(plain: bytes) -> bytes:
        din, _keep1 = _blob_in(plain)
        ent, _keep2 = _blob_in(_ENTROPY)
        out = _DataBlob()
        if not _crypt32.CryptProtectData(
            ctypes.byref(din), "PanelFlow", ctypes.byref(ent), None, None,
            _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out),
        ):
            raise SecretStoreError(f"Windows could not encrypt the key (error {ctypes.get_last_error()}).")
        return _take_output(out)

    def _unprotect(blob: bytes) -> Optional[bytes]:
        """Decrypted bytes, or None when Windows refuses the blob."""
        din, _keep1 = _blob_in(blob)
        ent, _keep2 = _blob_in(_ENTROPY)
        out = _DataBlob()
        if not _crypt32.CryptUnprotectData(
            ctypes.byref(din), None, ctypes.byref(ent), None, None,
            _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out),
        ):
            return None
        return _take_output(out)


class SecretStore:
    """``set/get/delete/has`` for named secrets, encrypted for the current Windows user."""

    def __init__(self, path: Path):
        if not _IS_WINDOWS:
            raise RuntimeError("SecretStore needs Windows DPAPI")
        self._path = Path(path)

    def __repr__(self) -> str:
        return f"SecretStore(path={str(self._path)!r})"

    # -- file access -------------------------------------------------------------------------
    def _read(self) -> dict[str, str]:
        try:
            raw = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}
        except OSError as exc:
            raise SecretStoreError(f"Cannot read the secret file {self._path}: {exc.strerror or 'I/O error'}.") from None
        try:
            data = json.loads(raw)
        except ValueError:
            raise SecretStoreError(
                f"The secret file {self._path} is not valid JSON; it was left untouched. "
                "Re-enter the keys after moving it aside."
            ) from None
        if not isinstance(data, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in data.items()):
            raise SecretStoreError(
                f"The secret file {self._path} has an unexpected layout; it was left untouched."
            )
        return data

    def _write(self, data: dict[str, str]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=self._path.name + ".", suffix=".tmp", dir=str(self._path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, sort_keys=True)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self._path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    @staticmethod
    def _check_ref(ref: str) -> str:
        if not isinstance(ref, str) or not ref.strip():
            raise ValueError("secret ref must be a non-empty string")
        return ref

    # -- public API --------------------------------------------------------------------------
    def set(self, ref: str, value: str) -> None:
        self._check_ref(ref)
        clean = value.strip() if isinstance(value, str) else ""
        if not clean:
            raise ValueError("secret value is empty")
        blob = _protect(clean.encode("utf-8"))
        with _LOCK:
            data = self._read()
            data[ref] = base64.b64encode(blob).decode("ascii")
            self._write(data)

    def get(self, ref: str) -> Optional[str]:
        with _LOCK:
            encoded = self._read().get(ref)
        if encoded is None:
            return None
        try:
            blob = base64.b64decode(encoded.encode("ascii"), validate=True)
        except (binascii.Error, ValueError, UnicodeEncodeError):
            plain = None
        else:
            plain = _unprotect(blob)
        if plain is None:
            raise SecretStoreError(
                f"The stored key {ref!r} cannot be decrypted (damaged, or saved by another Windows user or "
                "machine). Re-enter it."
            )
        try:
            return plain.decode("utf-8")
        except UnicodeDecodeError:
            raise SecretStoreError(f"The stored key {ref!r} is damaged. Re-enter it.") from None

    def delete(self, ref: str) -> None:
        with _LOCK:
            data = self._read()
            if ref in data:
                del data[ref]
                self._write(data)

    def has(self, ref: str) -> bool:
        with _LOCK:
            return ref in self._read()
