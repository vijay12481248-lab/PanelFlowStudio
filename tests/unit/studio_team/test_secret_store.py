"""SecretStore: Windows DPAPI encrypted key store (current-user scope)."""
from __future__ import annotations

import base64
import json
import threading

import pytest

from engine.studio_team import secret_store
from engine.studio_team.secret_store import SecretStore, SecretStoreError

pytestmark = pytest.mark.skipif(
    not secret_store._IS_WINDOWS, reason="DPAPI is Windows-only"
)


@pytest.fixture()
def path(tmp_path):
    return tmp_path / "secrets.json"


def test_roundtrip(path):
    store = SecretStore(path)
    store.set("gemini", "abc123\n")
    assert store.get("gemini") == "abc123"


def test_value_is_stripped_of_surrounding_whitespace(path):
    store = SecretStore(path)
    store.set("k", "  \tkey-with-spaces \r\n")
    assert store.get("k") == "key-with-spaces"


def test_file_has_no_plaintext(path):
    store = SecretStore(path)
    store.set("k", "SECRET-VALUE-XYZ")
    raw = path.read_bytes()
    assert b"SECRET-VALUE-XYZ" not in raw
    # also not hidden as plain base64 of the value
    assert base64.b64encode(b"SECRET-VALUE-XYZ") not in raw
    assert base64.b64encode("SECRET-VALUE-XYZ".encode("utf-16-le")) not in raw
    assert json.loads(raw)["k"]  # the blob is stored under the ref


def test_empty_value_refused(path):
    store = SecretStore(path)
    with pytest.raises(ValueError):
        store.set("k", "  \n")
    assert not store.has("k")


def test_empty_ref_refused(path):
    store = SecretStore(path)
    with pytest.raises(ValueError):
        store.set("  ", "value")


def test_delete_and_has(path):
    store = SecretStore(path)
    store.set("k", "v1")
    assert store.has("k")
    store.delete("k")
    assert not store.has("k")
    assert store.get("k") is None
    store.delete("k")  # deleting a missing ref is a no-op


def test_get_missing_ref_returns_none(path):
    store = SecretStore(path)
    assert store.get("nope") is None
    store.set("other", "x")
    assert store.get("nope") is None


def test_repr_hides_values(path):
    store = SecretStore(path)
    store.set("gemini", "SECRET-VALUE-XYZ")
    assert "SECRET-VALUE-XYZ" not in repr(store)
    assert "SECRET-VALUE-XYZ" not in str(store)


def test_second_instance_reads_same_file(path):
    SecretStore(path).set("k", "shared-value")
    assert SecretStore(path).get("k") == "shared-value"


def test_overwrite_replaces_value(path):
    store = SecretStore(path)
    store.set("k", "old")
    store.set("k", "new")
    assert store.get("k") == "new"


def test_unicode_value_roundtrip(path):
    store = SecretStore(path)
    store.set("k", "klüç-中文")
    assert store.get("k") == "klüç-中文"


def test_corrupted_blob_raises_clear_error_without_secret(path):
    store = SecretStore(path)
    store.set("k", "SECRET-VALUE-XYZ")
    data = json.loads(path.read_text(encoding="utf-8"))
    blob = bytearray(base64.b64decode(data["k"]))
    for i in range(len(blob) - 16, len(blob)):
        blob[i] ^= 0xFF
    data["k"] = base64.b64encode(bytes(blob)).decode("ascii")
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(SecretStoreError) as exc:
        store.get("k")
    msg = str(exc.value) + repr(exc.value)
    assert "SECRET-VALUE-XYZ" not in msg
    assert "'k'" in msg or "k" in msg  # names the ref, not the value
    assert "re-enter" in msg.lower()


def test_foreign_blob_raises_clear_error(path):
    # not a DPAPI blob at all (what another user/machine's blob looks like to us: undecryptable)
    path.write_text(json.dumps({"k": base64.b64encode(b"not-a-dpapi-blob" * 8).decode()}), encoding="utf-8")
    with pytest.raises(SecretStoreError) as exc:
        SecretStore(path).get("k")
    assert "re-enter" in str(exc.value).lower()


def test_invalid_base64_raises_clear_error(path):
    path.write_text(json.dumps({"k": "!!!not base64!!!"}), encoding="utf-8")
    with pytest.raises(SecretStoreError):
        SecretStore(path).get("k")


def test_corrupted_file_raises_clear_error_and_is_not_overwritten(path):
    path.write_text("{ this is not json", encoding="utf-8")
    store = SecretStore(path)
    with pytest.raises(SecretStoreError):
        store.get("k")
    with pytest.raises(SecretStoreError):
        store.set("k", "v")
    assert path.read_text(encoding="utf-8") == "{ this is not json"


def test_concurrent_sets_do_not_corrupt_file(path):
    errors: list[BaseException] = []

    def worker(prefix: str):
        try:
            store = SecretStore(path)
            for i in range(15):
                store.set(f"{prefix}{i}", f"value-{prefix}-{i}")
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(p,)) for p in ("a", "b")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    json.loads(path.read_text(encoding="utf-8"))  # still valid JSON
    store = SecretStore(path)
    for p in ("a", "b"):
        for i in range(15):
            assert store.get(f"{p}{i}") == f"value-{p}-{i}"


def test_no_temp_files_left_behind(path):
    store = SecretStore(path)
    store.set("k", "v")
    store.set("k2", "v2")
    assert [p.name for p in path.parent.iterdir()] == [path.name]


def test_creates_parent_directory(tmp_path):
    nested = tmp_path / "a" / "b" / "secrets.json"
    SecretStore(nested).set("k", "v")
    assert SecretStore(nested).get("k") == "v"


def test_secret_never_logged(path, caplog):
    import logging

    with caplog.at_level(logging.DEBUG):
        store = SecretStore(path)
        store.set("k", "SECRET-VALUE-XYZ")
        store.get("k")
        store.delete("k")
    assert "SECRET-VALUE-XYZ" not in caplog.text


def test_non_windows_refuses(path, monkeypatch):
    monkeypatch.setattr(secret_store, "_IS_WINDOWS", False)
    with pytest.raises(RuntimeError, match="SecretStore needs Windows DPAPI"):
        SecretStore(path)
