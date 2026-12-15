"""What a script leaves out takes the defaults of one Blender, the reference,
whatever Blender runs it (``nodebpy.targets._bake``)."""

import copy

import pytest

from nodebpy import TreeBuilder, targets
from nodebpy import compositor as c
from nodebpy import geometry as g
from nodebpy.export import to_python
from nodebpy.nodes._blender import GENERATED_FOR
from nodebpy.targets import _bake


def _write(folder, name, text):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text)


def test_the_project_declares_the_reference(tmp_path):
    extension = tmp_path / "extension"
    _write(extension, "blender_manifest.toml", 'blender_version_min = "5.2.0"\n')
    assert _bake.declared(extension / "trees") == (5, 2)

    # [tool.nodebpy] defaults wins over the extension's minimum
    both = tmp_path / "both"
    _write(both, "blender_manifest.toml", 'blender_version_min = "5.2.0"\n')
    _write(both, "pyproject.toml", '[tool.nodebpy]\ndefaults = "5.3"\n')
    assert _bake.declared(both) == (5, 3)

    # not an extension: the Blender of its [tool.nodebpy] target
    project = tmp_path / "project"
    _write(project, "pyproject.toml", '[tool.nodebpy]\ntarget = "blender@5.2-gltf"\n')
    assert _bake.declared(project / "src" / "pkg") == (5, 2)

    # the nearest project ends the search, declaring or not
    inner = project / "vendored"
    _write(inner, "pyproject.toml", "[project]\nname = 'x'\n")
    assert _bake.declared(inner) is None
    assert _bake.reference(inner / "x.py") == GENERATED_FOR


def test_a_version_without_catalog_takes_the_nearest():
    assert _bake._with_catalog((4, 2)) == targets.versions()[0]
    assert _bake._with_catalog((9, 9)) == targets.versions()[-1]


def test_switch_takes_the_reference_type():
    """A new compositor Switch is Float in 5.2 and Color in 5.3."""
    with targets.defaults("5.2"), c.tree():
        assert c.Switch().input_type == "FLOAT"
    with targets.defaults("5.3"), c.tree():
        assert c.Switch().input_type == "RGBA"


@pytest.fixture
def level_7_in_5_2(monkeypatch):
    """A 5.2 catalog where Subdivision Surface starts at level 7, and the
    reference set to 5.2 whatever Blender runs."""
    real = _bake.catalog
    patched = copy.deepcopy(real((5, 2)))
    node = patched["trees"]["GeometryNodeTree"]["GeometryNodeSubdivisionSurface"]
    node["inputs"]["Level"]["defaults"]["INT"] = 7
    monkeypatch.setattr(
        _bake,
        "catalog",
        lambda version: patched if version == (5, 2) else real(version),
    )
    monkeypatch.setattr(_bake, "running", lambda: (0, 0))
    with targets.defaults("5.2"):
        yield


def test_left_out_inputs_take_the_reference_value(level_7_in_5_2):
    with g.tree():
        left_out = g.SubdivisionSurface()
        passed = g.SubdivisionSurface(level=1)
    assert left_out.node.inputs["Level"].default_value == 7
    assert passed.node.inputs["Level"].default_value == 1


def test_to_python_writes_what_differs_from_the_reference(level_7_in_5_2):
    with TreeBuilder("Reference") as tree:
        g.SubdivisionSurface(level=1)
        g.SubdivisionSurface()
    code = to_python(tree.tree)
    assert code.count("g.SubdivisionSurface(level=1)") == 1
    assert code.count("g.SubdivisionSurface()") == 1
