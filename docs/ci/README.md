# Checking `.blend` files in CI: `nodebpy targets check-blend`

For pipeline TDs and technical artists: check that every material of the
`.blend` files of a repository fits its destination (glTF, Cycles, EEVEE),
without opening Blender's interface.

```bash
pip install "nodebpy[bpy]"
nodebpy targets check-blend assets/*.blend
```

Each file is opened in the background (the `bpy` module: no window, no UI), so
it runs on a CI runner as well as on a workstation.

## What is checked

Every material that uses nodes, against:

- `--target gltf` (repeatable: `--target gltf --target eevee`), else the target
  of the project holding the file (`[tool.nodebpy] target = "blender@5.2-gltf"`
  in the nearest `pyproject.toml`);
- the variants it holds a block of (`with mat.cycles():` leaves a labelled
  frame in the file), each against its own target;
- the engine of each dedicated Material Output: a Cycles output against
  `cycles`, an EEVEE output against `eevee`. The output for all engines is what
  glTF reads, so it goes against the project's target.

## Output and exit code

```text
assets/crate.blend: warning: node 'NoiseTexture' outside target 'gltf' (material 'Wood', node 'Noise Texture') [gltf]
```

| `--format` | Output |
|---|---|
| `gcc` (default) | `file.blend: warning: message [target]` |
| `json` | one object, `{"issues": [...]}` |
| `github` | GitHub Actions annotations on the pull request |

| Exit code | Meaning |
|---|---|
| 0 | every material fits |
| 1 | at least one issue |
| 2 | a file cannot be opened, or a material has no target to be checked against |

## GitHub Actions

[`check-blend.yml`](check-blend.yml), to copy to `.github/workflows/`:

```yaml
name: Check materials
on:
  pull_request:
    paths: ["**/*.blend", "pyproject.toml"]

jobs:
  targets:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          lfs: true # if the .blend files are in Git LFS
      - uses: actions/setup-python@v5
        with:
          python-version: "3.13"
      - run: pip install "nodebpy[bpy]"
      - run: nodebpy targets check-blend --format github $(git ls-files '*.blend')
```

The same command works in GitLab CI, Jenkins or a pre-commit hook: the exit
code is the verdict.
