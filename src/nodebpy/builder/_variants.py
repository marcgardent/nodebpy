"""The variants of a material or world: the branch one reader of it reads,
glTF, Cycles or EEVEE, beside what they share::

    with s.material("Glass", clear=True) as mat:
        tint = s.Mix.color(0.5, red, blue)          # shared
        with mat.gltf() as n:
            n.PrincipledBSDF(base_color=tint, alpha=0.3) >> n.MaterialOutput()
        with mat.cycles() as n:
            n.PrincipledBSDF(base_color=tint, normal=n.Bevel()) >> n.MaterialOutput()

A block gives the shader nodes as ``n`` (:mod:`nodebpy.nodes.shader.variants`):
the same classes as ``s``, which ``nodebpy stubs`` narrows to the block's
variant, so the editor underlines as it is typed what that variant does not
read, whatever the project's target. It holds its nodes in a frame labelled
with its variant, and the output it adds is the one its reader reads in
Blender:

- glTF reads the output for all engines (``target`` ``ALL``), and no other:
  Blender's exporter inlines the material from it;
- Cycles reads its own output (``CYCLES``), else the one for all;
- EEVEE reads its own output (``EEVEE``), else the one for all.

A reader without a block reads the output for all: with a glTF and a Cycles
block, EEVEE renders the glTF branch.

The project's target (``[tool.nodebpy] target = "blender@5.2-gltf"``) is the
variant of everything written outside a block. As the material is built:

- each variant block is checked against its variant's target, from the output
  its reader reads, each issue a :class:`~nodebpy.targets.TargetWarning` at
  its line; the project's target is checked as before;
- a node of one variant that feeds a node outside it warns
  (:class:`~nodebpy.targets.VariantWarning`) at the line that links them:
  another reader would read it too;
- the output for all is made the active one, the one the editor shows.
"""

from __future__ import annotations

import warnings
from typing import TYPE_CHECKING, Literal, cast

import bpy

from ..targets import _source

if TYPE_CHECKING:
    from .tree import TreeBuilder

Variant = Literal["gltf", "cycles", "eevee"]

# The output each variant's reader reads, and the frame's label
TARGETS: dict[str, Literal["ALL", "CYCLES", "EEVEE"]] = {
    "gltf": "ALL",
    "cycles": "CYCLES",
    "eevee": "EEVEE",
}
_LABELS = {"gltf": "glTF", "cycles": "Cycles", "eevee": "EEVEE"}

# The output nodes that render a material or world, for one engine or all
OUTPUTS = ("ShaderNodeOutputMaterial", "ShaderNodeOutputWorld")
# The custom property that marks a variant's frame with its variant
_KEY = "nodebpy_variant"


def variant_of(node: bpy.types.Node) -> str | None:
    """The variant whose block holds ``node``, None for a shared node."""
    parent = node if node.bl_idname == "NodeFrame" else node.parent
    while parent is not None:
        variant = parent.get(_KEY)
        if variant is not None:
            return str(variant)
        parent = parent.parent
    return None


def variants(tree: bpy.types.NodeTree) -> list[str]:
    """The variants ``tree`` has a block of: ``["cycles", "gltf"]``."""
    return sorted(
        {
            str(n[_KEY])
            for n in tree.nodes
            if n.bl_idname == "NodeFrame" and n.get(_KEY) is not None
        }
    )


def _outputs(tree: bpy.types.NodeTree) -> list[bpy.types.ShaderNodeOutputMaterial]:
    """The Material or World Outputs of ``tree`` (both have a ``target``)."""
    return [
        cast("bpy.types.ShaderNodeOutputMaterial", n)
        for n in tree.nodes
        if n.bl_idname in OUTPUTS
    ]


class VariantBlock[NodesT]:
    """The branch one reader of a material or world reads: ``with
    mat.gltf() as n:``, ``with mat.cycles() as n:`` or ``with mat.eevee() as
    n:`` around its nodes, ``n`` the shader nodes narrowed to the variant."""

    def __init__(self, builder: TreeBuilder, variant: Variant, nodes: type[NodesT]):
        self.builder = builder
        self.variant: Variant = variant
        self.nodes = nodes
        self.frame: bpy.types.NodeFrame | None = None

    def __enter__(self) -> type[NodesT]:
        from .tree import TreeBuilder

        contexts = TreeBuilder._tree_contexts
        if not contexts or contexts[-1] is not self.builder:
            raise RuntimeError(
                f"{self.variant}() opens a variant of the material or world "
                "being built: use it inside its `with` block"
            )
        inside = next(
            (f for f in TreeBuilder._frame_contexts if variant_of(f) is not None),
            None,
        )
        if inside is not None:
            raise RuntimeError(
                f"the {_LABELS[self.variant]} variant is opened inside the "
                f"{inside.label} one: variants sit side by side"
            )
        frame = self.builder.add("NodeFrame")
        assert isinstance(frame, bpy.types.NodeFrame)
        frame.label = _LABELS[self.variant]
        frame[_KEY] = self.variant
        self.frame = frame
        TreeBuilder._frame_contexts.append(frame)
        return self.nodes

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
        target = TARGETS[self.variant]
        for node in held:
            if node.bl_idname not in OUTPUTS:
                continue
            output = cast("bpy.types.ShaderNodeOutputMaterial", node)
            if output.target == "ALL":
                output.target = target
            elif output.target != target:
                where = _source.of_node(node)
                at = f" ({where})" if where is not None else ""
                raise ValueError(
                    f"{node.name}{at} renders for {output.target} inside the "
                    f"{_LABELS[self.variant]} variant, whose output is "
                    f"{target}"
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
    that feeds one outside it, and make the output for all the active one."""
    from ..targets._check import VariantWarning

    for link in tree.links:
        if not link.is_valid or link.is_muted:
            continue
        frm, to, socket = link.from_node, link.to_node, link.to_socket
        if frm is None or to is None or socket is None:
            continue
        variant = variant_of(frm)
        other = variant_of(to)
        if variant is None or other == variant:
            continue
        into = f"of the {_LABELS[other]} variant" if other is not None else "outside it"
        message = (
            f"{frm.name} of the {_LABELS[variant]} variant feeds "
            f"{to.name}.{socket.name}, {into}: another reader reads it too. "
            "Build what variants share before their blocks."
        )
        where = _source.of_input(socket)
        if where is None:
            warnings.warn(message, VariantWarning, stacklevel=4)
        else:
            warnings.warn_explicit(message, VariantWarning, where.file, where.line)
    outputs = _outputs(tree)
    if all(n.target == "ALL" for n in outputs):
        return
    for_all = [n for n in outputs if n.target == "ALL" and not n.mute]
    if len(for_all) > 1 and any(variant_of(n) == "gltf" for n in for_all):
        names = ", ".join(n.name for n in for_all)
        raise ValueError(
            f"{tree.name}: the glTF variant's output is the output for all "
            f"engines, and so are {names}: glTF would read only one of them"
        )
    shader = cast("bpy.types.ShaderNodeTree", tree)
    rendered = shader.get_output_node("ALL") or shader.get_output_node("EEVEE")
    if rendered is not None:
        cast("bpy.types.ShaderNodeOutputMaterial", rendered).is_active_output = True
