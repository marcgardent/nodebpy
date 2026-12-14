"""``python -m gen.catalog`` writes the catalog of the running Blender.

A catalog lists what one Blender version offers to each tree type: its nodes,
their settings (with every value an enum takes), and their input and output
sockets in any mode (with every item a menu socket offers), and the value
each setting and input starts with on a freshly added node. It is written from
the same introspection as the node classes, into
``src/nodebpy/targets/blender-<major>.<minor>.json``, and read by
:mod:`nodebpy.targets`. Run it in each Blender nodebpy supports, as
``python -m gen`` is run in the one the classes are generated from.

It describes Blender, not nodebpy: nodes nodebpy writes by hand or skips are in
it too, so a tree built by any means can be checked against it.
"""

from __future__ import annotations

import ast
import json
from typing import Any

from .config import _REPO_ROOT, ALL_CONFIGS
from .introspect import get_node_names, introspect_node, probe_node_tree_compatibility
from .model import NodeInfo, SocketInfo

CATALOG_DIR = _REPO_ROOT / "src" / "nodebpy" / "targets"


def _value(value: Any) -> Any:
    """A default as JSON: floats to 9 significant digits, which rebuild the
    float32 Blender stores exactly; sets and vectors as lists, sets sorted; a
    datablock (the built-in font of a Font socket) by its name."""
    if hasattr(value, "bl_rna"):
        return getattr(value, "name", None)
    if isinstance(value, float):
        return float(f"{value:.9g}")
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    if (
        isinstance(value, (list, tuple))
        or hasattr(value, "__len__")
        and not isinstance(value, str)
    ):
        return [_value(item) for item in value]
    return value


def _sockets(
    sockets: list[SocketInfo], *, defaults: bool = False
) -> dict[str, dict[str, Any]]:
    """Socket identifier → the types it takes in any mode (a socket keeps its
    identifier when the node's type option changes its type), the items of a
    menu socket, and with ``defaults`` the value it starts with for each type."""
    out: dict[str, dict[str, Any]] = {}
    for socket in sockets:
        entry = out.setdefault(socket.identifier, {"types": []})
        if socket.socket_type not in entry["types"]:
            entry["types"].append(socket.socket_type)
        if defaults and socket.default_value is not None:
            entry.setdefault("defaults", {}).setdefault(
                socket.socket_type, _value(socket.default_value)
            )
        if socket.menu_items:
            entry["menu"] = sorted(set(entry.get("menu", [])) | _menu_items(socket))
    for entry in out.values():
        entry["types"].sort()
    return out


def _menu_items(socket: SocketInfo) -> set[str]:
    """A menu socket's item names. The introspection keeps them as the
    fragments of a Python tuple, split on ", ", so a name holding a comma
    ("Keep Corners, Junctions") is joined again here."""
    try:
        items = ast.literal_eval("(" + ", ".join(socket.menu_items) + ",)")
    except (ValueError, SyntaxError):
        return set(socket.menu_items)
    return {str(item) for item in items}


def _inputs(info: NodeInfo) -> list[SocketInfo]:
    """Every input socket of the node, once per mode it appears in."""
    sockets = list(info.inputs)
    for prop in info.properties:
        for enum in prop.enum_items:
            sockets += enum.sockets
    for enum in info.type_socket_enums:
        sockets += enum.sockets
    return sockets


def _outputs(info: NodeInfo) -> list[SocketInfo]:
    """Every output socket of the node, once per mode it appears in."""
    sockets = list(info.outputs)
    for prop in info.properties:
        for enum in prop.enum_items:
            sockets += enum.output_sockets
    return sockets


def _settings(info: NodeInfo) -> dict[str, Any]:
    """Property identifier → its enum values, or its type for any other kind."""
    settings: dict[str, Any] = {}
    for prop in info.properties:
        if prop.prop_type == "ENUM":
            settings[prop.identifier] = sorted(
                item.identifier for item in prop.enum_items
            )
        else:
            settings[prop.identifier] = prop.prop_type
    return settings


def _defaults(info: NodeInfo) -> dict[str, Any]:
    """Property identifier → the value it has on a freshly added node."""
    return {
        prop.identifier: _value(prop.default)
        for prop in info.properties
        if prop.prop_type != "POINTER" and prop.default is not None
    }


def node_entry(info: NodeInfo) -> dict[str, Any]:
    """One node of the catalog."""
    return {
        "settings": _settings(info),
        "defaults": _defaults(info),
        "inputs": _sockets(_inputs(info), defaults=True),
        "outputs": _sockets(_outputs(info)),
    }


def build_catalog() -> dict[str, Any]:
    """The catalog of the running Blender."""
    import bpy

    trees: dict[str, dict[str, Any]] = {}
    for node_type in get_node_names():
        for tree_type in probe_node_tree_compatibility(node_type):
            info = introspect_node(node_type, tree_type)
            if info is None:
                continue
            trees.setdefault(tree_type, {})[node_type.__name__] = node_entry(info)
    known = {config.tree_type for config in ALL_CONFIGS}
    return {
        "blender": bpy.app.version_string,
        "trees": {tree: trees.get(tree, {}) for tree in sorted(known)},
    }


def catalog_path(version: tuple[int, int]) -> Any:
    return CATALOG_DIR / f"blender-{version[0]}.{version[1]}.json"


def dumps(catalog: dict[str, Any]) -> str:
    """The catalog as written to disk: sorted, one key per line, for diffs."""
    return json.dumps(catalog, indent=1, sort_keys=True) + "\n"


def main() -> None:
    import bpy

    path = catalog_path(tuple(bpy.app.version[:2]))  # ty: ignore[invalid-argument-type]
    catalog = build_catalog()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps(catalog))
    nodes = sum(len(nodes) for nodes in catalog["trees"].values())
    print(f"Wrote {path.relative_to(_REPO_ROOT)}: {nodes} nodes")


if __name__ == "__main__":
    main()
