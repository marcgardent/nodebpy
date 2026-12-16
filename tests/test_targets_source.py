"""An issue of a target points at the line of the script that writes it.

nodebpy notes where the script adds each node, link and interface socket
(``nodebpy.targets._source``); ``targets.check`` gives each issue that place,
the ``TargetWarning`` of a project's target falls there, and ``nodebpy
targets check`` prints it for an editor (gcc), a tool (json) or a pull request
(github).
"""

from __future__ import annotations

import json
import runpy
import warnings
from pathlib import Path

import bpy
import pytest

from nodebpy import targets
from nodebpy.targets import _check

# A script, its lines numbered from 1 as the tests name them
_SCRIPT = """\
from nodebpy import shader as s

with s.material("Rough"):
    noise = s.NoiseTexture()
    rough = noise.o.factor * 0.5
    bsdf = s.PrincipledBSDF(subsurface_weight=0.5)
    rough >> bsdf.i.roughness
    s.MaterialOutput(bsdf)
"""


def _write(folder: Path, text: str, name: str = "materials.py") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / name
    script.write_text(text)
    return script.resolve()


def _found(script: Path, target: str | None = "gltf") -> list[_check.Found]:
    with _check.collecting(target) as found:
        runpy.run_path(str(script))
    return found


def _by_name(found):
    return {f.issue.name: f for f in found}


@pytest.fixture(autouse=True)
def _fresh():
    for material in list(bpy.data.materials):
        if material.name in ("Rough", "Fine", "Lossy", "Grouped", "Hand"):
            bpy.data.materials.remove(material)
    yield


def test_each_issue_at_the_line_that_writes_it(tmp_path):
    script = _write(tmp_path, _SCRIPT)
    found = _by_name(_found(script))
    # a node the target has not: where it is added, columns included
    noise = found["NoiseTexture"].issue.source
    assert (noise.file, noise.line) == (str(script), 4)
    assert (noise.column, noise.end_column) == (13, 29)  # s.NoiseTexture()
    # a refused link: the line that links it, not the one that adds the node
    link = found["PrincipledBSDF.roughness ← Math(NoiseTexture)"]
    assert link.issue.source.line == 7
    # with the node that feeds it as a note
    [(what, fed)] = link.issue.notes
    assert what == "Math(NoiseTexture) is added here"
    assert fed.line == 5


def test_a_refused_value_is_where_its_node_is_added(tmp_path):
    script = _write(tmp_path, _SCRIPT)
    found = _by_name(_found(script))
    assert found["PrincipledBSDF.subsurface_weight ← constant"].at.line == 6


def test_an_arranged_tree_keeps_the_place_of_its_links(tmp_path):
    """Arranging a tree replaces a long link with reroutes: the place of the
    link they carry stays."""
    script = _write(
        tmp_path,
        """\
from nodebpy import shader as s
from nodebpy.layout import SugiyamaOptions

with s.material("Rough", arrange=SugiyamaOptions(reroutes="all")) as m:
    rough = s.NoiseTexture().o.factor * 0.5
    bsdf = s.PrincipledBSDF(base_color=s.ColorRamp(rough).o.color)
    rough >> bsdf.i.roughness
    s.MaterialOutput(bsdf)
""",
    )
    found = _by_name(_found(script))
    tree = bpy.data.materials["Rough"].node_tree
    assert any(n.bl_idname == "NodeReroute" for n in tree.nodes)
    assert found["PrincipledBSDF.roughness ← Math(NoiseTexture)"].at.line == 7


def test_a_rebuilt_material_points_at_its_new_lines(tmp_path):
    """``clear=True`` builds the material anew in place: its places too."""
    script = _write(tmp_path, _SCRIPT)
    _found(script)
    again = _write(
        tmp_path,
        "\n\n"
        + _SCRIPT.replace('s.material("Rough")', 's.material("Rough", clear=True)'),
        "again.py",
    )
    found = _by_name(_found(again))
    assert found["NoiseTexture"].at.line == 6
    assert found["NoiseTexture"].at.file == str(again)


def test_a_group_read_through_points_into_the_group(tmp_path):
    script = _write(
        tmp_path,
        """\
from nodebpy import shader as s

with s.tree("noisy") as group:
    noise = s.NoiseTexture()
    noise.o.factor >> group.outputs.float("Factor")

with s.material("Grouped"):
    node = s.Group()
    node.node.node_tree = group.tree
    s.MaterialOutput(s.PrincipledBSDF(roughness=node.node.outputs[0]))
""",
    )
    found = _by_name(_found(script))
    assert found["NoiseTexture"].at.line == 4
    assert found["PrincipledBSDF.roughness ← NoiseTexture"].at.line == 10


def test_an_interface_type_is_where_the_socket_is_added(tmp_path):
    script = _write(
        tmp_path,
        """\
from nodebpy import shader as s

with s.tree("textured") as group:
    name = group.inputs.string("Name")
    rough = group.inputs.float("Roughness", 0.3)
    s.PrincipledBSDF(roughness=rough) >> group.outputs.shader("Shader")
""",
    )
    runpy.run_path(str(script))
    [issue] = targets.check(bpy.data.node_groups["textured"], "gltf")
    assert (issue.what, issue.name, issue.source.line) == ("type", "STRING", 4)


