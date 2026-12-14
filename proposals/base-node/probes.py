"""Probes behind the report in this folder: each prints what nodebpy does today.

Run headless from the repository root, with Blender 5.3:

    blender -b --factory-startup --python proposals/base-node/probes.py

The repository's ``src`` is put first on ``sys.path``; when no installed
``nodebpy`` metadata is found (a bare Blender), a temporary one is made so
that ``nodebpy.__version__`` resolves.
"""

import sys
import tempfile
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
try:
    metadata.version("nodebpy")
except metadata.PackageNotFoundError:
    meta = Path(tempfile.mkdtemp()) / "nodebpy-0.dev0.dist-info"
    meta.mkdir()
    (meta / "METADATA").write_text("Metadata-Version: 2.1\nName: nodebpy\nVersion: 0.dev0\n")
    sys.path.insert(0, str(meta.parent))

import bpy  # noqa: E402

from nodebpy import geometry as g  # noqa: E402
from nodebpy.export import to_python  # noqa: E402


def section(title: str) -> None:
    print(f"\n=== {title}")


section("P1 source names and comments do not survive code -> tree -> code")
SOURCE = '''
from nodebpy import geometry as g
with g.tree("Names") as tree:
    geo = tree.inputs.geometry()
    # the ripple height, in metres
    height = g.Math.sine(g.Position().o.position.x) * 0.2
    lifted = geo >> g.SetPosition(offset=g.CombineXYZ(z=height))
    lifted >> tree.outputs.geometry()
'''
namespace: dict = {}
exec(SOURCE, namespace)
print(namespace["tree"].to_python())
print("node names:", [n.name for n in namespace["tree"].tree.nodes])

section("P2 hand-given node names are dropped by to_python")
nt = bpy.data.node_groups.new("Hand", "GeometryNodeTree")
nt.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
out = nt.nodes.new("NodeGroupOutput")
grid = nt.nodes.new("GeometryNodeMeshGrid")
grid.name = "Floor"
sub = nt.nodes.new("GeometryNodeSubdivideMesh")
sub.name = "Refined floor"
level = nt.nodes.new("ShaderNodeValue")
level.name = "Wave speed"  # what a driver path would address: nodes["Wave speed"]
nt.links.new(grid.outputs[0], sub.inputs[0])
nt.links.new(sub.outputs[0], out.inputs[0])
nt.links.new(level.outputs[0], sub.inputs["Level"])
code = to_python(nt)
print(code)
namespace = {}
exec(code.replace('TreeBuilder("Hand")', 'TreeBuilder("Hand rebuilt")'), namespace)
print("names after rebuild:", [n.name for n in namespace["tree"].tree.nodes])

section("P3 a frame whose nodes are not contiguous is dropped by to_python")
with g.tree("Frames") as tree:
    geo = tree.inputs.geometry()
    deform = g.Frame("Deform")
    with deform:
        a = geo >> g.SetPosition(offset=(0, 0, 1))
    b = a >> g.SubdivisionSurface()
    with deform:
        c = b >> g.SetShadeSmooth()
    c >> tree.outputs.geometry()
print("frame members:", [n.name for n in tree.tree.nodes if n.parent])
code = tree.to_python()
print(code)
namespace = {}
exec(code.replace('TreeBuilder("Frames")', 'TreeBuilder("Frames rebuilt")'), namespace)
print("frames after rebuild:", sum(n.bl_idname == "NodeFrame" for n in namespace["tree"].tree.nodes))

section("P4 the tree description is lost by the default `with` form")
with g.tree("Doc") as tree:
    g.Grid() >> tree.outputs.geometry()
tree.tree.description = "Lifts the middle"
print("in the with form:", "Lifts the middle" in tree.to_python())
print("in the class form:", "Lifts the middle" in tree.to_python(top_level="class"))

section("P5 issue #340 still reproduces")
with g.tree("Defaults"):
    r = g.RandomValue(data_type="INT")
print("RandomValue(data_type='INT') Max:", [s.default_value for s in r.node.inputs if s.name == "Max" and s.enabled])

section("P6 issue #153: does split_inputs still reorder a multi-input?")
from nodebpy import TreeBuilder  # noqa: E402

for split in (False, True):
    with TreeBuilder(f"Split {split}", split_inputs=split) as tree:
        geometry = tree.inputs.geometry("Geometry")
        item = tree.inputs.string("Item", "B")
        key = "/" + item + "/"
        ok = g.Compare.string.equal(key, "/B/").o.result
        geometry >> g.StoreNamedAttribute.point.boolean(name="ok", value=ok) >> tree.outputs.geometry("Geometry")
    joins = [n for n in tree.tree.nodes if n.bl_idname == "GeometryNodeStringJoin"]
    for join in joins:
        fed = sorted(
            (link for link in tree.tree.links if link.to_node == join),
            key=lambda link: -link.multi_input_sort_id,
        )
        print(f"split_inputs={split}", join.name, [link.from_node.name for link in fed])
