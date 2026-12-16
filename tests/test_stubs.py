"""``nodebpy stubs``: nodebpy's API narrowed to what the project declares,
the oldest Blender it supports and its target, which the editor reads ahead of
nodebpy. Checked with ty on an environment holding only the stubs."""

from __future__ import annotations

import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest

from nodebpy.assets._library import main
from nodebpy.targets import _bake

from .test_targets_gltf import _project


def _ty() -> str | None:
    here = Path(sys.executable).parent / "ty"
    return str(here) if here.exists() else shutil.which("ty")


@pytest.fixture
def stubs(tmp_path, monkeypatch):
    """Run ``nodebpy stubs`` in a project folder, into an empty environment,
    and ty on the project: the lines it reports at."""
    ty = _ty()
    if ty is None:
        pytest.skip("ty is not installed")
    env = tmp_path / "env"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", env], check=True)
    site = Path(sysconfig.get_path("purelib", vars={"base": str(env)}))
    monkeypatch.setattr("sysconfig.get_path", lambda name, *a, **k: str(site))

    def run(project: Path) -> tuple[list[str], str]:
        monkeypatch.chdir(project)
        _bake.project.cache_clear()
        main(["stubs"])
        if not (site / "nodebpy-stubs").exists():
            return [], ""
        done = subprocess.run(
            # the environment holds no bpy: only nodebpy's stubs
            [ty, "check", "--python", str(env), "--ignore", "import-not-found"]
            + ["--output-format", "concise"],
            cwd=project,
            capture_output=True,
            text=True,
            check=False,
        )
        lines = [
            line.split(":")[1]
            for line in done.stdout.splitlines()
            if line.startswith("addon/")
        ]
        return lines, done.stdout

    run.site = site
    return run


def test_stubs_underline_what_gltf_loses(tmp_path, stubs):
    """A project declaring gltf: ty reports each line a glTF material loses
    at, and nothing in the material that fits."""
    project = tmp_path / "addon"
    _project(project, '[tool.nodebpy]\ntarget = "gltf"\n')
    lines, out = stubs(project)
    assert lines == ["12", "13", "14", "14", "15"], out
    assert "has no member `NoiseTexture`" in out
    assert 'found `Literal["CLIP"]`' in out
    assert "has no attribute `normal`" in out

    # the project no longer declares a target: the stubs go
    (project / "pyproject.toml").write_text("[project]\nname = 'addon'\n")
    assert stubs(project) == ([], "")
    assert not (stubs.site / "nodebpy-stubs").exists()


_TREES = """\
import nodebpy
from nodebpy import geometry as g

with g.tree("Old and new"):
    g.GetGridNames()
    g.ConstructCurves()
    g.SetGreasePencilColor(mode="Both")
    g.SetGreasePencilColor(mode="Stroke")
    g.MergeLayers(mode="By Name")
    g.CurveToMesh(miter_scale=True)
    if nodebpy.BLENDER >= (5, 3):
        g.GetGridNames()
"""


def test_stubs_underline_what_the_oldest_blender_lacks(tmp_path, stubs):
    """``target = "blender@5.2"``: a node, an input or a menu value 5.3 added is
    underlined; what nodebpy maps onto 5.2 (``"Stroke"``, ``"By Name"``) and
    a call guarded by ``nodebpy.BLENDER`` are not."""
    project = tmp_path / "addon"
    (project / "addon").mkdir(parents=True)
    (project / "pyproject.toml").write_text(
        "[project]\nname = 'addon'\n[tool.nodebpy]\ntarget = \"blender@5.2\"\n"
    )
    (project / "addon" / "trees.py").write_text(_TREES)
    lines, out = stubs(project)
    assert lines == ["5", "6", "7", "10"], out
    assert "has no member `GetGridNames`" in out
    assert 'found `Literal["Both"]`' in out
    assert "miter_scale" in out


def test_an_extension_supports_from_its_manifest(tmp_path, stubs):
    project = tmp_path / "addon"
    (project / "addon").mkdir(parents=True)
    (project / "blender_manifest.toml").write_text('blender_version_min = "5.2.0"\n')
    (project / "addon" / "trees.py").write_text(_TREES)
    lines, _ = stubs(project)
    assert lines == ["5", "6", "7", "10"]


def test_one_tag_names_the_blender_and_the_destination(tmp_path, stubs):
    """``blender@5.2-gltf``, like a container image tag: the stubs are
    narrowed to both."""
    project = tmp_path / "addon"
    _project(project, '[tool.nodebpy]\ntarget = "blender@5.2-gltf"\n')
    (project / "addon" / "trees.py").write_text(_TREES)
    lines, out = stubs(project)
    # materials.py: what glTF loses; trees.py: what 5.2 lacks
    expected = ["12", "13", "14", "14", "15", "5", "6", "7", "10"]
    assert sorted(lines) == sorted(expected), out


@pytest.mark.parametrize(
    ("text", "parsed"),
    [
        ("blender@5.2-gltf", ((5, 2), "gltf")),
        ("blender@5.3", ((5, 3), None)),
        ("gltf", (None, "gltf")),
    ],
)
def test_a_target_is_a_blender_and_a_variant(text, parsed):
    assert _bake.parse_target(text) == parsed


def test_a_target_says_how_it_is_written():
    with pytest.raises(ValueError, match="write blender@5.2-gltf"):
        _bake.parse_target("blender@52gltf")


_VARIANTS = """\
from nodebpy import shader as s

with s.material("Variants") as mat:
    s.Bevel()
    with mat.cycles() as n:
        n.PrincipledBSDF(normal=n.Bevel()) >> n.MaterialOutput()
        n.ShaderToRGB()
    with mat.eevee() as n:
        n.ShaderToRGB()
        n.Bevel()
    with mat.gltf() as n:
        n.PrincipledBSDF() >> n.MaterialOutput()
        n.NoiseTexture()
"""


def test_each_variant_block_is_narrowed_to_its_variant(tmp_path, stubs):
    """In a project declaring gltf, ``s`` is narrowed to gltf and each block's
    nodes to its own variant: Bevel is underlined outside and in the EEVEE
    block, not in the Cycles one; Shader to RGB in the Cycles block only."""
    project = tmp_path / "addon"
    _project(project, '[tool.nodebpy]\ntarget = "gltf"\n')
    (project / "addon" / "materials.py").write_text(_VARIANTS)
    lines, out = stubs(project)
    assert lines == ["4", "7", "10", "13"], out
