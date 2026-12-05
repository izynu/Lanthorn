#!/usr/bin/env bash
# install.sh — install the zynu-claude package for the invoking user.
#
#   ./install.sh                install into $HOME
#   ./install.sh --dry-run      print every action, change nothing
#   ./install.sh --uninstall    remove what this installer created
#   ./install.sh --force        overwrite files you have hand-edited (still backs up)
#   ./install.sh --no-rc        don't touch ~/.bashrc
#   ./install.sh --no-skills    don't install the Claude Code skills
#   ./install.sh --theme        also write the Zynu pink/purple palette into
#                               your terminal (Terminator, xfce4-terminal, kitty)
#   ./install.sh --help
#
# Everything is derived from $HOME, so this works for any user on any machine.

set -euo pipefail

# Where this script lives, and therefore where the files it installs live.
#
# A piped run (`curl … | bash`) has no path to itself: BASH_SOURCE is empty and
# $0 is the bare word "bash", so the naive `cd "$(dirname …)"` would run with
# `set -u` failing on an unbound array or, worse, fall back to the caller's
# working directory and try to install whatever happened to be in it. This
# installer is not a single file — it ships scripts/, config/ and windows/
# beside it — so it cannot be curled on its own, and it says so instead of
# proceeding against a directory that is not a checkout.
_SELF="${BASH_SOURCE[0]:-}"
if [[ -z "$_SELF" ]]; then
  printf '[x] this installer cannot run from a pipe; it needs the package around it.\n' >&2
  printf '    Clone the repository, then run packaging/zynu-claude/install.sh from it.\n' >&2
  exit 1
fi
SRC_DIR="$(cd -- "$(dirname -- "$_SELF")" && pwd -P)"
if [[ ! -f "$SRC_DIR/scripts/zynu-claude" ]]; then
  printf '[x] %s does not look like the zynu-claude package (no scripts/zynu-claude).\n' \
    "$SRC_DIR" >&2
  printf '    Run the install.sh that lives beside the package, not a copy of it.\n' >&2
  exit 1
fi

# --- what we install, and where ---------------------------------------------
# zynu-claude routes to its providers through the bundled per-session
# translation proxy plus its native-Anthropic shims. There is no external
# gateway, no credential profile and no model-name configuration to place: the
# wrapper owns every route it uses.
PREFIX="${PREFIX:-$HOME/.local}"
BIN_DIR="$PREFIX/bin"

STATE_DIR="$HOME/.local/share/zynu-claude"
STATE_FILE="$STATE_DIR/installed.tsv"
BACKUP_ROOT="$STATE_DIR/backups"
UPDATE_CONF="$STATE_DIR/update.conf"
STAMP="$(date +%Y%m%d-%H%M%S)"

ENVD_DIR="$HOME/.config/environment.d"
ENVD_CONF="$ENVD_DIR/zynu-claude.conf"
MARKER_BEGIN="# >>> zynu-claude >>>"
MARKER_END="# <<< zynu-claude <<<"

# --- flags -------------------------------------------------------------------
DRY_RUN=0 UNINSTALL=0 FORCE=0 TOUCH_RC=1 DO_THEME=0 DO_SKILLS=1

usage() { sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'; }

while (($#)); do
  case "$1" in
    --dry-run)   DRY_RUN=1 ;;
    --uninstall) UNINSTALL=1 ;;
    --force)     FORCE=1 ;;
    --no-rc)     TOUCH_RC=0 ;;
    --no-skills) DO_SKILLS=0 ;;
    --theme)     DO_THEME=1 ;;
    -h|--help)   usage; exit 0 ;;
    *) printf 'unknown option: %s\n\n' "$1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

# --- the Zynu palette --------------------------------------------------------
# Pink and purple on a deep plum base. A terminal has no theming API, so each
# emulator keeps its colours somewhere different; this writes the one that is
# actually installed and says plainly when it finds none rather than pretending
# to have applied something.
#
# The 16 slots are positional: black red green yellow blue magenta cyan white,
# then the bright set. Pink lives in magenta and bright-magenta because that is
# where Claude Code's `dark-ansi` theme takes its accent, and purple in blue.
ZYNU_PALETTE="#241b2f:#ff5c8a:#a2e8c8:#ffd0e8:#322a49:#ff8fd8:#a5d8ff:#f6e6f4:#3b2b4d:#ff89ad:#c4f5dc:#fff0f7:#c9a7ff:#ffb3e6:#c2e6ff:#ffffff"
ZYNU_BG="#241b2f"
ZYNU_FG="#f6e6f4"

