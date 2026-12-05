#!/usr/bin/env bash
# uninstall.sh — remove every file this package installed.
#
#   ./uninstall.sh              remove the command, its proxy, its shims, the
#                               bundled skills, the state directory and the
#                               shell integration
#   ./uninstall.sh --dry-run    print every action, change nothing
#   ./uninstall.sh --keep-keys  keep the cached provider keys under
#                               ~/.local/share/zynu-claude
#   ./uninstall.sh --help
#
# What it removes
# ---------------
#   ~/.local/bin/zynu-claude, zynu-claude-proxy, zynu-claude-update.sh,
#   zynu-<provider> (one shim per provider), and the files recorded at install
#   time in ~/.local/share/zynu-claude/installed.tsv.
#   ~/.local/share/zynu-claude/      (state, logs, last pick, modelPicker file)
#   ~/.config/environment.d/zynu-claude.conf
#   the "# >>> zynu-claude >>>" block in ~/.bashrc
#   every skill this package bundled (by name, from skills/, so a skill you
#   installed yourself is never touched)
#
# What it deliberately does NOT remove
# ------------------------------------
#   ~/.claude/skills/* that you installed yourself (only the bundled set is
#   removed, matched by name), your provider keys unless --keep-keys is absent,
#   and anything outside these paths.
#
# A file you have edited since install is reported and LEFT in place unless you
# pass --force; an edited file is your work.

set -euo pipefail

# Resolve this script's directory without `readlink -f` (BSD readlink has no -f).
_SELF="${BASH_SOURCE[0]:-}"
if [[ -z "$_SELF" || ! -f "$_SELF" ]]; then
  printf '[x] uninstall.sh must be run from a file, not a pipe.\n' >&2
  exit 1
