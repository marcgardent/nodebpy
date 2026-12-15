"""Write tests/data/gltf_cases.json from Base Node's glTF conformance cases.

Base Node checks its ``gltf`` target on 93 materials, each a ``.bn`` text, and
checks the rules against Blender's glTF exporter with the same cases
(``conformance/gltf-cases.json`` in base-node-for-blender). This script builds
each case into a material with Base Node's add-on, writes it back as a nodebpy
script with ``to_python``, and keeps what Base Node expects of it:

- ``issues``: what Base Node's rules refuse, against ``blender@5.3 gltf`` (the
  rules of Blender 5.2 and 5.3 are the same; Blender 4.5 is out of nodebpy's
  reach);
- ``gltf`` and ``gltf_warnings``: what Blender's exporter writes and says.

Run it once in the nodebpy environment, with a checkout of
base-node-for-blender whose ``addon/lang`` is linked (``make addon-lang``)::

    python -m gen.gltf_cases /path/to/base-node-for-blender

The output is a starting point: tests/test_targets_gltf.py is the reference,
and the expected issues are nodebpy's from then on.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "tests" / "data" / "gltf_cases.json"


def main(root: Path) -> None:
    addon = root / "addon"
    spec = importlib.util.spec_from_file_location(
        "base_node", addon / "__init__.py", submodule_search_locations=[str(addon)]
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["base_node"] = module
    spec.loader.exec_module(module)

    import bpy
    from base_node.blender.targets import check_target  # ty: ignore[unresolved-import]
    from base_node.host import build_source  # ty: ignore[unresolved-import]
    from base_node.lang import parse  # ty: ignore[unresolved-import]

    sys.path.insert(0, str(addon / "tests"))
    from test_gltf_export import case_text  # ty: ignore[unresolved-import]

    from nodebpy.export.codegen import to_python

    corpus = json.loads((root / "conformance" / "gltf-cases.json").read_text())
    for name in corpus["images"]:
        bpy.data.images.new(name, 8, 8)
    cases = []
    for case in corpus["cases"]:
        text = case_text(case)
        build_source(text, f"{case['name']}.bn")
        material = bpy.data.materials[case["name"]]
        script = FIXES.get(case["name"]) or to_python(material, top_level="with")
        built = _links(material)
        issues = [
            i.name
            for i in check_target(parse(text, f"{case['name']}.bn"), "blender@5.3 gltf")
        ]
        out = {
            "name": case["name"],
            "issues": issues,
            "gltf": case.get("gltf", []),
        }
        if case.get("gltf_warnings"):
            out["gltf_warnings"] = case["gltf_warnings"]
        out["script"] = script.rstrip("\n").split("\n")
        cases.append(out)
        bpy.data.materials.remove(material)
        exec(script, {})
        again = _links(bpy.data.materials[case["name"]])
        if again != built:
            print(f"{case['name']}: the script does not build the case's links:")
            print(f"  lost {sorted(built - again)}, added {sorted(again - built)}")
        bpy.data.materials.remove(bpy.data.materials[case["name"]])
    OUT.write_text(
        json.dumps(
            {
                "about": ABOUT,
                "images": corpus["images"],
                "cases": cases,
            },
            indent=1,
            ensure_ascii=False,
        )
        + "\n"
    )
    print(f"{len(cases)} cases written to {OUT}")


# The cases whose script to_python does not write as Base Node built them: the
# link of a Mix's A, which Blender reports unused when the Mix is made (its
# factor is 1 and it mixes yet), is refused by nodebpy and left out by
# to_python. The bpy link stands in for it.
FIXES = {
    "base_mix_of_numbers": """import bpy

from nodebpy import shader as s

with s.material("base_mix_of_numbers") as tree:
    color_attribute = s.ColorAttribute()
    mix = s.Mix.float(
        b=s.ImageTexture(vector=s.UVMap(), image=bpy.data.images.get("Paint")).o.color,
        blend_type="MULTIPLY",
    )
    a_float = next(i for i in mix.node.inputs if i.identifier == "A_Float")
    tree.tree.links.new(color_attribute.node.outputs["Color"], a_float)
    _material_output = s.MaterialOutput(s.PrincipledBSDF(mix.o.result_float))
""",
}


def _links(material) -> set[tuple[str, str, str, str]]:
    """The links of a material, and of the groups it holds, by node type and socket."""
    found = set()
    trees, seen = [material.node_tree], set()
    while trees:
        tree = trees.pop()
        if tree.name in seen:
            continue
        seen.add(tree.name)
        for link in tree.links:
            found.add(
                (
                    link.from_node.bl_idname,
                    link.from_socket.identifier,
                    link.to_node.bl_idname,
                    link.to_socket.identifier,
                )
            )
        trees += [n.node_tree for n in tree.nodes if getattr(n, "node_tree", None)]
    return found


ABOUT = (
    "Materials checked against the gltf target, and against Blender's glTF "
    "exporter by tests/test_targets_gltf.py. Each case is a nodebpy `script` "
    "that builds a material of the case's name. `issues` are what "
    "nodebpy.targets.check(material, 'gltf') reports. `gltf` is what the "
    "exported material shows: `path` is there, `!path` is not, `path=value` "
    "equals it; `mesh.` names an attribute of the mesh, `sampler.` a field of "
    "its first sampler, `json.` the whole file. `gltf_warnings` are what the "
    "exporter warns about it, each a part of its message: a warning not listed "
    "fails the case. An accepted case shows what reached the glTF, a refused "
    "one what was lost. The cases come from Base Node's "
    "conformance/gltf-cases.json (gen/gltf_cases.py)."
)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
