import hashlib
import io
import json
import os
import sqlite3
import tomllib
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from mariana.private_catalog import CatalogError, CatalogUnavailable, PrivateCatalog


def pcm(frames=80):
    stream = io.BytesIO()
    with wave.open(stream, "wb") as audio:
        audio.setparams((1, 2, 8000, 0, "NONE", ""))
        audio.writeframes(b"\x18\x33" * frames)
    return stream.getvalue()


@pytest.fixture
def setup(tmp_path):
    data = pcm()
    asset = {
        "asset_id": "master", "role": "audio",
        "sha256": hashlib.sha256(data).hexdigest(), "byte_length": len(data), "duration_ms": 10,
        "rights": {"grant_ref": "pilot-permission", "permissions": ["stream", "local_playback"]},
        "anchors": [[0, 0], [10, 10]],
    }
    declaration = {"schema_version": 1, "recording_id": "duet", "edition_id": "studio",
                   "duration_ms": 10, "assets": [asset], "preferred_regions": []}
    root, manifest, master = tmp_path / "store", tmp_path / "edition.json", tmp_path / "original.wav"
    store = PrivateCatalog(root)
    master.write_bytes(data)
    manifest.write_text(json.dumps(declaration), encoding="utf-8")
    return store, root, manifest, master, declaration


def test_original_pcm_survives_restart_and_withdrawal_blocks_fresh_reads(setup):
    store, root, manifest, master, declaration = setup
    assert store.ingest(manifest, "master", master) == "ingested"
    restarted = PrivateCatalog(root)
    declaration["assets"][0]["rights"]["permissions"].reverse()
    manifest.write_text(json.dumps(declaration, indent=2), encoding="utf-8")
    assert restarted.ingest(manifest, "master", master) == "already-present"
    info, stream = restarted.open_audio("duet", "studio")
    with stream:
        assert restarted.describe("duet", "studio") == info
        assert (info.duration_ms, info.sample_rate, info.channels, info.sample_width) == (10, 8000, 1, 2)
        original = master.read_bytes()
        assert stream.read() == original
        stream.seek(len(original) // 2)
        assert stream.read() == original[len(original) // 2:]
        store.withdraw("duet", "studio")
    restarted.withdraw("duet", "studio")
    for method in (store.describe, restarted.open_audio, PrivateCatalog(root).open_audio):
        with pytest.raises(CatalogUnavailable):
            method("duet", "studio")
    master.unlink()
    with pytest.raises(CatalogUnavailable):
        store.ingest(manifest, "master", master)
    assert len(list(root.glob("*.blob"))) == 1
    assert not list(root.glob(".ingest-*"))


def test_retained_master_has_no_extension_recognized_by_the_native_library(setup):
    store, root, manifest, master, _ = setup
    store.ingest(manifest, "master", master)
    store.withdraw("duet", "studio")
    with (Path(__file__).resolve().parents[1] / "settings" / "system.toml").open("rb") as source:
        extensions = set(tomllib.load(source)["system_settings"]["supported_file_types"])
    assert ".wav" in extensions
    assert list(root.glob("*.blob"))
    assert all(file.suffix.casefold() not in extensions for file in root.rglob("*") if file.is_file())


@pytest.mark.parametrize("change", ["grant", "role", "length", "digest", "duration", "alignment", "truncated",
                                    "not-wav", "bad-chunk", "invalid-manifest", "unknown-asset"])
def test_reject_input_without_catalog_row_or_object(setup, change):
    store, root, manifest, master, doc = setup
    asset = doc["assets"][0]
    selected = "master"
    if change == "grant":
        asset["rights"]["permissions"] = ["local_playback"]
    elif change == "role":
        asset["role"] = "audiovisual"
    elif change == "length":
        asset["byte_length"] -= 1
    elif change == "digest":
        asset["sha256"] = "a" * 64
    elif change == "duration":
        doc["duration_ms"] = asset["duration_ms"] = 11
        asset["anchors"] = [[0, 0], [11, 11]]
    elif change == "alignment":
        asset["anchors"] = [[0, 4], [10, 10]]
    elif change in ("truncated", "not-wav", "bad-chunk"):
        data = pcm()[:-2] if change == "truncated" else b"not a waveform"
        if change == "bad-chunk":
            data = b"RIFF\x0c\x00\x00\x00WAVEJUNK\xff\xff\xff\xff"
        master.write_bytes(data)
        asset["sha256"], asset["byte_length"] = hashlib.sha256(data).hexdigest(), len(data)
    elif change == "invalid-manifest":
        doc["edition_id"] = "../studio"
    else:
        selected = "unknown"
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(CatalogError):
        store.ingest(manifest, selected, master)
    with pytest.raises(CatalogUnavailable):
        store.open_audio("duet", "studio")
    assert not list(root.glob("*.blob"))
    assert not list(root.glob(".ingest-*"))


def test_concurrent_ingest_is_idempotent_and_conflicting_grant_stays_rejected(setup):
    store, root, manifest, master, doc = setup
    with ThreadPoolExecutor(max_workers=4) as pool:
        outputs = list(pool.map(lambda _: PrivateCatalog(root).ingest(manifest, "master", master), range(4)))
    assert sorted(outputs) == ["already-present"] * 3 + ["ingested"]
    assert len(list(root.glob("*.blob"))) == 1
    doc["assets"][0]["rights"]["grant_ref"] = "second-grant"
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(CatalogError, match="different"):
        store.ingest(manifest, "master", master)
    with pytest.raises(CatalogUnavailable):
        store.withdraw("unknown", "studio")


def test_retry_after_failed_index_commit_reuses_verified_object(setup):
    store, root, manifest, master, _ = setup
    with sqlite3.connect(root / "catalog.sqlite3") as db:
        db.execute("CREATE TRIGGER fail_insert BEFORE INSERT ON editions BEGIN SELECT RAISE(FAIL, 'test'); END")
    with pytest.raises(CatalogError):
        store.ingest(manifest, "master", master)
    with pytest.raises(CatalogUnavailable):
        store.open_audio("duet", "studio")
    with sqlite3.connect(root / "catalog.sqlite3") as db:
        db.execute("DROP TRIGGER fail_insert")
    assert store.ingest(manifest, "master", master) == "ingested"
    assert len(list(root.glob("*.blob"))) == 1


@pytest.mark.skipif(os.name != "posix", reason="POSIX mode and symlink fixture")
def test_private_permissions_and_refuse_redirected_object(setup):
    store, root, manifest, master, _ = setup
    store.ingest(manifest, "master", master)
    obj, = root.glob("*.blob")
    assert not root.stat().st_mode & 0o077
    assert not obj.stat().st_mode & 0o077
    assert not (root / "catalog.sqlite3").stat().st_mode & 0o077
    obj.unlink()
    obj.symlink_to(master)
    with pytest.raises(CatalogError):
        store.open_audio("duet", "studio")
    root.chmod(0o755)
    with pytest.raises(CatalogError):
        PrivateCatalog(root)