apply_theme() {
  local did=0
  # Terminator: a real INI file, and the only one here that can be edited
  # safely with sed (plugins aside, its `[profiles]`/`[[default]]` blocks are
  # plain key/value).
  if [[ -f "$HOME/.config/terminator/config" ]]; then
    local cfg="$HOME/.config/terminator/config" backup
    backup="$cfg.zynu-backup"
    [[ -f "$backup" ]] || cp -- "$cfg" "$backup" 2>/dev/null || true
    # Only the FIRST `[[default]]` is the profile block; the file also has a
    # `[layouts]` section containing its own `[[default]]`, and a blanket sed
    # inserted the keys into the layout instead — where they do nothing and the
    # background stayed the old colour.
    python3 - "$cfg" "$ZYNU_PALETTE" "$ZYNU_BG" "$ZYNU_FG" <<'PYEOF'
import sys
path, palette, bg, fg = sys.argv[1:5]
want = {"palette": palette, "background_color": bg,
        "foreground_color": fg, "background_type": "solid"}
lines = open(path, encoding="utf-8", errors="surrogateescape").read().split(chr(10))
out, in_profile, seen, closed = [], False, set(), False
for line in lines:
    stripped = line.strip()
    if stripped == "[[default]]" and not closed:
        in_profile = True
        out.append(line)
        continue
    if in_profile and stripped.startswith("["):
        # End of the profile block: add whatever was not already there.
        for k, v in want.items():
            if k not in seen:
                out.append(f'    {k} = "{v}"')
        in_profile = False
        closed = True
    if in_profile:
        key = stripped.split("=")[0].strip()
        if key in want:
            out.append(f'    {key} = "{want[key]}"')
            seen.add(key)
            continue
    out.append(line)
if not closed:
    out.append('[[default]]')
    for k, v in want.items():
        out.append(f'    {k} = "{v}"')
open(path, "w", encoding="utf-8", errors="surrogateescape").write(chr(10).join(out))
PYEOF
    ok "Terminator palette set (backup: $backup)"
    did=1
  fi

  # XFCE Terminal: an .ini under ~/.config/xfce4/terminal.
  if [[ -d "$HOME/.config/xfce4/terminal" ]]; then
    local rc="$HOME/.config/xfce4/terminal/terminalrc"
    mkdir -p "$(dirname "$rc")" 2>/dev/null || true
    [[ -f "$rc" ]] || printf '[Configuration]\n' > "$rc"
    grep -q '^Palette=' "$rc" || printf 'Palette=%s\n' "$ZYNU_PALETTE" >> "$rc"
    sed -i "s|^Palette=.*|Palette=$ZYNU_PALETTE|" "$rc"
    ok "xfce4-terminal palette set ($rc)"
    did=1
  fi

  # Kitty: a config file under ~/.config/kitty.
  if [[ -d "$HOME/.config/kitty" ]]; then
    local kc="$HOME/.config/kitty/kitty.conf"
    [[ -f "$kc" ]] || : > "$kc"
    if ! grep -q '^# zynu theme' "$kc"; then
      {
        printf '\n# zynu theme\n'
        printf 'background %s\n' "$ZYNU_BG"
        printf 'foreground %s\n' "$ZYNU_FG"
        local i=0 c
        for c in ${ZYNU_PALETTE//:/ }; do
          printf 'color%d %s\n' "$i" "$c"
          i=$((i+1))
        done
      } >> "$kc"
      ok "kitty palette appended ($kc)"
      did=1
    fi
  fi

  if [[ "$did" == "0" ]]; then
    warn "no supported terminal config found"
    printf '      Zynu-Claude still runs with theme dark-ansi; it will use\n' >&2
    printf '      whatever 16 colours your terminal already has. To get the\n' >&2
    printf '      pink/purple set, apply this palette yourself:\n' >&2
    printf '      %s\n' "$ZYNU_PALETTE" >&2
  fi
}

# --- output ------------------------------------------------------------------
# Colour is for a terminal. These helpers print through colour variables so a
# piped run (`… | tee log`, CI, the test harness) is plain text, and NO_COLOR
# (https://no-color.org) switches it off everywhere. Both installers print the
# same way now, so a log captured from either one reads the same.
if [[ -t 1 ]] && [[ -z "${NO_COLOR:-}" ]]; then
  C_SAY=$'\033[36m'; C_WARN=$'\033[33m'; C_ERR=$'\033[31m'; C_OK=$'\033[32m'
  C_BRAND=$'\033[1;38;5;212m'; C_DIM=$'\033[2;37m'; C_STEP=$'\033[1;36m'
  C_OFF=$'\033[0m'
else
  C_SAY="" C_WARN="" C_ERR="" C_OK="" C_BRAND="" C_DIM="" C_STEP="" C_OFF=""
fi
say()  { printf '%s==>%s %s\n' "$C_SAY" "$C_OFF" "$*"; }
warn() { printf '%s[!]%s %s\n' "$C_WARN" "$C_OFF" "$*" >&2; }
err()  { printf '%s[x]%s %s\n' "$C_ERR" "$C_OFF" "$*" >&2; }
ok()   { printf '%s[+]%s %s\n' "$C_OK" "$C_OFF" "$*"; }
# A numbered step header: "1/5  Installing files".
step() { printf '\n%s%d/%d%s  %s%s%s\n' "$C_STEP" "$1" "${2:-6}" "$C_OFF" "$C_BRAND" "$3" "$C_OFF"; }
dim()  { printf '%s%s%s\n' "$C_DIM" "$*" "$C_OFF"; }
brand() { printf '\n%s  Zynu-Claude%s  %s%s%s\n' "$C_BRAND" "$C_OFF" "$C_DIM" "${1:-}" "$C_OFF"; }

# Every mutation goes through run(), so --dry-run is honest.
run() {
  if (( DRY_RUN )); then printf '    would: %s\n' "$*"
  else "$@"; fi
}

# --- state tracking ----------------------------------------------------------
# path<TAB>sha256<TAB>mode — lets --uninstall tell "we installed this" from
# "the user edited it since".

record_state() {
  local path="$1" mode="$2" hash
  hash="$(sha256sum -- "$path" 2>/dev/null | cut -d' ' -f1 || true)"
  (( DRY_RUN )) && return 0
  run mkdir -p -- "$STATE_DIR"
  run chmod 700 -- "$STATE_DIR"
  printf '%s\t%s\t%s\n' "$path" "$hash" "$mode" >>"$STATE_FILE"
  run chmod 600 -- "$STATE_FILE"
}

recorded_hash() {
  [[ -f "$STATE_FILE" ]] || return 1
  # The LAST matching line, not every match. record_state appends on each
  # install, so a re-installed file has several rows; printing them all would
  # make `want` a multi-line string that can never equal a single hash, and
  # every later install would report the file as user-modified.
  awk -F'\t' -v p="$1" '$1==p {h=$2; found=1} END{if (!found) exit 1; print h}' "$STATE_FILE"
}

file_is_ours() {
  local path="$1" want got
  want="$(recorded_hash "$path")" || return 1
  got="$(sha256sum -- "$path" 2>/dev/null | cut -d' ' -f1 || true)"
  [[ "$want" == "$got" ]]
}

# --- backups -----------------------------------------------------------------

backup_if_exists() {
  local target="$1" rel dest
  [[ -e "$target" || -L "$target" ]] || return 0
  rel="${target#"$HOME"/}"
  dest="$BACKUP_ROOT/$STAMP/${rel//\//__}"
  say "backing up $target -> $dest"
  run mkdir -p -- "$(dirname -- "$dest")"
  run chmod 700 -- "$BACKUP_ROOT" "$BACKUP_ROOT/$STAMP"
  run cp -a -- "$target" "$dest"
}

# --- file installation -------------------------------------------------------

install_file() {   # install_file <src> <dest> <mode>
  local src="$1" dest="$2" mode="$3"

  if [[ -e "$dest" ]] && cmp -s -- "$src" "$dest"; then
    say "unchanged: $dest"
    run chmod "$mode" -- "$dest"
    return 0
  fi

  if [[ -e "$dest" ]] && (( ! FORCE )) && ! file_is_ours "$dest"; then
    warn "you have modified this file; leaving it alone: $dest"
    warn "  re-run with --force to overwrite (a backup is still taken)"
    return 0
  fi

  backup_if_exists "$dest"
  say "installing $dest"
  run install -D -m "$mode" -- "$src" "$dest"
  record_state "$dest" "$mode"
}

# --- auto-update -------------------------------------------------------------

# Record where this checkout lives and which branch it tracks, so the wrapper's
# background updater can fast-forward it. The updater reads this file; keeping
# the values out of the installed scripts means one checkout can be moved or
# re-cloned without editing anything.
#
# Auto-update is only enabled when the source really is a git checkout on a
# named branch. An unpacked tarball has nothing to pull from, and enabling it
# there would just log a failure once an hour.
#
# The file is rewritten on every install — unlike the credential profile, this
# is bookkeeping, not user data.
write_update_conf() {
  local repo="" branch="" enabled=0

  if git -C "$SRC_DIR" rev-parse --git-dir >/dev/null 2>&1; then
    repo="$SRC_DIR"
    branch="$(git -C "$SRC_DIR" symbolic-ref --quiet --short HEAD 2>/dev/null || true)"
    [[ -n "$branch" ]] && enabled=1
  fi

  if (( enabled )); then
    say "auto-update: tracking origin/$branch in $repo"
  else
    say "auto-update: disabled (source is not a git checkout on a branch)"
  fi

  run mkdir -p -- "$STATE_DIR"
  run chmod 700 -- "$STATE_DIR"
  if (( DRY_RUN )); then
    printf '    would write %s (auto-update=%s, branch=%s)\n' \
      "$UPDATE_CONF" "$enabled" "${branch:-none}"
    return 0
  fi

  {
    printf '# Written by zynu-claude install.sh; read by zynu-claude-update.sh.\n'
    printf 'ZYNU_CLAUDE_AUTO_UPDATE=%s\n' "$enabled"
    printf 'ZYNU_CLAUDE_REPO_DIR=%q\n' "$repo"
    printf 'ZYNU_CLAUDE_REPO_BRANCH=%q\n' "$branch"
  } >"$UPDATE_CONF"
  chmod 600 -- "$UPDATE_CONF"
}

# --- the bundled Claude Code skills -----------------------------------------
#
# These skills ship inside the package and are installed by default, so a
# session has them with no network and no extra step. They are grouped by
# category under skills/ and land in Claude Code's own skills directory, one
# directory per skill — the layout Claude Code reads. A skill already present
# is left untouched, so re-running the installer never overwrites a copy the
# operator edited.
# --- the browser engines -----------------------------------------------------
#
# Two engines behind `zynu-browse`. Obscura is a self-contained binary (Rust,
# no Chromium) for fast reads; Bladebro drives a real Chromium for interactive
# work. Both are optional: the skills fall back to whichever is present, and
# `zynu-browse which` reports what is installed. Obscura is copied from the
# package when bundled, or from ZYNU_OBSCURA_BIN. Bladebro installs with npm
# when Node is present and the user agrees.
install_browsers() {
  local obscura_src="" installed=0

  if [[ -n "${ZYNU_OBSCURA_BIN:-}" && -x "${ZYNU_OBSCURA_BIN}" ]]; then
    obscura_src="$ZYNU_OBSCURA_BIN"
  elif [[ -x "$SRC_DIR/browsers/obscura" ]]; then
    obscura_src="$SRC_DIR/browsers/obscura"
  elif command -v obscura >/dev/null 2>&1; then
    say "obscura already on PATH: $(command -v obscura)"
    installed=1
  fi
  if [[ -z "$obscura_src" ]]; then
    # Not bundled: fetch the release binary if the host is reachable. A failed
    # download is not fatal, the reader falls back to Bladebro.
    # Asset names are per OS/arch tarballs, e.g.
    # obscura-x86_64-linux.tar.gz. Build the right one, then unpack it.
    local os arch asset
    case "$(uname -s)" in
      Linux*)  os=linux ;;
      Darwin*) os=macos ;;
      *)       os="" ;;
    esac
    case "$(uname -m)" in
      x86_64|amd64) arch=x86_64 ;;
      aarch64|arm64) arch=aarch64 ;;
      *) arch="" ;;
    esac
    if [[ -n "$os" && -n "$arch" ]]; then
      asset="obscura-${arch}-${os}.tar.gz"
      local url="https://github.com/h4ckf0r0day/obscura/releases/latest/download/${asset}"
      if command -v curl >/dev/null 2>&1 && command -v tar >/dev/null 2>&1 && (( ! DRY_RUN )); then
        say "downloading obscura ($asset)"
        mkdir -p -- "$STATE_DIR/obscura-dl"
        if curl -fsSL --max-time 180 "$url" -o "$STATE_DIR/obscura-dl/$asset" 2>/dev/null \
           && tar -xzf "$STATE_DIR/obscura-dl/$asset" -C "$STATE_DIR/obscura-dl" 2>/dev/null; then
          local bin
          bin="$(find "$STATE_DIR/obscura-dl" -type f -name obscura -perm -u+x 2>/dev/null | head -1)"
          if [[ -n "$bin" ]] && "$bin" --version >/dev/null 2>&1; then
            obscura_src="$bin"
          fi
        fi
      fi
    fi
  fi
  if [[ -n "$obscura_src" ]]; then
    say "installing obscura (headless engine)"
    run install -D -m 755 -- "$obscura_src" "$BIN_DIR/obscura"
    installed=1
  else
    dim "  obscura not bundled; set ZYNU_OBSCURA_BIN to its binary to add it"
  fi

  if command -v bladebro >/dev/null 2>&1; then
    say "bladebro already on PATH: $(command -v bladebro)"
  elif command -v npm >/dev/null 2>&1; then
    if (( ! DRY_RUN )) && ask_consent "Bladebro browser driver"          "npm install -g bladebro (drives a local Chromium)"; then
      say "installing bladebro"
      npm install -g bladebro >/dev/null 2>&1 \
        && ok "bladebro installed" \
        || warn "bladebro install failed; zynu-browse still reads with obscura"
    elif (( DRY_RUN )); then
      printf '    would: npm install -g bladebro\n'
    else
      dim "  skipping bladebro (say yes at the prompt to install it)"
    fi
  else
    dim "  npm not found; bladebro is optional (Obscura still reads pages)"
  fi

  (( installed )) || dim "  no browser engine installed; web-browsing will say which to add"
  return 0
}

