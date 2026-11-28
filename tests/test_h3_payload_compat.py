"""Payload self-test against the installed ComfyUI MiniMaxH3 source.

Current ComfyUI builds ``cond_video_latents`` in ``MiniMaxH3._cond_latents``
and only merges that dict from ``extra_conds``. The self-test has to accept
that shape. It still refuses a build that dropped the field.
"""

from __future__ import annotations

import importlib
import inspect
import sys
import types
from pathlib import Path

import pytest
import torch

ROOT = Path(__file__).parents[1]
PKG = "minimax_h3_payload_under_test"


class _Payload:
    def __init__(self, cond):
        self.cond = cond


def _reset_payload_state(module):
    module._applied = False
    module._failure_reason = None
    module._orig_extra_conds = None


def _load_package():
    if PKG in sys.modules:
        return sys.modules[PKG]
    package = types.ModuleType(PKG)
    package.__path__ = [str(ROOT)]
    package.__package__ = PKG
    sys.modules[PKG] = package
    return package


@pytest.fixture
def payload_module(monkeypatch):
    import comfy.model_base as model_base

    _load_package()
    module = importlib.import_module(PKG + ".patches.h3_payload")
    original_cls = model_base.MiniMaxH3
    original_extra = original_cls.extra_conds
    _reset_payload_state(module)
    monkeypatch.setattr(module, "model_base", model_base)
    yield module
    model_base.MiniMaxH3 = original_cls
    original_cls.extra_conds = original_extra
    _reset_payload_state(module)


def test_installed_extra_conds_delegates_cond_video_latents(payload_module):
    """Lock the check to this ComfyUI, where the literal left extra_conds."""
    cls = payload_module.model_base.MiniMaxH3
    extra = inspect.getsource(cls.extra_conds)
    cond = inspect.getsource(cls._cond_latents)
    assert "cond_video_latents" not in extra
    assert "_cond_latents(" in extra
    assert "cond_video_latents" in cond
    assert payload_module._missing_payload_fields(cls) == []


def test_installed_payload_patch_applies_and_stays_idempotent(payload_module):
    cls = payload_module.model_base.MiniMaxH3
    keyframes = [{"latent": "kf-video", "audio_latent": "kf-audio"}]
    refs = [
        {"latent": "ref-video", "audio_latent": "ref-audio"},
        {"latent": "ref-only"},
    ]
    native = cls._cond_latents(keyframes, refs)
    merged = dict(native)
    payload_module.merge_payload_latents(merged, keyframes, refs, frame_count=17)
    assert merged["cond_video_latents"] == native["cond_video_latents"] == [
        "kf-video",
        "ref-video",
        "ref-only",
    ]
    assert merged["cond_audio_latents"] == native["cond_audio_latents"] == [
        "kf-audio",
        "ref-audio",
    ]
    assert merged["frame_count"] == 17

    assert payload_module.apply_patch() is True
    assert payload_module.is_applied() is True
    assert payload_module.failure_reason() is None
    assert payload_module.apply_patch() is True


class _LegacyExtra:
    """Older ComfyUI: the field is assigned inside extra_conds, refs overwrite."""

    def extra_conds(self, **kwargs):
        keyframes = kwargs.get("minimax_keyframes", None) or []
        refs = kwargs.get("minimax_refs", None) or []
        del keyframes
        payload = {
            "cond_video_latents": [ref["latent"] for ref in refs if ref.get("latent") is not None],
            "cond_audio_latents": [
                ref["audio_latent"] for ref in refs if ref.get("audio_latent") is not None
            ],
        }
        return {"minimax_payload": _Payload(payload)}


class _MovedField:
    def extra_conds(self, **kwargs):
        keyframes = kwargs.get("minimax_keyframes", None)
        refs = kwargs.get("minimax_refs", None)
        payload = {}
        payload.update(self._cond_latents(keyframes, refs))
        return {"minimax_payload": _Payload(payload)}

    @staticmethod
    def _cond_latents(keyframes, refs):
        keyframes, refs = keyframes or [], refs or []
        return {
            "cond_video_latents": [kf["latent"] for kf in keyframes if kf.get("latent") is not None]
            + [ref["latent"] for ref in refs if ref.get("latent") is not None],
            "cond_audio_latents": [
                kf["audio_latent"] for kf in keyframes if kf.get("audio_latent") is not None
            ]
            + [ref["audio_latent"] for ref in refs if ref.get("audio_latent") is not None],
        }


class _UncalledHelper:
    def extra_conds(self, **kwargs):
        kwargs.get("minimax_keyframes", None)
        kwargs.get("minimax_refs", None)
        return {"minimax_payload": _Payload({})}

    @staticmethod
    def _cond_latents(keyframes, refs):
        del keyframes, refs
        return {"cond_video_latents": []}


class _DroppedField:
    def extra_conds(self, **kwargs):
        keyframes = kwargs.get("minimax_keyframes", None)
        refs = kwargs.get("minimax_refs", None)
        del keyframes, refs
        return {"minimax_payload": _Payload({})}


