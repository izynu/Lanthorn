#!/usr/bin/env bash
# uninstall.sh — remove Lanthorn, and leave everything that is yours alone.
#
#   ./uninstall.sh            # remove the code, keep your keys and sessions
#   ./uninstall.sh --dry-run  # print exactly what would be removed
#   ./uninstall.sh --purge    # also remove $LANTHORN_HOME (keys, sessions, AGENTS.md)
#
# This reverses install.sh, and nothing more:
#
#   removes  $LANTHORN_INSTALL_DIR      the checkout and its venv
#            $LANTHORN_BIN_DIR/lanthorn  the launcher shim, if it is ours
#
#   keeps    $LANTHORN_HOME             provider profiles (mode 600), sessions/,
#                                       AGENTS.md, start-litellm.sh, current-source
#
# The split is deliberate. `~/.lanthorn` holds the operator's credentials and
# their reconnaissance sessions; deleting it because they asked to uninstall the
# *program* would destroy data they never asked to lose, and a credential can
# cost money or an account to replace. `--purge` exists for the case where they
# really do mean all of it — and it says what it is about to delete before it
# does.
#
# Nothing here needs the checkout to be present: the launcher shim is a small
# text file and the install dir is found from the same environment variables
# install.sh used, so a half-broken install can still be removed cleanly.
#
# Environment overrides (all optional, same names install.sh honours):
#   LANTHORN_INSTALL_DIR   where the checkout and venv live
#                          (default ${XDG_DATA_HOME:-~/.local/share}/lanthorn)
#   LANTHORN_BIN_DIR       where the `lanthorn` launcher was written
#                          (default ~/.local/bin)
#   LANTHORN_HOME          the state directory (default ~/.lanthorn)

set -euo pipefail

INSTALL_DIR="${LANTHORN_INSTALL_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/lanthorn}"
BIN_DIR="${LANTHORN_BIN_DIR:-$HOME/.local/bin}"
LANTHORN_HOME="${LANTHORN_HOME:-$HOME/.lanthorn}"

DRY_RUN=0
PURGE=0
ASSUME_YES=0

bold() { printf '\033[1m%s\033[0m\n' "$*"; }
step() { printf '\n\033[36m▸\033[0m \033[1m%s\033[0m\n' "$*"; }
ok()   { printf '  \033[32m✔\033[0m %s\n' "$*"; }
skip() { printf '  \033[36m•\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m⚠\033[0m %s\n' "$*" >&2; }
die()  { printf '\n\033[31m✖ %s\033[0m\n' "$*" >&2; exit 1; }
note() { printf '      \033[36m%s\033[0m\n' "$*" >&2; }

usage() {
  cat <<EOF
Usage: $0 [OPTIONS]

Remove the Lanthorn program. Your keys and sessions are kept unless --purge.

Options:
  --dry-run     Print what would be removed, change nothing
  --purge       Also delete \$LANTHORN_HOME (credentials, sessions, AGENTS.md)
  -y, --yes     Do not ask for confirmation before removing the state directory
  -h, --help    Show this help

What is removed:
  \$LANTHORN_INSTALL_DIR        the checkout and its virtualenv
  \$LANTHORN_BIN_DIR/lanthorn   the launcher, when it is the one install.sh wrote

What is kept:
  \$LANTHORN_HOME               provider profiles (mode 600), sessions/, AGENTS.md,
                               start-litellm.sh, current-source — everything the
                               install never owned

Environment overrides: LANTHORN_INSTALL_DIR, LANTHORN_BIN_DIR, LANTHORN_HOME
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=1 ;;
    --purge)   PURGE=1 ;;
    -y|--yes)  ASSUME_YES=1 ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown option: $1 (try --help)" ;;
  esac
  shift
done

# An uninstall is not reversible; a dry run is. Say what would happen first.
if [[ "$DRY_RUN" == "1" ]]; then
  bold "dry run — nothing will be removed"
fi

removed_any=0

# --- 1. the launcher ---------------------------------------------------------

step "Launcher"
if [[ -f "$BIN_DIR/lanthorn" ]]; then
  # Only remove a launcher this project wrote. A `lanthorn` that is somebody
  # else's program, or a shell alias file that merely mentions the name, is not
  # ours to delete — so the shim's own header is the test, not its filename.
  if head -n 5 "$BIN_DIR/lanthorn" 2>/dev/null | grep -q "installed launcher (written by install.sh)"; then
    if [[ "$DRY_RUN" == "1" ]]; then
      skip "would remove $BIN_DIR/lanthorn"
    else
      rm -f "$BIN_DIR/lanthorn"
      ok "removed $BIN_DIR/lanthorn"
    fi
    removed_any=1
  else
    warn "$BIN_DIR/lanthorn is not the launcher install.sh writes — left alone"
  fi

  # The second option's launcher, same header test: a file someone else wrote
  # under this name is not ours to delete.
  if head -n 5 "$BIN_DIR/zynu-claude" 2>/dev/null | grep -q "installed launcher (written by install.sh)"; then
    if [[ "$DRY_RUN" == "1" ]]; then
      skip "would remove $BIN_DIR/zynu-claude"
    else
      rm -f "$BIN_DIR/zynu-claude"
      ok "removed $BIN_DIR/zynu-claude"
    fi
    removed_any=1
  fi
