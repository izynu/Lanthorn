#!/usr/bin/env bash
# install.sh — one-line installer for Lanthorn.
#
#   curl -fsSL https://raw.githubusercontent.com/izynu/Lanthorn/main/install.sh | bash
#
# Clones Lanthorn into ~/.local/share/lanthorn, builds a virtualenv there and
# installs the dependencies into it, then drops a `lanthorn` launcher into
# ~/.local/bin. After this the operator never creates, activates or pip-installs
# anything by hand: `lanthorn` finds its own venv and runs from any directory.
#
# The venv is built here, on this machine, rather than shipped — a venv is not
# portable (its interpreter symlink, the console-script shebangs and pyvenv.cfg
# all bake in absolute paths and one exact base interpreter), so the only way
# to hand someone a working one is to build it where it will run. That is what
# this does, and it is the same thing pipx and uv do.
#
# Idempotent: re-run it any time to update an existing install. The launcher it
# writes refreshes the venv itself when requirements.txt changes, so this only
# needs to run once.
#
# Environment overrides (all optional):
#   LANTHORN_REPO          git URL to install from
#                          (default https://github.com/izynu/Lanthorn.git)
#   LANTHORN_INSTALL_DIR   where the checkout and venv live
#                          (default ${XDG_DATA_HOME:-~/.local/share}/lanthorn)
#   LANTHORN_BIN_DIR       where the `lanthorn` launcher is written
#                          (default ~/.local/bin)
#   LANTHORN_HOME          state directory (default ~/.lanthorn)
#
# The scope files are seeded into $HOME/.lanthorn specifically, whichever way
# LANTHORN_HOME is set: __main__._find resolves its fallback as
# Path.home()/".lanthorn" literally, so that is the one directory the guard
# reads when the working directory has no allow.yaml/out-of-scope.yaml.
#   LANTHORN_SKIP_DEPS=1   lay the files down but do not build the venv
#   LANTHORN_SKIP_SETUP=1  do not run setup.sh at the end
#   LANTHORN_SKIP_SKILLS=1 do not install the Claude Code skills
#   LANTHORN_COMPRESS=0    turn tool-output compression off for a session
#                          (the installed launcher turns it on by default)
#   LANTHORN_NO_PKG_INSTALL=1  never install system packages (git, python3-venv)
#   LANTHORN_ASSUME_YES=1  allow an interactive sudo prompt for those packages
#                          when passwordless sudo is unavailable
#
# This is meant to be run from a pipe (`curl … | bash`), where standard input
# is the script itself — so nothing here may read stdin. External commands get
# </dev/null. setup.sh does not prompt either: it writes the direct Logfare
# profile without inventing a credential, so a fresh install finishes
# unattended.

set -euo pipefail

