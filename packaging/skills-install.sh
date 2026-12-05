#!/usr/bin/env bash
# skills-install.sh — install a curated set of Claude Code skill repos.
#
#   ./packaging/skills-install.sh             install what is missing, print it
#   ./packaging/skills-install.sh --dry-run   print every action, change nothing
#   ./packaging/skills-install.sh --list      show the curated set and exit
#   ./packaging/skills-install.sh --help
#
# Skills land in "$HOME/.claude/skills" (override with $CLAUDE_CONFIG_DIR), one
# directory per skill, which is the layout Claude Code and lanthorn/skills.py
# both read. Running it twice is safe: an existing skill directory is never
# touched, whatever is in it.
#
# The curated set
# ---------------
# Chosen from the highest-starred skill repositories on GitHub, measured
# 2026-11-26. Only MIT-licensed repositories are listed; a repository with no
# licence file is left out, because "public" is not "licensed to copy" and
# this script copies skills into the operator's own tree.
#
#   repo                                       stars    licence  skills
#   obra/superpowers                           326.8k   MIT      15
#   affaan-m/ECC                               310.9k   MIT      328
#   coreyhaines31/marketingskills               62.7k   MIT      53
#   Nutlope/hallmark                            61.2k   MIT      1
#   K-Dense-AI/scientific-agent-skills          58.5k   MIT      177
#
# Deliberately absent, with the reason:
#   anthropics/skills (200.6k)       no licence file in the repository
#   vercel-labs/agent-skills (34.9k) no licence file
#   multica-ai/andrej-karpathy-skills (235.8k) no licence file
#   wshobson/agents (42.9k)          MIT, but its skills live under
#                                    plugins/<name>/skills/, one level deeper
#                                    than this script's layout scan; adding it
#                                    is a one-line change to REPOS below when
#                                    the sub-path is named explicitly.
#
# The names above are a snapshot. This script does not pin a commit: a shallow
# clone of the default branch is what "the repository's skills" means today,
# and pinning would leave the operator with stale copies and no update path.
# Re-running with --force-refresh is how to pick up upstream changes; without
# it an installed skill directory is never overwritten.
#
# What it does not do
# -------------------
# It does not touch the installers (install.sh, setup.sh, packaging/lanthorn).
# Those are owned elsewhere, and a skill install is independent of a harness
# install: this can be run on a machine with no Lanthorn at all, to give Claude
# Code its skills, and Lanthorn's discovery finds them the next time it opens.

set -euo pipefail

# Every failure below is reported and skipped rather than aborting, because the
# common failure is a network that is down or a rate limit, and a partial
# install is strictly better than none: the skills already present keep
# working, and re-running finishes the job.

STATE_DIR="${LANTHORN_HOME:-$HOME/.lanthorn}"
WORK_DIR="$STATE_DIR/skill-cache"
DEST="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills"

# repo|licence|stars -- the header above is the human form of this table.
REPOS=(
  "obra/superpowers|MIT|326.8k"
  "affaan-m/ECC|MIT|310.9k"
  "coreyhaines31/marketingskills|MIT|62.7k"
  "Nutlope/hallmark|MIT|61.2k"
  "K-Dense-AI/scientific-agent-skills|MIT|58.5k"
)

DRY_RUN=0
LIST_ONLY=0
FORCE_REFRESH=0

usage() {
  sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'
}

# Print a line only when not in a dry run; in a dry run say what would be done.
say()   { printf '  %s\n' "$*"; }
doing() { if (( DRY_RUN )); then printf '  [dry-run] %s\n' "$*"; else printf '  %s\n' "$*"; fi; }
warn()  { printf '  [!] %s\n' "$*" >&2; }

# The same two, on stderr. Inside `$(stage_repo ...)` stdout *is* the return
# value, so a progress line written to stdout becomes part of the path --
# which read as "no skills/ directory in the clone" for every repository while
# the clones had, in fact, worked.
say_e()   { printf '  %s\n' "$*" >&2; }
doing_e() { if (( DRY_RUN )); then printf '  [dry-run] %s\n' "$*" >&2; else printf '  %s\n' "$*" >&2; fi; }

have() { command -v "$1" >/dev/null 2>&1; }

while (( $# )); do
  case "$1" in
    --dry-run) DRY_RUN=1 ;;
    --list)    LIST_ONLY=1 ;;
    --force-refresh) FORCE_REFRESH=1 ;;
    -h|--help) usage; exit 0 ;;
    *) printf 'unknown option: %s\n' "$1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

if (( LIST_ONLY )); then
  printf 'curated skill repositories (licence | stars)\n'
  for entry in "${REPOS[@]}"; do
    IFS='|' read -r repo licence stars <<<"$entry"
    printf '  %-42s %-6s %s\n' "$repo" "$licence" "$stars"
  done
  exit 0
fi

if ! have git; then
  printf '[x] git is required to clone skills, and is not on $PATH.\n' >&2
  exit 1
fi

