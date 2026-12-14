# Targets: one catalog per Blender version

A design for nodebpy, from Base Node's targets. Nothing here is upstream yet.

## The problem

nodebpy generates its node classes from one Blender (`nodes/_blender.py`, `GENERATED_FOR = (5, 3)`)
and also runs on the line before it. On that older line, what it lacks is found while the tree is
built:

- an input that only 5.3 has is skipped when left at its default and raises `NodeUnavailableError`
  otherwise (`builder/node.py:383`),
- a node or a menu option that only 5.3 has raises the same error (`builder/tree.py:393`,
  `builder/_utils.py:82`),
- a few renamed settings are mapped by hand (`_legacy_menu_values`).

So an add-on author working in 5.3 learns that a tree needs 5.3 from a user on 5.2, or from the CI
job on 5.2: one error at a time, and only for the line before the one generated from. Nothing says
which Blender a script needs before it runs there. (Blender 4.5 is out of reach: it ships Python
3.11, and nodebpy needs 3.13.)

Issue 46 ("How to version the package") reached the same point: run the generator once per
Blender, store each result as data, then combine. Brady: "That is likely the only way to merge data
from multiple versions". This proposal is that data, and what it buys.

## What Base Node does

Each Blender version has a catalog of its nodes, written from what that Blender reports
(`targets/backends/blender-<x.y>.json`, ~100 KB each): per tree type, every node with its settings
(enum items, defaults), inputs and outputs. `targets/blender.json` names the versions a text
promises (`promised: 4.5, 5.2, 5.3`) and which are LTS. A text is checked against every promised
version without running any of them, and each issue names the node, the version and the line
(`python/base_node_blender/targets.py:863`, `check_targets`).

## Design for nodebpy

### 1. Catalogs (data only)

`src/nodebpy/targets/blender-<x.y>.json`, one per supported Blender, written by a new
`python -m gen.catalog` run inside that Blender. It serializes what `gen.introspect.introspect_node`
already collects, the same `NodeInfo` the classes are generated from:

```json
{
  "blender": "5.2.5 LTS",
  "trees": {
    "GeometryNodeTree": {
      "GeometryNodeRandomValue": {
        "settings": {"data_type": ["FLOAT", "INT", "FLOAT_VECTOR", "BOOLEAN"]},
        "inputs": {"Min": "VALUE", "Max": "VALUE", "Min_001": "INT", "...": "..."},
        "outputs": {"Value": "VALUE", "...": "..."}
      }
    }
  }
}
```

and `src/nodebpy/targets/blender.json`:

```json
{"generated_from": "5.3", "promised": ["5.2", "5.3"], "lts": ["5.2"]}
```

The CI jobs that already exist per Blender (`tests-5.2.yml`, `tests-5.3.yml`, `tests-5.4.yml`)
regenerate their catalog and fail when it differs from the checked-in one, as the node classes are
checked today. A new line (5.4) is a new file, nothing else.

The format could be the one Base Node uses, so that both projects read each other's catalogs.

### 2. A linter: stubs per version

A nodebpy script can't be read like a `.bn` text: what it builds depends on its Python. But every
node it builds goes through a typed call, and a type checker already reads every call. So the
static check is ty (or pyright) run against nodebpy's API as it is on the target Blender:

- `stubs/blender-5.2/nodebpy/...`: the API generated from the newest Blender, with what the 5.2
  catalog lacks taken out: classes, `Literal` options, parameters. Shims that make nodebpy accept
  a 5.3 spelling on 5.2 stay in.
- The add-on's `pyproject.toml` picks the target, for the editor and for CI:

  ```toml
  [tool.nodebpy]
  targets = ["5.2", "5.3"]          # what the add-on promises; nodebpy targets runs ty per version

  [tool.ty.environment]
  extra-paths = [".nodebpy/stubs/blender-5.2"]   # what the editor underlines, the oldest target
  ```

- `nodebpy.BLENDER`, the running Blender as `tuple[int, int]`, and a literal in each stub set,
  so that `if nodebpy.BLENDER >= (5, 3):` hides a guarded branch from the 5.2 check.

The editor then underlines `g.ConstructCurves()` or `mode="Both"` as the line is typed, against
5.2, without running anything, and in every branch of the code. The proof of concept is in
[targets-poc](targets-poc/README.md).

### 3. A checker: build once, check for every version

```python
from nodebpy import targets

issues = targets.check(tree, ["5.2", "5.3"])
# [Issue(node="Construct Curves", what="node", missing_in="5.2"),
#  Issue(node="Set Grease Pencil Color", what="option mode='Both'", missing_in="5.2"), ...]
```

It reads a built `bpy` node tree, whoever built it (nodebpy, `to_python` output, a hand-made tree),
and reports every node, setting value, linked socket, unlinked socket away from its default,
interface socket type and zone that a version lacks, all at once. And from the command line:

```bash
nodebpy targets --run my_addon/trees.py --target 5.2 --target 5.3
```

