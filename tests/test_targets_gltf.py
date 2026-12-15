"""The ``gltf`` target against Blender's glTF exporter.

Each case of tests/data/gltf_cases.json is a nodebpy script that builds a
material. The rules must say what the case says (``issues``), and the material,
exported to a ``.glb``, must show what the case says (``gltf``): what the rules
accept reaches the glTF, what they refuse is lost. The cases come from Base
Node's conformance cases (gen/gltf_cases.py).
"""

from __future__ import annotations

import json
import logging
import struct
from collections import Counter
from pathlib import Path

import bpy
import pytest

from nodebpy import geometry as g
from nodebpy import shader as s
from nodebpy import targets

CASES = json.loads((Path(__file__).parent / "data" / "gltf_cases.json").read_text())


def _images() -> None:
    for name in CASES["images"]:
        if name not in bpy.data.images:
            image = bpy.data.images.new(name, 8, 8)
            image.pixels = [0.5] * (8 * 8 * 4)
            image.pack()


def _build(case: dict) -> bpy.types.Material:
    _images()
    exec("\n".join(case["script"]), {})
    return bpy.data.materials[case["name"]]


@pytest.mark.parametrize("case", CASES["cases"], ids=lambda c: c["name"])
def test_rules(case):
    issues = [i.name for i in targets.check(_build(case), "gltf")]
    assert Counter(issues) == Counter(case["issues"])


# ---- What the exporter writes


class _Heard(logging.Filter):
    """The exporter's warnings, kept for the case to check."""

    def __init__(self):
        super().__init__()
        self.warnings: list[str] = []

    def filter(self, record):
        if record.levelno < logging.WARNING:
            return True
        self.warnings.append(record.getMessage())
        return False


def _export(material, folder: Path, colored: bool):
    """(glTF, its material, the mesh's attributes, the exporter's warnings) of
    a plane with ``material``, with a color attribute when ``colored``."""
    bpy.ops.mesh.primitive_plane_add()  # selected alone, which is what is exported
    plane = bpy.context.active_object
    plane.data.materials.append(material)
    if colored:
        plane.data.color_attributes.new("Col", "FLOAT_COLOR", "POINT")
    path = folder / f"{material.name}.glb"
    heard = _Heard()
    logger = logging.getLogger("glTFImporter")  # the exporter's too
    logger.addFilter(heard)
    try:
        bpy.ops.export_scene.gltf(
            filepath=str(path),
            export_format="GLB",
            use_selection=True,
            export_all_vertex_colors=False,
        )
    finally:
        logger.removeFilter(heard)
    data = path.read_bytes()
    size = struct.unpack_from("<I", data, 12)[0]
    gltf = json.loads(data[20 : 20 + size])
    attributes = gltf["meshes"][0]["primitives"][0]["attributes"]
    return gltf, gltf["materials"][0], attributes, heard.warnings


def _close(a, b) -> bool:
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_close(x, y) for x, y in zip(a, b))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= 1e-4
    return a == b


def _holds(check: str, gltf, material, attributes) -> bool:
    """Whether the glTF shows ``check``: ``path``, ``!path`` or ``path=value``."""
    absent = check.startswith("!")
    path, _, want = check.lstrip("!").partition("=")
    head, _, rest = path.partition(".")
    if head == "mesh":
        here = attributes
    elif head == "sampler":
        here = (gltf.get("samplers") or [{}])[0]
    elif head == "json":
        here = gltf
    else:
        here, rest = material, path
    for step in rest.split("."):
        if isinstance(here, list) and step.isdigit() and int(step) < len(here):
            here = here[int(step)]
        elif isinstance(here, dict) and step in here:
            here = here[step]
        else:
            return absent
    if absent:
        return False
    if not want:
        return True
    try:
        expected = json.loads(want)
    except ValueError:  # a word: MASK, BLEND
        expected = want
    return _close(here, expected)


@pytest.mark.parametrize(
    "case", [c for c in CASES["cases"] if c["gltf"]], ids=lambda c: c["name"]
)
def test_export(case, tmp_path):
    material = _build(case)
    # A color attribute for the cases that look at the mesh's attributes alone:
    # on the others the exporter would warn that it drops a color unread
    colored = any(c.lstrip("!").startswith("mesh.") for c in case["gltf"])
    gltf, exported, attributes, warnings = _export(material, tmp_path, colored)
    want = case.get("gltf_warnings", [])
    assert [w for w in warnings if not any(part in w for part in want)] == []
    assert [part for part in want if not any(part in w for w in warnings)] == []
    wrong = [c for c in case["gltf"] if not _holds(c, gltf, exported, attributes)]
    assert wrong == [], json.dumps(exported)


# ---- The API


def _issues(tree, target="gltf"):
    return [(i.what, i.name) for i in targets.check(tree, target)]


def test_names():
    assert targets.names() == ["gltf"]


def test_unknown_target():
    with s.material("m") as tree:
        s.MaterialOutput(s.PrincipledBSDF())
    with pytest.raises(ValueError, match="unknown target 'nope'; targets: gltf"):
        targets.check(tree, "nope")


def test_takes_a_builder_a_material_and_a_tree():
    with s.material("m") as tree:
        s.MaterialOutput(s.PrincipledBSDF(roughness=s.NoiseTexture().o.factor))
    want = [
        ("node", "NoiseTexture"),
        ("link", "PrincipledBSDF.roughness ← NoiseTexture"),
    ]
    material = bpy.data.materials["m"]
    assert _issues(tree) == want
    assert _issues(material) == want
    assert _issues(material.node_tree) == want
    with pytest.raises(TypeError, match="not int"):
        targets.check(1, "gltf")