install_skills() {
  local dest="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills"
  local src="$SRC_DIR/skills"
  local count=0 skipped=0 category skill_dir name

  if (( ! DO_SKILLS )); then
    warn "skipping the bundled skills (--no-skills)"
    return 0
  fi
  if [[ ! -d "$src" ]]; then
    warn "no skills/ directory beside this installer; skipping the skills"
    return 0
  fi

  say "installing the bundled Claude Code skills"
  run mkdir -p -- "$dest"
  run chmod 700 -- "$dest" 2>/dev/null || true

  # Walk skills/<category>/<skill>/SKILL.md and print one group per category.
  for category in $(find "$src" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | sort); do
    [[ -d "$src/$category" ]] || continue
    printf '    %s%s/%s\n' "$C_DIM" "$category" "$C_OFF"
    while IFS= read -r skill_dir; do
      [[ -n "$skill_dir" ]] || continue
      name="$(basename -- "$skill_dir")"
      if [[ -d "$dest/$name" ]]; then
        printf '      %s· %s (already present)%s\n' "$C_DIM" "$name" "$C_OFF"
        skipped=$((skipped + 1))
        continue
      fi
      if (( DRY_RUN )); then
        printf '      would install: %s\n' "$name"
      else
        cp -R -- "$skill_dir" "$dest/$name"
        printf '      %s+%s %s\n' "$C_OK" "$C_OFF" "$name"
      fi
      count=$((count + 1))
    done < <(find "$src/$category" -type f -name SKILL.md -printf '%h\n' 2>/dev/null | sort)
  done

  if (( DRY_RUN )); then
    printf '    would install %d skill(s) into %s\n' "$count" "$dest"
  elif (( count > 0 )); then
    ok "$count skill(s) installed -> $dest"
    (( skipped > 0 )) && dim "  $skipped already present, left untouched"
  elif (( skipped > 0 )); then
    dim "  all $skipped bundled skill(s) already present"
  fi
  return 0
}

