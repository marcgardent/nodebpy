# Proof of concept: a linter for the target Blender

Can ty tell, without running anything, that a script written for Blender 5.3 leaves 5.2? Yes: give
it nodebpy's API as it is on 5.2, ahead of the nodebpy installed. Tried with ty 1.0.0, nodebpy at
`fix/unset-sentinel`, bpy 5.2.5 LTS and 5.3.0.

## How

- `make_stubs.sh` runs nodebpy's own generator under bpy 5.2 and puts the result in
  `stubs/blender-5.2/nodebpy` (3.2 MB, not committed). It also adds `BLENDER = (5, 2)` typed as a
  literal.
- The add-on's `pyproject.toml` picks the target for the editor and for `ty check`:

  ```toml
  [tool.ty.environment]
  extra-paths = ["stubs/blender-5.2"]
  ```

  ty finds `nodebpy` in `extra-paths` before site-packages, so the code is checked against 5.2
  while the real nodebpy still runs in Blender.

```bash
./make_stubs.sh                                   # from the nodebpy checkout
ty check --python <nodebpy>/.venv addon/          # against 5.2, from this folder
```

## Results

`addon/trees.py`, written for 5.3, with a loop and a function around the calls:

| Line | Call | Against 5.3 | Against 5.2 |
|---|---|---|---|
| 8 | `g.GetGridNames()` | ok | `Module nodebpy.nodes.geometry has no member GetGridNames` |
| 9 | `g.ConstructCurves()` | ok | `has no member ConstructCurves` |
| 10 | `g.SetGreasePencilColor(mode="Both")` | ok | `Argument to SetGreasePencilColor.__init__ is incorrect` |
| 11-12 | the loop of `SetGreasePencilColor(opacity=...)` | ok | ok |

Every call outside 5.2 is reported at its line, and nothing else. The Python around the calls
doesn't matter: the checker reads the calls, there is no graph to predict.

## Findings

1. **The mechanism works as is.** No new analyser: the stubs and one line of configuration.
2. **The stubs must not be regenerated from the old Blender.** `addon/stroke.py` writes
   `mode="Stroke"`: nodebpy 530 accepts it on 5.2 (it maps the menu value onto 5.2's `mode`
   property), but the API generated from 5.2 only knows `"STROKE"`, so ty reports it wrongly. The
   real stubs are the API generated from the newest Blender, with what the older catalog lacks
   taken out (nodes, options, inputs). That keeps nodebpy's compatibility shims, and it needs the
   catalogs of the design.
3. **Version guards work with a literal version.** Under `if bpy.app.version >= (5, 3):` ty
   reports the guarded call too: it can't know `bpy.app.version`. With `nodebpy.BLENDER`, typed
   `tuple[Literal[5], Literal[2]]` in the 5.2 stubs and `tuple[int, int]` in nodebpy, ty treats
   the guarded branch as unreachable against 5.2 and checks it against 5.3 (`addon/guard.py`: the
   guarded call isn't reported, the unguarded one is). nodebpy would gain `BLENDER`, read from
   `bpy.app.version`.
4. **What stays out of reach:** a value computed at run time (`mode=choice`, typed `str`), and the
   type of a link, known once the nodes exist. Checking the built tree against the catalog covers
   those.
