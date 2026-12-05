#!/usr/bin/env bash
# skills-bundled.sh — install the skills that ship inside this package.
#
#   ./packaging/skills-bundled.sh             install what is missing
#   ./packaging/skills-bundled.sh --dry-run   print every action, change nothing
#   ./packaging/skills-bundled.sh --list      show what the package carries
#   ./packaging/skills-bundled.sh --help
#
# Skills land in "$HOME/.claude/skills" (override with $CLAUDE_CONFIG_DIR), one
# directory per skill. That is the directory Claude Code reads, so a skill
# installed here is available to Zynu-Claude as well — same tree, no second
# copy, no second mechanism.
#
# Why this exists next to skills-install.sh
# -----------------------------------------
# They answer different questions:
#
#   skills-bundled.sh   copies what THIS PACKAGE ships. No network. Deterministic
#                       — two machines installing the same Lanthorn get the same
#                       skills. Runs during ./install.
#   skills-install.sh   clones additional third-party sets from GitHub. Needs a
#                       network, changes upstream without notice, and is opt-in.
#
# A bundled skill is never overwritten, whatever is already in its place: an
# operator who edited a skill keeps their edit. Re-running is safe.
#
# Licensing
# ---------
# Only skills whose SKILL.md declares a licence are bundled. Three skills in a
# typical Claude Code install (prompt-master, build-your-own-x, craft-anything)
# declare none, so they are deliberately absent from skills/bundled/ — "public"
# is not "licensed to redistribute". A skill whose frontmatter carries no
# licence is skipped here too, so the check holds even if one is added to the
# directory by mistake.

set -euo pipefail

DRY_RUN=0
LIST_ONLY=0

# The package root: this script's own directory, one level up.
SELF_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd)"
PKG_ROOT="$(dirname -- "$SELF_DIR")"
SRC="$PKG_ROOT/skills/bundled"
DEST="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills"

for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=1 ;;
    --list)    LIST_ONLY=1 ;;
    -h|--help)
      sed -n '2,40p' "${BASH_SOURCE[0]:-$0}" | sed 's/^# \{0,1\}//'
      exit 0 ;;
    *) printf 'unknown option: %s (try --help)\n' "$arg" >&2; exit 2 ;;
  esac
done

if [[ ! -d "$SRC" ]]; then
  printf 'no bundled skills at %s — this package carries none\n' "$SRC" >&2
  exit 0
fi

if [[ "$LIST_ONLY" == "1" ]]; then
  printf 'bundled skills in %s:\n' "$SRC"
  for d in "$SRC"/*/; do
    [[ -f "$d/SKILL.md" ]] || continue
    printf '  %s\n' "$(basename "$d")"
  done
  exit 0
fi

installed=0
skipped=0
unlicensed=0

for d in "$SRC"/*/; do
  [[ -d "$d" ]] || continue
  name="$(basename "$d")"
  [[ -f "$d/SKILL.md" ]] || continue

  # Licence gate at install time as well as at bundle time: a directory that
  # declares none is not copied, so a mistake in the bundle cannot turn into a
  # redistribution.
  if ! grep -qi '^license:' "$d/SKILL.md" 2>/dev/null; then
    unlicensed=$((unlicensed + 1))
    printf '  skip  %s (no licence declared)\n' "$name"
    continue
  fi

  target="$DEST/$name"
  if [[ -e "$target" ]]; then
    skipped=$((skipped + 1))
    continue
  fi

  if [[ "$DRY_RUN" == "1" ]]; then
    printf '  would install %s\n' "$name"
    installed=$((installed + 1))
    continue
  fi

  mkdir -p "$DEST" 2>/dev/null || {
    printf 'cannot create %s\n' "$DEST" >&2
    exit 1
  }
  # Copy to a temporary name and move it into place, so an interrupted copy
  # never leaves a half-written skill that discovery would then load.
  tmp="$DEST/.$name.partial"
  rm -rf -- "$tmp" 2>/dev/null || true
  cp -R -- "$d" "$tmp" 2>/dev/null || { rm -rf -- "$tmp"; continue; }
  mv -- "$tmp" "$target" 2>/dev/null || { rm -rf -- "$tmp"; continue; }
  installed=$((installed + 1))
  printf '  +     %s\n' "$name"
done

verb="installed"
[[ "$DRY_RUN" == "1" ]] && verb="would install"
printf '%s %d skill(s); %d already present' "$verb" "$installed" "$skipped"
[[ "$unlicensed" -gt 0 ]] && printf '; %d skipped for having no licence' "$unlicensed"
printf '\n'
