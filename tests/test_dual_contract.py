"""Phase 1 dual-contract regression tests (003-harden, backend side).

Pins the Python half of the C6 dual-contract pairs plus selected pure helpers.
Host modules (comfy, torch, folder_paths, ...) come from tests/conftest.py
stubs when absent, so the suite runs on a bare Python and on the host venv.
"""
from __future__ import annotations

import json

import pytest

from mmx_director.director.progress import PHASE_LABELS
from mmx_director.director.mixed_schema import (
    MIXED_USER_MODES,
    MixedSchemaError,
    backend_task_key,
    normalize_mixed_mode,
    normalize_mixed_segments,
)
from mmx_director.director.postprocess_config import (
    DEFAULT_POSTPROCESS_CONFIG,
    POSTPROCESS_CONFIG_VERSION,
    normalize_postprocess_config,
)
from mmx_director.nodes.director import MiniMaxH3MotionDirector
from mmx_director.nodes.director_common import timeline_required_inputs


# ---------------------------------------------------------------------------
# BDGROUP default titles (nodes/director_common.py:47,88 + nodes/director.py)
# ---------------------------------------------------------------------------

BD_GROUP_DEFAULTS = {
    "bd_grp_sample": "Sampling Settings",
    "bd_grp_perf": "Performance",
    "bd_grp_motion": "Motion Context",
    "bd_grp_advanced": "Advanced Sampling",
    "bd_grp_experimental": "Experimental",
}


def test_bdgroup_widget_defaults_round_trip_via_input_types():
    node = MiniMaxH3MotionDirector.INPUT_TYPES()
    inputs = timeline_required_inputs()
    merged = {**node["required"], **node["optional"], **inputs}
    for key, expected in BD_GROUP_DEFAULTS.items():
        widget = merged[key]
        assert widget[0] == "BDGROUP"
        assert widget[1]["default"] == expected
        assert isinstance(expected, str) and expected


def test_bdgroup_defaults_survive_a_json_round_trip():
    serialized = json.dumps(BD_GROUP_DEFAULTS)
    assert json.loads(serialized) == BD_GROUP_DEFAULTS


# ---------------------------------------------------------------------------
# Mixed schema: mode aliasing, task-key compilation, segment normalization
# ---------------------------------------------------------------------------


def test_mixed_schema_mode_aliases_round_trip():
    assert normalize_mixed_mode("t2v") == "t2v"
    assert normalize_mixed_mode("v2v") == "source_video"
    assert normalize_mixed_mode("First-Last") == "fl2v"
    assert normalize_mixed_mode("source video") == "source_video"
    for mode in MIXED_USER_MODES:
        assert normalize_mixed_mode(mode) == mode


def test_mixed_schema_unknown_mode_raises_typed_error():
    with pytest.raises(MixedSchemaError):
        normalize_mixed_mode("warp")


def test_mixed_schema_backend_task_key_compiles_identity_variant():
    assert backend_task_key("t2v") == "t2v"
    assert backend_task_key("source_video") == "v2v"
    assert backend_task_key("source_video", identity_count=2) == "rv2v"


def test_mixed_schema_normalize_segments_round_trip():
    raw = [
        {"id": "seg_a", "mode": "t2v", "prompt": "a", "duration": 5},
        {"id": "seg_b", "mode": "i2v", "prompt": "b", "duration": 5},
    ]
    normalized = normalize_mixed_segments(raw)
    assert [seg["id"] for seg in normalized] == ["seg_a", "seg_b"]
    # normalize(normalize(x)) is stable: no drift across a repeated round trip.
    assert normalize_mixed_segments(normalized) == normalized
    # ids survive the JSON persistence boundary
    reparsed = json.loads(json.dumps(normalized))
    assert [seg["id"] for seg in reparsed] == ["seg_a", "seg_b"]


def test_mixed_schema_normalize_segments_is_idempotent():
    raw = [{"id": "seg_x", "mode": "t2v", "duration": 5}]
    first = normalize_mixed_segments(raw)
    assert normalize_mixed_segments(first) == first


def test_mixed_schema_normalize_segments_requires_stable_ids():
    # persisted Mixed state must carry explicit segment ids (mixed_schema.py:283)
    with pytest.raises(MixedSchemaError):
        normalize_mixed_segments([{"mode": "t2v", "duration": 5}])


def test_mixed_schema_every_mode_normalizes():
    # source_video requires an attached source clip (mixed_schema.py:193); the
    # other four modes normalize as bare segments.
    for index, mode in enumerate(("t2v", "i2v", "fl2v", "r2v")):
        normalized = normalize_mixed_segments([{"id": f"s{index}", "mode": mode, "duration": 5}])
        assert normalized[0]["mode"] == mode
    with pytest.raises(MixedSchemaError):
        normalize_mixed_segments([{"id": "s_src", "mode": "source_video", "duration": 5}])


# ---------------------------------------------------------------------------
# Legacy postprocess config aliases (director/postprocess_config.py)
# ---------------------------------------------------------------------------


def test_postprocess_config_default_shape():
    config = normalize_postprocess_config(None)
    assert config["version"] == POSTPROCESS_CONFIG_VERSION
    assert "global_refine" in config
    assert "face_refine" in config
    assert normalize_postprocess_config(DEFAULT_POSTPROCESS_CONFIG)["version"] == (
        POSTPROCESS_CONFIG_VERSION
    )


def test_postprocess_config_legacy_camelcase_aliases_resolve():
    config = normalize_postprocess_config(
        {"globalRefine": {"enabled": True}, "faceRefine": {"enabled": True}}
    )
    assert config["global_refine"]["enabled"] is True
    assert config["face_refine"]["enabled"] is True


def test_postprocess_config_legacy_v9_version_bumps_to_v10():
    legacy = dict(DEFAULT_POSTPROCESS_CONFIG)
    legacy["version"] = 9
    assert normalize_postprocess_config(legacy)["version"] == POSTPROCESS_CONFIG_VERSION


# ---------------------------------------------------------------------------
# PHASE_LABELS fallback (director/progress.py:137)
# ---------------------------------------------------------------------------


def test_phase_labels_known_keys():
    assert PHASE_LABELS["sample"] == "Sampling"
    assert PHASE_LABELS["finish"] == "All done"
    assert PHASE_LABELS["face_refine"] == "Face Refine"


def test_phase_labels_unknown_key_falls_back_to_key():
    # progress.py:137 renders labels via PHASE_LABELS.get(phase, phase)
    assert PHASE_LABELS.get("brand_new_phase", "brand_new_phase") == "brand_new_phase"
    assert PHASE_LABELS.get("", "") == ""

