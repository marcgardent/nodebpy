#!/usr/bin/env bash
# Build stubs/blender-5.2: nodebpy as the generator writes it from Blender 5.2.
# Run from the nodebpy checkout; leaves it untouched (works in a worktree).
#
# A proof of concept only: the real stubs would be the generated API with what
# the 5.2 catalog lacks taken out (see README.md, finding 2).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
git worktree add -q --detach "$work/nb" HEAD
uv pip install -q --python "$repo/.venv" "bpy==5.2.*"
cd "$work/nb"
# On 5.2 the menu properties 5.3 deprecates are still current: no shim to build.
sed -i 's/        raise ValueError(f"{bl_idname}.{prop} is no longer a deprecated enum")/        return NodeCustomization(bl_idname=bl_idname)/' gen/customizations.py
PYTHONPATH="$work/nb/src" "$repo/.venv/bin/python" -m gen
rm -rf "$here/stubs/blender-5.2" && mkdir -p "$here/stubs/blender-5.2"
cp -r src/nodebpy "$here/stubs/blender-5.2/"
cat >> "$here/stubs/blender-5.2/nodebpy/__init__.py" <<'PY'

from typing import Literal

BLENDER: tuple[Literal[5], Literal[2]] = (5, 2)
PY
cd "$repo" && git worktree remove --force "$work/nb"
(cd "$repo" && uv sync -q --all-extras --dev)  # back to the locked bpy