def test_a_node_nodebpy_did_not_add_falls_back_on_the_material(tmp_path):
    """A node added with bpy has no place: its issue falls on the line that
    builds the material, as before."""
    script = _write(
        tmp_path,
        """\
from nodebpy import shader as s

with s.material("Hand") as m:
    noise = m.tree.nodes.new("ShaderNodeTexNoise")
    bsdf = s.PrincipledBSDF()
    m.tree.links.new(noise.outputs[0], bsdf.node.inputs["Roughness"])
    s.MaterialOutput(bsdf)
""",
    )
    found = _by_name(_found(script))
    assert found["NoiseTexture"].issue.source is None
    assert found["NoiseTexture"].at.line == 3
    # the link was not nodebpy's either: the line that adds its node
    assert found["PrincipledBSDF.roughness ← NoiseTexture"].at.line == 5


def test_issues_compare_as_before():
    """Two issues are the same issue wherever they are written."""
    a = targets.Issue("node", "NoiseTexture", "n", "m", "gltf")
    b = targets.Issue(
        "node", "NoiseTexture", "n", "m", "gltf", _check.Source("x.py", 3)
    )
    assert a == b


# ---- The warning of a project's target


def test_the_warning_falls_on_the_line_that_writes_it(tmp_path):
    folder = tmp_path / "addon"
    _write(
        folder,
        '[project]\nname = "addon"\n[tool.nodebpy]\ntarget = "gltf"\n',
        "pyproject.toml",
    )
    script = _write(folder, _SCRIPT)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        runpy.run_path(str(script))
    found = {
        str(w.message): (Path(w.filename), w.lineno)
        for w in caught
        if issubclass(w.category, targets.TargetWarning)
    }
    assert sorted(line for _, line in found.values()) == [4, 6, 7]
    assert {file for file, _ in found.values()} == {script}
    warning = next(
        w.message for w in caught if isinstance(w.message, targets.TargetWarning)
    )
    assert warning.issue is not None


# ---- nodebpy targets check


def _command(capsys, *argv) -> tuple[int, str, str]:
    from nodebpy.assets._library import main

    with pytest.raises(SystemExit) as exit:
        main(["targets", "check", *map(str, argv)])
    out = capsys.readouterr()
    return exit.value.code, out.out, out.err


def test_command_gcc(tmp_path, capsys, monkeypatch):
    script = _write(tmp_path, _SCRIPT)
    monkeypatch.chdir(tmp_path)
    code, out, _ = _command(capsys, script, "--target", "gltf")
    assert code == 1
    lines = out.splitlines()
    assert lines[0] == (
        "materials.py:4:13: warning: node 'NoiseTexture' outside target 'gltf' "
        "(material 'Rough', node 'Noise Texture') [gltf]"
    )
    assert any(line.startswith("materials.py:7:") for line in lines)
    assert "materials.py:5:13: note: Math(NoiseTexture) is added here" in lines


def test_command_json(tmp_path, capsys):
    script = _write(tmp_path, _SCRIPT)
    code, out, _ = _command(capsys, script, "--target", "gltf", "--format", "json")
    assert code == 1
    issues = json.loads(out)["issues"]
    noise = next(i for i in issues if i["name"] == "NoiseTexture")
    assert noise | {"message": ""} == {
        "file": str(script),
        "line": 4,
        "column": 13,
        "end_line": 4,
        "end_column": 29,
        "severity": "warning",
        "target": "gltf",
        "what": "node",
        "name": "NoiseTexture",
        "node": "Noise Texture",
        "material": "Rough",
        "message": "",
        "notes": [],
    }


def test_command_github(tmp_path, capsys, monkeypatch):
    script = _write(tmp_path, _SCRIPT)
    monkeypatch.chdir(tmp_path)
    code, out, _ = _command(capsys, script, "--target", "gltf", "--format", "github")
    assert code == 1
    assert out.splitlines()[0].startswith(
        "::warning file=materials.py,line=4,col=13,endLine=4,endColumn=29,"
        "title=nodebpy target gltf::node 'NoiseTexture'"
    )


def test_command_reads_the_project_target(tmp_path, capsys):
    folder = tmp_path / "addon"
    _write(
        folder,
        '[project]\nname = "addon"\n[tool.nodebpy]\ntarget = "blender@5.2-gltf"\n',
        "pyproject.toml",
    )
    script = _write(folder, _SCRIPT)
    code, out, _ = _command(capsys, script)
    assert code == 1
    assert ": warning: node 'NoiseTexture'" in out


def test_command_without_a_target_finds_nothing(tmp_path, capsys):
    from nodebpy.assets._library import main

    script = _write(tmp_path, _SCRIPT)
    main(["targets", "check", str(script)])
    assert capsys.readouterr().out == ""


def test_command_fine_material_exits_0(tmp_path, capsys):
    from nodebpy.assets._library import main

    script = _write(
        tmp_path,
        """\
from nodebpy import shader as s

with s.material("Fine"):
    s.MaterialOutput(s.PrincipledBSDF(roughness=0.4))
""",
    )
    main(["targets", "check", str(script), "--target", "gltf"])
    assert capsys.readouterr().out == ""


def test_command_unknown_target(tmp_path, capsys):
    script = _write(tmp_path, _SCRIPT)
    code, _, _ = _command(capsys, script, "--target", "nope")
    assert code == "unknown target 'nope'; targets: cycles, eevee, gltf"


def test_command_a_failing_script_exits_2(tmp_path, capsys):
    script = _write(tmp_path, "raise RuntimeError('boom')\n")
    code, _, err = _command(capsys, script, tmp_path / "missing.py")
    assert code == 2
    assert "RuntimeError: boom" in err
    assert "No script" in err