(`nodebpy check` is taken: it checks that an asset library's build and dump agree.)

runs the script headless in the Blender at hand, then checks each tree it built. It completes the
linter where the source says too little: a value computed at run time (`mode=choice`, a `str`), the
type of a link, known once the nodes exist. The check reads nodes, settings and links only, so it
takes a tree from anywhere: nodebpy, a hand-made tree, another add-on's `.blend`.

Limits:

- Only the path that ran is checked: a branch the run didn't take (the linter does check it), or a
  tree that depends on scene data, is checked for what ran.
- It finds what a version lacks, not a node that behaves differently between two versions that
  both have it: that still takes a test run in that Blender.

### 4. Errors at build time, from the data

`TreeBuilder(target="5.2")`, or `with nodebpy.target("5.2"):`, makes the builder raise
`NodeUnavailableError` at the user's line while building in 5.3, for anything 5.2 lacks. The same
lookup replaces the version branches written by hand in `builder/node.py` and `builder/tree.py`,
and the message names the first version that has it: "Construct Curves needs Blender 5.3; this tree
targets 5.2".

### 5. Docs and code generation from the data

With every catalog at hand, the generator knows, per node, setting value and input, the first
version that has it. The reference docs say "New in Blender 5.3", and `to_python(tree, target="5.2")`
warns when the tree it writes needs a newer Blender. The node classes and their signatures don't
change: still one set, generated from one Blender.

### 6. Default value divergence

A node can exist in two versions and start with another value in each. A script that leaves that
value to Blender, a setting not passed or an input left at `UNSET`, then builds another tree on each
version, and nothing in steps 2 to 4 notices: every version has the node and the value.

The catalogs record the value each setting and input starts with on a fresh node, so the
divergences are known from the data, with no run:

```bash
$ nodebpy targets divergences 5.2 5.3
warning: default value divergence: CompositorNodeTree GeometryNodeSwitch: input_type: "FLOAT" -> "RGBA"
1 default value divergences between 5.2, 5.3
```

Between 5.2 and 5.3 there is exactly that one: `compositor.Switch()` is a Float switch on 5.2 and a
Color switch on 5.3. The values nodebpy's constructors write themselves (`level: int = 1`) don't
diverge: they come from one Blender and are set on every version. Only what nodebpy leaves to
Blender does.

Why the Switch slipped through: it is hand-written (`_SwitchMixin`), not generated. Without an
`input_type` it infers the type from the values switched between (`Switch(cond, 1.0, 2.0)` is
Float), and when they don't decide (`Switch()`, `Switch(cond)`) it takes the type a new node has, so
the type of the Blender at hand. Its comment says "Color in shader and compositor trees", true
of 5.3 only. CI runs the suite on 5.2 and on 5.3 but never compares the trees the two build, and the
defaults test covers the generated constructors' inputs, not a hand-written node's settings. Two
fixes to offer upstream: fall back to Float when the values don't decide, or to a type fixed in the
code rather than read from the node.

The general case has the same hole. On a release for a new Blender (530 → 540), `gen.api_diff`
lists every public name lost (classes, parameters, `Literal` values, sockets), but not a default
that changed: the regenerated signature changes silently, and the same call builds another tree
after the upgrade, with no warning and no changelog entry. `nodebpy targets divergences` belongs in
the release procedure next to `api_diff`, or `api_diff` reports a changed default too.

The warning then follows the code at each step:

- **Build time (step 4):** with several targets, `TreeBuilder(target=["5.2", "5.3"])` warns
  (`DefaultDivergenceWarning`) at the user's line when nodebpy leaves a diverging value to Blender,
  and names the value to pass to get the same tree everywhere.
- **`to_python(target=[...])` (step 5):** writes a diverging value explicitly instead of leaving it
  out because it equals the default of the Blender at hand.
- **The linter (step 2)** can't warn: ty reports errors, not a left-out argument. A diverging
  parameter could become required in the stubs of a multi-target project, which turns the warning
  into an error that asks for the value. That stays a choice for later.

## Pull requests, in order

From the least structural to the most: each one stands alone, lands before the ones that change
more, and none needs a later one.

| # | Pull request | Touches | Fork PR |
|---|---|---|---|
| 1 | **Switch: the same type on every Blender.** Without a deciding value, the 5.3 type, not the running Blender's. | One hand-written mixin | [#5](https://github.com/marcgardent/nodebpy/pull/5) |
| 2 | **`gen.api_diff` reports a changed default.** A release can't change a default silently any more. | Maintainer tool, nothing shipped | [#6](https://github.com/marcgardent/nodebpy/pull/6) |
| 3 | **Catalogs.** `python -m gen.catalog`, the 5.2 and 5.3 catalogs, `nodebpy.targets` to read them. No behaviour change. | Data and a read-only module | [#3](https://github.com/marcgardent/nodebpy/pull/3) |
| 4 | **Default value divergences.** Defaults in the catalogs, `nodebpy targets divergences`. | A command over the catalogs | [#4](https://github.com/marcgardent/nodebpy/pull/4), on #3 |
| 5 | **The linter.** Stubs per version, `nodebpy.BLENDER`, `[tool.nodebpy]` selecting the stubs. | Tooling, one public constant | to do |
| 6 | **`targets.check()` on a built tree**, for what the linter can't see. | New public API, reads trees only | to do |
| 7 | **Docs and `to_python(target=...)`.** "New in" notes; codegen warns, and writes diverging values out. | The code `to_python` writes | to do |
| 8 | **Build-time target.** `TreeBuilder(target=...)` raises at the user's line and warns about divergences; the version branches written by hand read the catalogs. | The builder | to do |
| 9 | **Defaults from a declared Blender** (Marc's proposal, `[tool.nodebpy] blender = "5.2"`): what a script leaves out gets that version's defaults on every Blender. | How every node gets its defaults | to confirm |

## Bringing it to Brady

1. The `UNSET` PR first, so the first contact is a fix he asked for (issues 251 and 340).
2. A comment on issue 46: the data step it already agreed on, this design, and a working branch on
   the fork with PRs 1 and 2, so he can see his editor underline a script against 5.2. Base Node is cited as
   where the design comes from.
3. PR 1 upstream only once he agrees on the format.
