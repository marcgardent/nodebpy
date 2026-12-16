"""``nodebpy targets check-blend``: the materials of ``.blend`` files, opened
in the background, checked against their target."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path

import bpy
import pytest

from nodebpy import shader as s
from nodebpy.__main__ import main
from nodebpy.targets import _blend


def _save(path: Path, build) -> Path:
    """A file with the material ``build`` makes, on a cube so it is kept."""
    with contextlib.redirect_stdout(io.StringIO()):  # Blender's "Saved as"
        bpy.ops.wm.read_factory_settings(use_empty=True)
        with s.material("Mat", clear=True) as mat:
            build(mat)
        bpy.ops.mesh.primitive_cube_add()
        bpy.context.object.data.materials.append(mat.material)
        bpy.ops.wm.save_as_mainfile(filepath=str(path))
    return path


def _fits(mat) -> None:
    s.PrincipledBSDF(base_color=(1, 0, 0, 1)) >> s.MaterialOutput()


def _noisy(mat) -> None:
    s.PrincipledBSDF(roughness=s.NoiseTexture()) >> s.MaterialOutput()


def _run(*args: str) -> int:
    with pytest.raises(SystemExit) as stop:
        main(["targets", "check-blend", *args])
    return stop.value.code


def _clean(*args: str) -> None:
    """A run that exits without ``SystemExit``: nothing to report."""
    main(["targets", "check-blend", *args])


def test_a_material_that_fits_exits_clean(tmp_path, capsys):
    blend = _save(tmp_path / "ok.blend", _fits)
    _clean(str(blend), "--target", "gltf")
    assert capsys.readouterr().out == ""


def test_what_the_target_loses_is_reported_with_exit_1(tmp_path, capsys):
    blend = _save(tmp_path / "bad.blend", _noisy)
    assert _run(str(blend), "--target", "gltf") == 1
    out = capsys.readouterr().out
    assert f"{blend}: warning: node 'NoiseTexture' outside target 'gltf'" in out
    assert "(material 'Mat'" in out and out.rstrip().endswith("[gltf]")


def test_the_project_target_is_the_default(tmp_path, capsys):
    (tmp_path / "pyproject.toml").write_text('[tool.nodebpy]\ntarget = "gltf"\n')
    blend = _save(tmp_path / "bad.blend", _noisy)
    assert _run(str(blend)) == 1
    assert "[gltf]" in capsys.readouterr().out


def test_no_target_is_an_error(tmp_path, capsys):
    blend = _save(tmp_path / "bad.blend", _noisy)
    assert _run(str(blend)) == 2
    assert "no target" in capsys.readouterr().err


def test_a_missing_file_is_an_error(tmp_path, capsys):
    assert _run(str(tmp_path / "nope.blend"), "--target", "gltf") == 2
    assert "nope.blend: error" in capsys.readouterr().err


def test_a_file_that_is_not_a_blend_is_an_error(tmp_path, capsys):
    bad = tmp_path / "text.blend"
    bad.write_text("not a blend")
    assert _run(str(bad), "--target", "gltf") == 2
    assert "cannot open" in capsys.readouterr().err


def test_an_unknown_target_names_the_ones_there_are(tmp_path):
    blend = _save(tmp_path / "ok.blend", _fits)
    with pytest.raises(SystemExit, match="unknown target"):
        main(["targets", "check-blend", str(blend), "--target", "nope"])


def test_the_engine_of_a_dedicated_output_is_checked(tmp_path):
    """An EEVEE output is read by EEVEE: it is checked against ``eevee``,
    though only glTF was asked for, which reads the output for all."""

    def build(mat) -> None:
        s.PrincipledBSDF() >> s.MaterialOutput()
        s.PrincipledBSDF(normal=s.Bevel()) >> s.MaterialOutput.eevee()

    blend = _save(tmp_path / "engine.blend", build)
    issues = _blend.check_file(blend, ["gltf"])
    assert {(i.issue.target, i.issue.name) for i in issues} == {("eevee", "Bevel")}


def test_the_variant_blocks_of_a_file_are_checked(tmp_path):
    """The frame of ``with mat.eevee():`` is kept in the file."""

    def build(mat) -> None:
        s.PrincipledBSDF() >> s.MaterialOutput()
        with mat.eevee() as n:
            n.PrincipledBSDF(normal=s.Bevel()) >> n.MaterialOutput()

    blend = _save(tmp_path / "variant.blend", build)
    issues = _blend.check_file(blend, ["gltf"])
    assert {i.issue.target for i in issues} == {"eevee"}


def test_json_is_one_clean_object(tmp_path, capsys):
    """Blender's own ``Read blend`` line does not reach stdout."""
    blend = _save(tmp_path / "bad.blend", _noisy)
    assert _run(str(blend), "--target", "gltf", "--format", "json") == 1
    issues = json.loads(capsys.readouterr().out)["issues"]
    assert {i["material"] for i in issues} == {"Mat"}
    assert {i["target"] for i in issues} == {"gltf"}
    assert {"file", "what", "name", "node", "message"} <= issues[0].keys()


def test_github_annotations(tmp_path, capsys):
    blend = _save(tmp_path / "bad.blend", _noisy)
    assert _run(str(blend), "--target", "gltf", "--format", "github") == 1
    lines = capsys.readouterr().out.splitlines()
    assert all(
        line.startswith(f"::warning file={blend},title=nodebpy target gltf::")
        for line in lines
    )


def test_every_file_is_checked(tmp_path, capsys):
    ok = _save(tmp_path / "a.blend", _fits)
    bad = _save(tmp_path / "b.blend", _noisy)
    assert _run(str(ok), str(bad), "--target", "gltf") == 1
    out = capsys.readouterr().out
    assert str(bad) in out and str(ok) not in out
