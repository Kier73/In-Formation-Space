"""Zero-dependency internal module loader for In-Formation-Space contracts.

Loads existing verified format and bridge modules directly from their canonical
paths in the repository without duplicating code or polluting global imports.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
from types import ModuleType

REPO_ROOT: Path = Path(__file__).resolve().parent.parent

_CACHE: dict[str, ModuleType] = {}


def load_repo_module(cache_name: str, relative_path: str) -> ModuleType:
    """Load a Python module from a repo-relative path using importlib.util."""
    if cache_name in _CACHE:
        return _CACHE[cache_name]

    full_path = (REPO_ROOT / relative_path).resolve()
    if not full_path.is_file():
        raise FileNotFoundError(f"Expected In-Formation-Space module not found: {full_path}")

    root_str = str(REPO_ROOT)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)

    spec = importlib.util.spec_from_file_location(cache_name, full_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot build module spec for {full_path}")

    module = importlib.util.module_from_spec(spec)
    sys.modules[cache_name] = module
    parent_str = str(full_path.parent)
    added_parent = parent_str not in sys.path
    if added_parent:
        sys.path.insert(0, parent_str)
    try:
        spec.loader.exec_module(module)
    finally:
        if added_parent and parent_str in sys.path:
            sys.path.remove(parent_str)
    _CACHE[cache_name] = module
    return module
