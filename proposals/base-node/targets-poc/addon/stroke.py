import bpy

from nodebpy import geometry as g

with g.tree("Stroke"):
    g.SetGreasePencilColor(mode="Stroke")  # nodebpy 530 maps this on 5.2 too
    if bpy.app.version >= (5, 3, 0):
        g.ConstructCurves()  # guarded, never runs on 5.2
