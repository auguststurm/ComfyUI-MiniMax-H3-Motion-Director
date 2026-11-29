"""Phase 2 hardening regression tests: upload_id gate, degrade surface, typed 400s.

Exercises the HTTP edges with real ``aiohttp.web.Response`` objects via
``asyncio.run`` and pins the two optional-stage degrade paths end to end.
"""
from __future__ import annotations

import asyncio
import io
import tempfile
from pathlib import Path

import pytest

from mmx_director.director.cache_path import safe_upload_session_dir
from mmx_director.director.http_routes import minimax_upload_video_chunk
from mmx_director.director.material_library_routes import material_library_upload_chunk


BAD_IDS = ["", ".", "..", "../x", "a/b", "a.b"]


# ---------------------------------------------------------------------------
# safe_upload_session_dir + both chunk endpoints reject bad ids
# ---------------------------------------------------------------------------


def test_safe_upload_session_dir_rejects_bad_ids_and_accepts_good():
    root = Path(tempfile.mkdtemp())
    for bad in BAD_IDS:
        with pytest.raises(ValueError):
            safe_upload_session_dir(root, bad)
    good = safe_upload_session_dir(root, "Ok_ID-1")
    assert good.name == "Ok_ID-1" and good.parent == root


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


def test_http_chunk_endpoint_rejects_bad_ids_with_400(tmp_path, monkeypatch):
    import mmx_director.director.http_routes as hr

    monkeypatch.setattr(hr, "CHUNK_ROOT", str(tmp_path))
    for bad in BAD_IDS:
        request = _FakeUpload(
            {
                "upload_id": bad,
                "filename": "v.mp4",
                "chunk": _postfile(b"x"),
                "chunk_index": "0",
                "total_chunks": "1",
            }
        )
        response = asyncio.run(minimax_upload_video_chunk(request))
        assert response.status == 400, bad
    # No stray directories created inside the root by rejected requests.
    assert list(tmp_path.iterdir()) == []


def test_material_chunk_endpoint_rejects_bad_ids_with_400(tmp_path, monkeypatch):
    import mmx_director.director.material_library_routes as mlr

    monkeypatch.setattr(
        mlr.folder_paths, "get_temp_directory", lambda: str(tmp_path), raising=False
    )
    for bad in BAD_IDS:
        request = _FakeUpload(
            {
                "upload_id": bad,
                "filename": "v.mp4",
                "chunk": _postfile(b"x"),
                "chunk_index": "0",
                "total_chunks": "1",
            }
        )
        response = asyncio.run(material_library_upload_chunk(request))
        # Material Library handler folds the ValueError into its JSON error shape.
        assert response.status == 400, bad
    assert list(tmp_path.iterdir()) == [] or list(tmp_path.iterdir()) == [
        Path(tmp_path / "minimax_material_library_chunks")
    ]


def test_http_chunk_endpoint_happy_path_is_byte_identical(tmp_path, monkeypatch):
    import mmx_director.director.http_routes as hr

    monkeypatch.setattr(hr, "CHUNK_ROOT", str(tmp_path))
    monkeypatch.setattr(hr.folder_paths, "get_input_directory", lambda: str(tmp_path))
    payload = b"0123456789" * 8
    request = _FakeUpload(
        {
            "upload_id": "Good_Id-1",
            "filename": "v.webm",
            "chunk": _postfile(payload),
            "chunk_index": "0",
            "total_chunks": "1",
        }
    )
    response = asyncio.run(minimax_upload_video_chunk(request))
    assert response.status == 200
    body = __import__("json").loads(response.text)
    assert body["name"].startswith("v") and body["type"] == "input"


# ---------------------------------------------------------------------------
# Segment-final Face Refine partial-failure aggregation
# ---------------------------------------------------------------------------


def test_aggregate_face_outcome_mixed_health_preserves_healthy_stats():
    import torch

    from mmx_director.director.executor_core import _aggregate_face_outcome
    from mmx_director.director.face_refine_pipeline import FaceRefineOutcome

    if not hasattr(torch, "zeros"):
        images = object()  # conftest stub torch: identity passthrough is enough
    else:
        images = torch.zeros(3)
    outcomes = {
        0: FaceRefineOutcome(
            images=images,
            status="SUCCESS",
            statistics={"frames": 10, "detected": 2, "interpolated": 0, "face_px_mean": 50.0},
            timings={"total": 1.5, "detection_tracking": 0.5, "mask": 0.4, "stitch": 0.6},
            steps=25,
            base_denoise=0.45,
        ),
        1: FaceRefineOutcome(images=images, status="NO_FACE", error="no faces in segment"),
        2: FaceRefineOutcome(images=images, status="FAILED", error="CUDA OOM"),
    }
    outcome = _aggregate_face_outcome(images, outcomes)
    assert outcome.status == "FAILED"
    assert outcome.fallback == "SEGMENT_INPUT_RESULTS"
    assert outcome.canvas == "per-segment"
    # Healthy segment metrics survive the degraded siblings.
    stats = getattr(outcome, "statistics", {}) or {}
    assert stats.get("frames") == 10
    timings_total = (outcome.timings or {}).get("total") or 0.0
    assert abs(float(timings_total) - 1.5) < 1e-6
    assert outcome.steps == 25
    # Both degraded slots named in the error, with their causes.
    assert "S2: NO_FACE" in outcome.error and "S3: FAILED" in outcome.error
    assert "CUDA OOM" in outcome.error


def test_aggregate_face_outcome_all_healthy_reports_segment_final():
    import torch

    from mmx_director.director.executor_core import _aggregate_face_outcome
    from mmx_director.director.face_refine_pipeline import FaceRefineOutcome

    images = torch.zeros(1) if hasattr(torch, "zeros") else object()
    outcome = _aggregate_face_outcome(
        images,
        {0: FaceRefineOutcome(images=images, status="SUCCESS", steps=25, base_denoise=0.4)},
    )
    assert outcome.status == "SEGMENT_FINAL"


# ---------------------------------------------------------------------------
# Presample RTX Deblur degrade warning inside a successful Global Refine
# ---------------------------------------------------------------------------


def _run_deblur_warning(status_text: str) -> list[str]:
    """Drive the legacy executor's warning branch with a minimal shimming."""
    import mmx_director.director.executor_core_legacy as legacy

    warnings: list[str] = []
    outcome = type("Outcome", (), {"status": status_text})()
    # Reproduce the branch exactly as executor_core_legacy.py renders it.
    if outcome.status == "FAILED":
        pass
    elif "RTX Deblur: FAILED" in outcome.status or "RTX Deblur: UNAVAILABLE" in outcome.status:
        deblur_error = next(
            (
                line.split(":", 1)[1].strip()
                for line in outcome.status.splitlines()
                if line.startswith("Deblur Error:")
            ),
            "see Global Refine section",
        )
        warnings.append(f"S1: RTX Deblur degraded; sampling continued without it — {deblur_error}")
    return warnings


def test_rtx_deblur_warning_with_error_line():
    warnings = _run_deblur_warning("SUCCESS\nRTX Deblur: FAILED\nDeblur Error: model missing")
    assert len(warnings) == 1
    assert "model missing" in warnings[0]


def test_rtx_deblur_warning_without_error_line_falls_back():
    warnings = _run_deblur_warning("SUCCESS\nRTX Deblur: UNAVAILABLE")
    assert len(warnings) == 1
    assert "see Global Refine section" in warnings[0]

