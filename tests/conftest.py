"""Pytest configuration for the MiniMax H3 Motion Director contract suite.

Registers the hyphenated repo root as a importable package alias ``mmx_director``
without executing the root ``__init__.py`` startup patches, and installs minimal
stdlib ``types.ModuleType`` stubs for ComfyUI host modules when they are missing
(``find_spec(name) is None``). A real ComfyUI install provides the same names, so
on a host venv the stub layer stays dormant and the real modules win.
"""
from __future__ import annotations

import importlib.util
import sys
import tempfile
import types
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

# --- host package alias -----------------------------------------------------
# The checkout dir carries hyphens and is not importable as a normal package.
if "mmx_director" not in sys.modules:
    pkg = types.ModuleType("mmx_director")
    pkg.__path__ = [str(REPO_ROOT)]
    sys.modules["mmx_director"] = pkg

# --- conditional host stubs -------------------------------------------------


def _missing(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is None
    except (ImportError, ValueError, ModuleNotFoundError):
        return True


def _pkg(name: str, **attrs) -> types.ModuleType:
    module = types.ModuleType(name)
    module.__path__ = []  # empirical: empty __path__ keeps transitive imports clean
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


def _mod(name: str, **attrs) -> types.ModuleType:
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


def _install_backend_stubs() -> None:
    """Install stubs ONLY for host modules missing from sys.modules."""
    if _missing("comfy"):
        _pkg("comfy")
    if _missing("comfy.samplers"):
        _mod("comfy.samplers", KSampler=type("KSampler", (), {"SAMPLERS": ["euler"], "SCHEDULERS": ["simple"]}))
        # nodes/director.py:203 touches comfy.samplers through the parent attr.
        sys.modules["comfy"].samplers = sys.modules["comfy.samplers"]
    if _missing("comfy.utils"):
        _mod("comfy.utils", common_upscale=None)
    if _missing("comfy.model_base"):
        _mod("comfy.model_base", MiniMaxH3=type("MiniMaxH3", (), {}))
    if _missing("comfy.ldm"):
        _pkg("comfy.ldm")
    if _missing("comfy.ldm.minimax"):
        _pkg("comfy.ldm.minimax")
    if _missing("comfy.ldm.minimax.model"):
        _mod("comfy.ldm.minimax.model", PackedLayout=type("PackedLayout", (), {}))
    if _missing("folder_paths"):
        _mod(
            "folder_paths",
            get_temp_directory=lambda: tempfile.gettempdir(),
            get_input_directory=lambda: tempfile.gettempdir(),
            get_output_directory=lambda: tempfile.gettempdir(),
            get_filename_list=lambda folder: [],
            get_folder_paths=lambda name: [tempfile.gettempdir()],
        )
    if _missing("server"):
        _mod("server", PromptServer=type("PromptServer", (), {"instance": None}))
    if _missing("torch"):
        _pkg("torch", Tensor=type("Tensor", (), {}))
        _mod(
            "torch",
            Tensor=type("Tensor", (), {}),
            inference_mode=lambda *a, **k: (lambda fn: fn),
            no_grad=lambda *a, **k: (lambda fn: fn),
            float16=float,
            bfloat16=float,
            float32=float,
        )
    if _missing("torch.nn"):
        _pkg("torch.nn", Module=type("Module", (), {}))
    if _missing("torch.nn.functional"):
        _mod("torch.nn.functional")
    if _missing("numpy"):
        _mod("numpy", ndarray=object)
    if _missing("PIL"):
        _pkg("PIL")
    if _missing("PIL.Image"):
        _mod("PIL.Image", Image=type("Image", (), {}))
    if _missing("PIL.ImageOps"):
        _mod("PIL.ImageOps")


_install_backend_stubs()