def _install_cls(payload_module, cls):
    _reset_payload_state(payload_module)
    payload_module.model_base.MiniMaxH3 = cls


def test_legacy_inline_field_still_patches_and_restores_keyframe_order(payload_module):
    _install_cls(payload_module, _LegacyExtra)
    assert payload_module.apply_patch() is True
    out = _LegacyExtra.extra_conds(
        _LegacyExtra(),
        minimax_keyframes=[{"latent": "kf", "audio_latent": "kf-a"}],
        minimax_refs=[{"latent": "ref", "audio_latent": "ref-a"}],
        minimax_frame_count=9,
    )
    payload = out["minimax_payload"].cond
    assert payload["cond_video_latents"] == ["kf", "ref"]
    assert payload["cond_audio_latents"] == ["kf-a", "ref-a"]
    assert payload["frame_count"] == 9


def test_moved_field_patch_keeps_keyframe_then_reference_order(payload_module):
    _install_cls(payload_module, _MovedField)
    assert payload_module.apply_patch() is True
    out = _MovedField.extra_conds(
        _MovedField(),
        minimax_keyframes=[{"latent": "kf", "audio_latent": "kf-a"}],
        minimax_refs=[{"latent": "ref", "audio_latent": "ref-a"}],
    )
    assert out["minimax_payload"].cond["cond_video_latents"] == ["kf", "ref"]
    assert out["minimax_payload"].cond["cond_audio_latents"] == ["kf-a", "ref-a"]


def test_uncalled_helper_is_still_a_startup_failure(payload_module):
    _install_cls(payload_module, _UncalledHelper)
    assert payload_module.apply_patch() is False
    assert payload_module.is_applied() is False
    assert "cond_video_latents" in payload_module.failure_reason()


def test_dropped_field_is_still_a_startup_failure(payload_module):
    import comfy.ldm.minimax.model as mm

    layout = importlib.import_module(PKG + ".patches.h3_layout")
    patches = importlib.import_module(PKG + ".patches")
    original_init = mm.PackedLayout.__init__
    layout._applied = False
    layout._orig_init = None
    layout._failure_reason = None
    _install_cls(payload_module, _DroppedField)
    try:
        assert patches.apply_motion_context_patches() is False
        ready, reason = patches.motion_context_patch_status()
        assert ready is False
        assert "cond_video_latents" in reason
        assert layout.is_applied() is True
        assert payload_module.is_applied() is False
    finally:
        mm.PackedLayout.__init__ = original_init
        layout._applied = False
        layout._orig_init = None
        layout._failure_reason = None


def test_default_multisegment_run_passes_the_startup_gate(payload_module):
    """Node defaults: Motion Context on, Source Bridge 5, two segments."""
    import comfy.ldm.minimax.model as mm

    layout = importlib.import_module(PKG + ".patches.h3_layout")
    patches = importlib.import_module(PKG + ".patches")
    original_init = mm.PackedLayout.__init__
    layout._applied = False
    layout._orig_init = None
    layout._failure_reason = None
    _reset_payload_state(payload_module)
    payload_module.model_base.MiniMaxH3 = __import__(
        "comfy.model_base", fromlist=["MiniMaxH3"]
    ).MiniMaxH3
    try:
        assert patches.apply_motion_context_patches() is True
        ready, reason = patches.motion_context_patch_status()
        assert ready, reason

        executor = importlib.import_module(PKG + ".director.executor_core")
        plan_mod = importlib.import_module(PKG + ".director.plan")
        legacy = importlib.import_module(PKG + ".director.executor_core_legacy")

        def entered_segment(*_args, **_kwargs):
            raise RuntimeError("PAST_GATE")

        legacy.report_director_progress = entered_segment
        segments = [
            plan_mod.SegmentPlan(
                index=index,
                start_frame=index * 81,
                end_frame=(index + 1) * 81,
                prompt="continue the shot",
                task_type="t2v",
                task_key="t2v",
                use_global=True,
            )
            for index in (0, 1)
        ]
        plan = plan_mod.DirectorPlan(
            frame_rate=24.0,
            total_frames=162,
            width=640,
            height=384,
            ref_max_size=512,
            output_mode="video",
            source_width=640,
            source_height=384,
            global_task_type="t2v",
            global_task_key="t2v",
            global_prompt="",
            global_refs=[],
            segments=segments,
            source_video=torch.zeros(1, 4, 4, 3),
            edit_mode="global",
            raw={"timelineMode": "gen_blank"},
        )

        class _Model:
            model = object()
            model_options = {}

        with pytest.raises(RuntimeError, match="PAST_GATE"):
            executor.execute_director_plan_core(
                plan,
                model=_Model(),
                vae=None,
                audio_vae=None,
                clip=None,
                motion_context_enabled=True,
                source_overlap_frames=5,
            )
    finally:
        mm.PackedLayout.__init__ = original_init
        layout._applied = False
        layout._orig_init = None
        layout._failure_reason = None
