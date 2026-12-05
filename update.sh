#!/usr/bin/env bash
# update.sh — pull the latest Lanthorn from its git remote and apply it.
#
#   ./update.sh              # update, rebuild deps if needed, keep your data
#   ./update.sh --check      # report whether an update exists, change nothing
#   ./update.sh --dry-run    # show what would happen, change nothing
#
# This is the thin wrapper the operator runs day to day. It is deliberately
# separate from install.sh:
#
#   install.sh   first-time setup — clone, venv, launcher, route
#   update.sh    ongoing — fetch, apply, refresh deps, reinstall the launcher
#
# Both share one idea of what "apply" means: only a fast-forward, a rebase of
# your own commits, or a backed-up reset. It never force-pushes, never discards
# tracked work, and never touches $LANTHORN_HOME.
#
# What is never touched:
#   ~/.lanthorn          your keys (mode 600), sessions/, AGENTS.md
#   your working tree    uncommitted changes are left alone; the update stops
#                        and says so rather than stashing them behind your back
#
# Environment overrides:
#   LANTHORN_REPO           git remote to update from
#   LANTHORN_INSTALL_DIR    the checkout to update
#   LANTHORN_HOME           state dir (read-only here; never modified)
#   LANTHORN_SKIP_DEPS=1    skip the dependency refresh
#   LANTHORN_UPDATE_BRANCH  branch to track (default: origin/HEAD, then main,
#                           then master — whichever exists)

set -euo pipefail

REPO="${LANTHORN_REPO:-https://github.com/izynu/Lanthorn.git}"
INSTALL_DIR="${LANTHORN_INSTALL_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/lanthorn}"
BIN_DIR="${LANTHORN_BIN_DIR:-$HOME/.local/bin}"
LANTHORN_HOME="${LANTHORN_HOME:-$HOME/.lanthorn}"

CHECK_ONLY=0
DRY_RUN=0

bold() { printf '\033[1m%s\033[0m\n' "$*"; }
step() { printf '\n\033[36m▸\033[0m \033[1m%s\033[0m\n' "$*"; }
ok()   { printf '  \033[32m✔\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m⚠\033[0m %s\n' "$*" >&2; }
die()  { printf '\n\033[31m✖ %s\033[0m\n' "$*" >&2; exit 1; }
note() { printf '      \033[36m%s\033[0m\n' "$*" >&2; }

usage() {
  cat <<EOF
Usage: $0 [OPTIONS]

Update Lanthorn from its git remote. Your keys and sessions are never touched.

Options:
  --check       Report whether an update is available; change nothing
  --dry-run     Show what would be done; change nothing
  -h, --help    Show this help

What it does:
  1. fetch the remote
  2. fast-forward, or rebase your own commits on top of it
  3. rebuild the venv only if requirements.txt changed
  4. warn if the launcher points somewhere else

What it refuses to do:
  - discard uncommitted changes (it stops and names them)
  - force-push anything
  - touch \$LANTHORN_HOME (keys, sessions, AGENTS.md)

Environment: LANTHORN_REPO, LANTHORN_INSTALL_DIR, LANTHORN_BIN_DIR,
             LANTHORN_HOME, LANTHORN_SKIP_DEPS, LANTHORN_UPDATE_BRANCH
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --check)   CHECK_ONLY=1 ;;
    --dry-run) DRY_RUN=1 ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown option: $1 (try --help)" ;;
  esac
  shift
done

[[ "$DRY_RUN" == "1" ]] && bold "dry run — nothing will be changed"

# --- 0. is there a checkout to update? ---------------------------------------

step "Checking the install"
if [[ ! -d "$INSTALL_DIR/.git" ]]; then
  warn "no git checkout at $INSTALL_DIR"
  note "this is a source copy or a path that has moved — nothing to update"
  note "re-install, or point at the right tree:"
  note "  LANTHORN_INSTALL_DIR=/path/to/checkout $0"
  exit 2
fi
command -v git >/dev/null 2>&1 || die "git is required"
ok "$INSTALL_DIR"

gitc=(git -C "$INSTALL_DIR")

# --- 1. what does the remote have? ------------------------------------------

step "Checking the remote"
_remote_url="$("${gitc[@]}" remote get-url origin 2>/dev/null || true)"

# An `origin` that is a local path is not a remote at all — it is how this
# machine's install was first set up (install.sh points at the checkout it was
# run from). Updating from it would silently "succeed" against a directory that
# only exists on this box, and never see GitHub. Say so and use the real URL.
_use_github=0
case "$_remote_url" in
  file://*|/*)
    warn "origin is a local path, not a remote: $_remote_url"
    note "updating would read this machine's own directory, not GitHub"
    note "using $REPO instead for this run"
    _remote_url="$REPO"
    _use_github=1
    ;;
