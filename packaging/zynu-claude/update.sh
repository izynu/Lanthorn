#!/usr/bin/env bash
# update.sh — bring an installed Zynu-Claude up to date, in the foreground.
#
#   ./update.sh              fetch, fast-forward, and re-install now
#   ./update.sh --check      say whether an update exists, change nothing
#   ./update.sh --dry-run    print what would happen, change nothing
#   ./update.sh --help
#
# This is the manual counterpart to the background self-updater that
# `zynu-claude` launches on each run (scripts/zynu-claude-update.sh). It always
# runs now, ignoring the hourly interval, and prints each step. Every decision
# is the same conservative one the background updater makes:
#
#   - fast-forward only: never reset, force, stash or merge
#   - a dirty checkout is reported and left exactly as it is
#   - a diverged branch is reported and left alone
#   - after a fast-forward it re-runs this checkout's install.sh, so the
#     installed command, proxy and shims match the code
#
# It works from a git checkout. Installed from a tarball, there is nothing to
# pull from and it says so.

set -uo pipefail

_SELF="${BASH_SOURCE[0]:-}"
[[ -n "$_SELF" && -f "$_SELF" ]] || { printf '[x] run update.sh from a file.\n' >&2; exit 1; }
while [[ -L "$_SELF" ]]; do
  _d="$(cd -- "$(dirname -- "$_SELF")" && pwd -P)"
  _SELF="$(readlink -- "$_SELF")"
  [[ "$_SELF" == /* ]] || _SELF="$_d/$_SELF"
done
SRC_DIR="$(cd -- "$(dirname -- "$_SELF")" && pwd -P)"

CHECK=0 DRY_RUN=0
usage() { sed -n '2,24p' "$0" | sed 's/^# \{0,1\}//'; }
while (($#)); do
  case "$1" in
    --check)   CHECK=1 ;;
    --dry-run) DRY_RUN=1 ;;
    -h|--help) usage; exit 0 ;;
    *) printf 'unknown option: %s\n\n' "$1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

if [[ -t 1 && -z "${NO_COLOR:-}" ]]; then
  C_SAY=$'\033[36m'; C_WARN=$'\033[33m'; C_ERR=$'\033[31m'; C_OK=$'\033[32m'; C_DIM=$'\033[2m'; C_OFF=$'\033[0m'
else
  C_SAY=""; C_WARN=""; C_ERR=""; C_OK=""; C_DIM=""; C_OFF=""
fi
say()  { printf '%s==>%s %s\n' "$C_SAY" "$C_OFF" "$*"; }
warn() { printf '%s[!]%s %s\n' "$C_WARN" "$C_OFF" "$*" >&2; }
err()  { printf '%s[x]%s %s\n' "$C_ERR" "$C_OFF" "$*" >&2; }
ok()   { printf '%s[+]%s %s\n' "$C_OK" "$C_OFF" "$*"; }
dim()  { printf '%s    %s%s\n' "$C_DIM" "$*" "$C_OFF"; }

state_dir="${ZYNU_CLAUDE_STATE_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/zynu-claude}"
update_conf="$state_dir/update.conf"
repo_dir="$SRC_DIR"
branch="main"

# The background updater records the checkout and branch it tracks; prefer that
# so `update.sh` run from anywhere follows the same source.
if [[ -f "$update_conf" ]]; then
  _repo="$(sed -n 's/^ZYNU_CLAUDE_REPO_DIR=//p' "$update_conf" | head -1)"
  _branch="$(sed -n 's/^ZYNU_CLAUDE_REPO_BRANCH=//p' "$update_conf" | head -1)"
  # %q-quoted by the writer; strip the shell quoting if present.
  _repo="${_repo%\"}"; _repo="${_repo#\"}"
  _branch="${_branch%\"}"; _branch="${_branch#\"}"
  [[ -d "${_repo:-}" ]] && repo_dir="$_repo"
  [[ -n "${_branch:-}" ]] && branch="$_branch"
fi

say "Zynu-Claude updater"
dim "checkout: $repo_dir"
dim "branch:   $branch"
(( DRY_RUN )) && warn "DRY RUN; nothing will be changed"

if ! git -C "$repo_dir" rev-parse --git-dir >/dev/null 2>&1; then
  err "$repo_dir is not a git checkout; re-install from a clone to enable updates."
  exit 1
fi

# A dirty tree is never stashed or overwritten: it may be the operator's work.
if [[ -n "$(git -C "$repo_dir" status --porcelain 2>/dev/null)" ]]; then
  warn "the checkout has local changes; refusing to update it."
  dim "commit or stash them, then run update.sh again."
  exit 1
fi

if ! git -C "$repo_dir" fetch --quiet origin "$branch" 2>/dev/null; then
  err "could not fetch origin/$branch. Check your network, then retry."
  exit 1
fi

local_rev="$(git -C "$repo_dir" rev-parse HEAD 2>/dev/null)"
remote_rev="$(git -C "$repo_dir" rev-parse "origin/$branch" 2>/dev/null)"

if [[ "$local_rev" == "$remote_rev" ]]; then
  ok "already up to date ($(git -C "$repo_dir" rev-parse --short HEAD))."
  exit 0
fi

# Only a fast-forward is allowed. If HEAD is not an ancestor of origin/<branch>
# the branches have diverged, and merging them is not this tool's call.
if ! git -C "$repo_dir" merge-base --is-ancestor "$local_rev" "$remote_rev" 2>/dev/null; then
  warn "the branch has diverged from origin/$branch; leaving it alone."
  dim "reconcile it by hand, then re-run update.sh."
  exit 1
fi

count="$(git -C "$repo_dir" rev-list --count "$local_rev..$remote_rev" 2>/dev/null || echo '?')"
say "update available: $count new commit(s)"
git -C "$repo_dir" log --oneline "$local_rev..$remote_rev" 2>/dev/null | sed 's/^/      /'

if (( CHECK )); then
  ok "run ./update.sh to apply it."
  exit 0
fi

if (( DRY_RUN )); then
  dim "would: git merge --ff-only origin/$branch, then re-run install.sh"
  exit 0
fi

if ! git -C "$repo_dir" merge --ff-only "origin/$branch" >/dev/null 2>&1; then
  err "fast-forward failed; the checkout is unchanged."
  exit 1
fi
ok "updated to $(git -C "$repo_dir" rev-parse --short HEAD)"

if [[ -f "$repo_dir/install.sh" ]]; then
  say "re-installing from the updated checkout"
  if bash "$repo_dir/install.sh" </dev/null; then
    ok "update complete."
  else
    warn "install.sh finished with errors; re-run it to see the detail."
    exit 1
  fi
else
  warn "no install.sh in the checkout; files updated but not installed."
fi