# --- prerequisites: check, warn, ask -----------------------------------------

PREREQ_FAILED=0

# Distro detection, for install HINTS only — never for behaviour.
pkg_manager() {
  if [[ -n "${TERMUX_VERSION:-}" ]] || [[ "${PREFIX:-}" == *com.termux* ]]; then echo termux
  elif command -v pacman >/dev/null 2>&1; then echo pacman
  elif command -v apt-get >/dev/null 2>&1; then echo apt
  elif command -v dnf >/dev/null 2>&1; then echo dnf
  else echo unknown
  fi
}

# ask_yes <name> <display-command> — prompt only; 0 if the user agreed.
# It only asks: the caller runs the command, because the Claude Code installer
# is a shell pipeline and cannot be passed as arguments to a function.
ask_yes() {
  local name="$1" display="$2" reply=""

  # No controlling terminal (CI, piped install): never prompt, just report the
  # command. /dev/tty exists as a node even without one, so actually open it.
  # The group is required: redirections apply left-to-right, so a bare
  # `exec 3</dev/tty 2>/dev/null` would print the error before muting stderr.
  if ! { exec 3</dev/tty; } 2>/dev/null; then
    warn "$name not found. Install with:"
    warn "  $display"
    return 1
  fi

  printf '%s[!]%s %s not found. Install now?\n      %s\n      [y/N] ' "$C_WARN" "$C_OFF" "$name" "$display" >&2
  read -r reply <&3 || reply=""
  exec 3<&-
  case "$reply" in
    [yY]|[yY][eE][sS]) return 0 ;;
    *) warn "skipped $name."; return 1 ;;
  esac
}

