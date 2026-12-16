"""The engine variants of a material or world: the branch Cycles renders and
the branch EEVEE renders, beside what both share::

    with s.material("Glass", clear=True) as mat:
        tint = s.NoiseTexture(scale=4.0).o.color          # shared
        with mat.cycles():
            s.PrincipledBSDF(base_color=tint, transmission_weight=1.0) >> s.MaterialOutput()
        with mat.eevee():
            s.PrincipledBSDF(base_color=tint, alpha=0.3) >> s.MaterialOutput()

A variant block holds its nodes in a frame labelled with its engine. Blender
renders, for each engine, the output of that engine, else the output for all:

- the output of the Cycles block renders for Cycles only (``target`` ``CYCLES``);
- the output of the EEVEE block is the output for all (``ALL``): EEVEE renders
  it, and so does what reads a material without being Cycles, Blender's glTF
  exporter first, which reads the output for all and nothing else. An output
  written ``MaterialOutput.eevee()`` there renders for EEVEE only.

As the material is built:

- a node of one variant that feeds a node outside it warns
  (:class:`~nodebpy.targets.EngineWarning`) at the line that links them:
  the other engine would render it too;
- the output for all is made the active one, the one the editor shows and
  that the glTF exporter reads when it reads the active output;
- the branch each engine renders is checked against what it renders (the
  ``cycles`` and ``eevee`` targets), each issue a
  :class:`~nodebpy.targets.TargetWarning` at its line.
"""

from __future__ import annotations

import warnings
from typing import TYPE_CHECKING, Literal, Self, cast

import bpy

from ..targets import _source

if TYPE_CHECKING:
    from .tree import TreeBuilder

Engine = Literal["CYCLES", "EEVEE"]

# The output nodes that render for one engine or for all
OUTPUTS = ("ShaderNodeOutputMaterial", "ShaderNodeOutputWorld")
# The custom property that marks a variant's frame with its engine
_KEY = "nodebpy_engine"
_LABELS = {"CYCLES": "Cycles", "EEVEE": "EEVEE"}


def engine_of(node: bpy.types.Node) -> str | None:
    """The engine of the variant that holds ``node``, None for a shared node."""
    parent = node if node.bl_idname == "NodeFrame" else node.parent
    while parent is not None:
        engine = parent.get(_KEY)
        if engine is not None:
            return str(engine)
        parent = parent.parent
    return None


def _outputs(tree: bpy.types.NodeTree) -> list[bpy.types.ShaderNodeOutputMaterial]:
    """The Material or World Outputs of ``tree`` (both have a ``target``)."""
    return [
        cast("bpy.types.ShaderNodeOutputMaterial", n)
        for n in tree.nodes
        if n.bl_idname in OUTPUTS
    ]


def engines(tree: bpy.types.NodeTree) -> list[str]:
    """The engines a tree renders differently for: ``["CYCLES", "EEVEE"]``
    when it has a variant block or an output for one engine only, else none."""
    if any(n.target != "ALL" for n in _outputs(tree)) or any(
        n.bl_idname == "NodeFrame" and n.get(_KEY) is not None for n in tree.nodes
    ):
        return ["CYCLES", "EEVEE"]
    return []


class EngineVariant:
    """The branch of a material or world one engine renders: ``with
    mat.cycles():`` or ``with mat.eevee():`` around its nodes."""

    def __init__(self, builder: TreeBuilder, engine: Engine):
        self.builder = builder
        self.engine: Engine = engine
        self.frame: bpy.types.NodeFrame | None = None

    def __enter__(self) -> Self:
        from .tree import TreeBuilder

        contexts = TreeBuilder._tree_contexts
        if not contexts or contexts[-1] is not self.builder:
            raise RuntimeError(
                f"{self.engine.lower()}() opens a variant of the material or "
                "world being built: use it inside its `with` block"
            )
        inside = next(
            (f for f in TreeBuilder._frame_contexts if engine_of(f) is not None),
            None,
        )
        if inside is not None:
            raise RuntimeError(
                f"the {_LABELS[self.engine]} variant is opened inside the "
                f"{inside.label} one: variants sit side by side"
            )
        frame = self.builder.add("NodeFrame")
        assert isinstance(frame, bpy.types.NodeFrame)
        frame.label = _LABELS[self.engine]
        frame[_KEY] = self.engine
        self.frame = frame
        TreeBuilder._frame_contexts.append(frame)
        return self

    def __exit__(self, exc_type, *args: object) -> None:
        from .tree import TreeBuilder

        TreeBuilder._frame_contexts.pop()
        frame = self.frame
        assert frame is not None
        tree = self.builder.tree
        held = [n for n in tree.nodes if n != frame and _within(n, frame)]
        if not held:
            tree.nodes.remove(frame)
            return
        if exc_type is not None:
            return
        for node in held:
            if node.bl_idname not in OUTPUTS:
                continue
            output = cast("bpy.types.ShaderNodeOutputMaterial", node)
            if output.target == "ALL" and self.engine == "CYCLES":
                output.target = "CYCLES"
            elif output.target not in ("ALL", self.engine):
                where = _source.of_node(node)
                at = f" ({where})" if where is not None else ""
                raise ValueError(
                    f"{node.name}{at} renders for {output.target} inside the "
                    f"{_LABELS[self.engine]} variant, which {self.engine} renders"
                )


def _within(node: bpy.types.Node, frame: bpy.types.NodeFrame) -> bool:
    parent = node.parent
    while parent is not None:
        if parent == frame:
            return True
        parent = parent.parent
    return False


def settle(tree: bpy.types.NodeTree) -> None:
    """Before a material or world is arranged: warn of each node of a variant
    that feeds one outside it, and make active the output EEVEE renders."""
    from ..targets._check import EngineWarning

    for link in tree.links:
        if not link.is_valid or link.is_muted:
            continue
        frm, to, socket = link.from_node, link.to_node, link.to_socket
        if frm is None or to is None or socket is None:
            continue
        engine = engine_of(frm)
        if engine is None or engine_of(to) == engine:
            continue
        other = engine_of(to)
        into = f"of the {_LABELS[other]} variant" if other is not None else "outside it"
        message = (
            f"{frm.name} of the {_LABELS[engine]} variant feeds "
            f"{to.name}.{socket.name}, {into}: the other engine renders "
            "it too. Build what both variants share before their blocks."
        )
        where = _source.of_input(socket)
        if where is None:
            warnings.warn(message, EngineWarning, stacklevel=4)
        else:
            warnings.warn_explicit(message, EngineWarning, where.file, where.line)
    if not engines(tree):
        return
    for_all = [n for n in _outputs(tree) if n.target == "ALL" and not n.mute]
    if len(for_all) > 1 and any(engine_of(n) == "EEVEE" for n in for_all):
        names = ", ".join(n.name for n in for_all)
        raise ValueError(
            f"{tree.name}: the output of the EEVEE variant is the output for "
            f"all, and so are {names}: EEVEE would render only one of them"
        )
    shader = cast("bpy.types.ShaderNodeTree", tree)
    rendered = shader.get_output_node("ALL") or shader.get_output_node("EEVEE")
    if rendered is not None:
        cast("bpy.types.ShaderNodeOutputMaterial", rendered).is_active_output = True
