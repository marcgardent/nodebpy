import nodebpy
from nodebpy import geometry as g

with g.tree("Guard"):
    if nodebpy.BLENDER >= (5, 3):
        g.ConstructCurves()  # guarded: not reported against 5.2
    g.ConstructCurves()  # unguarded: reported