# ask_consent <name> <what> — ask before an optional download; declines with no tty.
ask_consent() {
  local name="$1" what="$2" reply=""

  if ! { exec 3</dev/tty; } 2>/dev/null; then
    warn "no terminal to ask about $name; skipping."
    warn "  $what"
    return 1
  fi
  printf '%s[!]%s %s; %s\n      [y/N] ' "$C_WARN" "$C_OFF" "$name" "$what" >&2
  read -r reply <&3 || reply=""
  exec 3<&-
  case "$reply" in
    [yY]|[yY][eE][sS]) return 0 ;;
    *) return 1 ;;
  esac
}

check_prereqs() {
  local t
  for t in bash curl base64; do
    command -v "$t" >/dev/null 2>&1 || { err "required tool missing: $t"; PREREQ_FAILED=1; }
  done

  # python3 is load-bearing for the Numes route: Claude Code speaks Anthropic
  # Messages and Numes speaks OpenAI Chat Completions, so the per-session
  # translation proxy is Python.
  if ! command -v python3 >/dev/null 2>&1; then
    err "python3 is required for the Numes translation proxy, and it is not on PATH."
    case "$(pkg_manager)" in
      apt)    warn "    sudo apt install python3" ;;
      pacman) warn "    sudo pacman -S python" ;;
      dnf)    warn "    sudo dnf install python3" ;;
      *)      warn "    install Python 3.8+ from https://python.org" ;;
    esac
    PREREQ_FAILED=1
  elif ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)' 2>/dev/null; then
    err "python3 is too old for the Numes translation proxy (need 3.8+): $(python3 --version 2>&1)"
    PREREQ_FAILED=1
  else
    say "found python3: $(command -v python3)"
  fi

  if command -v claude >/dev/null 2>&1; then
    say "found claude: $(command -v claude)"
  else
    warn "claude not found on PATH."
    # Anthropic's own installer. Preferred over `npm install -g`: no Node
    # dependency, and it sets up the launcher and shell integration itself.
    #
    # Run WITHOUT sudo on purpose. The script installs under $HOME and exits
    # with an explicit error if it detects sudo, so a sudo here would be a
    # guaranteed failure rather than a more thorough install.
    #
    # It does not put anything on PATH itself — it delegates to `claude
    # install`, which appends to ~/.bashrc / ~/.zshrc. A non-interactive
    # shell may not read those, so re-check both PATH and the usual spot.
    if ask_yes "Claude Code" "curl -fsSL https://claude.ai/install.sh | bash"; then
      say "running: curl -fsSL https://claude.ai/install.sh | bash"
      if curl -fsSL https://claude.ai/install.sh | bash; then
        ok "Claude Code installed."
      else
        warn "Claude Code install failed; continuing."
        PREREQ_FAILED=1
      fi
      if ! command -v claude >/dev/null 2>&1 && [[ -x "$BIN_DIR/claude" ]]; then
        warn "claude landed in $BIN_DIR but is not on PATH in this shell yet."
      fi
    else
      PREREQ_FAILED=1
    fi
  fi
}