esac
_added_remote=0
if [[ -z "$_remote_url" ]]; then
  # Probe before writing the remote: adding one and then failing the fetch
  # would leave a broken origin behind for every later run.
  if ! git ls-remote --exit-code "$REPO" >/dev/null 2>&1; then
    warn "no 'origin' remote, and $REPO could not be reached — nothing was changed"
    note "check your network, or pass the right remote:"
    note "  LANTHORN_REPO=<url> $0"
    exit 3
  fi
  if [[ "$CHECK_ONLY" == "1" || "$DRY_RUN" == "1" ]]; then
    # Read-only: ask the remote for its head without recording anything.
    _probe="$(git ls-remote "$REPO" HEAD 2>/dev/null | awk '{print $1}' | head -n1 || true)"
    if [[ -z "$_probe" ]]; then
      warn "no 'origin' remote, and $REPO could not be reached"
      note "pass the right remote: LANTHORN_REPO=<url> $0"
      exit 3
    fi
    if [[ "$_probe" == "$("${gitc[@]}" rev-parse HEAD 2>/dev/null)" ]]; then
      ok "no 'origin' remote, but $REPO matches this checkout — up to date"
    else
      ok "no 'origin' remote; $REPO has different code — an update is available"
      note "run without --check to add the remote and apply it"
    fi
    exit 0
  fi
  warn "no 'origin' remote — adding $REPO"
  "${gitc[@]}" remote add origin "$REPO"
  _added_remote=1
  _remote_url="$REPO"
fi

# When origin is a local path, fetch the real remote into the same
# `origin/*` refs so the branch lookup below is unchanged.
if [[ "$_use_github" == "1" ]]; then
  _fetch_ok=0
  "${gitc[@]}" fetch --quiet "$_remote_url" \
    "+refs/heads/*:refs/remotes/origin/*" </dev/null >/dev/null 2>&1 && _fetch_ok=1
  if [[ "$_fetch_ok" == "0" ]]; then
    warn "could not reach $_remote_url — nothing was changed"
    note "check your network, or pass another remote:"
    note "  LANTHORN_REPO=<url> $0"
    exit 3
  fi
elif ! "${gitc[@]}" fetch --quiet origin </dev/null 2>/dev/null; then
  warn "could not reach the remote — nothing was changed"
  note "check your network, or the remote URL:"
  note "  $_remote_url"
  if [[ "$_added_remote" == "1" ]]; then
    "${gitc[@]}" remote remove origin 2>/dev/null || true
    note "removed the origin this run had added"
  fi
  exit 3
fi

# The branch to track: an explicit override, else origin/HEAD, else main, else
# master. `origin/HEAD` is not always set on a clone made with --bare or from a
# bundle, so the fallbacks matter.
_target=""
_branch=""
for _cand in \
  "${LANTHORN_UPDATE_BRANCH:+refs/remotes/origin/$LANTHORN_UPDATE_BRANCH}" \
  "refs/remotes/origin/HEAD" \
  "refs/remotes/origin/main" \
  "refs/remotes/origin/master"; do
  [[ -n "$_cand" ]] || continue
  _target="$("${gitc[@]}" rev-parse --verify --quiet "${_cand}^{commit}" 2>/dev/null || true)"
  if [[ -n "$_target" ]]; then _branch="${_cand##*/}"; break; fi
done
[[ -n "$_target" ]] || die "the remote has no main, master, or HEAD branch to follow"

_head="$("${gitc[@]}" rev-parse HEAD 2>/dev/null || true)"
ok "tracking origin/$_branch"

if [[ "$_head" == "$_target" ]]; then
  ok "already up to date ($("${gitc[@]}" rev-parse --short HEAD))"
  exit 0
fi

# How far apart are we? Two different situations, and they deserve different
# words: "behind" (a fast-forward, safe) and "diverged" (you have commits of
# your own that have to be replayed).
_ahead="$("${gitc[@]}" rev-list --count "$_target..HEAD" 2>/dev/null || echo 0)"
_behind="$("${gitc[@]}" rev-list --count "HEAD..$_target" 2>/dev/null || echo 0)"
_base="$("${gitc[@]}" merge-base HEAD "$_target" 2>/dev/null || true)"

printf '  %-12s %s\n' "local:"  "$("${gitc[@]}" rev-parse --short HEAD)"
printf '  %-12s %s\n' "remote:" "$("${gitc[@]}" rev-parse --short "$_target")"
printf '  %-12s %s ahead, %s behind\n' "divergence:" "$_ahead" "$_behind"

if [[ "$CHECK_ONLY" == "1" ]]; then
  if [[ "$_ahead" == "0" ]]; then
    ok "an update is available (fast-forward, $_behind commit(s))"
  else
    warn "an update is available — $_ahead local commit(s) will be replayed on top"
  fi
  note "run without --check to apply"
  exit 0
fi

if [[ "$DRY_RUN" == "1" ]]; then
  if [[ "$_ahead" == "0" ]]; then
    note "would fast-forward $_behind commit(s)"
  else
    note "would rebase $_ahead local commit(s) onto $_behind new one(s)"
  fi
  note "would then refresh the venv if requirements.txt changed"
  exit 0