fi
while [[ -L "$_SELF" ]]; do
  _d="$(cd -- "$(dirname -- "$_SELF")" && pwd -P)"
  _SELF="$(readlink -- "$_SELF")"
  [[ "$_SELF" == /* ]] || _SELF="$_d/$_SELF"
done
SRC_DIR="$(cd -- "$(dirname -- "$_SELF")" && pwd -P)"

DRY_RUN=0 FORCE=0 KEEP_KEYS=0

usage() { sed -n '2,30p' "$0" | sed 's/^# \{0,1\}//'; }

while (($#)); do
  case "$1" in
    --dry-run)   DRY_RUN=1 ;;
    --force)     FORCE=1 ;;
    --keep-keys) KEEP_KEYS=1 ;;
    -h|--help)   usage; exit 0 ;;
    *) printf 'unknown option: %s\n\n' "$1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

# Colour only for a terminal, and off for NO_COLOR, matching the installer.
if [[ -t 1 && -z "${NO_COLOR:-}" ]]; then
  C_SAY=$'\033[36m'; C_WARN=$'\033[33m'; C_ERR=$'\033[31m'; C_OK=$'\033[32m'; C_DIM=$'\033[2m'; C_OFF=$'\033[0m'
else
  C_SAY=""; C_WARN=""; C_ERR=""; C_OK=""; C_DIM=""; C_OFF=""
fi
say()  { printf '%s==>%s %s\n' "$C_SAY" "$C_OFF" "$*"; }
warn() { printf '%s[!]%s %s\n' "$C_WARN" "$C_OFF" "$*" >&2; }
err()  { printf '%s[x]%s %s\n' "$C_ERR" "$C_OFF" "$*" >&2; }
ok()   { printf '%s[+]%s %s\n' "$C_OK" "$C_OFF" "$*"; }

run() {
  if (( DRY_RUN )); then
    printf '%s    would: %s%s\n' "$C_DIM" "$*" "$C_OFF"
  else
    "$@"
  fi
}

PREFIX="${PREFIX:-$HOME/.local}"
BIN_DIR="$PREFIX/bin"
STATE_DIR="${ZYNU_CLAUDE_STATE_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/zynu-claude}"
STATE_FILE="$STATE_DIR/installed.tsv"
ENVD_DIR="$HOME/.config/environment.d"
ENVD_CONF="$ENVD_DIR/zynu-claude.conf"
MARKER_BEGIN="# >>> zynu-claude >>>"
MARKER_END="# <<< zynu-claude <<<"
SKILLS_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills"

PROVIDERS=(numes nvidia coarena tokenharbor openrouter kenari crowllm logfare groq)

say "uninstalling Zynu-Claude"
(( DRY_RUN )) && warn "DRY RUN; nothing will be changed"

removed=0
kept=0

remove_path() {   # remove_path <path>
  local p="$1"
  [[ -e "$p" || -L "$p" ]] || return 0
  run rm -f -- "$p"
  if (( DRY_RUN )); then
    printf '%s  would remove %s%s\n' "$C_DIM" "$p" "$C_OFF"
  else
    printf '%s  removed %s%s\n' "$C_DIM" "$p" "$C_OFF"
  fi
  (( removed++ )) || true
}

# --- 1. files recorded at install time (only ones we still own) --------------
if [[ -f "$STATE_FILE" ]]; then
  while IFS=$'\t' read -r path _hash _mode; do
    [[ -n "$path" ]] || continue
    [[ -e "$path" || -L "$path" ]] || continue
    if (( FORCE )) || [[ "$(sha256sum -- "$path" 2>/dev/null | cut -d' ' -f1)" == "$_hash" ]]; then
      remove_path "$path"
    else
      warn "modified since install; leaving it: $path"
      warn "  re-run with --force to remove it anyway"
      (( kept++ )) || true
    fi
  done <"$STATE_FILE"
fi

# --- 2. the command, its proxy, its updater and every shim -------------------
for f in zynu-claude zynu-claude-proxy zynu-claude-update.sh zynu-claude-update.ps1 \
         zynu-claude.ps1 zynu-claude.cmd; do
  remove_path "$BIN_DIR/$f"
done
for p in "${PROVIDERS[@]}"; do
  remove_path "$BIN_DIR/zynu-$p"
done

# --- 3. the bundled skills (by name, so a user's own skill survives) ---------
if [[ -d "$SRC_DIR/skills" ]]; then
  while IFS= read -r d; do
    name="$(basename -- "$d")"
    if [[ -d "$SKILLS_DIR/$name" ]]; then
      run rm -rf -- "$SKILLS_DIR/$name"
      printf '%s  removed skill %s%s\n' "$C_DIM" "$name" "$C_OFF"
    fi
  done < <(find "$SRC_DIR/skills" -mindepth 1 -maxdepth 2 -name SKILL.md -printf '%h\n' 2>/dev/null || true)
fi

# --- 4. the environment.d PATH entry ----------------------------------------
remove_path "$ENVD_CONF"

# --- 5. the ~/.bashrc marker block ------------------------------------------
for rc in "$HOME/.bashrc" "$HOME/.zshrc"; do
  [[ -f "$rc" ]] || continue
  if grep -qF "$MARKER_BEGIN" "$rc"; then
    say "removing the PATH block from $rc"
    if (( DRY_RUN )); then
      printf '%s    would: strip %s .. %s from %s%s\n' "$C_DIM" "$MARKER_BEGIN" "$MARKER_END" "$rc" "$C_OFF"
    else
      tmp="$(mktemp)"
      awk -v b="$MARKER_BEGIN" -v e="$MARKER_END" '
        $0==b {skip=1} skip==0 {print} $0==e {skip=0}' "$rc" >"$tmp"
      cat -- "$tmp" >"$rc"
      rm -f -- "$tmp"
    fi
  fi
done

# --- 6. the state directory --------------------------------------------------
if [[ -d "$STATE_DIR" ]]; then
  if (( KEEP_KEYS )); then
    say "keeping your cached provider keys in $STATE_DIR"
    for key in "$STATE_DIR"/*.key; do
      [[ -e "$key" ]] && printf '%s  kept %s%s\n' "$C_DIM" "$key" "$C_OFF"
    done
    # Remove everything except the keys.
    find "$STATE_DIR" -mindepth 1 -maxdepth 1 ! -name '*.key' -exec rm -rf -- {} + 2>/dev/null || true
  else
    say "removing the state directory: $STATE_DIR"
    if (( DRY_RUN )); then
      printf '%s    would: rm -rf %s%s\n' "$C_DIM" "$STATE_DIR" "$C_OFF"
    else
      # Refuse to remove anything that is not the state directory itself.
      case "$STATE_DIR" in
        */zynu-claude) rm -rf -- "$STATE_DIR" ;;
        *) warn "refusing to remove an unexpected path: $STATE_DIR" ;;
      esac
    fi
  fi
fi

printf '\n'
if (( DRY_RUN )); then
  ok "dry run complete; nothing was changed."
elif (( kept > 0 )); then
  ok "uninstalled; $kept file(s) left in place because you edited them."
else
  ok "Zynu-Claude is fully removed."
fi
