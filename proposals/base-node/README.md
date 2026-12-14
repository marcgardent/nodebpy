# What nodebpy could take from Base Node

Contributor notes. Base Node (`.bn`) is another way to write Blender node trees as text: a small
language with its own parser, in Python and Rust, and a Blender add-on that reads a tree to text and
builds it back. This report walks through what Base Node covers, checks each point against nodebpy,
and turns every gap into a proposal written for nodebpy: in Python, in nodebpy's style, inside its
design (explicit nodes, typed classes, `>>`, `to_python` as public output).

Nothing here asks nodebpy to become a DSL. Where Base Node's answer only makes sense for a language of
its own, the report says so and leaves it out.

## Versions compared

| Project | Version | Where |
|---|---|---|
| nodebpy | `main` at [`0112819`](https://github.com/BradyAJohnston/nodebpy/tree/0112819cec3e417f6d710ea7bb940fd3d45af71c) (530.0.3) | this fork |
| Base Node language | 1.2.0 at [`2f8cd90`](https://github.com/marcgardent/base-node-language/tree/2f8cd90e8944d0ff27a0f09df801e3ece6dc183c) | [`spec/reference.md`](https://github.com/marcgardent/base-node-language/blob/2f8cd90e8944d0ff27a0f09df801e3ece6dc183c/spec/reference.md), [`rust/src/ast.rs`](https://github.com/marcgardent/base-node-language/blob/2f8cd90e8944d0ff27a0f09df801e3ece6dc183c/rust/src/ast.rs) |
| Base Node for Blender | `main` at [`6d96cfd`](https://github.com/marcgardent/base-node-for-blender/tree/6d96cfdafd510d197505b03d70588243992e43ad) | the add-on and its tests |
| Blender | 5.3.1, headless (`blender -b`) | |

Every claim about nodebpy's current behaviour comes from [`probes.py`](probes.py), in this folder:

```sh
blender -b --factory-startup --python proposals/base-node/probes.py
```

Below, `BNB` links point into Base Node for Blender at `6d96cfd`, `BNL` into the language at `2f8cd90`,
`NB` into nodebpy at `0112819`.

## Coverage, point by point

| Capability | Base Node | nodebpy today | Status |
|---|---|---|---|
| Zones: repeat, simulation, for-each, closures | calls with a body (`repeat(…) -> { … }`) | `RepeatZone`, `zone.items.*`, `ZoneItem` roles | covered |
| Interface panels, panel toggles | `"Size"(…) { … }` in the signature | `tree.inputs.panel(...)`, `is_panel_toggle` | covered |
| Settings apart from inputs | `Node[SETTINGS](inputs)` | keyword-only `Literal` args and class-method variants | covered, another style |
| Named outputs | `node.output`, `-> (A: …, B: …)` | `.o.<name>`, `tree.outputs.*` | covered |
| Pipe | `a \|> f(b)` | `a >> f(b)`, socket picked by compatibility | covered |
| Operators to Math / Vector Math / Compare / Boolean | formulas, lifted back by the reader | operators, lifted back by `to_python` | covered |
| Tuples choosing a data type | `IndexSwitch(i, (1.0, 0.3, 0.04, 1.0), …)` makes a Color switch | `IndexSwitch(i, [(…4 floats…), …])` makes `RGBA` | covered |
| Frames, nested | `"Title" #color { … }` | `with g.Frame(...)` | covered |
| A frame continued after other code | `"Title" .. { … }` | builder: one `Frame` object reopened; **`to_python` drops the frame** (P3) | **gap (bug)** |
| Node looks: label, colour, collapse, mute, muted links | `@ "Label" #color hide mute` | `.props(...)`, `muted(...)` | covered (#303 mostly done) |
| Node names | the binding is the node's name, both ways | lost: generic variable names, Blender's default names on rebuild (P1, P2) | **gap** |
| Comments | kept in the tree and written back | Python comments are lost at the first round trip (P1) | **gap** |
| Tree description | the docstring is `tree.description` | kept by `top_level="class"`, **lost by the default `with` form** (P4) | **gap (small)** |
| Records and enums | `record`, `enum`, `with`, `match`, lowered to Bundles and Index Switch | raw `CombineBundle` / `SeparateBundle` items | **gap** |
| Templates (generic graphs) | `graph f<T: Float \| Vector>` | Python functions and classes do this already | covered by Python |
| Modules, a standard library | `use math`, stdlib modules for 4.5 LTS to 5.3 | custom group classes, asset libraries | covered |
| Defaults a node really has | read from Blender for each node and each variant | signature defaults written into sockets: #340 (P5) | **gap (bug, filed)** |
| Multi-input order | links re-created in written order | #153, no longer reproduces on 5.3.1 (P6) | probably fixed |
| One text, several Blender versions | targets checked offline: 4.5 LTS, 5.2, 5.3 | one package per Blender line; the older line fails at run time | **gap (design)** |
| Comparing two trees | node pairing by graph colouring, one difference per node | `export.parity`: per-type multisets, links counted | **gap (tooling)** |
| Round trips of third-party libraries | 16 libraries pinned by sha256, with baselines | Blender's bundled essentials | **gap (tooling)** |
| Layout outside the code | `.bnl` twin file, code kept clean | `snapshot_positions=True` writes a dict into the code | partial |
| Reading a file without running it | a parser with limits, no execution | `exec` | **gap (by design)** |
| Translated UI | node types by their English RNA name | works under French (checked) | covered |
| Canonical formatting | the formatter of the language | `ruff format` | covered |
| Conformance cases shared by two parsers | Python and Rust | one implementation | not applicable |

Where nodebpy is ahead, plainly: the layout engine (`nodebpy.layout`), live re-runs that keep
modifier values, animation and hand edits (`live.py`, `layout/keep.py`), typed classes with IDE
completion, `gen.api_diff` and the deprecation policy, the agent skill, `textconv` for `.blend`
diffs, plots and diagrams. Base Node has no equivalent of most of these.

## Proposals, ranked

Value is for people who use nodebpy. Chance is the chance that the change is accepted, judged from
the open issues, `CONTRIBUTING.md` and the design discussions. The order is value times chance, with
bugs first.

| # | Proposal | Kind | Value | Chance | Size | Issues |
|---|---|---|---|---|---|---|
| 1 | [Continued frames in `to_python`](#1-continued-frames-in-to_python) | bug | medium | very high | S | new |
| 2 | [Fix generic constructors' defaults](#2-fix-generic-constructors-defaults-340) | bug | high | very high | S | #340 |
| 3 | [Tree description in the `with` form](#3-the-tree-description-in-the-with-form) | bug | low to medium | very high | S | new |
| 4 | [Pair nodes in `export.parity`](#4-pair-nodes-in-exportparity) | tooling | high | high | M | #303 |
| 5 | [Round-trip third-party libraries](#5-round-trip-third-party-libraries) | tooling | high | high | M | new |
| 6 | [Keep hand-given node names](#6-keep-hand-given-node-names) | feature | medium to high | medium to high | M | new |
| 7 | [Keep source comments through a tree](#7-keep-source-comments-through-a-tree) | feature | high | medium | M to L | new |
| 8 | [Typed bundles and enums](#8-typed-bundles-and-enums) | feature | medium to high | medium to low | L | #327 |
| 9 | [Check a script against an older Blender line](#9-check-a-script-against-an-older-blender-line) | feature | medium | medium to low | M | #46 |
| 10 | [Layout beside the code](#10-layout-beside-the-code) | feature | medium | low to medium | M | #87 |
| 11 | [A static loader for `to_python` output](#11-a-static-loader-for-to_python-output) | feature | medium | low | L | #337 |
| — | [#153 looks fixed: close it with a test](#issue-153-looks-fixed) | housekeeping | low | very high | XS | #153 |

Suggested order: 1, 2, 3 and the #153 test as first pull requests (small, clearly wanted, they show
the codebase is understood); then 4 and 5, which make every later change safer; then 6 and 7, each
opened first as a `design` issue as `AGENTS.md` asks; 8 to 11 only once the discussion invites them.

---

### 1. Continued frames in `to_python`

**Missing.** The builder can put nodes that are not next to each other in the code into one frame, by
reopening the same `Frame` object. `to_python` then writes no frame at all, and the rebuilt tree has
none (P3):

```python
deform = g.Frame("Deform")
with deform:
    a = geo >> g.SetPosition(offset=(0, 0, 1))
b = a >> g.SubdivisionSurface()          # outside the frame
with deform:
    c = b >> g.SetShadeSmooth()
# to_python: one >> chain, no `with g.Frame`; rebuilt: 0 frames
```

The same happens to a frame made in the editor around nodes that a chain interleaves with others.

**Base Node.** A block that goes on with a frame already written is printed `"Deform" .. { … }`:
the reader decides it once the body is whole, in text order
([BNB `addon/host/framing.py:74`](https://github.com/marcgardent/base-node-for-blender/blob/6d96cfdafd510d197505b03d70588243992e43ad/addon/host/framing.py#L74)),
and the builder puts both blocks in one frame
([BNL `spec/reference.md` §4](https://github.com/marcgardent/base-node-language/blob/2f8cd90e8944d0ff27a0f09df801e3ece6dc183c/spec/reference.md#4-statements)).

**For nodebpy.** The builder already has the spelling: a frame bound to a name and reopened. In
`export/codegen.py`, when a frame's members are split across statements, bind it once and reopen it:

```python
deform = g.Frame("Deform")
with deform:
    set_position = geometry >> g.SetPosition(offset=(0.0, 0.0, 1.0))
subdivision_surface = set_position >> g.SubdivisionSurface()
with deform:
    subdivision_surface >> g.SetShadeSmooth.face() >> geometry_1
```

The chain has to break at a frame boundary, as it already does for two distinct frames of the same
title. Test: the P3 tree round-trips with one frame and the same members (`export.parity` with the
`presentation` surface on).

### 2. Fix generic constructors' defaults (#340)

**Missing.** `g.RandomValue(data_type="INT")` gives Max = 1 where a new Blender node has 100, and
eight other generic constructors raise for some types. The issue already names the cause and the fix.

**Base Node.** Defaults are never guessed from a signature: the backend catalog holds, for each node,
the sockets of a new node and of each variant its settings make, read from Blender itself
([BNB `python/base_node_blender/backend.py:64`](https://github.com/marcgardent/base-node-for-blender/blob/6d96cfdafd510d197505b03d70588243992e43ad/python/base_node_blender/backend.py#L64),
written by `addon/tests/export_backend.py`). A value equal to the variant's default is left out.

**For nodebpy.** Take the fix as #340 describes it (`None` for the inputs that change type in the
generic `__init__`, in `gen/emit.py`), and add the test that found it as a permanent one: build every
generic node through its constructor for each value of its type option, and compare every enabled
input with a fresh Blender node set to that option. That test is Base Node's catalog idea, run inside
the suite instead of written to a file. Check with Brady first: the issue is a few hours old and he
may already be on it.

**The general fix does not need Python 3.15.** The root cause is that a signature default
(`max: InputAny = 1.0`) cannot tell "not given" from "given 1.0", and `= None` lies to the type
checker. #251 waits for PEP 661's built-in `sentinel` (Python 3.15), but Blender ships 3.13. A
one-member `Enum` already is a typed sentinel there: mypy and ty narrow `value is UNSET` on both
branches. [`unset/`](unset/) has both versions side by side, runnable without Blender:
[`unset_313.py`](unset/unset_313.py) (Enum, runs and type-checks on 3.13 with mypy and ty) and
[`unset_315.py`](unset/unset_315.py) (`sentinel`, type-checks with ty for 3.15), against
[`today.py`](unset/today.py), which writes Max = 1.0 into an INT node. Switching later changes the two
definitions only (`UNSET = sentinel("UNSET")`, `type Unset = UNSET`): every signature stays
`InputFloat | Unset = UNSET`, so the generated classes do not change.

### 3. The tree description in the `with` form

**Missing.** `to_python(top_level="class")` writes the description through `_tree_properties`
([NB `export/codegen.py:4952`](https://github.com/BradyAJohnston/nodebpy/blob/0112819cec3e417f6d710ea7bb940fd3d45af71c/src/nodebpy/export/codegen.py#L4952)),
the default `with TreeBuilder(...)` form does not, and `TreeBuilder` takes no `description=` (P4).
Any tree exported the default way loses the tooltip its users see on the group node.

**Base Node.** The description is the graph's docstring, written to `tree.description` and read back
([BNB `addon/host/builder.py:280`](https://github.com/marcgardent/base-node-for-blender/blob/6d96cfdafd510d197505b03d70588243992e43ad/addon/host/builder.py#L280),
[BNB `addon/host/reader.py:313`](https://github.com/marcgardent/base-node-for-blender/blob/6d96cfdafd510d197505b03d70588243992e43ad/addon/host/reader.py#L313)).

**For nodebpy.** Add `description: str | None = None` to `TreeBuilder` (and `g.tree`, `s.material`…),
and emit it in the header when it differs from a new tree's. The other `_TREE_PROP_CANDIDATES` could
follow the same path, so both forms keep the same things.

### 4. Pair nodes in `export.parity`

**Missing.** `export.parity` compares node properties as multisets per node type and property path,
and links by count
([NB `export/parity.py:404`](https://github.com/BradyAJohnston/nodebpy/blob/0112819cec3e417f6d710ea7bb940fd3d45af71c/src/nodebpy/export/parity.py#L404)).
A codegen bug that wires `a - b` as `b - a`, or swaps two links of the same type, keeps every count
and passes. A finding names a node type, never a node.

**Base Node.** `tree_compare.py` pairs the nodes of both trees first: a Weisfeiler–Lehman colouring
on the graph (type, then the colours of the neighbours by socket), unique colours paired, then their
neighbours through the same sockets, then the rest by settings and place. It then compares each pair
on Blender's RNA, links included, and gives every difference a stable class, with presentation kept
apart
([BNB `addon/tests/tree_compare.py`](https://github.com/marcgardent/base-node-for-blender/blob/6d96cfdafd510d197505b03d70588243992e43ad/addon/tests/tree_compare.py),
`compare_trees` at line 1141).

**For nodebpy.** Add a pairing step to `parity.py` on the JSON it already gets from `tree_clipper`,
then compare per pair: properties, and each input's source as `(paired node, output index)`. Keep the
multiset comparison as the fallback for nodes left unpaired. `ParityFinding` gains the node's name in
both trees. The surfaces (`positions`, `presentation`, `reroutes`) stay as they are. This is what makes
the open rows of #303 checkable one node at a time.

### 5. Round-trip third-party libraries

**Missing.** `to_python` is validated against Blender's bundled essentials. Trees made by other people
in other styles (Molecular Nodes, Bioxel Nodes, rigid-body kits, VAT tools) are not in the suite, so a
regression on them is found by users.

**Base Node.** Each library is a small TOML manifest: name, author, license, version, a URL and its
`sha256`, the `.blend` inside a zip if need be. The file is fetched once into a cache. Every group is
read to text, built back, read again and evaluated or rendered beside the original, and the outcome of
each group is kept in `<name>.baseline.json`: the test fails when it changes, for better or worse
([BNB `addon/tests/libraries/README.md`](https://github.com/marcgardent/base-node-for-blender/blob/6d96cfdafd510d197505b03d70588243992e43ad/addon/tests/libraries/README.md),
`addon/tests/test_libraries.py`). Molecular Nodes v520.2.0 is one of the sixteen.

**For nodebpy.** A `tests/libraries/` folder with the same manifests, a pytest marker
(`@pytest.mark.libraries`, off by default, on in a weekly CI job), and per group: `to_python`,
`exec`, `export.parity` (with proposal 4), and the outcome in a baseline. The manifests can be copied
from Base Node's as they are: the libraries and their licenses are already checked there.

### 6. Keep hand-given node names

**Missing.** A node named `Floor` or `Wave speed` in the editor comes back from `to_python` as
`g.Grid()` and `g.Value()`, and the rebuilt nodes are called `Grid` and `Value` (P2). Variable names
written in the code (`height`, `lifted`) are not in the tree either, so they are gone at the next
export (P1). Names matter beyond reading: drivers and keyframes address `nodes["Wave speed"]`.
`snapshot_positions=True` keeps the names, but only inside the layout dict.

**Base Node.** The name a statement binds is the node's name, and a node named by hand is read back
under its name: the builder sets `node.name` from the binding
([BNB `addon/host/builder.py:462`](https://github.com/marcgardent/base-node-for-blender/blob/6d96cfdafd510d197505b03d70588243992e43ad/addon/host/builder.py#L462)),
the reader uses it when it is not Blender's default name, translated or not
([BNB `addon/host/reader.py:499`](https://github.com/marcgardent/base-node-for-blender/blob/6d96cfdafd510d197505b03d70588243992e43ad/addon/host/reader.py#L499)).

**For nodebpy**, in two steps that stand on their own:

- **Export.** In `to_python`, a node whose name is not its type's default (`Math`, `Math.001`, or the
  same in the current UI language: `bpy.app.translations.pgettext_data(bl_label)`) gets that name as
  its variable (`wave_speed = g.Value()`), and `.props(name="Wave speed")` when the variable cannot
  say it exactly. `props()` gains `name=`
  ([NB `builder/node.py:168`](https://github.com/BradyAJohnston/nodebpy/blob/0112819cec3e417f6d710ea7bb940fd3d45af71c/src/nodebpy/builder/node.py#L168)).
- **Build (optional).** `TreeBuilder(name_nodes=True)`: on `__exit__`, name each node held by a local
  variable of the `with` block after it (`height = …` names the multiply node `height`), unless it was
  named explicitly. Off by default, since it reads the caller's frame; `to_python` would turn it on in
  what it writes, so its own variable names survive the next round trip.

### 7. Keep source comments through a tree

**Missing.** A `# the ripple height, in metres` above a statement is gone after a rebuild and an
export (P1). For a tree kept as code in git and edited in the editor too, every round trip deletes the
comments. nodebpy already keeps hand edits of the layout across rebuilds (`layout/keep.py`); comments
are the same kind of work that the code holds and the tree does not.

**Base Node.** Comments are collected from the source with their place (before a statement, after it
on its line, at the end of a block, at the head of the file), stored as a custom property on the node
the statement makes (the frame of a block, the Group Output for the return, the tree for the file),
and written back at the same places by the reader
([BNB `addon/host/comments.py`](https://github.com/marcgardent/base-node-for-blender/blob/6d96cfdafd510d197505b03d70588243992e43ad/addon/host/comments.py),
`KEY = "base_node_comment"` at line 32; the builder stamps each node with its source line,
[BNB `addon/host/builder.py:465`](https://github.com/marcgardent/base-node-for-blender/blob/6d96cfdafd510d197505b03d70588243992e43ad/addon/host/builder.py#L465)).
The add-on also draws them above their nodes.

**For nodebpy.**

- When a node is created, record the line of the first frame outside nodebpy (the same walk
  `_deprecated` does) in `node["nodebpy_line"]`.
- After the build, `tokenize` the source (`linecache`, or the string `run_source` was given) and give
  each comment to the nodes made by the statement it precedes or ends: `node["nodebpy_comment"]`. A
  statement that makes no node passes its comments to the next one, as in Base Node.
- `to_python` writes `# …` lines above the statement that makes a node carrying a comment, and the
  file-level comments at the top.
- Editor-visible notes stay what they are today: Comment nodes. A `# comment` and a `g.Comment` are
  different things; this only keeps the first.

Custom properties on nodes are saved in the `.blend`, travel with append and link, and cost nothing at
evaluation. The `existing-trees` reference of the skill would need a line.

### 8. Typed bundles and enums

**Missing.** Bundles are written item by item (`CombineBundle().items.float(0.5, "a")`,
`SeparateBundle(b).items.float("a")`). Nothing types a bundle's fields, so a typo in a field name or a
wrong type is found when the tree runs, and `to_python` gives back items, not the structure the
author had in mind.

**Base Node.** `record Player(position: Vector, lives: Int = 3)` is a type. `Player(position: p)` is
a Combine Bundle of every field, defaults filled in; `player.lives` one Separate Bundle shared by every
read; `player with (lives: 2)` a Store Bundle Item; `match mode { … }` an Index Switch on an enum's
case. The reader turns those nodes back into the record
([BNB `python/base_node_blender/records.py`](https://github.com/marcgardent/base-node-for-blender/blob/6d96cfdafd510d197505b03d70588243992e43ad/python/base_node_blender/records.py),
[BNB `python/base_node_blender/lift.py`](https://github.com/marcgardent/base-node-for-blender/blob/6d96cfdafd510d197505b03d70588243992e43ad/python/base_node_blender/lift.py)).

**For nodebpy.** Reuse the field machinery of #327 / PR #328 (`dataclass_transform`, typed
descriptors) for bundles:

```python
class Player(g.Bundle):
    position: VectorField = VectorField()
    lives: IntegerField = IntegerField(default=3)

p = Player(position=g.Position())            # Combine Bundle, Lives = 3
p.lives                                       # IntegerSocket, one Separate Bundle
p2 = p.replace(lives=p.lives - 1)             # Store Bundle Item, like dataclasses.replace
tree.inputs.bundle("Player", type=Player)     # typed interface socket
```

Enums map well to Menu sockets: `class Mode(g.Menu): IDLE = "Idle"; WALK = "Walk"`, and
`Mode.switch(m, {Mode.WALK: 4.0, Mode.DASH: 8.0}, default=0.0)` as a Menu Switch. `to_python` lifts
a Combine Bundle whose items match a known `Bundle` class back into the class. This is new API
surface and nodebpy prefers explicit nodes; it belongs in a `design` issue first, next to #327.

### 9. Check a script against an older Blender line

**Missing.** Classes are generated from one Blender line and also run on the previous one, where a
missing node or option raises `NodeUnavailableError` at run time
([NB `builder/_utils.py:24`](https://github.com/BradyAJohnston/nodebpy/blob/0112819cec3e417f6d710ea7bb940fd3d45af71c/src/nodebpy/builder/_utils.py#L24)).
An add-on author working in 5.3 learns that a tree needs 5.3 only from a user on 5.2, or from a CI job
on 5.2.

**Base Node.** Each Blender version has a catalog of its nodes, written from that Blender
(`targets/backends/blender-<x.y>.json`), and a text is checked against the versions its head promises
(`// @target blender@4.5`) without running the older Blender: the error names the node and the line
([BNB `spec/targets.md`](https://github.com/marcgardent/base-node-for-blender/blob/6d96cfdafd510d197505b03d70588243992e43ad/spec/targets.md),
[BNB `targets/blender.json`](https://github.com/marcgardent/base-node-for-blender/blob/6d96cfdafd510d197505b03d70588243992e43ad/targets/blender.json)).

**For nodebpy.** `gen` already compares API between releases (`gen.api_diff`). Let it also record, per
node, option and input, the first line that has it (a `_since = (5, 3)` table beside
`nodes/_blender.py`). Then `TreeBuilder(min_blender=(5, 2))`, or a `with nodebpy.target((5, 2)):`
scope, raises `NodeUnavailableError` while building in 5.3, at the user's line. This fits #46's
question of how to version for several Blender lines, and adds nothing to the generated classes'
signatures. The full design, and its pull requests in order, is in [targets.md](targets.md).

### 10. Layout beside the code

**Missing.** `snapshot_positions=True` appends a `tree.layout_snapshot = {...}` dict to the code. A
moved node then shows in the code's diff, and the dict outweighs the code on large trees.

**Base Node.** The layout lives in a twin file, `ripples.bnl` beside `ripples.bn`, one fact per line,
headed by a hash of the code. Tools keep it in step: when the code changed, the layout is carried over
by diffing the old and new trees, never by hand
([BNL `spec/bnl.md`](https://github.com/marcgardent/base-node-language/blob/2f8cd90e8944d0ff27a0f09df801e3ece6dc183c/spec/bnl.md),
[BNB `python/base_node_blender/bnl_carry.py:29`](https://github.com/marcgardent/base-node-for-blender/blob/6d96cfdafd510d197505b03d70588243992e43ad/python/base_node_blender/bnl_carry.py#L29)).

**For nodebpy.** `to_python(snapshot_positions="sidecar", path=…)` writes `<name>.layout.json` next to
the script, and `run_source` / `TreeBuilder(layout=path)` reads it. The matching is already there:
`layout/keep.py` matches nodes by what they compute, which is exactly what a sidecar needs when the
code changed. Selective layout (#87) could then anchor the nodes the sidecar places.

### 11. A static loader for `to_python` output

**Missing.** Loading a tree from nodebpy source means running it. For sharing trees as files
(an asset site, an extension that imports `.py` trees, a review bot), running code from someone else
is the risk, and platforms like extensions.blender.org are wary of it.

**Base Node.** A `.bn` file is data: a parser that never executes anything, with hard limits on size,
nesting and expression height, so that any input ends in a tree or an error
([BNL `spec/reference.md` §7](https://github.com/marcgardent/base-node-language/blob/2f8cd90e8944d0ff27a0f09df801e3ece6dc183c/spec/reference.md#7-limits)).

**For nodebpy.** Not a DSL: Python's own `ast` on the subset `to_python` writes, which has no loops,
conditions, lambdas or imports but `from nodebpy import …`. A `nodebpy.export.load(source)` walks
that AST and calls the builder directly, refusing any other node kind, attribute access to anything
outside `g.`/`s.`/`c.` and the tree, and any name it did not bind. `to_python` output becomes data
that can be read safely, while hand-written code keeps all of Python. The maintainer has said a DSL is
not the way (#337); this proposal keeps Python, and should be argued on safety only.

### Issue #153 looks fixed

The reproduction of #153 no longer reorders the Join Strings inputs on 5.3.1: split and unsplit give
the same order, `String` then the input (P6). Base Node's rule for multi-inputs (read them from the
highest `multi_input_sort_id`, re-create them last value first:
[BNB `addon/host/builder.py:747`](https://github.com/marcgardent/base-node-for-blender/blob/6d96cfdafd510d197505b03d70588243992e43ad/addon/host/builder.py#L747),
[BNB `addon/host/wiring.py:20`](https://github.com/marcgardent/base-node-for-blender/blob/6d96cfdafd510d197505b03d70588243992e43ad/addon/host/wiring.py#L20))
can serve as the test: evaluate `"/" + item + "/"` with `split_inputs=True` and assert `/B/`, then
close the issue.

## Left out

- **The language itself**: `|>`, `? :`, `[settings]`, templates, `use`. Python already has its
  equivalents, and the maintainer's answer on #337 stands.
- **Canonical formatting**: `ruff format` does this for nodebpy.
- **Shared conformance cases**: Base Node has two parsers (Python, Rust) to keep in step; nodebpy has
  one implementation.
- **Translation (#97)**: building and exporting under a French UI works (checked); proposal 6 only
  needs the translated default names to be recognised as defaults.
