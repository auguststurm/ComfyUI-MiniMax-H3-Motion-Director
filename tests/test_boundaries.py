"""Phase 5 hardening regression tests: upload caps, stale-session sweep, cache retention.

Exercises the real HTTP edges via ``asyncio.run`` plus the shared
``cache_path`` retention helpers; all filesystem state lives under ``tmp_path``.
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import time
from pathlib import Path

import pytest

from mmx_director.director.cache_path import (
    MAX_CHUNK_BYTES,
    MAX_DIRECT_UPLOAD_BYTES,
    MAX_TOTAL_CHUNKS,
    prune_stale_node_cache_dirs,
    sweep_stale_upload_sessions,
)
from mmx_director.director.http_routes import minimax_upload_video_chunk
from mmx_director.director.material_library_routes import material_library_create, material_library_upload_chunk


class _FakeUpload:
    """Minimal aiohttp request stand-in for the chunk endpoints."""

    def __init__(self, post: dict):
        self._post = post

    async def post(self):
        return self._post


def _postfile(data: bytes, name: str = "chunk.bin"):
    field = type("P", (), {})
    field.file = io.BytesIO(data)
    field.filename = name
    return field


def _mkdtemp() -> str:
    import tempfile

    return tempfile.mkdtemp()


# ---------------------------------------------------------------------------
# Oversize total_chunks rejection (both chunk routes, before session mkdir)
# ---------------------------------------------------------------------------


def test_http_chunk_rejects_oversize_total_chunks(tmp_path, monkeypatch):
    import mmx_director.director.http_routes as hr

    monkeypatch.setattr(hr, "CHUNK_ROOT", str(tmp_path))
    request = _FakeUpload(
        {
            "upload_id": "Good1",
            "filename": "v.mp4",
            "chunk": _postfile(b"x"),
            "chunk_index": "0",
            "total_chunks": "513",
        }
    )
    response = asyncio.run(minimax_upload_video_chunk(request))
    assert response.status == 400
    assert "server limit" in response.text and "observed 513" in response.text
    # Rejection happens before session creation: no disk state.
    assert not (tmp_path / "Good1").exists()


def test_material_chunk_rejects_oversize_total_chunks(tmp_path, monkeypatch):
    import mmx_director.director.material_library_routes as mlr

    monkeypatch.setattr(
        mlr.folder_paths, "get_temp_directory", lambda: str(tmp_path), raising=False
    )
    request = _FakeUpload(
        {
            "upload_id": "Good1",
            "filename": "v.mp4",
            "chunk": _postfile(b"x"),
            "chunk_index": "0",
            "total_chunks": "513",
        }
    )
    response = asyncio.run(material_library_upload_chunk(request))
    assert response.status == 400
    body = json.loads(response.text)
    assert "server limit" in body["error"] and "observed 513" in body["error"]


# ---------------------------------------------------------------------------
# Oversize single chunk (on-disk .part cap) with clean partial cleanup
# ---------------------------------------------------------------------------


def _oversize_chunk_post():
    # One byte over the cap: the server write loop stops at bound+1.
    return {
        "upload_id": "BigChunk1",
        "filename": "v.mp4",
        "chunk": _postfile(b"x" * (MAX_CHUNK_BYTES + 1)),
        "chunk_index": "0",
        "total_chunks": "1",
    }


def test_http_chunk_rejects_oversize_chunk_and_unlinks_partial(tmp_path, monkeypatch):
    import mmx_director.director.http_routes as hr

    monkeypatch.setattr(hr, "CHUNK_ROOT", str(tmp_path))
    monkeypatch.setattr(hr.folder_paths, "get_input_directory", lambda: str(tmp_path))
    request = _FakeUpload(_oversize_chunk_post())
    response = asyncio.run(minimax_upload_video_chunk(request))
    assert response.status == 400
    assert "Chunk exceeds server limit (16 MiB)" in response.text
    assert "observed" in response.text
    # The partial .part is cleaned; no assembled output either.
    parts = (
        list((tmp_path / "BigChunk1").glob("*.part"))
        if (tmp_path / "BigChunk1").exists()
        else []
    )
    assert parts == []


def test_material_chunk_rejects_oversize_chunk_and_unlinks_partial(tmp_path, monkeypatch):
    import mmx_director.director.material_library_routes as mlr

    monkeypatch.setattr(
        mlr.folder_paths, "get_temp_directory", lambda: str(tmp_path), raising=False
    )
    request = _FakeUpload(_oversize_chunk_post())
    response = asyncio.run(material_library_upload_chunk(request))
    assert response.status == 400
    body = json.loads(response.text)
    assert "Chunk exceeds server limit (16 MiB)" in body["error"]
    session = Path(tmp_path) / "minimax_material_library_chunks" / "BigChunk1"
    assert not list(session.glob("*.part"))


# ---------------------------------------------------------------------------
# Oversize assembled upload (4 GiB ceiling path with tiny patched caps)
# ---------------------------------------------------------------------------


def test_http_assembly_rejects_oversize_upload_and_cleans_up(tmp_path, monkeypatch):
    import mmx_director.director.http_routes as hr

    monkeypatch.setattr(hr, "CHUNK_ROOT", str(tmp_path))
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    monkeypatch.setattr(hr.folder_paths, "get_input_directory", lambda: str(input_dir))

    # Two small on-disk chunks + a patched MAX_UPLOAD_BYTES keeps the runtime
    # tiny while exercising the exact production accounting path.
    session = tmp_path / "Assemble1"
    session.mkdir(exist_ok=True)
    (session / "000000.part").write_bytes(b"xy" * 16)
    (session / "000001.part").write_bytes(b"xy" * 16)
    monkeypatch.setattr(hr, "MAX_UPLOAD_BYTES", 33)
    # The final chunk POST carries real bytes (as in production) and rewrites
    # 000001.part; combined with 000000 the assembled total exceeds the cap.
    request = _FakeUpload(
        {
            "upload_id": "Assemble1",
            "filename": "big.mp4",
            "chunk": _postfile(b"xy" * 16),
            "chunk_index": "1",
            "total_chunks": "2",
        }
    )
    response = asyncio.run(minimax_upload_video_chunk(request))
    assert response.status == 400
    assert "Upload exceeds server limit (4 GiB)" in response.text
    # Partial output unlinked and session swept.
    assert not (input_dir / "big.mp4").exists()
    assert not session.exists() or list(session.glob("*.part")) == []


def test_material_assembly_reject_oversize_uses_named_error(tmp_path, monkeypatch):
    import mmx_director.director.material_library_routes as mlr

    monkeypatch.setattr(
        mlr.folder_paths, "get_temp_directory", lambda: str(tmp_path), raising=False
    )
    session = Path(tmp_path) / "minimax_material_library_chunks" / "Assemble2"
    session.mkdir(parents=True, exist_ok=True)
    (session / "000000.part").write_bytes(b"z" * 40)
    (session / "000001.part").write_bytes(b"z" * 40)
    monkeypatch.setattr(mlr, "MAX_UPLOAD_BYTES", 65)
    # Final chunk POST carries real bytes (as in production) and rewrites
    # 000001.part; combined with 000000 the assembled total exceeds the cap.
    request = _FakeUpload(
        {
            "upload_id": "Assemble2",
            "filename": "big.png",
            "chunk": _postfile(b"z" * 40),
            "chunk_index": "1",
            "total_chunks": "2",
            "type": "image",
            "title": "t",
        }
    )
    response = asyncio.run(material_library_upload_chunk(request))
    assert response.status == 400
    body = json.loads(response.text)
    assert "Upload exceeds server limit (4 GiB)" in body["error"]
    # finally-block cleanup ran: session dir removed, no stray incoming temp.
    assert not session.exists()
    uploads = Path(tmp_path) / "minimax_h3_motion_director" / ".uploads"
    if uploads.exists():
        assert list(uploads.glob("incoming_*")) == []


# ---------------------------------------------------------------------------
# Oversize direct multipart material_library_create (128 MiB cap)
# ---------------------------------------------------------------------------


class _FakePart:
    def __init__(self, name, filename=None, payload=b""):
        self.name = name
        self.filename = filename
        self._payload = bytearray(payload)
        self.headers = {}

    async def read_chunk(self, size=1 << 16):
        if not self._payload:
            return b""
        data = bytes(self._payload[:size])
        del self._payload[:size]
        return data

    async def text(self):
        return "promptvalue"


class _FakeMultipartRequest:
    content_type = "multipart/form-data"

    def __init__(self, parts):
        self._parts = list(parts)

    async def multipart(self):
        async def gen():
            for part in self._parts:
                yield part

        return gen()


def test_material_create_rejects_oversize_direct_upload(tmp_path, monkeypatch):
    import mmx_director.director.material_library_routes as mlr

    monkeypatch.setattr(mlr, "MAX_DIRECT_UPLOAD_BYTES", 64)
    requests = []

    class _StoreStub:
        @staticmethod
        def create_media_from_temp(path, **kwargs):
            requests.append(Path(path).exists())
            return {"id": "x"}

    monkeypatch.setattr(mlr, "STORE", _StoreStub)
    request = _FakeMultipartRequest(
        [
            _FakePart("file", "asset.png", b"q" * 65),
            _FakePart("type"),
            _FakePart("title", None, b"t"),
        ]
    )
    response = asyncio.run(material_library_create(request))
    assert response.status == 400
    body = json.loads(response.text)
    assert "Direct upload exceeds server limit (128 MiB)" in body["error"]
    assert "observed 65" in body["error"]
    # The handler never reached the store (single-asset path).
    assert requests == []


# ---------------------------------------------------------------------------
# Stale upload session sweep
# ---------------------------------------------------------------------------


def _make_session(root: Path, name: str, age_seconds: float) -> Path:
    session = root / name
    session.mkdir(parents=True, exist_ok=True)
    (session / "000000.part").write_bytes(b"x")
    stale = time.time() - age_seconds
    os.utime(session, (stale, stale))
    return session


def test_sweep_deletes_expired_sibling_dirs_and_preserves_active_and_fresh():
    root = Path(_mkdtemp())
    active = _make_session(root, "active1", 0)
    fresh = _make_session(root, "fresh2", 60)
    stale_a = _make_session(root, "staleA", 7200)
    stale_b = _make_session(root, "staleB", 3601)
    boundary = _make_session(root, "boundary", 3600)  # exactly at TTL: kept

    swept = sweep_stale_upload_sessions(root, "active1")

    # ``boundary`` sits exactly at the TTL, so its fate is sub-second timing;
    # assert the durable facts instead of an exact swept count.
    assert swept in (2, 3), sorted(p.name for p in root.iterdir())
    assert active.exists() and fresh.exists()
    assert not stale_a.exists() and not stale_b.exists()
    assert boundary.exists() or swept == 3


def test_sweep_is_safe_on_missing_root_and_handles_busy_entries():
    missing = Path(_mkdtemp()) / "nope"
    assert sweep_stale_upload_sessions(missing, "x") == 0
    root = Path(_mkdtemp())
    _make_session(root, "busy1", 9999)
    # A stale dir with an open file must not abort the sweep (LAN/Windows lock
    # analogue; rmtree ignore_errors still removes it on Linux).
    with (root / "busy1" / "000000.part").open("rb") as handle:
        assert handle.read(1) == b"x"
        swept = sweep_stale_upload_sessions(root, "activeX")
    assert swept == 1 and not (root / "busy1").exists()


def test_chunk_endpoint_sweeps_expired_siblings_on_write(tmp_path, monkeypatch):
    import mmx_director.director.http_routes as hr

    monkeypatch.setattr(hr, "CHUNK_ROOT", str(tmp_path))
    _make_session(Path(tmp_path), "old1", 9999)
    request = _FakeUpload(
        {
            "upload_id": "Trigger1",
            "filename": "v.mp4",
            "chunk": _postfile(b"data"),
            "chunk_index": "0",
            "total_chunks": "2",
        }
    )
    response = asyncio.run(minimax_upload_video_chunk(request))
    assert response.status == 200
    assert not (tmp_path / "old1").exists(), "chunk write must sweep expired siblings"
    assert (tmp_path / "Trigger1").exists()


# ---------------------------------------------------------------------------
# prune_stale_node_cache_dirs (node-level retention, both cache roots)
# ---------------------------------------------------------------------------


def _node_dir(parent: Path, node_id: str, age_seconds: float = 0) -> Path:
    node = parent / node_id
    node.mkdir(parents=True, exist_ok=True)
    if age_seconds:
        stale = time.time() - age_seconds
        os.utime(node, (stale, stale))
    return node


@pytest.mark.parametrize(
    "cache_name", ["minimax_motion_context_cache", "minimax_seg_cache"]
)
def test_prune_evicts_stale_and_excess_dirs_while_preserving_active(cache_name):
    parent = Path(_mkdtemp()) / cache_name
    parent.mkdir(parents=True)
    active = _node_dir(parent, "9")
    # Live multi-segment slots inside the active node dir must survive.
    (active / "seg_0000.pt").write_bytes(b"pt")
    (active / "seg_0001.pt").write_bytes(b"pt")
    (active / "seg_0001.av.pt").write_bytes(b"pt")
    (active / "seg_0001.meta.json").write_text("{}", encoding="utf-8")
    keep = _node_dir(parent, "3")
    stale = _node_dir(parent, "1", age_seconds=8 * 24 * 3600)
    _node_dir(parent, "2")
    _node_dir(parent, "4")

    removed = prune_stale_node_cache_dirs(parent, active_node_id="9")

    assert removed == 1, sorted(p.name for p in parent.iterdir())
    assert not stale.exists()
    assert active.exists() and keep.exists()
    # Every live segment slot inside the active dir survives untouched.
    assert (active / "seg_0000.pt").exists()
    assert (active / "seg_0001.pt").exists()
    assert (active / "seg_0001.av.pt").exists()

    # Count-based eviction: 25 sibling nodes + active exceeds the cap of 20.
    for index in range(25):
        _node_dir(parent, f"n{index:02d}")
    prune_stale_node_cache_dirs(parent, active_node_id="9")
    survivors = [p for p in parent.iterdir() if p.name != "9"]
    assert len(survivors) <= 19
    assert active.exists() and (active / "seg_0000.pt").exists()


def test_prune_ignores_files_and_missing_dirs_and_never_touches_active():
    # Missing parent is a no-op.
    assert prune_stale_node_cache_dirs(Path(_mkdtemp()) / "none", active_node_id="1") == 0
    parent = Path(_mkdtemp())
    (parent / "loose.pt").write_bytes(b"file")  # plain files are not node dirs
    active = _node_dir(parent, "7", age_seconds=30 * 24 * 3600)
    # An ancient active dir is never removed; files are ignored.
    assert prune_stale_node_cache_dirs(parent, active_node_id="7") == 0
    assert active.exists()
    assert (parent / "loose.pt").exists()


def test_prune_resolves_compound_node_ids_like_runtime():
    parent = Path(_mkdtemp())
    # Runtime dir names come from cache_node_dir_name (":" -> "_").
    active = _node_dir(parent, "12_3")
    other = _node_dir(parent, "12", age_seconds=30 * 24 * 3600)
    prune_stale_node_cache_dirs(parent, active_node_id="12:3")
    assert active.exists()
    assert not other.exists()


# ---------------------------------------------------------------------------
# Server constants pinning (plan contract)
# ---------------------------------------------------------------------------


def test_server_constants_match_plan_contract():
    assert MAX_CHUNK_BYTES == 16 * 1024 * 1024
    assert MAX_TOTAL_CHUNKS == 512
    assert MAX_DIRECT_UPLOAD_BYTES == 128 * 1024 * 1024
    from mmx_director.director.cache_path import MAX_UPLOAD_BYTES

    assert MAX_UPLOAD_BYTES == 4 * 1024 * 1024 * 1024