# --- PATH --------------------------------------------------------------------

ensure_path() {
  # This script is a subprocess: it cannot change the PATH of the shell that
  # launched it. So when BIN_DIR is missing, hand the user the one line that
  # fixes the CURRENT shell. ('hash -r' is not that line — it only clears the
  # command-lookup cache and never adds a directory to PATH.)
  case ":$PATH:" in
    *":$BIN_DIR:"*) say "$BIN_DIR is already on PATH" ;;
    *) warn "$BIN_DIR is not on PATH in this shell."
       warn "For THIS shell, run:"
       warn "    export PATH=\"$BIN_DIR:\$PATH\""
       warn "A new terminal will pick it up on its own." ;;
  esac

  # 1. systemd/uwsm user environment — the idiom already used by
  #    ~/.config/environment.d/local-bin.conf on Omarchy.
  if [[ -f "$ENVD_CONF" ]] && grep -qF "$BIN_DIR" "$ENVD_CONF"; then
    say "PATH already persisted in $ENVD_CONF"
  else
    say "persisting PATH for future sessions: $ENVD_CONF"
    run mkdir -p -- "$ENVD_DIR"
    if (( DRY_RUN )); then
      printf '    would append to %s: PATH=%s:$PATH\n' "$ENVD_CONF" "$BIN_DIR"
    else
      printf 'PATH=%s:$PATH\n' "$BIN_DIR" >>"$ENVD_CONF"
    fi
  fi

  # 2. ~/.bashrc marker block — secondary, covers non-uwsm shells.
  (( TOUCH_RC )) || { say "skipping shell rc (--no-rc)"; return 0; }
  local rc="$HOME/.bashrc"
  if [[ -f "$rc" ]] && grep -qF "$MARKER_BEGIN" "$rc"; then
    say "shell rc already configured"
    return 0
  fi
  backup_if_exists "$rc"
  say "adding $BIN_DIR to PATH in $rc"
  if (( DRY_RUN )); then
    printf '    would append to %s:\n' "$rc"
    printf '      %s\n      export PATH="%s:$PATH"\n      %s\n' \
      "$MARKER_BEGIN" "$BIN_DIR" "$MARKER_END"
  else
    {
      printf '\n%s\n' "$MARKER_BEGIN"
      printf '# Managed by zynu-claude install.sh. Re-run install.sh to update.\n'
      printf 'export PATH="%s:$PATH"\n' "$BIN_DIR"
      printf '%s\n' "$MARKER_END"
    } >>"$rc"
  fi
}