else
  skip "no launcher at $BIN_DIR/lanthorn"
fi

# --- 2. the checkout and venv ------------------------------------------------

step "Install directory"
if [[ -d "$INSTALL_DIR" ]]; then
  # Refuse to delete something that is not a Lanthorn checkout. A mistyped
  # LANTHORN_INSTALL_DIR (`$HOME`, a project tree) must not become an rm -rf of
  # the operator's work — so the marker is the project's own file, checked
  # before anything is touched.
  if [[ -f "$INSTALL_DIR/pyproject.toml" ]] && grep -q '^name *= *"lanthorn"' "$INSTALL_DIR/pyproject.toml" 2>/dev/null; then
    if [[ "$DRY_RUN" == "1" ]]; then
      skip "would remove $INSTALL_DIR ($(du -sh "$INSTALL_DIR" 2>/dev/null | cut -f1))"
    else
      # A copy of the checkout may hold uncommitted work. Say so rather than
      # silently deleting it: the operator asked to remove the program, not to
      # lose an experiment they were in the middle of.
      #
      # Mode bits alone are not work. install.sh chmods the entry scripts so
      # `lanthorn` can run, and that shows up in `git status` as a modification
      # on every install — which would block every uninstall with a message
      # describing changes that would lose nobody anything. So the check asks
      # whether any *content* differs, not merely whether the tree is dirty.
      # `--numstat` still lists a mode-only change, as "0 0 <path>", so presence
      # is not the test — a non-zero insertion or deletion count is. That is
      # what distinguishes "install.sh chmodded four files" (nothing to lose)
      # from "someone edited code" (do not delete it).
      if [[ -d "$INSTALL_DIR/.git" ]] \
         && git -C "$INSTALL_DIR" diff --numstat 2>/dev/null \
            | awk '$1 + $2 > 0 { found = 1 } END { exit !found }'; then
        warn "$INSTALL_DIR has uncommitted changes:"
        git -C "$INSTALL_DIR" status --short 2>/dev/null | sed 's/^/      /' >&2
        die "refusing to delete work in progress — commit it, copy it out, or remove the directory yourself"
      fi
      rm -rf "$INSTALL_DIR"
      ok "removed $INSTALL_DIR"
    fi
    removed_any=1
  else
    warn "$INSTALL_DIR is not a Lanthorn checkout — left alone"
    note "set LANTHORN_INSTALL_DIR to the directory install.sh used"
  fi
else
  skip "no install directory at $INSTALL_DIR"
fi

# --- 3. the state directory (only with --purge) ------------------------------

step "Your data"
if [[ ! -d "$LANTHORN_HOME" ]]; then
  skip "no state directory at $LANTHORN_HOME"
elif [[ "$PURGE" != "1" ]]; then
  ok "kept $LANTHORN_HOME"
  note "provider profiles, sessions/ and AGENTS.md live here; they are not the"
  note "program. Re-installing picks them up again. Use --purge to delete it."
else
  # Say exactly what is about to go. A password prompt is the wrong kind of
  # guard for a directory that can contain several credentials; a listing of
  # the paths is the right one. Only names are printed — never file contents.
  warn "this deletes your keys and sessions as well as the program:"
  printf '      %s\n' "$LANTHORN_HOME" >&2
  find "$LANTHORN_HOME" -mindepth 1 -maxdepth 1 -printf '        %f\n' 2>/dev/null >&2 || true
  if [[ "$ASSUME_YES" != "1" ]]; then
    if [[ -t 0 ]]; then
      printf '      type "purge" to confirm: ' >&2
      read -r _reply
      [[ "$_reply" == "purge" ]] || die "not purged — your data is untouched"
    else
      die "--purge needs -y when standard input is not a terminal"
    fi
  fi
  if [[ "$DRY_RUN" == "1" ]]; then
    skip "would remove $LANTHORN_HOME"
  else
    rm -rf "$LANTHORN_HOME"
    ok "removed $LANTHORN_HOME"
  fi
  removed_any=1
fi

# --- done --------------------------------------------------------------------

printf '\n'
if [[ "$DRY_RUN" == "1" ]]; then
  bold "dry run complete — nothing was removed"
  exit 0
fi

if [[ "$removed_any" == "1" ]]; then
  bold "╭──────────────────────────────────────────────╮"
  bold "│  uninstalled.                                │"
  bold "╰──────────────────────────────────────────────╯"
else
  bold "nothing to remove — Lanthorn is not installed at these paths"
  note "set LANTHORN_INSTALL_DIR / LANTHORN_BIN_DIR if it was installed elsewhere"
fi
printf '\n'

# If the launcher directory is on PATH it is the shell's setting, not ours —
# say so rather than leaving the operator wondering why a new shell still looks
# in a directory for a program that is gone.
case ":$PATH:" in
  *":$BIN_DIR:"*) note "$BIN_DIR is still on your PATH; that is your shell's setting, not ours." ;;
esac

if [[ -d "$LANTHORN_HOME" ]]; then
  printf '    \033[36mkept:\033[0m %s\n' "$LANTHORN_HOME"
  printf '    to remove it too:  %s --purge\n' "$0"
fi
printf '\n'