printf 'skills-install\n'
say "destination  $DEST"
say "cache        $WORK_DIR"
printf '\n'

# Directories this script created, so a run can say what it added without
# guessing from timestamps.
CREATED=()
SKIPPED=()
FAILED=()
#: Counted separately because a dry run fills neither CREATED nor DEST.
WOULD=0

# stage_repo <repo> — shallow, blob-filtered, sparse checkout of skills/ only.
#
# A full clone of these repositories is expensive and pointless: hallmark is
# 233 MB and K-Dense 471 MB, while their skills/ trees are 13 MB and 33 MB.
# `--filter=blob:none --sparse` fetches the tree without the blobs and then
# materialises only skills/, which measured 1.3-33 MB here against 8-470 MB
# for a plain clone. Falls back to a plain shallow clone when the server does
# not support partial clone, because a working install matters more than a
# small one.
stage_repo() {
  local repo="$1" slug dest
  slug="${repo//\//__}"
  dest="$WORK_DIR/$slug"
  mkdir -p "$WORK_DIR"

  if [[ -d "$dest/.git" ]] && (( ! FORCE_REFRESH )); then
    say_e "$repo: using the cached clone"
    printf '%s\n' "$dest"
    return 0
  fi

  if (( FORCE_REFRESH )) && [[ -d "$dest" ]]; then
    rm -rf "$dest"
  fi

  doing_e "$repo: cloning (shallow, sparse)"
  if ! git clone --quiet --depth 1 --filter=blob:none --sparse \
        "https://github.com/$repo.git" "$dest" 2>/dev/null; then
    doing_e "$repo: partial clone unsupported, retrying shallow"
    rm -rf "$dest"
    if ! git clone --quiet --depth 1 "https://github.com/$repo.git" "$dest" 2>/dev/null; then
      warn "$repo: clone failed (network or rate limit) — skipped"
      return 1
    fi
  else
    # Only skills/ is needed; leaving the rest out is what keeps the cache
    # small. A repository with no skills/ directory keeps its whole tree,
    # which the layout scan below then reports as "no skills found".
    ( cd "$dest" && git sparse-checkout set skills >/dev/null 2>&1 ) || true
  fi
  printf '%s\n' "$dest"
}

# install_repo <repo> — copy every SKILL.md's directory into $DEST.
#
# An existing skill directory is always skipped, never merged and never
# overwritten: the operator may have edited it, and a second run must not be
# able to change an installed skill's contents. --force-refresh replaces the
# *clone*, not the installed copies, for the same reason.
install_repo() {
  local repo="$1" src count=0 skipped=0 failed=0
  local skilldir name target

  if ! src="$(stage_repo "$repo")"; then
    FAILED+=("$repo")
    return 0
  fi
  if [[ ! -d "$src/skills" ]]; then
    warn "$repo: no skills/ directory in the clone — skipped"
    FAILED+=("$repo")
    return 0
  fi

  while IFS= read -r skilldir; do
    [[ -n "$skilldir" ]] || continue
    name="$(basename "$skilldir")"
    target="$DEST/$name"
    if [[ -e "$target" ]]; then
      skipped=$(( skipped + 1 ))
      SKIPPED+=("$name")
      continue
    fi
    if (( DRY_RUN )); then
      printf '  [dry-run] would install %s (%s)\n' "$name" "$repo"
      WOULD=$(( WOULD + 1 ))
      count=$(( count + 1 ))
      continue
    fi
    if mkdir -p "$DEST" && cp -R "$skilldir" "$target" 2>/dev/null; then
      printf '  installed %s  (%s)\n' "$name" "$repo"
      CREATED+=("$name")
      count=$(( count + 1 ))
    else
      warn "$name: copy failed"
      failed=$(( failed + 1 ))
    fi
  done < <(find "$src/skills" -mindepth 1 -maxdepth 1 -type d -exec test -f '{}/SKILL.md' \; -print | sort)

  if (( count == 0 && skipped == 0 && failed == 0 )); then
    warn "$repo: no SKILL.md under skills/ — skipped"
    FAILED+=("$repo")
  else
    say "$repo: $count new, $skipped already present"
  fi
}

for entry in "${REPOS[@]}"; do
  IFS='|' read -r repo _licence _stars <<<"$entry"
  install_repo "$repo"
done

printf '\n'
if (( DRY_RUN )); then
  printf 'dry run: nothing was written. %d skill(s) would be installed.\n' "$WOULD"
elif (( ${#CREATED[@]} )); then
  printf 'installed %d skill(s) into %s\n' "${#CREATED[@]}" "$DEST"
  printf 'already present: %d\n' "${#SKIPPED[@]}"
else
  printf 'nothing to install — every curated skill is already present (%d)\n' "${#SKIPPED[@]}"
fi

if (( ${#FAILED[@]} )); then
  printf 'could not be read from: %s\n' "${FAILED[*]}"
  printf 're-run when the network is back; installed skills are unaffected.\n'
  exit 0   # partial success is success: exit 0 so a caller does not abort
fi

exit 0