# --- advisory conflict checks (warn only — never mutate) ---------------------

check_conflicts() {
  local rc="$HOME/.bashrc"
  # Any ANTHROPIC_* export here is the user's own: this installer never writes
  # to the shell rc beyond its PATH marker.
  if [[ -f "$rc" ]] && grep -q 'ANTHROPIC_' "$rc"; then
    warn "$rc exports ANTHROPIC_*; plain 'claude' uses that provider."
    warn "'zynu-claude' overrides it. Affected lines:"
    # Redact the credential: this output is routinely pasted into a bug report.
    grep -n 'ANTHROPIC_' "$rc" \
      | sed 's/^\([0-9]*:\)export ANTHROPIC_AUTH_TOKEN=.*/\1export ANTHROPIC_AUTH_TOKEN=<redacted>/' \
      | sed 's/^/      /' >&2
  fi

  # Claude Code applies a settings.json "env" block AFTER inheriting the
  # process environment, so it would silently win over the wrapper.
  local s="$HOME/.claude/settings.json"
  if [[ -f "$s" ]] && command -v python3 >/dev/null 2>&1; then
    local keys
    keys="$(python3 -c '
import json, sys
try:
    d = json.load(open(sys.argv[1]))
except Exception:
    sys.exit(0)
print("\n".join(k for k in (d.get("env") or {}) if k.startswith("ANTHROPIC_")))
' "$s" 2>/dev/null || true)"
    if [[ -n "$keys" ]]; then
      warn "$s sets ANTHROPIC_* in its \"env\" block; that WINS over zynu-claude:"
      printf '      %s\n' $keys >&2
    fi
  fi
}

# --- uninstall ---------------------------------------------------------------