fi

# --- 2. is the tree clean? ---------------------------------------------------

step "Checking for local changes"
# Tracked-file changes belong to the operator. This is the one guard that
# matters: a rebase or reset over uncommitted work loses it, and silently
# stashing it means they find their edits somewhere they did not put them.
if [[ -n "$("${gitc[@]}" status --porcelain --untracked-files=no 2>/dev/null || true)" ]]; then
  warn "uncommitted changes in $INSTALL_DIR:"
  "${gitc[@]}" status --short --untracked-files=no 2>/dev/null | sed 's/^/      /' >&2
  die "refusing to update over uncommitted work — commit it, or stash it yourself, then re-run"
fi
ok "no tracked changes to lose"

# --- 3. apply ---------------------------------------------------------------

step "Updating"
_was="$("${gitc[@]}" rev-parse --short HEAD)"

if "${gitc[@]}" merge --ff-only --quiet "$_target" </dev/null >/dev/null 2>&1; then
  ok "fast-forwarded"
elif [[ "$_ahead" != "0" ]] && "${gitc[@]}" merge-base HEAD "$_target" >/dev/null 2>&1; then
  # Your commits exist on top of what upstream had: replay them. A conflict
  # aborts the rebase outright, leaving the branch exactly as it was.
  if "${gitc[@]}" rebase --quiet "$_target" </dev/null >/dev/null 2>&1; then
    ok "rebased $_ahead local commit(s) onto the new upstream"
  else
    "${gitc[@]}" rebase --abort </dev/null >/dev/null 2>&1 || true
    die "the rebase conflicted and was rolled back — your branch is exactly as it was"
  fi
elif [[ -z "$_base" ]]; then
  # Unrelated history: upstream was rewritten. Save the head being abandoned so
  # the move is recoverable, then land on upstream.
  _ref="refs/lanthorn/pre-update-$(date -u +%Y%m%dT%H%M%SZ)"
  "${gitc[@]}" update-ref "$_ref" HEAD 2>/dev/null || true
  "${gitc[@]}" reset --hard --quiet "$_target" </dev/null >/dev/null 2>&1 \
    || die "could not move onto the new upstream"
  warn "upstream history was rewritten — your old head is kept at $_ref"
  ok "moved to the new upstream"
else
  die "could not update — run: git -C $INSTALL_DIR status"
fi

_now="$("${gitc[@]}" rev-parse --short HEAD)"
[[ "$_was" == "$_now" ]] || ok "$_was → $_now"

# --- 4. dependencies --------------------------------------------------------

step "Refreshing dependencies"
_changed="$("${gitc[@]}" diff --name-only "$_was" "$_now" 2>/dev/null || true)"
if [[ "${LANTHORN_SKIP_DEPS:-0}" == "1" ]]; then
  warn "LANTHORN_SKIP_DEPS=1 — skipped"
elif [[ "$_changed" == *requirements.txt* || "$_changed" == *pyproject.toml* ]]; then
  _venv_py="$INSTALL_DIR/.venv/bin/python"
  [[ -x "$_venv_py" ]] || _venv_py="$INSTALL_DIR/.venv/Scripts/python.exe"
  if [[ ! -x "$_venv_py" ]]; then
    warn "no venv at $INSTALL_DIR/.venv — run install.sh to rebuild it"
  else
    # requirements.txt ends in `-e .`, so pip resolves it against the cwd.
    if ( cd "$INSTALL_DIR" && "$_venv_py" -m pip install --quiet \
           --disable-pip-version-check -r requirements.txt </dev/null ); then
      ok "dependencies updated"
    else
      die "dependency install failed — the code is updated but the venv is stale"
    fi
  fi
else
  ok "requirements.txt unchanged — venv left alone"
fi

# --- 5. launcher ------------------------------------------------------------

step "Checking the launcher"
_launcher="$BIN_DIR/lanthorn"
if [[ ! -f "$_launcher" ]]; then
  warn "no launcher at $_launcher — run $INSTALL_DIR/install.sh to create one"
elif ! grep -q "export LANTHORN_ROOT=$INSTALL_DIR" "$_launcher" 2>/dev/null; then
  warn "the launcher points somewhere else — run $INSTALL_DIR/install.sh to repoint it"
else
  ok "$_launcher → $INSTALL_DIR"
fi

# --- done -------------------------------------------------------------------

printf '\n'
bold "╭──────────────────────────────────────────────╮"
bold "│  updated.                                    │"
bold "╰──────────────────────────────────────────────╯"
printf '\n'
printf '    code:  \033[36m%s\033[0m\n' "$_now"
printf '    your data (%s) was not touched\n' "$LANTHORN_HOME"
printf '\n'
printf '    \033[36mlanthorn\033[0m   # launch\n\n'
