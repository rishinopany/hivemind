#!/bin/sh
# Install the hive CLI: copy it into a prefix and link `hive` into a bin directory.
#
# usage: ./install.sh [--prefix DIR] [--bin-dir DIR] [--shell-rc FILE] [--setup HOST] [--dry-run]
#
#   --prefix DIR     where the CLI and its text go (default ~/.local/share/hivemind)
#   --bin-dir DIR    where the `hive` link goes (default ~/.local/bin)
#   --shell-rc FILE  append a PATH export for the bin dir to FILE (nothing is edited without it)
#   --setup HOST     then run `hive setup HOST` (claude, codex: --global; agents-md: ./AGENTS.md)
#   --dry-run        print what would change; change nothing
#
# Examples:
#   ./install.sh
#   ./install.sh --prefix /opt/hivemind --bin-dir /usr/local/bin
#   ./install.sh --shell-rc ~/.zshrc --setup claude
#
# Rerunning it changes nothing unless the source changed. It never creates or touches a HiveMind root:
# that is `hive init`.

set -eu

usage() { sed -n '4,15s/^# \{0,1\}//p' "$0"; }

PREFIX=$HOME/.local/share/hivemind BIN_DIR=$HOME/.local/bin SHELL_RC= SETUP= DRY=
while [ $# -gt 0 ]; do
  case $1 in
    --prefix|--bin-dir|--shell-rc|--setup)
      [ $# -ge 2 ] || { usage >&2; exit 2; }
      case $1 in
        --prefix) PREFIX=$2 ;; --bin-dir) BIN_DIR=$2 ;; --shell-rc) SHELL_RC=$2 ;; --setup) SETUP=$2 ;;
      esac
      shift 2 ;;
    --dry-run) DRY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "install.sh: unknown option $1" >&2; usage >&2; exit 2 ;;
  esac
done
case $SETUP in ""|claude|codex|agents-md) ;; *) echo "install.sh: --setup takes claude, codex or agents-md" >&2; exit 2 ;; esac
case $PREFIX in /*) ;; *) PREFIX=$PWD/$PREFIX ;; esac
case $BIN_DIR in /*) ;; *) BIN_DIR=$PWD/$BIN_DIR ;; esac
PREFIX=${PREFIX%/} BIN_DIR=${BIN_DIR%/}

command -v python3 >/dev/null 2>&1 || { echo "install.sh: hive needs python3 (3.9 or newer) on PATH" >&2; exit 1; }

SRC=$(cd "$(dirname "$0")" && pwd -P)
# The physical path of $1, which may not exist yet.
phys() {
  d=$1 rest=
  while [ ! -d "$d" ]; do rest=/$(basename "$d")$rest; d=$(dirname "$d"); done
  echo "$(cd "$d" && pwd -P)$rest"
}
# The install replaces the prefix whole, so it must neither sit inside the source nor contain it.
P=$(phys "$PREFIX")
case $P/ in "$SRC"/*) echo "install.sh: --prefix must be outside the source tree ($SRC)" >&2; exit 2 ;; esac
case $SRC/ in "$P"/*) echo "install.sh: --prefix must not contain the source tree ($SRC)" >&2; exit 2 ;; esac
PARTS="bin schema templates guides agents"
# BIN_DIR as one literal single-quoted shell word, for the line written into --shell-rc.
QBIN="'$(printf '%s' "$BIN_DIR" | sed "s/'/'\\\\''/g")'"
CHANGED=

# Run a change, or only print it under --dry-run.
act() {
  CHANGED=1
  if [ -n "$DRY" ]; then echo "would: $*"; else "$@"; fi
}

# --- The CLI and its text --------------------------------------------------------------------------
# The prefix is replaced whole, so only one this installer wrote (it carries $MARKER) or an empty one.
MARKER=.hive-install
if [ -e "$PREFIX" ] || [ -L "$PREFIX" ]; then
  if ! [ -f "$PREFIX/$MARKER" ] && ! { [ -d "$PREFIX" ] && [ -z "$(ls -A "$PREFIX")" ]; }; then
    echo "install.sh: $PREFIX exists and was not written by this installer (no $MARKER); refusing to replace it" >&2
    echo "next: ./install.sh --prefix <a new or empty directory>" >&2
    exit 2
  fi
fi
same=1
[ -f "$PREFIX/$MARKER" ] || same=
for d in $PARTS; do
  diff -rq -x __pycache__ "$SRC/$d" "$PREFIX/$d" >/dev/null 2>&1 || same=
done
if [ -z "$same" ]; then
  CHANGED=1
  if [ -n "$DRY" ]; then
    echo "would: copy $PARTS from $SRC into $PREFIX (staged in a temp dir beside it, then swapped in)"
  else
    # Staged beside the prefix and swapped in, so a failed copy leaves the old install working.
    mkdir -p "$(dirname "$PREFIX")"
    STAGE=$(mktemp -d "$(dirname "$PREFIX")/.hive-install.XXXXXX")
    trap 'rm -rf "$STAGE"' EXIT
    mkdir "$STAGE/new"
    for d in $PARTS; do cp -R "$SRC/$d" "$STAGE/new/$d"; done
    find "$STAGE/new" -name __pycache__ -type d -prune -exec rm -rf {} +
    : > "$STAGE/new/$MARKER"
    if [ -e "$PREFIX" ] || [ -L "$PREFIX" ]; then mv "$PREFIX" "$STAGE/old"; fi
    mv "$STAGE/new" "$PREFIX"
    echo "installed $PREFIX"
  fi
fi

# --- hive on PATH ----------------------------------------------------------------------------------
if [ "$(readlink "$BIN_DIR/hive" 2>/dev/null || true)" != "$PREFIX/bin/hive" ]; then
  act mkdir -p "$BIN_DIR"
  act ln -sfn "$PREFIX/bin/hive" "$BIN_DIR/hive"
  [ -n "$DRY" ] || echo "linked $BIN_DIR/hive -> $PREFIX/bin/hive"
fi

# --- Edits made only when asked --------------------------------------------------------------------
if [ -n "$SHELL_RC" ] && ! { [ -f "$SHELL_RC" ] && grep -q '^# >>> hivemind >>>$' "$SHELL_RC"; }; then
  CHANGED=1
  if [ -n "$DRY" ]; then
    echo "would: append a PATH export for $BIN_DIR to $SHELL_RC"
  else
    {
      [ -s "$SHELL_RC" ] && echo
      echo '# >>> hivemind >>>'
      echo "case \":\$PATH:\" in *:$QBIN:*) ;; *) export PATH=$QBIN:\"\$PATH\" ;; esac"
      echo '# <<< hivemind <<<'
    } >> "$SHELL_RC"
    echo "appended a PATH export to $SHELL_RC"
  fi
fi
[ -n "$CHANGED" ] || echo "hive is already installed at $PREFIX; the install changed nothing."
if [ -n "$SETUP" ]; then
  case $SETUP in agents-md) scope= ;; *) scope=--global ;; esac
  if [ -n "$DRY" ]; then
    "$SRC/bin/hive" setup "$SETUP" $scope --dry-run
  else
    "$BIN_DIR/hive" setup "$SETUP" $scope
  fi
fi

case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) echo "$BIN_DIR is not on PATH; add it: export PATH=\"$BIN_DIR:\$PATH\" (or rerun with --shell-rc FILE)" ;;
esac
echo "next: hive init"