do_uninstall() {
  say "uninstalling zynu-claude"

  # 1. ~/.bashrc marker block
  local rc="$HOME/.bashrc"
  if [[ -f "$rc" ]] && grep -qF "$MARKER_BEGIN" "$rc"; then
    backup_if_exists "$rc"
    say "removing PATH block from $rc"
    if (( DRY_RUN )); then
      printf '    would remove the %s .. %s block\n' "$MARKER_BEGIN" "$MARKER_END"
    else
      sed -i "\|^${MARKER_BEGIN}$|,\|^${MARKER_END}$|d" "$rc"
    fi
  fi

  # 2. environment.d entry
  if [[ -f "$ENVD_CONF" ]]; then
    backup_if_exists "$ENVD_CONF"
    say "removing $ENVD_CONF"
    if (( DRY_RUN )); then
      printf '    would delete %s\n' "$ENVD_CONF"
    else
      rm -f -- "$ENVD_CONF"
    fi
  fi

  # 3. installed files — only if unmodified since install
  if [[ -f "$STATE_FILE" ]]; then
    local path mode
    while IFS=$'\t' read -r path _hash mode; do
      [[ -n "$path" ]] || continue
      if [[ ! -e "$path" ]]; then
        say "already gone: $path"; continue
      fi
      if file_is_ours "$path"; then
        say "removing $path"
        run rm -f -- "$path"
      else
        warn "modified since install; leaving: $path"
        warn "  backup from install time is under $BACKUP_ROOT"
      fi
    done <"$STATE_FILE"
  fi

  # 4. A virtualenv left behind by an older layout. The marker file is written
  #    only by that builder, so its presence is exactly "a previous version of
  #    this installer made it" (the older marker name is still honoured) — a venv someone provisioned for another tool has
  #    no marker and is left alone.
  local _old_venv="$STATE_DIR/venv"
  if [[ -f "$_old_venv/.zynu-proxy-venv" || -f "$_old_venv/.litellm-req" ]]; then
    say "removing the leftover proxy virtualenv: $_old_venv"
    run rm -rf -- "$_old_venv"
  elif [[ -d "$_old_venv" ]]; then
    say "keeping $_old_venv (not created by this installer)"
  fi

  # 5. Never touch user data. Provider keys cached by the wrapper under
  #    $STATE_DIR are the user's own and stay put.
  if [[ -d "$STATE_DIR" ]]; then
    say "keeping your cached provider keys in $STATE_DIR (delete them yourself if you want)"
  fi

  # 6. Auto-update bookkeeping. Removing it is the point: a later wrapper from
  #    a fresh install must not inherit a stale checkout path.
  if [[ -f "$UPDATE_CONF" ]]; then
    say "removing $UPDATE_CONF"
    run rm -f -- "$UPDATE_CONF"
  fi

  (( DRY_RUN )) && return 0
  [[ -f "$STATE_FILE" ]] && rm -f -- "$STATE_FILE"
  ok "uninstalled."
}

# --- main --------------------------------------------------------------------

if (( UNINSTALL )); then
  do_uninstall
  exit 0
fi

brand "installer"
dim "  source: $SRC_DIR"
dim "  target: $BIN_DIR"
(( DRY_RUN )) && warn "DRY RUN; nothing will be changed"

step 1 6 "Checking prerequisites"
check_prereqs

step 2 6 "Installing the command, proxy and shims"
install_file "$SRC_DIR/scripts/zynu-claude"       "$BIN_DIR/zynu-claude"       755
install_file "$SRC_DIR/scripts/zynu-claude-proxy" \
             "$BIN_DIR/zynu-claude-proxy" 755
install_file "$SRC_DIR/scripts/zynu-claude-update.sh" "$BIN_DIR/zynu-claude-update.sh" 755
install_file "$SRC_DIR/scripts/zynu-browse" "$BIN_DIR/zynu-browse" 755

# One pinned entry point per provider, so `zynu-groq`, `zynu-coarena` and the rest
# skip the provider menu. They are thin shims that exec zynu-claude with
# ZYNU_CLAUDE_PROVIDER set, so they never go stale on their own — but a provider
# added to the wrapper needs a shim added here too.
if [[ -d "$SRC_DIR/scripts/entrypoints" ]]; then
  shopt -s nullglob
  for _entry in "$SRC_DIR"/scripts/entrypoints/zynu-*; do
    install_file "$_entry" "$BIN_DIR/$(basename -- "$_entry")" 755
  done
  shopt -u nullglob
fi
write_update_conf

# The palette is opt-in: it rewrites the user's terminal colours, which is a
# change to their whole desktop, not just this tool.
(( DO_THEME )) && apply_theme

step 3 6 "Installing the bundled skills"
install_skills

step 4 6 "Installing the browser engines"
install_browsers

step 5 6 "Configuring your shell"
ensure_path
check_conflicts

step 6 6 "Finishing"

printf '\n'
if (( PREREQ_FAILED )); then
  warn "install incomplete; missing prerequisites (see above)."
fi
ok "done. Try:  zynu-claude --version"

printf '\n'
say "zynu-claude routes to any of: numes nvidia coarena tokenharbor openrouter"
say "                              kenari crowllm logfare groq"
say "  Run zynu-claude and pick a provider; it asks for that provider's key once"
say "  and saves it to $STATE_DIR/<provider>.key (mode 600)."
say "  Pin one provider with its shim instead: zynu-numes, zynu-groq, zynu-logfare,"
say "  … (see $BIN_DIR/zynu-*)."
say "  Each provider runs behind its own proxy process, on loopback, for the"
say "  session only; it needs python3. For an OpenAI provider it translates"
say "  Anthropic Messages; for a native provider it passes the request through."
say "  In both cases it absorbs rate limits, so the session sees a reply."

(( PREREQ_FAILED )) && exit 1
exit 0