def test_an_issue_says_where():
    with s.material("m") as tree:
        s.MaterialOutput(s.PrincipledBSDF(roughness=s.NoiseTexture().o.factor))
    issue = targets.check(tree, "gltf")[0]
    assert issue.node == "Noise Texture"
    assert str(issue) == (
        "m: node 'NoiseTexture' outside target 'gltf' (node 'Noise Texture')"
    )


def test_a_node_nothing_reads_is_not_checked():
    with s.material("m") as tree:
        s.NoiseTexture()
        s.MaterialOutput(s.PrincipledBSDF())
    assert _issues(tree) == []


def test_a_group_is_read_through():
    """The nodes of a group are checked where the material reads them, and
    their place names the group node."""

    with s.tree("noisy") as group:
        noise = s.NoiseTexture()
        noise.o.factor >> group.outputs.float("Factor")
    with s.material("m") as tree:
        node = s.Group()
        node.node.node_tree = group.tree
        s.MaterialOutput(s.PrincipledBSDF(roughness=node.node.outputs[0]))
    found = targets.check(tree, "gltf")
    assert [(i.what, i.name) for i in found] == [
        ("node", "NoiseTexture"),
        ("link", "PrincipledBSDF.roughness ← NoiseTexture"),
    ]
    assert found[0].node == f"{node.node.name}/Noise Texture"


def test_a_group_alone_and_its_types():
    """A group checked alone is read from its Group Output, its parameters
    taken as values; an interface socket of a type glTF has not is an issue."""
    with s.tree("textured") as group:
        name = group.inputs.string("Name")
        rough = group.inputs.float("Roughness", 0.3)
        _ = name
        s.PrincipledBSDF(roughness=rough) >> group.outputs.shader("Shader")
    assert _issues(group) == [("type", "STRING")]


def test_a_tree_of_another_kind():
    with g.tree("geo") as tree:
        tree.inputs.geometry() >> tree.outputs.geometry()
    assert _issues(tree) == [("kind", "geometry")]


def test_targets_check_command(tmp_path, capsys):
    from nodebpy.assets._library import main

    script = tmp_path / "trees.py"
    script.write_text(
        "from nodebpy import shader as s\n"
        "with s.material('noisy'):\n"
        "    s.MaterialOutput(s.PrincipledBSDF(roughness=s.NoiseTexture().o.factor))\n"
    )
    with pytest.raises(SystemExit) as exit:
        main(["targets", "check", str(script), "--target", "gltf"])
    assert exit.value.code == 1
    out = capsys.readouterr().out
    assert "noisy: node 'NoiseTexture' outside target 'gltf'" in out
    assert "2 issues against gltf" in out

    fine = tmp_path / "fine.py"
    fine.write_text(
        "from nodebpy import shader as s\n"
        "with s.material('fine'):\n"
        "    s.MaterialOutput(s.PrincipledBSDF(roughness=0.2))\n"
    )
    for m in list(bpy.data.materials):
        bpy.data.materials.remove(m)
    main(["targets", "check", str(fine), "--target", "gltf"])
    assert "0 issues against gltf" in capsys.readouterr().out


# ---- In the editor: stubs narrowed to the target

_SCRIPT = """\
from nodebpy import shader as s

with s.material("Fine"):
    t = s.ImageTexture(s.UVMap(), extension="MIRROR")
    s.MaterialOutput(s.PrincipledBSDF(base_color=t.o.color, roughness=t.o.alpha))

with s.material("Lossy"):
    s.NoiseTexture()
    t = s.ImageTexture(s.UVMap(), extension="CLIP")
    s.MaterialOutput(s.PrincipledBSDF(ior=t.o.alpha, subsurface_weight=0.5))
    s.Mapping.normal(s.UVMap())
"""


def _ty() -> str | None:
    import shutil
    import sys

    here = Path(sys.executable).parent / "ty"
    return str(here) if here.exists() else shutil.which("ty")


def test_stubs_underline_what_gltf_loses(tmp_path):
    """ty, given the gltf stubs ahead of nodebpy, reports each line a glTF
    material loses at, and nothing in the material that fits."""
    import subprocess
    import sys

    ty = _ty()
    if ty is None:
        pytest.skip("ty is not installed")
    stubs = targets.write_stubs("gltf", tmp_path / "stubs")
    assert stubs == tmp_path / "stubs" / "gltf"
    assert (stubs / "nodebpy" / "nodes" / "shader" / "__init__.pyi").is_file()
    project = tmp_path / "addon"
    project.mkdir()
    (project / "materials.py").write_text(_SCRIPT)
    run = subprocess.run(
        [
            ty,
            "check",
            "--python",
            sys.prefix,
            "--extra-search-path",
            str(stubs),
            "--output-format",
            "concise",
            "materials.py",
        ],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    lines = [
        line.split(":")[1]
        for line in run.stdout.splitlines()
        if line.startswith("materials.py:")
    ]
    assert lines == ["8", "9", "10", "10", "11"], run.stdout
    assert "has no member `NoiseTexture`" in run.stdout
    assert 'found `Literal["CLIP"]`' in run.stdout
    assert "has no attribute `normal`" in run.stdout


def test_targets_stubs_command(tmp_path, capsys):
    from nodebpy.assets._library import main

    main(["targets", "stubs", "--target", "gltf", "--out", str(tmp_path)])
    out = capsys.readouterr().out
    assert f'extra-paths = ["{tmp_path / "gltf"}"]' in out
    assert (tmp_path / "gltf" / "nodebpy" / "py.typed").is_file()
    with pytest.raises(SystemExit, match="unknown target 'nope'"):
        main(["targets", "stubs", "--target", "nope", "--out", str(tmp_path)])
