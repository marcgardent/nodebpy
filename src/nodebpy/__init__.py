from importlib.metadata import version as _version

import bpy as _bpy

from . import builder, export, live, nodes, types
from .builder import (
    SIMPLE_OPTIONS,
    ArrangeMethod,
    SugiyamaOptions,
    TreeBuilder,
    arrange,
    default_keep_edits,
    default_split_inputs,
    default_sugiyama_options,
    muted,
)
from .nodes import compositor, geometry, shader
from .types import UNSET, Default

__version__ = _version("nodebpy")

BLENDER: tuple[int, int] = (_bpy.app.version[0], _bpy.app.version[1])
"""The Blender running: guard a call to what an older Blender lacks with
``if nodebpy.BLENDER >= (5, 3):``. The stubs of ``nodebpy stubs`` type it as
the oldest Blender the project supports, so the editor reads the guarded
branch as the newer Blender's and does not underline it."""

__all__ = [
    "BLENDER",
    "SIMPLE_OPTIONS",
    "UNSET",
    "ArrangeMethod",
    "Default",
    "SugiyamaOptions",
    "TreeBuilder",
    "__version__",
    "arrange",
    "builder",
    "compositor",
    "default_keep_edits",
    "default_split_inputs",
    "default_sugiyama_options",
    "export",
    "geometry",
    "live",
    "muted",
    "nodes",
    "shader",
    "types",
]
