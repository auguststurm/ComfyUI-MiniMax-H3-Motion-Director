"""Shared filesystem-safe cache path helpers for ComfyUI node IDs."""
from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

# Zero dependencies: imported by both http_routes.py and
# material_library_routes.py, so keeping this module leaf-level avoids the
# http_routes <-> material_library_routes circular import.
SAFE_UPLOAD_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,159}$")

# --- upload / cache retention bounds (phase 5) -------------------------------
# C8 why: single source of truth for every cap so the HTTP 400 messages, the
# client chunkers, and the retention sweeps can never drift apart.
MAX_CHUNK_BYTES = 16 * 1024 * 1024  # 16 MiB; 2x margin above all 8 MiB client chunkers.
MAX_TOTAL_CHUNKS = 512  # 4 GiB at 8 MiB/chunk covers the largest source videos.
MAX_UPLOAD_BYTES = 4 * 1024 * 1024 * 1024  # 4 GiB assembled upload ceiling.
MAX_DIRECT_UPLOAD_BYTES = 128 * 1024 * 1024  # direct multipart; > 80 MiB client chunk threshold.
SESSION_TTL_SECONDS = 3600  # 1 hour; cleans abandoned tabs, safe for slow LAN transfers.
MAX_CACHE_NODE_DIRS = 20  # bounded node dirs per cache root.
MAX_CACHE_NODE_AGE_SECONDS = 7 * 24 * 3600  # 7 days.


def cache_node_dir_name(node_id: object) -> str:
    """Convert ComfyUI compound node IDs into Windows-safe directory names."""
    return str(node_id).replace(":", "_")


def cache_root(output_directory: str | Path, cache_name: str, node_id: object) -> Path:
    """Create and return the cache directory for one Director node."""
    root = Path(output_directory) / cache_name / cache_node_dir_name(node_id)
    root.mkdir(parents=True, exist_ok=True)
    return root


def safe_upload_session_dir(root: str | Path, upload_id: str) -> Path:
    """Resolve one upload session directory, validating the client-supplied id.

    Raises ValueError naming the fix when ``upload_id`` is not a bare token
    (``[A-Za-z0-9_-]``, no dots, no separators), so callers never rmtree a
    shared parent such as ``temp/`` or the chunk root by accident.
    """
    if not SAFE_UPLOAD_ID_RE.match(str(upload_id or "")):
        raise ValueError(
            "Invalid upload_id: use 1-160 characters of A-Z a-z 0-9 _ - "
            f"(got {upload_id!r})."
        )
    root_path = Path(root)
    candidate = root_path / str(upload_id)
    resolved = candidate.resolve()
    if not resolved.is_relative_to(Path(root).resolve()):
        raise ValueError(
            "Invalid upload_id: session directory escapes the upload root."
        )
    return candidate


def sweep_stale_upload_sessions(
    chunk_root: str | Path,
    active_upload_id: str | int | None,
    *,
    ttl_seconds: int = SESSION_TTL_SECONDS,
    now: float | None = None,
) -> int:
    """Best-effort delete of sibling session dirs older than ``ttl_seconds``.

    Called on each chunk write so abandoned browser tabs self-clean without a
    background task. The active upload's directory is never touched and one
    busy/unreadable entry never aborts the whole sweep (C8 why: a locked file
    on LAN mounts is routine, not fatal).
    """
    root = Path(chunk_root)
    now = time.time() if now is None else now
    active_name = str(active_upload_id or "")
    swept = 0
    try:
        entries = list(root.iterdir())
    except OSError:
        return 0
    for entry in entries:
        if not entry.is_dir() or entry.name == active_name:
            continue
        try:
            if now - entry.stat().st_mtime <= ttl_seconds:
                continue
        except OSError:
            continue  # C8 why: a vanished/busy sibling must not abort the sweep.
        try:
            _rmtree_path(entry)
            swept += 1
        except OSError:
            continue  # C8 why: same as above; retried on the next chunk write.
    return swept


def _rmtree_path(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


def prune_stale_node_cache_dirs(
    cache_parent_dir: str | Path,
    *,
    active_node_id: object,
    max_node_dirs: int = MAX_CACHE_NODE_DIRS,
    max_age_seconds: int = MAX_CACHE_NODE_AGE_SECONDS,
    now: float | None = None,
) -> int:
    """Bound node-level cache directories under one cache root.

    Deletes ``<node_id>`` subdirectories older than ``max_age_seconds`` and,
    beyond ``max_node_dirs``, the oldest-mtime ones first. The active node's
    directory (and every live ``seg_*`` slot inside it) is NEVER removed, so
    multi-segment timelines and the shared context/latent folder stay intact.
    """
    parent = Path(cache_parent_dir)
    if not parent.is_dir():
        return 0
    active_name = cache_node_dir_name(active_node_id)
    now = time.time() if now is None else now
    candidates: list[tuple[float, Path]] = []
    try:
        entries = [entry for entry in parent.iterdir() if entry.is_dir()]
    except OSError:
        return 0
    for entry in entries:
        if entry.name == active_name:
            continue
        try:
            candidates.append((entry.stat().st_mtime, entry))
        except OSError:
            continue  # C8 why: unreadable sibling dirs are skipped, not fatal.
    removed = 0
    # Age-based eviction first, then count-based eviction oldest-mtime first.
    for mtime, entry in list(candidates):
        if now - mtime > max_age_seconds:
            try:
                _rmtree_path(entry)
                removed += 1
            except OSError:
                continue  # C8 why: best-effort retention; retried next write.
    survivors = [(mtime, entry) for mtime, entry in candidates if entry.is_dir()]
    excess = len(survivors) + 1 - max(0, int(max_node_dirs))  # +1 reserves the active dir slot.
    if excess > 0:
        for _mtime, entry in sorted(survivors, key=lambda pair: pair[0]):
            if excess <= 0:
                break
            try:
                _rmtree_path(entry)
                removed += 1
                excess -= 1
            except OSError:
                continue  # C8 why: best-effort retention; retried next write.
    return removed