# Windows has no shebang: CreateProcess cannot start a text file, so a script
# named on a command line -- install.sh, setup.sh, this launcher -- is run by
# whatever bash Windows associates with .sh. The MSYS one, when it is what
# spawned us, does not pass the environment through the way a native process
# does (HOME becomes /root, LANTHORN_ROOT and PYTHONPATH are lost), so a
# re-executed script would run against the wrong environment or fail outright.
# Re-exec under the Git Bash on PATH, once, and the script runs in the shell
# the operator actually invoked it from.
if [[ "${OSTYPE:-}" == msys* || "${OSTYPE:-}" == cygwin* ]]; then
  if [[ -z "${LANTHORN_REEXEC:-}" ]] && command -v cygpath >/dev/null 2>&1; then
    _self_bash="$(command -v bash || true)"
    _self_src="${BASH_SOURCE[0]:-}"
    if [[ -n "$_self_bash" && -n "$_self_src" && -f "$_self_src" ]]; then
      case "$_self_bash" in
        /usr/bin/*|/bin/*)
          export LANTHORN_REEXEC=1
          _self_win="$(cygpath -w "$_self_src")"
          exec "$_self_bash" "$_self_win" "$@"
          ;;
      esac
    fi
  fi
fi

REPO="${LANTHORN_REPO:-https://github.com/izynu/Lanthorn.git}"
INSTALL_DIR="${LANTHORN_INSTALL_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/lanthorn}"
BIN_DIR="${LANTHORN_BIN_DIR:-$HOME/.local/bin}"
LANTHORN_HOME="${LANTHORN_HOME:-$HOME/.lanthorn}"

# --- palette -----------------------------------------------------------------
# Pink and violet on a dim rule, in 256-colour form so it renders the same in
# every terminal that speaks it. Colours are switched off wholesale when the
# output cannot use them -- a pipe, a redirect, CI, `curl … | bash > log`, the
# test harness -- or when NO_COLOR is set (https://no-color.org). Everything
# below prints through these variables, so neither path needs a second check
# and the plain-text log stays byte-clean.
if [[ -t 1 ]] && [[ -z "${NO_COLOR:-}" ]]; then
  C_PINK=$'\033[38;5;212m'
  C_VIOLET=$'\033[38;5;141m'
  C_DIM=$'\033[38;5;244m'
  C_OK=$'\033[38;5;114m'
  C_WARN=$'\033[38;5;222m'
  C_FAIL=$'\033[38;5;203m'
  C_OFF=$'\033[0m'
else
  C_PINK="" C_VIOLET="" C_DIM="" C_OK="" C_WARN="" C_FAIL="" C_OFF=""
fi

bold() { printf '%s%s%s\n' "$C_PINK" "$*" "$C_OFF"; }
step() { printf '\n%s◆%s %s%s%s\n' "$C_PINK" "$C_OFF" "$C_VIOLET" "$*" "$C_OFF"; }
ok()   { printf '  %s✔%s %s\n' "$C_OK" "$C_OFF" "$*"; }
warn() { printf '  %s⚠%s %s\n' "$C_WARN" "$C_OFF" "$*" >&2; }
die()  { printf '\n%s✖ %s%s\n' "$C_FAIL" "$*" "$C_OFF" >&2; exit 1; }
note() { printf '      %s%s%s\n' "$C_DIM" "$*" "$C_OFF" >&2; }

# The little opening mark: a flower, the name, and a rule to sit it on.
banner() {
  printf '\n'
  printf '   %s✿%s  %sLANTHORN%s\n' "$C_PINK" "$C_OFF" "$C_VIOLET" "$C_OFF"
  printf '   %s──────────────────────────%s\n' "$C_DIM" "$C_OFF"
  printf '   %sthe harness, and Claude Code pointed at Numes%s\n\n' "$C_DIM" "$C_OFF"
}

usage() {
  sed -n '3,47p' "${BASH_SOURCE[0]:-$0}" | sed 's/^# \{0,1\}//'
  printf '\nOptions:\n'
  printf '  --no-venv    lay the files down but do not build the venv (LANTHORN_SKIP_DEPS=1)\n'
  printf '  --no-setup   do not run setup.sh at the end (LANTHORN_SKIP_SETUP=1)\n'
  printf '  --no-skills  do not install the Claude Code skills (LANTHORN_SKIP_SKILLS=1)\n'
  printf '  --dry-run    print every step that would run; change nothing\n'
  printf '  -h, --help   this text\n'
}

# --- flags -------------------------------------------------------------------
# The environment variables stay the documented interface (they survive
# `curl … | bash`); these flags are the same switches for a local checkout.
# --dry-run prints the plan and exits before anything is written, which is what
# makes it safe to run against the real $HOME.
DRY_RUN=0
while (($#)); do
  case "$1" in
    --dry-run)  DRY_RUN=1 ;;
    --no-venv)  LANTHORN_SKIP_DEPS=1 ;;
    --no-setup) LANTHORN_SKIP_SETUP=1 ;;
    --no-skills) LANTHORN_SKIP_SKILLS=1 ;;
    -h|--help)  usage; exit 0 ;;
    *)          printf 'unknown option: %s\n\n' "$1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

# Animate while a command runs, then report it exactly like ok() would have.
#
# The command's output is captured and replayed only if it fails, so a spinner
# never interleaves with pip or git mid-line — and on failure the real error
# lands right above the ✖ that explains it. When stdout is not a terminal (a
# pipe, a redirect, CI, the test harness) this falls back to plain execution
# and emits no control characters, so the log stays byte-clean.
spin() {
  local msg="$1"; shift
  local rc=0

  if [[ ! -t 1 ]]; then
    # Not a terminal: no spinner, but the command's own output still goes to
    # stderr. Swallowing it is how a failed install used to print nothing but
    # "could not install the dependencies" with no pip output to act on.
    "$@" >&2 || rc=$?
    if [[ $rc -eq 0 ]]; then ok "$msg"; fi
    return "$rc"
  fi

  if [[ -z "$SPIN_LOG" ]]; then
    SPIN_LOG="$(mktemp "${TMPDIR:-/tmp}/lanthorn-install.XXXXXX")"
  fi
  : > "$SPIN_LOG"
  "$@" >"$SPIN_LOG" 2>&1 &

  # A braille spinner, plus the elapsed seconds once a step drags — the
  # dependency install is a minute or two and wants a heartbeat.
  local -a frames=(⠋ ⠙ ⠹ ⠸ ⠼ ⠴ ⠦ ⠧ ⠇ ⠏)
  local pid=$! i=0 start=$SECONDS el
  while kill -0 "$pid" 2>/dev/null; do
    el=$((SECONDS - start))
    printf '\r\033[K  %s%s%s %s' "$C_PINK" "${frames[i++ % ${#frames[@]}]}" "$C_OFF" "$msg"
    if (( el > 0 )); then printf ' %s%ds%s' "$C_DIM" "$el" "$C_OFF"; fi
    sleep 0.08
  done
  wait "$pid" || rc=$?
  printf '\r\033[K'

  if [[ $rc -eq 0 ]]; then
    ok "$msg"
  elif [[ -s "$SPIN_LOG" ]]; then
    cat "$SPIN_LOG" >&2
  fi
  return "$rc"
}

# The spinner's scratch file, created on first use and removed on any exit.
SPIN_LOG=""
trap 'if [[ -n "$SPIN_LOG" ]]; then rm -f "$SPIN_LOG"; fi' EXIT

# The hash the launcher also uses to decide whether the venv is stale. Same
# algorithm in both places, so the stamp written here is honoured there.
hash_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | cut -d' ' -f1
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | cut -d' ' -f1
  else
    return 1
  fi
}

# Bring an existing checkout up to the upstream head, without throwing away
# work that belongs to the operator.
#
# Returns 0 when the checkout now matches upstream, 3 when local work means it
# was deliberately left alone, 2 when the upstream could not be reached.
#
# `git pull --ff-only` is the ordinary path. When it refuses, the cause is one
# of three, and only the first can be repaired without touching the operator's
# own work:
#
#   * the upstream history was rewritten — a filtered history, a re-created
#     repository. The checkout then shares no commit with upstream, so every
#     fast-forward aborts for ever. That is how an install ends up frozen at
#     the commit it was cloned at, missing every command shipped since
#     (`/effort`, `/obfuscate`, and whatever comes next), while the installer
#     still prints "installed." and exits 0 — the operator re-runs it, reads
#     success, and the command is simply not there. Nothing of the operator's
#     is at stake in a *clean* checkout, so it is reset onto the upstream head
#     and the abandoned head is kept in a ref in case anything in it mattered.
#   * the operator has local commits on top of a history upstream still shares.
#     Those are replayed onto the upstream head — and if that conflicts, the
#     branch is put back exactly as it was and the install is reported as not
#     updated.
#   * local edits, or a network that is down. Never discarded, never merged
#     behind the operator's back: the checkout is left alone and said so.
update_checkout() {
  local dir="$1" target
  local -a gitc=(git -C "$dir")

  if "${gitc[@]}" pull --ff-only --quiet </dev/null >/dev/null 2>&1; then
    return 0
  fi
  "${gitc[@]}" fetch --quiet origin </dev/null >/dev/null 2>&1 || return 2

  target="$("${gitc[@]}" rev-parse --verify --quiet 'refs/remotes/origin/HEAD^{commit}' 2>/dev/null || true)"
  [[ -n "$target" ]] || target="$("${gitc[@]}" rev-parse --verify --quiet 'refs/remotes/origin/main^{commit}' 2>/dev/null || true)"
  [[ -n "$target" ]] || target="$("${gitc[@]}" rev-parse --verify --quiet 'refs/remotes/origin/master^{commit}' 2>/dev/null || true)"
  [[ -n "$target" ]] || return 2

  # Already there: a failed pull with nothing to pull is not a failure.
  if [[ "$("${gitc[@]}" rev-parse --quiet --verify HEAD 2>/dev/null || true)" == "$target" ]]; then
    return 0
  fi

  # Tracked-file changes belong to the operator. Untracked files cannot be lost
  # by a reset, so they do not block one.
  if [[ -n "$("${gitc[@]}" status --porcelain --untracked-files=no 2>/dev/null || true)" ]]; then
    return 3
  fi

  # Related history: the checkout carries commits of its own on top of what
  # upstream still has. Replay them; on conflict, restore the branch untouched.
  if "${gitc[@]}" merge-base HEAD "$target" >/dev/null 2>&1; then
    if "${gitc[@]}" rebase --quiet "$target" </dev/null >/dev/null 2>&1; then
      return 0
    fi
    "${gitc[@]}" rebase --abort </dev/null >/dev/null 2>&1 || true
    return 3
  fi

  # Unrelated history: a rewritten upstream. Keep the head being abandoned, so
  # the reset is recoverable, then move onto upstream.
  "${gitc[@]}" update-ref \
    "refs/lanthorn/pre-update-$(date -u +%Y%m%dT%H%M%SZ)" HEAD 2>/dev/null || true
  "${gitc[@]}" reset --hard --quiet "$target" </dev/null >/dev/null 2>&1 || return 2
  return 0
}

banner

# --dry-run: say what would happen and stop. Nothing above this line has
# written anything (the flags only set variables), so this is the whole plan.
if [[ "$DRY_RUN" == "1" ]]; then
  step "Checking prerequisites"
  ok "git and python3 would be verified"
  step "Fetching Lanthorn"
  note "checkout: $INSTALL_DIR   (from $REPO)"
  if [[ "${LANTHORN_SKIP_DEPS:-0}" == "1" ]]; then
    step "Building the virtualenv"
    warn "LANTHORN_SKIP_DEPS=1 — the venv would be skipped"
  else
    step "Building the virtualenv"
    note "$INSTALL_DIR/.venv  +  pip install -r requirements.txt"
  fi
  step "Preparing the entry scripts"
  step "Installing the launcher"
  note "$BIN_DIR/lanthorn        (the harness)"
  note "$BIN_DIR/zynu-claude     (Claude Code, pointed at Numes)"
  note "LANTHORN_COMPRESS=1 is exported in the launcher — tool output is compressed"
  if [[ "${LANTHORN_SKIP_SKILLS:-0}" == "1" ]]; then
    step "Installing the Claude Code skills"

# The bundled set runs FIRST and needs no network. These are the skills this
# package ships in skills/bundled/, so a machine with no connectivity still
# ends up with a usable set — and every install of this version of Lanthorn
# gets the same ones. The GitHub clone below is the optional extra on top.
_bundled_skills="$INSTALL_DIR/packaging/skills-bundled.sh"
if [[ "${LANTHORN_SKIP_SKILLS:-0}" == "1" ]]; then
  :
elif [[ -f "$_bundled_skills" ]]; then
  chmod +x "$_bundled_skills" 2>/dev/null || true
  if bash "$_bundled_skills" </dev/null; then
    ok "bundled skills installed"
  else
    warn "the bundled skills did not install — re-run $_bundled_skills"
  fi
else
  warn "packaging/skills-bundled.sh is not in this checkout — no bundled skills"
fi
    warn "LANTHORN_SKIP_SKILLS=1 — the skills would be skipped"
  else
    step "Installing the Claude Code skills"
    # INSTALL_DIR is not resolved yet at this point (the checkout is chosen
    # below), so judge from the copy of install.sh that is running: a local
    # checkout carries packaging/ next to it, and a piped one does not.
    _self_dir_dry="$(cd -- "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd -P || true)"
    if [[ -f "$_self_dir_dry/packaging/skills-install.sh" \
          || -f "$INSTALL_DIR/packaging/skills-install.sh" ]]; then
      note "packaging/skills-install.sh  (into ~/.claude/skills)"
    else
      warn "packaging/skills-install.sh is not in this checkout — nothing to run"
    fi
  fi
  step "Preparing the scope guard"
  note "$HOME/.lanthorn/allow.yaml, out-of-scope.yaml"
  if [[ "${LANTHORN_SKIP_SETUP:-0}" == "1" ]]; then
    step "Configuring the Logfare route (direct)"
    warn "LANTHORN_SKIP_SETUP=1 — setup.sh would be skipped"
  else
    step "Configuring the Logfare route (direct)"
    note "$INSTALL_DIR/setup.sh"
  fi
  printf '\n%s✿ dry run — nothing was changed%s\n\n' "$C_DIM" "$C_OFF"
  exit 0
fi


# --- 0. preconditions --------------------------------------------------------

step "Checking prerequisites"

# The one system package Lanthorn needs beyond Python is git (to clone) and,
# on Linux, a python that provides `venv` — Debian and Ubuntu ship them as
# separate packages, so `python3` alone is not enough and the venv step fails
# with a message about ensurepip that reads like a Lanthorn bug.
#
# This installs them when it can, instead of telling the operator to go and do
# it. Installing needs root and an explicit opt-in: LANTHORN_ASSUME_YES=1. With
# no terminal and no opt-in it refuses rather than running sudo against a
# prompt nobody can answer. LANTHORN_NO_PKG_INSTALL=1 skips the whole thing.
can_install_pkgs() {
  [[ "${LANTHORN_NO_PKG_INSTALL:-0}" == "1" ]] && return 1
  if [[ "$(id -u)" == "0" ]]; then return 0; fi
  command -v sudo >/dev/null 2>&1 || return 1
  # Passwordless sudo is the no-surprises case: it works unattended.
  sudo -n true 2>/dev/null && return 0
  # Otherwise fall back to an interactive sudo, but only when there is a real
  # terminal to prompt on. Under `curl | bash` stdin is the script itself, so a
  # prompt would be read from the pipe and hang — never do that.
  [[ "${LANTHORN_ASSUME_YES:-0}" == "1" ]] && [[ -t 0 ]]
}

# The package manager, named the way the operator's distro spells it. Empty
# when none is recognised, which is the honest "I do not know how to install
# this here" answer rather than a wrong guess.
pkg_manager() {
  for pm in apt-get dnf yum pacman apk zypper brew; do
    command -v "$pm" >/dev/null 2>&1 && { printf '%s' "$pm"; return 0; }
  done
  printf ''
}

# Install the given package names with the detected manager. `sudo` is used
# only when not already root, so a root shell does not gain a pointless hop.
install_pkgs() {
  local pm; pm="$(pkg_manager)"
  [[ -n "$pm" ]] || return 1
  local -a cmd
  case "$pm" in
    apt-get) cmd=(apt-get install -y --no-install-recommends) ;;
    dnf|yum) cmd=("$pm" install -y) ;;
    pacman)  cmd=(pacman -S --noconfirm --needed) ;;
    apk)     cmd=(apk add --no-cache) ;;
    zypper)  cmd=(zypper --non-interactive install) ;;
    brew)    cmd=(brew install) ;;
  esac
  if [[ "$(id -u)" != "0" ]] && command -v sudo >/dev/null 2>&1; then
    cmd=(sudo "${cmd[@]}")
  fi
  "${cmd[@]}" "$@" </dev/null
}

# Package names differ per distro; this maps the one thing being asked for.
pkg_for_venv() {
  case "$(pkg_manager)" in
    apt-get) printf 'python3-venv' ;;
    dnf|yum) printf 'python3' ;;
    *)       printf 'python' ;;
  esac
}

ensure_git() {
  command -v git >/dev/null 2>&1 && return 0
  if can_install_pkgs; then
    note "git is not installed — installing it"
    if install_pkgs git >/dev/null 2>&1 && command -v git >/dev/null 2>&1; then
      ok "git installed"
      return 0
    fi
    warn "could not install git automatically"
  elif [[ "${LANTHORN_NO_PKG_INSTALL:-0}" != "1" ]]; then
    warn "git is missing, and installing it needs root"
    note "re-run as root or with: LANTHORN_ASSUME_YES=1 $0"
  fi
  if [[ "$(uname -s)" == "Darwin" ]]; then
    die "git is required — run: xcode-select --install"
  fi
  die "git is required — install it (apt install git / dnf install git), then re-run."
}
ensure_git

# python3 first, then python. On Windows (Git Bash) `python3` is often the
# Microsoft Store alias — a stub that fails rather than a missing file, so
# `command -v` finds it and the version probe below rejects it — while the
# real interpreter is plain `python`. Trying both is what makes a Windows
# install work instead of dying on the stub.
PY="$(command -v python3 || true)"
_py_ok() {
  [[ -n "$1" ]] && "$1" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null
}
if ! _py_ok "$PY"; then
  _alt="$(command -v python || true)"
  if _py_ok "$_alt"; then PY="$_alt"; fi
fi
[[ -n "$PY" ]] || die "python3 not found — install Python 3.11 or newer."
if ! "$PY" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
  _pyver="$("$PY" -c 'import sys;print("%d.%d"%sys.version_info[:2])' 2>/dev/null || echo unknown)"
  if [[ "$(uname -s)" == "Darwin" ]]; then
    die "Python 3.11+ is required; $PY is $_pyver. Install it with: brew install python@3.12"
  fi
  die "Python 3.11+ is required; $PY is $_pyver."
fi
ok "git and $("$PY" -c 'import sys;print("%d.%d.%d"%sys.version_info[:3])')"

# --- 1. get the source -------------------------------------------------------

step "Fetching Lanthorn"
STALE_NOTE=""

# Running this script from inside a checkout means "install THIS code". If we
# went on to clone, the operator would be installing whatever upstream happens
# to be at, silently discarding the tree they are standing in — which is how
# `./install.sh` from a working copy ends up deploying the old release.
#
# So a checkout of our own wins, when one is detectable, and it is used in
# place: no clone, no pull, no history rewritten. LANTHORN_FORCE_CLONE=1 opts
# back into the clone path for the case where someone keeps a scratch copy of
# install.sh outside a repo.
SELF_DIR="$(cd -- "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd -P || true)"
LOCAL_CHECKOUT=""
if [[ "${LANTHORN_FORCE_CLONE:-0}" != "1" && -n "$SELF_DIR" ]] \
   && [[ -f "$SELF_DIR/pyproject.toml" ]] \
   && grep -q '^name *= *"lanthorn"' "$SELF_DIR/pyproject.toml" 2>/dev/null; then
  LOCAL_CHECKOUT="$SELF_DIR"
fi

if [[ -n "$LOCAL_CHECKOUT" && "$LOCAL_CHECKOUT" != "$INSTALL_DIR" ]]; then
  # Point the install at the checkout in place rather than copying it: a copy
  # would silently drift from the tree the operator edits, and `pip install -e`
  # in a copy is a different codebase from the one under version control.
  INSTALL_DIR="$LOCAL_CHECKOUT"
  ok "using the checkout at $INSTALL_DIR (no clone)"
elif [[ -d "$INSTALL_DIR/.git" ]]; then
  # An existing install. `update_checkout` fast-forwards when it can and
  # recovers when the upstream history has been rewritten; it never discards
  # local work, and it never lets a checkout that did *not* update pass as one
  # that did — that silence is what leaves an install without `/effort` while
  # the operator is told the update worked.
  _was="$(git -C "$INSTALL_DIR" rev-parse --short HEAD 2>/dev/null || echo '?')"
  _rc=0
  spin "updated $INSTALL_DIR" update_checkout "$INSTALL_DIR" || _rc=$?
  _now="$(git -C "$INSTALL_DIR" rev-parse --short HEAD 2>/dev/null || echo '?')"
  case "$_rc" in
    0)
      [[ "$_now" == "$_was" ]] || note "$_was → $_now"
      # A reset onto rewritten history left the old head in a ref. Say where,
      # so "the update moved me off a commit I had" is answerable.
      _kept="$(git -C "$INSTALL_DIR" for-each-ref --sort=-creatordate \
                 --format='%(refname)' refs/lanthorn/ 2>/dev/null | head -n 1 || true)"
      if [[ -n "$_kept" && "$(git -C "$INSTALL_DIR" rev-parse "$_kept" 2>/dev/null || true)" \
            == "$(git -C "$INSTALL_DIR" rev-parse "$_was" 2>/dev/null || true)" ]]; then
        note "the upstream history was rewritten — old head kept at $_kept"
      fi
      ;;
    3)
      warn "local work in $INSTALL_DIR — left exactly as it was, still at $_now"
      note "stash or commit it, then re-run this installer, to pick up new commands"
      STALE_NOTE="this install was NOT updated — it still runs $_now"
      ;;
    *)
      warn "could not reach the upstream — using what is there ($_now)"
      STALE_NOTE="this install may be out of date — it runs $_now and the upstream was unreachable"
      ;;
  esac
elif [[ -e "$INSTALL_DIR" ]]; then
  die "$INSTALL_DIR exists but is not a git checkout — move it aside and re-run."
else
  mkdir -p "$(dirname "$INSTALL_DIR")"
  # A full clone, not --depth 1: the launcher's update check counts how far
  # behind the checkout is and fast-forwards it, and both want real history.
  # The repository is a couple of MB, so there is nothing to save by shallow.
  spin "cloned into $INSTALL_DIR" \
    git clone --quiet "$REPO" "$INSTALL_DIR" </dev/null \
    || die "could not clone $REPO"
fi

# --- 2. build the venv -------------------------------------------------------

# POSIX venvs put the interpreter in .venv/bin; a Windows venv (python -m venv
# under Git Bash) uses .venv/Scripts.
#
# This is a *function*, called again after `python -m venv` runs, and that is
# load-bearing: resolving it once, before the venv exists, always picks the
# Windows spelling on a POSIX box (the `-x` test cannot pass for a file that is
# not there yet) and then hands every later pip call a path that does not exist.
# That is exactly the "…/.venv/Scripts/python.exe: No such file or directory"
# failure — the venv was built fine, the variable was just captured too early.
resolve_venv_py() {
  if [[ -x "$INSTALL_DIR/.venv/bin/python" ]]; then
    VENV_PY="$INSTALL_DIR/.venv/bin/python"
  elif [[ -x "$INSTALL_DIR/.venv/Scripts/python.exe" ]]; then
    VENV_PY="$INSTALL_DIR/.venv/Scripts/python.exe"
  else
    VENV_PY=""
  fi
}
resolve_venv_py

if [[ "${LANTHORN_SKIP_DEPS:-0}" == "1" ]]; then
  warn "LANTHORN_SKIP_DEPS=1 — skipping the venv (the launcher will not run yet)"
else
  step "Building the virtualenv"
  if [[ -n "$VENV_PY" ]]; then
    ok "venv already present"
  else
    if ! spin "venv at $INSTALL_DIR/.venv" \
         "$PY" -m venv "$INSTALL_DIR/.venv" </dev/null; then
      # The commonest cause on Linux is `ensurepip` being a separate package
      # from the interpreter — Debian and Ubuntu split it out as
      # python3-venv, and the raw error talks about ensurepip, which reads
      # like a Lanthorn bug rather than a missing system package. Install it
      # and try once more before giving up.
      if can_install_pkgs; then
        _venv_pkg="$(pkg_for_venv)"
        warn "could not create the venv — installing $_venv_pkg"
        if install_pkgs "$_venv_pkg" >/dev/null 2>&1 \
           && spin "venv at $INSTALL_DIR/.venv (retry)" \
              "$PY" -m venv "$INSTALL_DIR/.venv" </dev/null; then
          ok "venv created after installing $_venv_pkg"
        else
          die "could not create the venv even after installing $_venv_pkg — see the error above."
        fi
      else
        die "could not create the venv — on Debian/Ubuntu install python3-venv and re-run."
      fi
    fi
    # Re-resolve: the venv exists now, and which directory holds the
    # interpreter is only knowable after this point. See resolve_venv_py.
    resolve_venv_py
    [[ -n "$VENV_PY" ]] \
      || die "the venv was created but no interpreter was found in it — check $INSTALL_DIR/.venv"
  fi

  step "Installing dependencies (a minute or two the first time)"
  # One spinner covers the whole step — the pip self-upgrade and then
  # requirements.txt — because together they are the wait worth animating.
  _install_deps() {
    "$VENV_PY" -m pip install --quiet --disable-pip-version-check --upgrade pip </dev/null || true
    # Run from the checkout: requirements.txt ends in `-e .`, and pip resolves
    # that against the current directory rather than the requirements file.
    # Under `curl | bash` the cwd is wherever the operator happened to be.
    ( cd "$INSTALL_DIR" && \
      "$VENV_PY" -m pip install --quiet --disable-pip-version-check \
        -r "$INSTALL_DIR/requirements.txt" </dev/null )
  }
  spin "dependencies installed" _install_deps \
    || die "could not install the dependencies — see the pip output above."
  # Stamp the requirements hash so the launcher's incremental refresh sees a
  # matching venv and does nothing on the first launch.
  if _h="$(hash_file "$INSTALL_DIR/requirements.txt")"; then
    printf '%s' "$_h" > "$INSTALL_DIR/.venv/.requirements.sha"
  fi
fi

# --- 2b. make the entry scripts executable -----------------------------------

# Git records a file's executable bit, but a checkout can still arrive without
# it: a clone from an older commit, an archive extraction, a filesystem that
# drops the mode, or Windows (where there is no such bit at all). Every one of
# those leaves `packaging/lanthorn` non-executable, and the failure surfaces
# much later as "…/packaging/lanthorn: Permission denied" when the operator
# types `lanthorn` — a message that points at the wrong thing entirely.
#
# Setting the bit here costs nothing and removes that whole class of report.
step "Preparing the entry scripts"
for _script in packaging/lanthorn packaging/zynu-claude/scripts/zynu-claude \
               packaging/zynu-claude/scripts/zynu-claude-numes-proxy \
               packaging/zynu-claude/install.sh \
               run.sh setup.sh uninstall.sh update.sh install.sh; do
  if [[ -f "$INSTALL_DIR/$_script" ]]; then
    chmod +x "$INSTALL_DIR/$_script" 2>/dev/null || true
  fi
done
ok "entry scripts are executable"

# --- 3. the launcher on PATH -------------------------------------------------

step "Installing the launcher"
mkdir -p "$BIN_DIR"
# A tiny shim, not the launcher itself: it pins LANTHORN_ROOT to the checkout
# so the real launcher (which lives in packaging/) finds the venv and the
# profile no matter where `lanthorn` is invoked from. Written fresh each run so
# a moved install re-points itself.
#
# Tool-output compression is switched on here rather than inside the launcher,
# because a new install should get it without anyone reading a changelog — and
# because a machine that already exports LANTHORN_COMPRESS keeps its own answer.
# The default is resolved at launch, not baked in at install time, so an
# operator who exports LANTHORN_COMPRESS=0 later is not fighting a frozen "1".
{
  printf '#!/usr/bin/env bash\n'
  printf '# lanthorn — installed launcher (written by install.sh).\n'
  printf '# Pins the checkout and hands every argument to the real launcher.\n'
  printf 'export LANTHORN_ROOT=%q\n' "$INSTALL_DIR"
  printf 'export LANTHORN_COMPRESS="${LANTHORN_COMPRESS:-1}"\n'
  printf 'exec %q "$@"\n' "$INSTALL_DIR/packaging/lanthorn"
} > "$BIN_DIR/lanthorn"
chmod 755 "$BIN_DIR/lanthorn"
ok "$BIN_DIR/lanthorn"

# The second option: Zynu-Claude, the same Claude Code pointed at Numes. It
# installs its own files into BIN_DIR and is inert unless run, so a machine
# that only wants the harness pays nothing but a few hundred KB on disk.
if [[ -x "$INSTALL_DIR/packaging/zynu-claude/scripts/zynu-claude" ]]; then
  {
    printf '#!/usr/bin/env bash\n'
    printf '# zynu-claude — installed launcher (written by install.sh).\n'
    printf '# Pins the checkout and hands every argument to the real wrapper.\n'
    printf 'export ZYNU_CLAUDE_ROOT=%q\n' "$INSTALL_DIR/packaging/zynu-claude"
    printf 'exec %q "$@"\n' "$INSTALL_DIR/packaging/zynu-claude/scripts/zynu-claude"
  } > "$BIN_DIR/zynu-claude"
  chmod 755 "$BIN_DIR/zynu-claude"
  ok "$BIN_DIR/zynu-claude"
fi

case ":$PATH:" in
  *":$BIN_DIR:"*) ok "$BIN_DIR is on PATH" ;;
  *)
    # macOS defaults to zsh, where ~/.bashrc is not read at all. Print the file
    # the operator's shell actually loads rather than a line that does nothing.
    _rc=".bashrc"
    case "${SHELL:-}" in *zsh) _rc=".zshrc" ;; esac
    warn "$BIN_DIR is not on your PATH — add it, then open a new shell:"
    note "echo 'export PATH=\"$BIN_DIR:\$PATH\"' >> ~/$_rc"
    ;;
esac

# --- 3b. the Claude Code skills ----------------------------------------------

step "Installing the Claude Code skills"

# The skills the operator already collects for Claude Code are half of what
# makes a session useful, and a fresh `curl … | bash` used to bring none of
# them: the harness installed, and every skill it had been taught was missing
# until someone remembered to clone them again. This runs the shared installer
# for that set so both programs get them from the same list.
#
# It is a separate script because packaging must stay liftable: the Zynu-Claude
# installer runs the same file (see packaging/zynu-claude/install.sh), and a
# second copy of the list is a second thing to drift.
#
# Nothing here may fail the install. The skills live on GitHub, so a machine
# behind a proxy or with no network is a normal case, and it must end with a
# working harness and a warning rather than an aborted install. stdin is
# /dev/null for the same reason every other external command gets it: under
# `curl … | bash` stdin is this script, and anything that reads it eats the
# rest of the install.
_skills_install="$INSTALL_DIR/packaging/skills-install.sh"
if [[ "${LANTHORN_SKIP_SKILLS:-0}" == "1" ]]; then
  warn "LANTHORN_SKIP_SKILLS=1 — not installing the skills"
elif [[ ! -f "$_skills_install" ]]; then
  warn "packaging/skills-install.sh is not in this checkout — skipping the skills"
  note "re-run this installer from a full checkout to install them"
else
  # An archive extraction or an old commit can drop the mode bit; the file is
  # ours and bash reads it either way, so restore the bit rather than fail.
  chmod +x "$_skills_install" 2>/dev/null || true
  # Run it plainly, not through spin(): that script's whole report is what it
  # cloned and what it left alone, and a spinner swallows success output. A
  # failed run is still only a warning — see above.
  if bash "$_skills_install" </dev/null; then
    ok "Claude Code skills are in place"
  else
    warn "the skills installer did not finish — re-run $_skills_install to retry"
  fi
fi

# --- 3c. the scope guard -----------------------------------------------------

step "Preparing the scope guard"

# scope.py reads two files, one job each: allow.yaml (its PRESENCE arms the
# session — gated tools then run unattended) and out-of-scope.yaml (the
# never-touch list, enforced on every command). Neither is required, and
# nothing used to create them, so a fresh install shows "not found — create it
# here to enable" under /scope until the operator hand-writes both. These
# starters are what makes the guard exist out of the box.
#
# Both go in $HOME/.lanthorn, deliberately — not the checkout, not the working
# directory. __main__._find searches the working directory first, then
# ~/.lanthorn, and an allow.yaml in the working directory would arm every
# session launched from there, silently, whoever opens that directory next.
# A file in the checkout would do the same and would also show up in the
# installer's own "+N uncommitted" banner and in `git status`. ~/.lanthorn is
# this user's own state directory, already one of the two documented search
# locations, and outside any checkout.
#
# The trade is stated plainly in the allow.yaml header: from ~/.lanthorn it
# arms sessions in every directory, so deleting that one file is the disarm.
# The starts are empty on purpose — presence arms, the list declares. Running
# the installer again changes nothing: an existing file is never touched.
_seed_scope() {
  local path="$1" kind="$2"
  [[ -e "$path" ]] && return 1
  mkdir -p "$(dirname "$path")" || return 1
  if [[ "$kind" == "allow" ]]; then
    # noclobber makes the create atomic: if anything appeared between the
    # test above and here, the redirect fails instead of truncating it.
    ( set -o noclobber; cat > "$path" <<'YAML'
# allow.yaml — the targets declared for the Lanthorn scope guard.
#
# Written by install.sh as an empty starter. Add the assets you are authorised
# to test; until then this list declares nothing.
#
# ITS PRESENCE ARMS THE SESSION. While this file exists, every Lanthorn session
# on this machine runs its gated tools (bash, write_file, edit_file) without
# asking, exactly as in /mode danger. The list itself is a declaration, not a
# fence: a host that is not listed here is NOT blocked by it.
#
# It lives in ~/.lanthorn, not in a project directory, so it applies wherever
# you launch from. It is read as the fallback after the working directory: a
# project's own allow.yaml takes precedence. To disarm, delete this file.
# install.sh never overwrites it, so keep your entries here.
#
# Format — a YAML list. A listed domain also covers its subdomains.
#
# domain:
#   - example.com
#   - app.example.com
# ip:
#   - 203.0.113.10
# cidr:
#   - 198.51.100.0/24

domain: []
ip: []
cidr: []
YAML
    ) 2>/dev/null || return 1
  else
    ( set -o noclobber; cat > "$path" <<'YAML'
# out-of-scope.yaml — hosts that must never be touched.
#
# Written by install.sh as an empty starter. Add the programme's exclusions
# (third-party services, shared infrastructure, anything off limits).
#
# This list is ENFORCED. A bash command that appears to reach one of these
# hosts is hard-blocked before it runs, and a fetch to one is refused. Deny
# always beats allow.yaml, whatever that file lists. Loading this file alone
# arms nothing — it only subtracts.
#
# It is a static text scan of the command line, not a sandbox: a target built
# at runtime ($(...), backticks, python3 -c) or reached through an unlisted
# redirect is not detected. A seatbelt, not a cage.
#
# Format — a YAML list. A listed domain also covers its subdomains.
#
# domain:
#   - out-of-scope.example.com
# ip:
#   - 192.0.2.66
# cidr:
#   - 203.0.113.128/25

domain: []
ip: []
cidr: []
YAML
    ) 2>/dev/null || return 1
  fi
  return 0
}

SCOPE_DIR="$HOME/.lanthorn"
# Only the deny list is seeded. It is the one file that cannot arm anything — it
# only subtracts — so installing it silently is safe. allow.yaml is the opposite:
# its presence is what makes bash/write/edit run without asking, so writing one
# on the operator's behalf would arm every session on this machine from a
# decision they never made. The file is created when they declare a target
# (`/scope` or by hand), and the installer only tells them where it goes.
for _scope_name in out-of-scope.yaml; do
  _scope_kind="deny"
  if _seed_scope "$SCOPE_DIR/$_scope_name" "$_scope_kind"; then
    ok "$SCOPE_DIR/$_scope_name (starter)"
  elif [[ -e "$SCOPE_DIR/$_scope_name" ]]; then
    ok "$SCOPE_DIR/$_scope_name (kept — already present)"
  else
    warn "could not write $SCOPE_DIR/$_scope_name — create it by hand if you want the guard"
  fi
done
if [[ -e "$SCOPE_DIR/allow.yaml" ]]; then
  note "allow.yaml is present — this machine's sessions run tools unattended."
  note "delete $SCOPE_DIR/allow.yaml to disarm (that is what it means)."
else
  note "no allow.yaml — sessions ask before running tools. Create one under"
  note "$SCOPE_DIR to declare targets and run unattended."
fi

# --- 4. the credential -------------------------------------------------------

if [[ "${LANTHORN_SKIP_SETUP:-0}" == "1" ]]; then
  warn "LANTHORN_SKIP_SETUP=1 — not configuring the route"
else
  # Run it even when a profile already exists: an install from before the
  # direct route has a profile pointing at the retired :4001 proxy, and setup.sh
  # is what migrates it. It no longer builds or starts a proxy, so this is a
  # quick, idempotent step.
  #
  # A setup.sh that fails must not fail the install: an upstream that is down or
  # a machine with no network still leaves a working checkout, and the launcher
  # retries on launch. Hence `|| warn` rather than a bare call under `set -e`.
  step "Configuring the Logfare route (direct)"
  "$INSTALL_DIR/setup.sh" </dev/null \
    || warn "setup did not finish — run $INSTALL_DIR/setup.sh to retry"
fi

# --- done --------------------------------------------------------------------

# An install that did not update is not a silent one. The banner is what the
# operator actually reads at the end of a `curl … | bash`, so the state of the
# code is printed here rather than left to be discovered as a missing command.
if [[ -n "${STALE_NOTE:-}" ]]; then
  printf '\n'
  warn "$STALE_NOTE"
  note "fix that, then re-run: $INSTALL_DIR/install.sh"
fi

_code_sha="$(git -C "$INSTALL_DIR" rev-parse --short HEAD 2>/dev/null || echo unknown)"
_code_branch="$(git -C "$INSTALL_DIR" rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
# A working tree with uncommitted edits is NOT running the commit named above.
# Reporting the bare SHA after installing local changes is the same class of
# untruth the "this install was NOT updated" note exists to prevent: the
# operator reads a commit id and believes that is what will run. Say "+N
# uncommitted" so the answer is the tree's, not the last commit's.
if [[ -d "$INSTALL_DIR/.git" ]]; then
  _dirty="$(git -C "$INSTALL_DIR" status --porcelain 2>/dev/null | wc -l | tr -d ' ')"
  [[ "${_dirty:-0}" != "0" ]] && _code_sha="${_code_sha}+${_dirty} uncommitted"
fi

# What actually landed in BIN_DIR, named in the box so the operator sees the
# two programs rather than a generic "installed.".
_installed=""
[[ -x "$BIN_DIR/lanthorn" ]] && _installed="${_installed}  ${C_OK}✔${C_OFF} lanthorn      ${C_DIM}· the harness${C_OFF}\n"
[[ -x "$BIN_DIR/zynu-claude" ]] && _installed="${_installed}  ${C_OK}✔${C_OFF} zynu-claude   ${C_DIM}· Claude Code, pointed at Numes${C_OFF}\n"

printf '\n'
printf '%s╭──────────────────────────────────────────────╮%s\n' "$C_DIM" "$C_OFF"
printf '%s│%s   %s✿%s %sinstalled%s                                %s│%s\n' \
       "$C_DIM" "$C_OFF" "$C_PINK" "$C_OFF" "$C_VIOLET" "$C_OFF" "$C_DIM" "$C_OFF"
printf '%s╰──────────────────────────────────────────────╯%s\n' "$C_DIM" "$C_OFF"
printf '\n'
printf '%b' "$_installed"
printf '\n'
printf '    code:  %s%s%s on %s\n' "$C_VIOLET" "$_code_sha" "$C_OFF" "$_code_branch"
printf '\n'
printf '    %slanthorn%s          # the harness\n' "$C_PINK" "$C_OFF"
printf '    %szynu-claude%s       # Claude Code, pointed at Numes\n' "$C_PINK" "$C_OFF"
printf '\n'
printf '    %slanthorn -C ~/proj%s       # run against another directory\n' "$C_DIM" "$C_OFF"
printf '    %slanthorn --mode auto-run%s  # full auto, follows AGENTS.md\n\n' "$C_DIM" "$C_OFF"
printf '  Re-run this installer to update:  %s/install.sh\n' "$INSTALL_DIR"
printf '  Or update just the code:          %s/update.sh\n' "$INSTALL_DIR"
printf '  It keeps its own venv, so nothing to activate and nothing to pip-install.\n\n'
