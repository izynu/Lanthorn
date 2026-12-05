#!/usr/bin/env bash
# run-tests.sh — end-to-end tests for the zynu-claude package.
#
# Everything runs against a throwaway sandbox $HOME, so the real ~ is never
# touched. Usage:  ./tests/run-tests.sh

set -uo pipefail

REPO="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
STUB="$REPO/tests/stub/claude"

PASS=0 FAIL=0 SKIP=0

c_g=$'\033[32m'; c_r=$'\033[31m'; c_y=$'\033[33m'; c_b=$'\033[36m'; c_0=$'\033[0m'

pass() { PASS=$((PASS + 1)); printf '  %sPASS%s %s\n' "$c_g" "$c_0" "$1"; }
fail() { FAIL=$((FAIL + 1)); printf '  %sFAIL%s %s\n' "$c_r" "$c_0" "$1"
         [[ -n "${2:-}" ]] && printf '       %s\n' "$2"; }
skip() { SKIP=$((SKIP + 1)); printf '  %sSKIP%s %s\n' "$c_y" "$c_0" "$1"; }
section() { printf '\n%s== %s%s\n' "$c_b" "$1" "$c_0"; }

# assert_eq <label> <expected> <actual>
assert_eq() {
  if [[ "$2" == "$3" ]]; then pass "$1"
  else fail "$1" "expected: $(printf '%q' "$2")  actual: $(printf '%q' "$3")"; fi
}

# assert_contains <label> <needle> <haystack>
assert_contains() {
  if [[ "$3" == *"$2"* ]]; then pass "$1"
  else fail "$1" "expected to contain: $(printf '%q' "$2")"$'\n'"got: $3"; fi
}

# assert_lacks <label> <needle> <haystack>
assert_lacks() {
  if [[ "$3" != *"$2"* ]]; then pass "$1"
  else fail "$1" "did not expect to find: $(printf '%q' "$2")"; fi
}

# ---------------------------------------------------------------- static ----

section "static checks"

for f in "$REPO/install.sh" "$REPO/scripts/zynu-claude" "$STUB"; do
  if bash -n "$f" 2>/dev/null; then pass "syntax: ${f#"$REPO"/}"
  else fail "syntax: ${f#"$REPO"/}" "$(bash -n "$f" 2>&1)"; fi
done

PROXY="$REPO/scripts/zynu-claude-proxy"
if [[ -x "$PROXY" ]]; then pass "scripts/zynu-claude-proxy is executable"
else fail "scripts/zynu-claude-proxy is executable" "the wrapper skips a non-executable proxy"; fi
if python3 -c 'import sys; compile(open(sys.argv[1], encoding="utf-8").read(), sys.argv[1], "exec")' "$PROXY" 2>/dev/null; then
  pass "syntax: scripts/zynu-claude-proxy"
else
  fail "syntax: scripts/zynu-claude-proxy" "python3 could not compile it"
fi

if command -v shellcheck >/dev/null 2>&1; then
  for f in "$REPO/install.sh" "$REPO/scripts/zynu-claude"; do
    if shellcheck -S warning "$f" >/dev/null 2>&1; then pass "shellcheck: ${f#"$REPO"/}"
    else fail "shellcheck: ${f#"$REPO"/}" "$(shellcheck -S warning "$f" 2>&1 | head -5)"; fi
  done
else
  skip "shellcheck not installed"
fi

# The LiteLLM/Token Juice route is gone from the package. Assert the whole
# tree carries no reference, so a stale copy cannot creep back in with a future
# edit: the files, the config directory and the desktop integration are all
# deleted, and nothing mentions them.
for gone in scripts/start-litellm.sh config claude-desktop-integration; do
  [[ -e "$REPO/$gone" ]] && fail "deleted: $gone" "still present in the tree" \
    || pass "deleted: $gone"
done
# (.litellm-req is exempt: --uninstall keys on that marker to clean up a
# virtualenv an older version left behind.)
hits="$(grep -rliE 'tokenjuice|token juice|api\.tokenjuice|litellm|tj_' "$REPO" \
          --exclude-dir=.git --exclude-dir=tests 2>/dev/null \
        | while IFS= read -r f; do
            grep -q 'litellm-req' "$f" || printf '%s\n' "$f"
          done)"
if [[ -n "$hits" ]]; then
  fail "no LiteLLM/Token Juice reference remains" "$hits"
else
  pass "no LiteLLM/Token Juice reference remains"
fi

# Nothing may tell the user to mutate the system Python.
if hits="$(grep -rn 'break-system-packages' "$REPO/install.sh" "$REPO/scripts" 2>/dev/null)"; then
  fail "no --break-system-packages advice remains" "$hits"
else pass "no --break-system-packages advice remains"; fi

# No credential ships in the tree at all. It used to: a Token Juice key was
# committed on the reasoning that it was public by design. A key in a public
# repository is a leaked key, whatever the intent, so the file is gone and this
# asserts it stays gone.
if [[ ! -e "$REPO/config/token" ]]; then
  pass "no credential ships in config/token"
else fail "no credential ships in config/token" "config/token exists and must be removed"; fi

# Nothing may READ it back: not the installer, not the wrapper, not the Windows
# port. That is the whole point of the change. (Prose about it is fine; a load
# is not, so match the two read idioms rather than the string.)
if grep -qF '<"$SRC_DIR/config/token"' "$REPO/install.sh" ||
   grep -qF "config\\token" "$REPO/windows/win-install.ps1"; then
  fail "no installer loads the shipped key" "a config/token read survived"
else
  pass "no installer loads the shipped key"
fi
if grep -qF 'config/token' "$REPO/scripts/zynu-claude" ||
   grep -qF 'config\token' "$REPO/windows/zynu-claude.ps1"; then
  fail "the wrapper never mentions the shipped key" "the wrapper would read it again"
else
  pass "the wrapper never mentions the shipped key"
fi

if hits="$(grep -rnE '(tj|lfu|thk)_[A-Za-z0-9_-]{16,}' "$REPO" \
             --exclude-dir=.git --exclude-dir=tests 2>/dev/null \
             | grep -v "^$REPO/config/token:")"; then
  fail "no other live API key is committed" "$hits"
else pass "no other live API key is committed"; fi

# The wrapper routes to Numes, and the base URL includes /api/v1 because Numes
# serves /key and /models beside the chat route.
if grep -qF 'https://api.numes.ai/api/v1' "$REPO/scripts/zynu-claude" &&
   grep -qF 'https://numes.ai/dashboard/keys' "$REPO/scripts/zynu-claude" &&
   grep -qF 'deepseek/deepseek-v4.1-flash' "$REPO/scripts/zynu-claude"; then
  pass "the wrapper targets Numes and defaults to a free deepseek model"
else
  fail "the wrapper targets Numes and defaults to a free deepseek model" \
       "expected https://api.numes.ai/api/v1, the key page and the default model"
fi

# Numes is OpenAI-compatible, not Anthropic-native: the translation proxy is
# mandatory, and the wrapper must ship it and point Claude Code at it.
if grep -qF 'zynu-claude-proxy' "$REPO/scripts/zynu-claude" &&
   grep -qF 'ZYNU_CLAUDE_PROXY_URL' "$REPO/scripts/zynu-claude" &&
   grep -qF 'ANTHROPIC_BASE_URL="$PROXY_BASE"' "$REPO/scripts/zynu-claude"; then
  pass "the wrapper starts and points Claude Code at the translation proxy"
else
  fail "the wrapper starts and points Claude Code at the translation proxy" \
       "Numes has no Anthropic Messages route; a direct base URL cannot work"
fi

# The credential probe must be /key, not /models: /key is the route that
# actually 401s and it also carries the budget. /models alone would accept a
# syntactically plausible key and only fail on the first turn.
if grep -qF 'api_get /key' "$REPO/scripts/zynu-claude"; then
  pass "the wrapper probes /key for the credential"
else
  fail "the wrapper probes /key for the credential" \
       "a /models probe would not report the key's budget or disabled state"
fi

# Claude Code is tool-driven, so a catalogue entry without tools cannot drive
# it. The wrapper asks Numes for tool-capable text models only.
if grep -qF 'supported_parameters=tools' "$REPO/scripts/zynu-claude"; then
  pass "the wrapper filters to tool-capable models"
else
  fail "the wrapper filters to tool-capable models" \
       "Claude Code cannot run on a model that does not call tools"
fi

# A Numes key is cached under its own name; reusing another provider's filename
# would silently send the old key to the wrong host. Every provider gets its own
# <provider>.key, so the Numes name must still appear and the file must be built
# from the provider, not a fixed slot.
if grep -qF 'numes.key' "$REPO/scripts/zynu-claude" ||
   grep -qF "'%s/%s.key'" "$REPO/scripts/zynu-claude"; then
  pass "the wrapper caches a key per provider"
else
  fail "the wrapper caches a key per provider" \
       "a single shared key file would let one provider's key reach another"
fi

# Coarena is a supported provider, not a leftover: it serves Anthropic Messages
# natively. What must not happen is a Coarena URL being used for a provider that
# does not own it, which the per-provider base-URL table prevents.
if grep -qF 'coarena)' "$REPO/scripts/zynu-claude" &&
   grep -qF 'provider_kind' "$REPO/scripts/zynu-claude"; then
  pass "Coarena is routed as a native Anthropic provider"
else
  fail "Coarena is routed as a native Anthropic provider" \
       "expected a coarena case and the provider_kind table"
fi

# Groq serves the OpenAI API under /openai/v1 and needs the translation proxy,
# so it must be in the openai branch of provider_kind (by omission from the
# anthropic list) and carry a real base URL and model default.
if grep -qF 'https://api.groq.com/openai/v1' "$REPO/scripts/zynu-claude" &&
   grep -qF 'GROQ_API_KEY' "$REPO/scripts/zynu-claude" &&
   grep -qF 'groq)' "$REPO/scripts/zynu-claude"; then
  pass "Groq is a routed OpenAI-compatible provider"
else
  fail "Groq is a routed OpenAI-compatible provider" \
       "expected base URL, key variable and a provider case"
fi

# A saved free-only preference must not make a paid-only provider unreachable.
if grep -qF 'confirm_paid_catalog' "$REPO/scripts/zynu-claude"; then
  pass "free-only asks instead of refusing when nothing is free"
else
  fail "free-only asks instead of refusing when nothing is free" \
       "a remembered free-only flag would empty a paid catalog with no way out"
fi

# /model gets the whole catalog through a modelPicker settings file, because
# Claude Code's own gateway discovery keeps only ids containing claude/anthropic.
if grep -qF 'modelPicker' "$REPO/scripts/zynu-claude" &&
   grep -qF 'replaceBuiltInOptions' "$REPO/scripts/zynu-claude" &&
   grep -qF -- '--settings' "$REPO/scripts/zynu-claude"; then
  pass "the wrapper writes a modelPicker settings file"
else
  fail "the wrapper writes a modelPicker settings file" \
       "expected modelPicker, replaceBuiltInOptions and --settings"
fi

# ------------------------------------------------------------- windows ------

section "windows artifacts"

# The Windows port is PowerShell, which this Linux box cannot execute (no pwsh).
# What IS checkable here is that the files exist and that the shims point at the
# right targets: a .bat wired to a renamed .ps1 is a silent, total failure that
# no amount of review would catch, and it is exactly what a rename would break.
for f in win-install.bat win-install.ps1 zynu-claude.cmd zynu-claude.ps1 \
         zynu-claude-update.ps1; do
  if [[ -f "$REPO/windows/$f" ]]; then pass "windows/$f present"
  else fail "windows/$f present"; fi
done

# The Linux updater must ship and be executable: the wrapper only launches it
# when it is, so a non-executable copy would silently disable auto-update.
if [[ -x "$REPO/scripts/zynu-claude-update.sh" ]]; then
  pass "scripts/zynu-claude-update.sh is executable"
else
  fail "scripts/zynu-claude-update.sh is not executable" \
       "the wrapper would skip it and auto-update would never run"
fi

# win-install.bat must invoke win-install.ps1.
if grep -q 'win-install\.ps1' "$REPO/windows/win-install.bat" 2>/dev/null; then
  pass "win-install.bat invokes win-install.ps1"
else fail "win-install.bat does not reference win-install.ps1"; fi

# zynu-claude.cmd must invoke zynu-claude.ps1.
if grep -q 'zynu-claude\.ps1' "$REPO/windows/zynu-claude.cmd" 2>/dev/null; then
  pass "zynu-claude.cmd invokes zynu-claude.ps1"
else fail "zynu-claude.cmd does not reference zynu-claude.ps1"; fi

# The Windows wrapper routes to the same place as the bash one, with the same
# default model, the same translation proxy and the same /model mechanism.
if grep -qF 'https://api.numes.ai/api/v1' "$REPO/windows/zynu-claude.ps1" &&
   grep -qF 'deepseek/deepseek-v4.1-flash' "$REPO/windows/zynu-claude.ps1" &&
   grep -qF 'zynu-claude-proxy' "$REPO/windows/zynu-claude.ps1" &&
   grep -qF 'modelPicker' "$REPO/windows/zynu-claude.ps1"; then
  pass "zynu-claude.ps1 targets Numes with the same default, proxy and picker"
else
  fail "zynu-claude.ps1 targets Numes with the same default, proxy and picker" \
       "expected https://api.numes.ai/api/v1, the default model, the proxy and modelPicker"
fi
if grep -qF "'/key'" "$REPO/windows/zynu-claude.ps1"; then
  pass "zynu-claude.ps1 probes /key for the credential"
else
  fail "zynu-claude.ps1 probes /key for the credential" \
       "a /models probe cannot tell a good key from a missing one"
fi
if grep -qF 'zynu-claude-proxy' "$REPO/windows/win-install.ps1"; then
  pass "win-install.ps1 ships the translation proxy"
else
  fail "win-install.ps1 ships the translation proxy" \
       "the wrapper would have no proxy to start"
fi
# No Windows artifact may reference the retired LiteLLM/Token Juice route.
if hits="$(grep -rliE 'tokenjuice|token juice|litellm|start-proxies|CLAUDE_DESKTOP_LITELLM_KEY' "$REPO/windows" 2>/dev/null)"; then
  fail "windows/ carries no LiteLLM-era references" "$hits"
else
  pass "windows/ carries no LiteLLM-era references"
fi

# Both .cmd shims must propagate the exit code, or failures are swallowed.
for f in win-install.bat zynu-claude.cmd; do
  if grep -q 'exit /b %ERRORLEVEL%' "$REPO/windows/$f" 2>/dev/null; then
    pass "$f propagates ERRORLEVEL"
  else fail "$f does not propagate ERRORLEVEL"; fi
done

# Every .ps1 that a user is told to run needs a .cmd/.bat shim beside it.
# A bare .ps1 cannot be run by name, and on a Windows client the default
# execution policy is Restricted - so a documented `.ps1 status` call is
# blocked outright. The shims pass -ExecutionPolicy Bypass, which is scoped to
# that one invocation and is the only reason the documented forms work.
for ps1 in "$REPO"/windows/*.ps1; do
  [[ -f "$ps1" ]] || continue
  base="$(basename "$ps1" .ps1)"
  if [[ -f "$REPO/windows/$base.cmd" || -f "$REPO/windows/$base.bat" ]]; then
    pass "windows/$base.ps1 has a shim"
  else
    fail "windows/$base.ps1 has no .cmd/.bat shim" \
         "a bare .ps1 is blocked by the default Windows execution policy"
  fi
done

# Each shim must pass -ExecutionPolicy Bypass, or it does not solve that.
for f in win-install.bat zynu-claude.cmd; do
  if grep -q -- '-ExecutionPolicy Bypass' "$REPO/windows/$f" 2>/dev/null; then
    pass "$f passes -ExecutionPolicy Bypass"
  else fail "$f does not pass -ExecutionPolicy Bypass"; fi
done

# The Windows scripts must not hardcode a user's home directory.
if hits="$(grep -rniE 'C:\\Users\\[A-Za-z0-9._-]+' "$REPO/windows" 2>/dev/null)"; then
  fail "no hardcoded C:\\Users\\<name> in windows/" "$hits"
else pass "no hardcoded C:\\Users\\<name> in windows/"; fi

# A dry run must not install prerequisites: Test-Prereqs shells out to winget,
# pip and the Claude Code installer, so answering 'y' would mutate the machine
# during -DryRun and contradict its "change nothing" contract.
if grep -qE '^\s*if \(\$DryRun\) \{' "$REPO/windows/win-install.ps1" 2>/dev/null &&
   awk '/^function Confirm-Install/,/^}/' "$REPO/windows/win-install.ps1" |
     grep -q '\$DryRun'; then
  pass "Confirm-Install is a no-op under -DryRun"
else
  fail "Confirm-Install ignores -DryRun" "-DryRun would still run winget/pip installs"
fi

# Add-UserPath must do BOTH of these, and they are not substitutes:
#   - prepend to its own PATH, so a child process it spawns finds the tools;
#   - still warn that the user's shell is unchanged, since that is the one they
#     type `zynu-claude` into. Doing only the first hides why the command is
#     "not recognized" in the window they are looking at.
path_fn="$(awk '/^function Add-UserPath/,/^}/' "$REPO/windows/win-install.ps1")"
if grep -qF '$env:Path = "$Dir;$env:Path"' <<<"$path_fn"; then
  pass "Add-UserPath prepends to PATH for the current run"
else
  fail "Add-UserPath does not prepend to PATH" \
       "a child process it spawns would not find the wrapper"
fi
if grep -qF 'is not on PATH in THIS window' <<<"$path_fn"; then
  pass "Add-UserPath still warns the user's shell is unchanged"
else
  fail "Add-UserPath stopped warning about the user's shell" \
       "zynu-claude would be 'not recognized' with nothing explaining it"
fi

# --- script encoding ---
# powershell.exe (Windows PowerShell 5.1, which both shims invoke) decodes a
# BOM-less .ps1 with the machine's ANSI codepage, NOT UTF-8. An em dash is the
# byte sequence E2 80 94; CP1252 maps 0x94 to a curly closing quote, and
# PowerShell accepts that as a string terminator. One em dash inside a "..."
# string therefore ends the string early, desynchronises every quote after it,
# and the file dies with "Missing closing '}'" hundreds of lines away — the
# reported line number has nothing to do with the real cause. cmd.exe reads its
# own file through the OEM codepage and fails the same way. Keeping everything
# the Windows port ships pure ASCII removes the codepage from the equation.
for f in "$REPO"/windows/*; do
  [[ -f "$f" ]] || continue
  if LC_ALL=C grep -q '[^[:print:][:space:]]' "$f" 2>/dev/null; then
    fail "windows/$(basename "$f") is pure ASCII" \
         "non-ASCII bytes misparse under PowerShell 5.1 / cmd.exe on a non-UTF-8 codepage"
  else
    pass "windows/$(basename "$f") is pure ASCII"
  fi
done

# Read-State must not hand out entries that lack a `path`. win-install.ps1 runs
# under Set-StrictMode -Version 2.0, where reading a missing property is a fatal
# PropertyNotFoundStrict error rather than $null - so one bad entry (older
# revision, hand-edited file, stray null) aborts the install the moment a caller
# touches .path. That is the "property 'path' cannot be found" crash at the
# Test-FileIsOurs pipeline. The filter is what makes the property access safe.
state_fn="$(awk '/^function Read-State/,/^}/' "$REPO/windows/win-install.ps1")"
if grep -qF "PSObject.Properties['path']" <<<"$state_fn"; then
  pass "Read-State filters entries without a path"
else
  fail "Read-State returns raw entries" \
       "StrictMode 2.0 turns a missing .path into a fatal error mid-install"
fi

# The reader must use the same encoding the writer does. Set-Content -Encoding
# UTF8 emits a BOM on PowerShell 5.1; reading that back under the ANSI default
# prepends junk to the JSON and ConvertFrom-Json rejects it.
if grep -qE 'Get-Content .*-Raw -Encoding UTF8' <<<"$state_fn"; then
  pass "Read-State reads the state file as UTF8"
else
  fail "Read-State reads the state file with the default encoding" \
       "the BOM written by Set-Content -Encoding UTF8 would corrupt the JSON"
fi

# The state file keeps ONE row per path, and the reader trusts the NEWEST. A
# port that appends a row per install and reads the first one mis-judges every
# file as user-modified from the third install onward and silently stops
# updating it (install.sh's recorded_hash makes the same last-match choice).
add_fn="$(awk '/^function Add-State/,/^}/' "$REPO/windows/win-install.ps1")"
ours_fn="$(awk '/^function Test-FileIsOurs/,/^}/' "$REPO/windows/win-install.ps1")"
if grep -qF 'Where-Object { $_.path -ne $Path }' <<<"$add_fn"; then
  pass "Add-State keeps one row per path"
else
  fail "Add-State appends a duplicate row per install" \
       "the reader would trust a stale hash and stop updating the file"
fi
if grep -qF 'Select-Object -Last 1' <<<"$ours_fn"; then
  pass "Test-FileIsOurs trusts the newest state row"
else
  fail "Test-FileIsOurs trusts the first (stale) state row" \
       "an old row would make the file read as user-modified"
fi
# Reading .sha256 under StrictMode 2.0 must not throw when a row lacks it.
if grep -qF "PSObject.Properties['sha256']" <<<"$ours_fn"; then
  pass "Test-FileIsOurs tolerates a row without sha256"
else
  fail "Test-FileIsOurs reads .sha256 unconditionally" \
       "a truncated state row would abort the install under StrictMode 2.0"
fi

# The wrapper must not use [CmdletBinding()] or a ValueFromRemainingArguments
# param block: the binder claims every flag-looking token, so `-p`/`-c`/`-d`
# fail to reach claude. A bare $args is the only form that forwards them all.
if grep -qE '^\s*\[CmdletBinding\(\)\]' "$REPO/windows/zynu-claude.ps1" ||
   grep -qE '^\s*\[Parameter\(ValueFromRemainingArguments' "$REPO/windows/zynu-claude.ps1"; then
  fail "zynu-claude.ps1 binds arguments with a param block" \
       "the binder would eat -p / -c / -d instead of forwarding them"
else
  pass "zynu-claude.ps1 forwards arguments via a bare \$args"
fi
if grep -qF '$ClaudeArgs = @($args)' "$REPO/windows/zynu-claude.ps1"; then
  pass "zynu-claude.ps1 captures \$args"
else
  fail "zynu-claude.ps1 does not capture \$args" "nothing would be forwarded"
fi

# The background updater must not pass a flag the installer no longer defines,
# or every successful auto-update dies on parameter binding and installs nothing.
if grep -qE '& \$installer -NoStart' "$REPO/windows/zynu-claude-update.ps1"; then
  fail "the Windows updater passes a stale -NoStart" \
       "win-install.ps1 has no -NoStart; the reinstall would always fail"
else
  pass "the Windows updater calls the installer with no stale flags"
fi


# --- line-ending policy ---
# The .bat shims need CRLF; the bash side needs LF.
if [[ -f "$REPO/.gitattributes" ]]; then
  pass ".gitattributes present"
  if grep -qE '^[[:space:]]*config/token' "$REPO/.gitattributes"; then
    fail ".gitattributes still pins a credential file" "config/token is no longer tracked"
  else pass ".gitattributes carries no credential rule"; fi
  if grep -qE '^[[:space:]]*\*\.bat[[:space:]]+text[[:space:]]+eol=crlf' "$REPO/.gitattributes"; then
    pass ".gitattributes gives *.bat CRLF"
  else fail ".gitattributes does not set *.bat eol=crlf"; fi
else
  fail ".gitattributes present" "a Windows checkout with autocrlf=true would corrupt the bash scripts"
fi

# ---------------------------------------------------------------- sandbox ---

SBX="$(mktemp -d "${TMPDIR:-/tmp}/zynu-test-XXXXXX")"
trap 'rm -rf "$SBX"' EXIT

# The installer probes localhost for a usable proxy port. Probing the REAL
# ports would make every assertion depend on whatever proxies this machine
# happens to be running, so the sandbox gets a stub curl that answers from
# ZYNU_TEST_BUSY / ZYNU_TEST_ACCEPT instead of the network.
#
#   busy   : health 200, /v1/models 400  (a proxy with a different master key)
#   accept : health 200, /v1/models 200  (a proxy that takes our token)
#   other  : 000                         (nothing listening)
STUB_BIN="$SBX/stubbin"
mkdir -p "$STUB_BIN"
cat > "$STUB_BIN/curl" <<'EOF'
#!/usr/bin/env bash
# A deterministic stand-in for curl. Local ports follow ZYNU_TEST_BUSY/ACCEPT so
# the proxy-port logic is testable; a real provider host answers a small catalog
# so the provider-selection tests measure selection rather than this machine's
# network. Any provider host that needs a specific shape gets it here.
port=""; health=0; url=""
for a in "$@"; do
  case "$a" in
    http://127.0.0.1:*) port="${a#http://127.0.0.1:}"; port="${port%%/*}" ;;
    */health/liveliness) health=1 ;;
    http://*|https://*) url="$a" ;;
  esac
done
if [[ -n "$url" ]]; then
  case "$url" in
    *coarena*|*tokenharbor*|*openrouter*|*kenari*|*crowllm*|*logfare*)
      # Native Anthropic: /v1/models lists an id, /v1/messages answers a message.
      case "$url" in
        */v1/models*|*/models*)
          printf '{"data":[{"id":"test-native-1","context_length":200000,"pricing":{"prompt":"0","completion":"0"}}]}'; exit 0;;
        *) printf '{"type":"message","role":"assistant","content":[{"type":"text","text":"ok"}]}'; exit 0;;
      esac ;;
    *groq*|*nvidia*|*numes*)
      case "$url" in
        */models*)
          printf '{"data":[{"id":"test/model-1","context_length":200000,"pricing":{"prompt":"0","completion":"0"},"supported_parameters":["tools"]}]}'; exit 0;;
        *) printf '{"data":{"hash":"h","label":"sk-...","name":"t","disabled":false,"limit":25,"limit_remaining":10}}'; exit 0;;
      esac ;;
  esac
  printf '200'; exit 0
fi
status=000
case " ${ZYNU_TEST_BUSY:-} " in *" $port "*) status=400 ;; esac
case " ${ZYNU_TEST_ACCEPT:-} " in *" $port "*) status=200 ;; esac
if (( health )) && [[ -n "$port" ]]; then
  case " ${ZYNU_TEST_BUSY:-} ${ZYNU_TEST_ACCEPT:-} " in *" $port "*) status=200 ;; esac
fi
printf '%s' "$status"
EOF
chmod +x "$STUB_BIN/curl"

# Run the installer with a HOME that has no ~/.local/bin on PATH, which also
# exercises the PATH-not-set branch.
sbx_install() {
  env -i HOME="$SBX" PATH="$STUB_BIN:/usr/bin:/bin" TERM=dumb \
    ZYNU_TEST_BUSY="${ZYNU_TEST_BUSY:-}" ZYNU_TEST_ACCEPT="${ZYNU_TEST_ACCEPT:-}" \
    bash "$REPO/install.sh" "$@" </dev/null
}

section "install into sandbox \$HOME"

sbx_install >/dev/null 2>&1
# Exit 1 is expected here: the sandbox PATH deliberately omits claude, so the
# installer reports a missing prerequisite. Files still land.
assert_eq "installer reports missing prereqs as exit 1" "1" "$?"
[[ -x "$SBX/.local/bin/zynu-claude" ]] && pass "wrapper installed" || fail "wrapper installed"
[[ -x "$SBX/.local/bin/zynu-claude-proxy" ]] && pass "translation proxy installed" \
  || fail "translation proxy installed"
[[ -x "$SBX/.local/bin/zynu-claude-update.sh" ]] && pass "updater installed" || fail "updater installed"
[[ -e "$SBX/.local/bin/start-litellm.sh" ]] && fail "no LiteLLM manager is installed" "start-litellm.sh came back" \
  || pass "no LiteLLM manager is installed"
[[ -e "$SBX/tokenjuice" ]] && fail "no ~/tokenjuice directory is created" "the LiteLLM route came back" \
  || pass "no ~/tokenjuice directory is created"

assert_eq "wrapper mode 755" "755" "$(stat -c%a "$SBX/.local/bin/zynu-claude" 2>/dev/null)"
assert_eq "state dir mode 700" "700" "$(stat -c%a "$SBX/.local/share/zynu-claude" 2>/dev/null)"
assert_contains "PATH persisted to environment.d" "$SBX/.local/bin" \
  "$(cat "$SBX/.config/environment.d/zynu-claude.conf" 2>/dev/null)"
assert_contains "bashrc marker block added" "# >>> zynu-claude >>>" \
  "$(cat "$SBX/.bashrc" 2>/dev/null)"

# Every provider entry point the wrapper offers must be installed beside it, or
# `zynu-groq` and friends would be a command the README names but the machine
# does not have.
n="$(ls "$SBX/.local/bin"/zynu-* 2>/dev/null | grep -vc 'zynu-claude')"
[[ "$n" -ge 8 ]] && pass "per-provider entry points installed ($n)" \
  || fail "per-provider entry points installed" "expected at least 8, found $n"

section "idempotency"

out="$(sbx_install 2>&1)"
assert_contains "second run reports unchanged" "unchanged: $SBX/.local/bin/zynu-claude" "$out"
n="$(sbx_install --dry-run 2>&1 | grep -c 'would: install')"
assert_eq "dry-run after install performs 0 installs" "0" "$n"
n="$(grep -c 'zynu-claude' "$SBX/.bashrc")"
assert_eq "bashrc marker not duplicated" "3" "$n"

# record_state appends a row per install, so a file installed more than once
# has duplicate rows. recorded_hash must use the newest, or every later run
# reports the file as user-modified and stops updating it.
sbx_install --force >/dev/null 2>&1
out="$(sbx_install 2>&1)"
if [[ "$out" == *"you have modified this file"* ]]; then
  fail "repeated installs keep recognising their own files" \
       "the state file's duplicate rows broke the hash comparison"
else
  pass "repeated installs keep recognising their own files"
fi

section "uninstall"

# The state file is what makes uninstall safe: it removes only what this
# installer put down and left unmodified. A key the wrapper cached is user data
# and must survive.
mkdir -p "$SBX/.local/share/zynu-claude"
printf 'sk-numes-test\n' > "$SBX/.local/share/zynu-claude/numes.key"
chmod 600 "$SBX/.local/share/zynu-claude/numes.key"
sbx_install --uninstall >/dev/null 2>&1
[[ -e "$SBX/.local/bin/zynu-claude" ]] && fail "uninstall removes the wrapper" "wrapper still present" \
  || pass "uninstall removes the wrapper"
[[ -e "$SBX/.local/share/zynu-claude/numes.key" ]] && pass "uninstall preserves the cached key" \
  || fail "uninstall preserves the cached key" "a cached key was deleted"
[[ -e "$SBX/.config/environment.d/zynu-claude.conf" ]] \
  && fail "uninstall removes the environment.d entry" "entry still present" \
  || pass "uninstall removes the environment.d entry"
if grep -qF '# >>> zynu-claude >>>' "$SBX/.bashrc" 2>/dev/null; then
  fail "uninstall removes the bashrc marker" "marker still present"
else pass "uninstall removes the bashrc marker"; fi

# Put the CLI back for the sections that follow.
sbx_install >/dev/null 2>&1


# ---------------------------------------------------------------- wrapper ---

section "argument pass-through"

ZC="$SBX/.local/bin/zynu-claude"

# The wrapper asks Numes for /key (credential + budget) and /models (catalog).
# A stub answers both from ZC_KEY_STATUS / ZC_MODELS_STATUS, so no test needs
# the network. It lives in its own bin dir: the installer's stub answers port
# probes with a bare status code and no body.
ZCURL="$SBX/zcbin"
mkdir -p "$ZCURL"
cat > "$ZCURL/curl" <<'EOF'
#!/usr/bin/env bash
# Test stub for curl. Deliberately avoids ${VAR:-{...}} defaults: bash ends
# such an expansion at the first unescaped '}', truncating a JSON default.
url=""
for a in "$@"; do url="$a"; done
code="${ZC_STATUS:-200}"
body=""
case "$url" in
  */v1/key)
    code="${ZC_KEY_STATUS:-$code}"
    if [[ "$code" == "200" ]]; then
      body="${ZC_KEY_BODY}"
      if [[ -z "$body" ]]; then
        body='{"data":{"hash":"test","label":"sk-...","name":"test","billing_currency":"USD","disabled":false,"limit":25,"limit_remaining":18.42,"limit_reset":"monthly","usage":6.58,"usage_daily":0.31,"usage_weekly":2.07,"usage_monthly":6.58,"created_at":"2026-09-01T09:30:00Z","updated_at":null,"expires_at":null,"is_management_key":false}}'
      fi
    fi
    ;;
  *coarena*|*tokenharbor*|*openrouter*|*kenari*|*crowllm*|*logfare*)
    # Native-Anthropic providers: a catalog for /v1/models, a message for
    # /v1/messages. Selection tests then measure selection, not the network.
    case "$url" in
      */models*) body='{"data":[{"id":"test-native-1","context_length":200000,"pricing":{"prompt":"0","completion":"0"}}]}' ;;
      *)         body='{"type":"message","role":"assistant","content":[{"type":"text","text":"ok"}]}' ;;
    esac
    code=200
    ;;
  */v1/models*)
    code="${ZC_MODELS_STATUS:-$code}"
    if [[ "$code" == "200" ]]; then
      body="${ZC_MODELS}"
      if [[ -z "$body" ]]; then
        body='{"data":[{"id":"deepseek/deepseek-v4.1-flash","name":"DeepSeek V4.1 Flash","context_length":1048576,"maximum_output_length":32768,"pricing":{"prompt":"0","completion":"0"}},{"id":"anthropic/claude-opus-5.5","name":"Claude Opus 5.5","context_length":1000000,"maximum_output_length":64000,"pricing":{"prompt":"0.000004","completion":"0.00002"}},{"id":"moonshotai/kimi-k3.1-pro","name":"Kimi K3.1 Pro","context_length":1048576,"maximum_output_length":32768,"pricing":{"prompt":"0","completion":"0"}},{"id":"openai/gpt-6-luna","name":"GPT-6 Luna","context_length":200000,"maximum_output_length":16384,"pricing":{"prompt":"0.000001","completion":"0.000002"}},{"id":"google/gemini-4-argon","name":"Gemini 4 Argon","context_length":200000,"maximum_output_length":16384,"pricing":{"prompt":"0.0000005","completion":"0.000001"}}]}'
      fi
    fi
    ;;
esac
printf '%s' "$body"
printf '\n%s' "$code"
EOF
chmod +x "$ZCURL/curl"

ZSTATE="$SBX/zstate"
# stderr is dropped here (and asserted separately where it matters) so the
# wrapper's advisory warnings don't clutter the test log. The proxy is stubbed
# out by ZYNU_CLAUDE_PROXY_URL: these tests are about argument/env handling, not
# translation, which tests/test-proxy-engine.py covers separately.
run_zc() { env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$ZSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_FREE_ONLY="${ZC_FREE_ONLY-0}" \
  ZYNU_CLAUDE_API_KEY="${ZC_KEY-sk-live_TESTKEY}" \
  ZYNU_CLAUDE_MODEL="${ZC_MODEL-deepseek/deepseek-v4.1-flash}" \
  "$ZC" "$@" 2>/dev/null; }

out="$(run_zc)"
assert_eq "no args -> ARGC=2 (the --settings pair)" "ARGC=2" "$(head -1 <<<"$out")"

out="$(run_zc --dangerously-skip-permissions)"
assert_eq "--dangerously-skip-permissions -> ARGC=3" "ARGC=3" "$(head -1 <<<"$out")"
assert_contains "  ...forwarded verbatim" "[3]=<--dangerously-skip-permissions>" "$out"

out="$(run_zc mcp add "my server" --command "npx -y foo bar")"
assert_eq "mcp add with spaces -> ARGC=7" "ARGC=7" "$(head -1 <<<"$out")"
assert_contains "  ...positional name with space preserved" "[5]=<my server>" "$out"
assert_contains "  ...embedded-space command preserved" "[7]=<npx -y foo bar>" "$out"

out="$(run_zc -- --not-a-flag)"
assert_eq "-- separator -> ARGC=4" "ARGC=4" "$(head -1 <<<"$out")"
assert_contains "  ...-- forwarded literally" "[3]=<-->" "$out"

out="$(run_zc "" x)"
assert_eq "empty string arg -> ARGC=4" "ARGC=4" "$(head -1 <<<"$out")"
assert_contains "  ...empty arg preserved" "[3]=<>" "$out"

out="$(run_zc "$(printf 'a\nb')" 'c"d')"
assert_eq "newline/quote args -> ARGC=4" "ARGC=4" "$(head -1 <<<"$out")"
assert_contains "  ...newline preserved" "[3]=<a" "$out"

out="$(run_zc mcp list)"
assert_eq "mcp list -> ARGC=4" "ARGC=4" "$(head -1 <<<"$out")"
assert_contains "  ...subcommand forwarded" "[3]=<mcp>" "$out"

section "environment handling"

out="$(run_zc --version)"
assert_contains "the translation proxy is the base url claude sees" \
  "BASE_URL=http://127.0.0.1:9" "$out"
assert_contains "the chosen model reaches claude" \
  "MODEL=deepseek/deepseek-v4.1-flash" "$out"
assert_contains "auth token exported" "TOKEN_SET=yes" "$out"
assert_contains "ANTHROPIC_API_KEY is empty" "APIKEY=<>" "$out"
assert_contains "every Anthropic tier is pinned to the chosen model" \
  "TIERS=deepseek/deepseek-v4.1-flash|deepseek/deepseek-v4.1-flash|deepseek/deepseek-v4.1-flash|deepseek/deepseek-v4.1-flash" "$out"

# The base URL is the Numes proxy, never the upstream: Claude Code appends
# /v1/messages, which Numes does not serve (404).
assert_lacks "the base url is not the Numes upstream" \
  "BASE_URL=https://api.numes.ai/api/v1" "$out"

# An inherited route from a provider this package no longer supports is
# reported and replaced rather than followed.
out="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$ZSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_API_KEY=sk-live_TESTKEY ZYNU_CLAUDE_MODEL=deepseek/deepseek-v4.1-flash \
  ANTHROPIC_BASE_URL="https://coarena.ai/api" "$ZC" --version 2>/dev/null)"
assert_contains "an inherited Coarena base url is not used" \
  "BASE_URL=http://127.0.0.1:9" "$out"

err="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$ZSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_API_KEY=sk-live_TESTKEY ZYNU_CLAUDE_MODEL=deepseek/deepseek-v4.1-flash \
  ANTHROPIC_BASE_URL="https://coarena.ai/api" ZYNU_CLAUDE_VERBOSE=1 "$ZC" --version 2>&1 >/dev/null)"
assert_contains "the dropped inherited route is reported" \
  "ignoring inherited ANTHROPIC_BASE_URL" "$err"

# ...but a normal launch says nothing beyond the one routing line, so Claude
# Code owns the terminal once the session starts.
err="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$ZSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_API_KEY=sk-live_TESTKEY ZYNU_CLAUDE_MODEL=deepseek/deepseek-v4.1-flash \
  ANTHROPIC_BASE_URL="https://coarena.ai/api" "$ZC" --version 2>&1 >/dev/null)"
assert_lacks "a normal launch does not repeat the dropped route" \
  "ignoring inherited ANTHROPIC_BASE_URL" "$err"
assert_eq "a normal launch prints exactly one routing line" \
  "1" "$(printf '%s\n' "$err" | grep -c . )"

out="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$ZSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_API_KEY=sk-live_TESTKEY ZYNU_CLAUDE_MODEL=deepseek/deepseek-v4.1-flash \
  ANTHROPIC_API_KEY="sk-a-real-looking-key" "$ZC" --version 2>/dev/null)"
assert_contains "inherited API key is cleared" "APIKEY=<>" "$out"

# set -a must not leak: only names the wrapper assigns are touched.
out="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$ZSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_API_KEY=sk-live_TESTKEY ZYNU_CLAUDE_MODEL=deepseek/deepseek-v4.1-flash \
  ZYNU_TEST_UNRELATED="untouched" "$ZC" --version 2>/dev/null)"
assert_contains "unrelated env var survives" "UNRELATED=untouched" "$out"

section "the API key"

# A key from the environment is the user's, not ours to keep on disk.
rm -rf "$ZSTATE"
run_zc --version >/dev/null 2>&1
[[ -e "$ZSTATE/numes.key" ]] \
  && fail "an environment key is never cached" "$ZSTATE/numes.key exists" \
  || pass "an environment key is never cached"

# A key typed at the prompt IS cached, mode 600, so the prompt is a first-run
# cost rather than a per-session tax.
KSTATE="$SBX/state-keyed"
mkdir -p "$KSTATE"
printf 'sk-live-CACHED\n' > "$KSTATE/numes.key"
chmod 600 "$KSTATE/numes.key"
out="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$KSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_MODEL=deepseek/deepseek-v4.1-flash "$ZC" --version 2>/dev/null)"
assert_contains "a cached key is used without a prompt" "TOKEN_SET=yes" "$out"

# NUMES_API_KEY is the official name; it is accepted as an alias.
out="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$ZSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  NUMES_API_KEY=sk-live_ALIAS ZYNU_CLAUDE_MODEL=deepseek/deepseek-v4.1-flash \
  "$ZC" --version 2>/dev/null)"
assert_contains "NUMES_API_KEY is accepted" "TOKEN_SET=yes" "$out"

KSSTATE="$SBX/keystate"

section "keys are matched to their provider"

# A provider whose surface is Anthropic-native is routed directly; a key with a
# recognisable prefix selects its own provider rather than being forced at Numes.
err="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$KSSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_API_KEY=coa_live_OLD ZYNU_CLAUDE_MODEL=x "$ZC" --version 2>&1 >/dev/null)"
assert_contains "a coa_ key selects Coarena" "Coarena" "$err"

# Token Juice is genuinely gone: its host does not resolve, so the key is named
# and refused instead of being sent somewhere it cannot work.
# A key from a provider this package no longer routes to must be
# refused by shape, not sent upstream and reported as a broken Numes key.
err="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$KSSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_API_KEY=lfa_OLDAPPID ZYNU_CLAUDE_MODEL=x "$ZC" --version 2>&1 >/dev/null)"
assert_eq "a Logfare app id is refused" "2" "$?"
assert_contains "the refusal names the key type" "Logfare app ID" "$err"

# A thk_ key selects TokenHarbor, which is routed natively.
err="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$KSSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_API_KEY=thk_live_OLD ZYNU_CLAUDE_MODEL=x "$ZC" --version 2>&1 >/dev/null)"
assert_contains "a thk_ key selects TokenHarbor" "TokenHarbor" "$err"

# A gsk_ key selects Groq, which needs the translation proxy.
err="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$KSSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_API_KEY=gsk_live_OLD ZYNU_CLAUDE_MODEL=x "$ZC" --version 2>&1 >/dev/null)"
assert_contains "a gsk_ key selects Groq" "Groq" "$err"

# A base URL pins the provider it belongs to, so a misrouted key is visible.
err="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$KSSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_API_KEY=sk-live_TESTKEY ZYNU_CLAUDE_MODEL=x \
  ZYNU_CLAUDE_BASE_URL="https://coarena.ai/api" "$ZC" --version 2>&1 >/dev/null)"
assert_contains "a Coarena base url selects Coarena" "Coarena" "$err"

# Nothing in the wrapper may read the old providers' state.
for needle in 'tokenjuice/source' 'config/token' 'LITELLM_ENV_FILE' 'tokenharbor.key'; do
  if grep -qF -- "$needle" "$REPO/scripts/zynu-claude"; then
    fail "the wrapper does not read old provider state" "found: $needle"
  else
    pass "the wrapper does not read old provider state ($needle)"
  fi
done

section "wrapper: the model picker"

if command -v script >/dev/null 2>&1; then
  # zc_pty <stdin> <shell-snippet> [models-json]
  zc_pty() {
    printf '%s' "$1" | env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
      ZC_MODELS="${3:-}" ZC_STATUS="${4:-200}" \
      ZYNU_CLAUDE_FREE_ONLY="${ZC_PTY_FREE_ONLY-0}" \
      script -qec "$2" /dev/null 2>&1
  }

  # No key anywhere: the wrapper asks for one, then offers the models. The pty
  # carries both answers.
  out="$(zc_pty $'sk-live-TYPED\n\n' \
        "ZYNU_CLAUDE_PROVIDER=numes ZYNU_CLAUDE_BIN=$STUB ZYNU_CLAUDE_STATE_DIR=$SBX/state-pty ZYNU_CLAUDE_NO_UPDATE=1 ZYNU_CLAUDE_PROXY_URL=http://127.0.0.1:9 $ZC --version")"
  assert_contains "a missing key is asked for" "paste the" "$out"
  assert_contains "the typed key is accepted" "TOKEN_SET=yes" "$out"
  assert_contains "the catalog is listed" "deepseek/deepseek-v4.1-flash" "$out"
  assert_contains "a second free model is listed" "moonshotai/kimi-k3.1-pro" "$out"
  assert_contains "display names are shown" "DeepSeek V4.1 Flash" "$out"
  assert_contains "free pricing is shown" "free" "$out"
  assert_contains "paid pricing is shown per million tokens" "per M" "$out"
  assert_contains "the key's remaining budget is shown" "left" "$out"
  assert_contains "the budget figure is shown" '$18.42 of $25.00' "$out"

  # A fresh install defaults to the free DeepSeek model: Enter takes it.
  assert_contains "the default is deepseek" "MODEL=deepseek/deepseek-v4.1-flash" "$out"
  assert_contains "the default is marked in the prompt" "[1]:" "$out"

  # Free-only is the default: the paid rows above only appear because the helper
  # pins the axis to 0. Unpinned, the same catalog must not offer a paid model,
  # and the picker must say the filter is on so the shortened list is explained.
  out="$(printf 'sk-live-TYPED\n\n' | env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" \
        TERM=dumb script -qec "ZYNU_CLAUDE_PROVIDER=numes ZYNU_CLAUDE_BIN=$STUB ZYNU_CLAUDE_STATE_DIR=$SBX/state-def ZYNU_CLAUDE_NO_UPDATE=1 ZYNU_CLAUDE_PROXY_URL=http://127.0.0.1:9 $ZC --version" /dev/null 2>&1)"
  assert_lacks "free-only is on by default: no paid model is offered" "per M" "$out"
  assert_contains "free-only is on by default: the $0 rows survive" \
    "deepseek/deepseek-v4.1-flash" "$out"
  assert_contains "free-only is on by default: the picker says so" \
    "free models only" "$out"

  # The second entry selects the second model (a free Kimi, after the sort).
  out="$(zc_pty $'sk-live-TYPED\n2\n' \
        "ZYNU_CLAUDE_PROVIDER=numes ZYNU_CLAUDE_BIN=$STUB ZYNU_CLAUDE_STATE_DIR=$SBX/state-pick2 ZYNU_CLAUDE_NO_UPDATE=1 ZYNU_CLAUDE_PROXY_URL=http://127.0.0.1:9 $ZC --version")"
  assert_contains "the second entry is selected" "MODEL=moonshotai/kimi-k3.1-pro" "$out"

  # A remembered choice becomes the default, so Enter is stable.
  out="$(zc_pty $'\n' \
        "ZYNU_CLAUDE_PROVIDER=numes ZYNU_CLAUDE_BIN=$STUB ZYNU_CLAUDE_STATE_DIR=$SBX/state-pick2 ZYNU_CLAUDE_NO_UPDATE=1 ZYNU_CLAUDE_PROXY_URL=http://127.0.0.1:9 $ZC --version")"
  assert_contains "the last pick is remembered as the default" "[2]:" "$out"

  # Nonsense is re-asked, not accepted.
  out="$(zc_pty $'9\n1\n' \
        "ZYNU_CLAUDE_PROVIDER=numes ZYNU_CLAUDE_BIN=$STUB ZYNU_CLAUDE_STATE_DIR=$SBX/state-pick2 ZYNU_CLAUDE_NO_UPDATE=1 ZYNU_CLAUDE_PROXY_URL=http://127.0.0.1:9 $ZC --version")"
  assert_contains "an out-of-range choice is rejected" "not a choice: 9" "$out"
  assert_contains "a valid choice still works after that" "MODEL=deepseek/deepseek-v4.1-flash" "$out"

  # A catalog whose default is absent still starts on the first entry.
  out="$(zc_pty $'sk-live-TYPED\n\n' \
        "ZYNU_CLAUDE_PROVIDER=numes ZYNU_CLAUDE_BIN=$STUB ZYNU_CLAUDE_STATE_DIR=$SBX/state-nodefault ZYNU_CLAUDE_NO_UPDATE=1 ZYNU_CLAUDE_PROXY_URL=http://127.0.0.1:9 $ZC --version" \
        '{"data":[{"id":"google/gemini-4-argon","name":"Gemini 4 Argon","context_length":200000,"pricing":{"prompt":"0.0000005","completion":"0.000001"}},{"id":"moonshotai/kimi-k3.1-pro","name":"Kimi K3.1 Pro","context_length":1048576,"pricing":{"prompt":"0","completion":"0"}}]}')"
  assert_contains "a catalog without the default falls back to the first" "MODEL=moonshotai/kimi-k3.1-pro" "$out"

  # Free-only filters the catalogue before the picker is drawn.
  out="$(zc_pty $'\n' \
        "ZYNU_CLAUDE_FREE_ONLY=1 ZYNU_CLAUDE_PROVIDER=numes ZYNU_CLAUDE_BIN=$STUB ZYNU_CLAUDE_STATE_DIR=$SBX/state-free ZYNU_CLAUDE_NO_UPDATE=1 ZYNU_CLAUDE_PROXY_URL=http://127.0.0.1:9 ZYNU_CLAUDE_API_KEY=sk-live_TESTKEY $ZC --version")"
  assert_contains "free-only says what it is showing" "free models only" "$out"
  assert_contains "free-only keeps free models" "MODEL=deepseek/deepseek-v4.1-flash" "$out"
  assert_lacks "free-only drops paid models" "anthropic/claude-opus-5.5" "$out"
else
  skip "script(1) not available — cannot drive the interactive prompts"
fi

# A pinned model skips the picker entirely.
out="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$ZSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_API_KEY=sk-live_TESTKEY ZYNU_CLAUDE_MODEL=moonshotai/kimi-k3.1-pro \
  "$ZC" --version 2>/dev/null)"
assert_lacks "a pinned model skips the picker" "models on" "$out"
assert_contains "a pinned model is used" "MODEL=moonshotai/kimi-k3.1-pro" "$out"

section "wrapper: /model gets the whole catalog"

# Claude Code's own gateway discovery keeps only ids containing "claude" or
# "anthropic", which would hide most of the Numes catalogue. The wrapper writes
# a modelPicker settings file instead and passes it with --settings.
# The axis is pinned to the paid catalogue: this section is about which rows a
# catalog produces, and the paid rows are the ones that test the filtering in
# modelPicker. Free-only as the default would leave only the $0 rows here.
out="$(ZC_FREE_ONLY=0 run_zc --version)"
assert_contains "the settings file is passed" "--settings" "$out"
assert_contains "  ...as a path under the state dir" "$ZSTATE/claude-settings.json" "$out"

SETTINGS="$ZSTATE/claude-settings.json"
if [[ -f "$SETTINGS" ]]; then
  pass "the settings file is written"
  if command -v python3 >/dev/null 2>&1; then
    rows="$(python3 -c '
import json, sys
d = json.load(open(sys.argv[1]))
p = d["modelPicker"]
print(len(p["options"]))
print("yes" if p.get("replaceBuiltInOptions") else "no")
print(" ".join(o["model"] for o in p["options"]))
' "$SETTINGS" 2>/dev/null || true)"
    assert_contains "  ...it lists every model" "5" "$(head -1 <<<"$rows")"
    assert_contains "  ...it replaces the built-in lineup" "yes" "$(sed -n 2p <<<"$rows")"
    assert_contains "  ...slash-qualified ids are included" "deepseek/deepseek-v4.1-flash" "$rows"
    assert_contains "  ...and so are Claude-labelled ids" "anthropic/claude-opus-5.5" "$rows"
  else
    skip "python3 not available — cannot parse the settings file"
  fi
else
  fail "the settings file is written" "$SETTINGS missing"
fi

# A user's own --settings wins: two would fight, and theirs is the one that
# should apply. The notice is advisory, so it is reported under ZYNU_CLAUDE_VERBOSE
# and stays out of a normal launch.
err="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$ZSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" ZYNU_CLAUDE_VERBOSE=1 \
  ZYNU_CLAUDE_FREE_ONLY=0 \
  ZYNU_CLAUDE_API_KEY=sk-live_TESTKEY ZYNU_CLAUDE_MODEL=moonshotai/kimi-k3.1-pro \
  "$ZC" --settings /tmp/mine.json --version 2>&1 >/dev/null)"
assert_contains "a user --settings is respected" "your --settings wins" "$err"

err="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$ZSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_FREE_ONLY=0 \
  ZYNU_CLAUDE_API_KEY=sk-live_TESTKEY ZYNU_CLAUDE_MODEL=moonshotai/kimi-k3.1-pro \
  "$ZC" --settings /tmp/mine.json --version 2>&1 >/dev/null)"
assert_lacks "a normal launch does not mention --settings" "your --settings wins" "$err"

out="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$ZSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_FREE_ONLY=0 \
  ZYNU_CLAUDE_API_KEY=sk-live_TESTKEY ZYNU_CLAUDE_MODEL=moonshotai/kimi-k3.1-pro \
  "$ZC" --settings /tmp/mine.json --version 2>/dev/null)"
assert_contains "  ...and is the only one passed" "[1]=<--settings>" "$out"
assert_contains "  ...with their path" "[2]=</tmp/mine.json>" "$out"

# ZYNU_CLAUDE_NO_PICKER=1 opts out of the settings file entirely.
out="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$SBX/state-nopicker" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_API_KEY=sk-live_TESTKEY ZYNU_CLAUDE_MODEL=moonshotai/kimi-k3.1-pro \
  ZYNU_CLAUDE_NO_PICKER=1 "$ZC" --version 2>/dev/null)"
assert_lacks "ZYNU_CLAUDE_NO_PICKER=1 adds no --settings" "--settings" "$out"

# ...and it must opt out on a machine that has already run once. The settings
# file from an earlier run is still on disk, so keying the hand-off off the
# file's existence would keep passing it and the flag would do nothing.
out="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$ZSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_API_KEY=sk-live_TESTKEY ZYNU_CLAUDE_MODEL=moonshotai/kimi-k3.1-pro \
  ZYNU_CLAUDE_NO_PICKER=1 "$ZC" --version 2>/dev/null)"
assert_lacks "ZYNU_CLAUDE_NO_PICKER=1 opts out even with a stale settings file" "--settings" "$out"

# Every Numes id needs behavesAs: even anthropic/claude-* is not an id Claude
# Code's own catalog knows, so without it the warning and the 1M assumption
# come back.
if [[ -f "$SETTINGS" ]] && command -v python3 >/dev/null 2>&1; then
  rows="$(python3 -c '
import json, sys
d = json.load(open(sys.argv[1]))
for o in d["modelPicker"]["options"]:
    print(o["model"] + "=" + str(o.get("behavesAs", "")))
' "$SETTINGS" 2>/dev/null || true)"
  assert_contains "a free id borrows a known model's handling" \
    "deepseek/deepseek-v4.1-flash=claude-sonnet-5" "$rows"
  assert_contains "a Claude-labelled Numes id borrows it too" \
    "anthropic/claude-opus-5.5=claude-sonnet-5" "$rows"
else
  skip "cannot check behavesAs without the settings file and python3"
fi

# The window Claude Code plans against comes from the catalog's own
# context_length, not from a hardcoded number: the stub advertises 1048576,
# which Claude Code caps at 1,000,000 (and warns above), so the wrapper clamps.
out="$(run_zc --version)"
assert_contains "the catalog's context length reaches claude (clamped to 1M)" \
  "WINDOW=1000000" "$out"

section "wrapper: failure modes"

err="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb ZC_STATUS=401 \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$ZSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_API_KEY=sk-live_BAD ZYNU_CLAUDE_MODEL=x "$ZC" --version 2>&1 >/dev/null)"
assert_eq "a rejected environment key exits 2" "2" "$?"
assert_contains "a rejected environment key says where to rotate" \
  "Rotate it at https://numes.ai/dashboard/keys" "$err"

err="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb ZC_STATUS=000 \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$ZSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_API_KEY=sk-live_TESTKEY ZYNU_CLAUDE_MODEL=x "$ZC" --version 2>&1 >/dev/null)"
assert_eq "an unreachable API exits 2" "2" "$?"
assert_contains "an unreachable API names the host" \
  "could not reach https://api.numes.ai/api/v1" "$err"

err="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb ZC_MODELS='{"data":[]}' \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$ZSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_FREE_ONLY=0 \
  ZYNU_CLAUDE_API_KEY=sk-live_TESTKEY "$ZC" --version 2>&1 >/dev/null)"
assert_eq "an empty catalog exits 2" "2" "$?"
assert_contains "an empty catalog says so" "returned no models this key can use" "$err"

# /key is the credential probe; a 200 catalog proves nothing because Numes'
# catalogue route is not the one that reports a bad key.
err="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZC_KEY_STATUS=401 ZC_MODELS_STATUS=200 \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$ZSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_API_KEY=sk-live_BAD ZYNU_CLAUDE_MODEL=x "$ZC" --version 2>&1 >/dev/null)"
assert_eq "a bad key is caught even when the catalog answers 200" "2" "$?"

env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN=/nonexistent/claude ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_API_KEY=sk-live_TESTKEY "$ZC" --version >/dev/null 2>&1
assert_eq "missing claude binary exits 2" "2" "$?"

# A non-zero exit from claude must pass through untouched, not become 2.
cat > "$SBX/stub-fail" <<'EOF'
#!/usr/bin/env bash
exit 42
EOF
chmod +x "$SBX/stub-fail"
env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$SBX/stub-fail" ZYNU_CLAUDE_STATE_DIR="$ZSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_API_KEY=sk-live_TESTKEY ZYNU_CLAUDE_MODEL=deepseek/deepseek-v4.1-flash "$ZC" \
  >/dev/null 2>&1
assert_eq "claude's exit code passes through" "42" "$?"

section "stdout hygiene"

out="$(run_zc --version)"
assert_contains "stub output reaches stdout" "ARGC=3" "$out"
if [[ "$out" == *"[zynu-claude]"* ]]; then
  fail "diagnostics stay off stdout" "found a [zynu-claude] line on stdout"
else pass "diagnostics stay off stdout (clean)"; fi

# Even the advisory warnings must not pollute stdout, or `-p ... | jq` breaks.
out="$(env -i HOME="$SBX" PATH="$ZCURL:/usr/bin:/bin" TERM=dumb \
  ZYNU_CLAUDE_BIN="$STUB" ZYNU_CLAUDE_STATE_DIR="$ZSTATE" ZYNU_CLAUDE_NO_UPDATE=1 \
  ZYNU_CLAUDE_PROXY_URL="http://127.0.0.1:9" \
  ZYNU_CLAUDE_API_KEY=sk-live_TESTKEY ZYNU_CLAUDE_MODEL=moonshotai/kimi-k3.1-pro \
  ANTHROPIC_BASE_URL="https://coarena.ai/api" "$ZC" --version 2>/dev/null)"
assert_lacks "the inherited-route warning does not reach stdout" "[zynu-claude]" "$out"

# ---------------------------------------------------- translation proxy ---

section "translation proxy"

# The proxy is the load-bearing piece of the Numes route: Claude Code speaks
# Anthropic Messages and Numes speaks OpenAI Chat Completions. The test suite
# is Python (stdlib unittest) and starts a fake upstream plus the real proxy.
if [[ -f "$REPO/tests/test-proxy-engine.py" ]] && command -v python3 >/dev/null 2>&1; then
  if out="$(python3 "$REPO/tests/test-proxy-engine.py" 2>&1)"; then
    pass "translation proxy, profiles and rate-limit absorption"
  else
    fail "translation proxy, profiles and rate-limit absorption" "$out"
  fi
else
  skip "python3 or tests/test-proxy-engine.py missing"
fi

# ------------------------------------------------------- auto-update ------

section "auto-update"

# A throwaway origin and clone. The updater only ever talks to whatever
# `origin` the checkout has, so a local bare repo exercises every path -
# fast-forward, up to date, dirty, diverged - without network access.
if ! command -v git >/dev/null 2>&1; then
  skip "git not installed - cannot exercise the updater"
else
  UP_SBX="$(mktemp -d "${TMPDIR:-/tmp}/zynu-test-update-XXXXXX")"
  ORIGIN="$UP_SBX/origin.git"
  CLONE="$UP_SBX/clone"
  STATE="$UP_SBX/state"

  git init -q --bare "$ORIGIN"
  git clone -q "$ORIGIN" "$CLONE" 2>/dev/null
  git -C "$CLONE" config user.name "Test"
  git -C "$CLONE" config user.email "test@example.invalid"
  # Minimal checkout: the updater re-runs install.sh, so it must be present
  # and must succeed without touching the network or the real $HOME.
  cat > "$CLONE/install.sh" <<'EOF'
#!/usr/bin/env bash
printf 'installed %s\n' "$(cat "$(dirname "$0")/VERSION")" >> "${UPDATE_MARK:?}"
EOF
  chmod +x "$CLONE/install.sh"
  printf 'v1\n' > "$CLONE/VERSION"
  git -C "$CLONE" add -A
  git -C "$CLONE" commit -qm v1
  branch="$(git -C "$CLONE" symbolic-ref --short HEAD)"
  git -C "$CLONE" push -q origin "$branch"

  mkdir -p "$STATE"
  printf 'ZYNU_CLAUDE_AUTO_UPDATE=1\nZYNU_CLAUDE_REPO_DIR=%q\nZYNU_CLAUDE_REPO_BRANCH=%q\n' \
    "$CLONE" "$branch" > "$STATE/update.conf"

  up() {
    env -i HOME="$UP_SBX" PATH="/usr/bin:/bin" TERM=dumb \
      UPDATE_MARK="$STATE/mark" \
      ZYNU_CLAUDE_STATE_DIR="$STATE" ZYNU_CLAUDE_UPDATE_CONF="$STATE/update.conf" \
      ZYNU_CLAUDE_UPDATE_LOG="$STATE/update.log" \
      ZYNU_CLAUDE_UPDATE_INTERVAL=0 \
      bash "$REPO/scripts/zynu-claude-update.sh" "$@"
  }

  # 1. up to date: nothing is installed, but it still succeeds.
  up
  assert_eq "updater exits 0 when up to date" "0" "$?"
  assert_contains "updater reports up to date" "already up to date" \
    "$(cat "$STATE/update.log" 2>/dev/null)"

  # 2. a new upstream commit is fast-forwarded and installed.
  git -C "$CLONE" pull -q origin "$branch"
  printf 'v2\n' > "$CLONE/VERSION"
  git -C "$CLONE" commit -qam v2
  git -C "$CLONE" push -q origin "$branch"
  # Put the clone back one commit, so the updater has work to do.
  git -C "$CLONE" reset -q --hard HEAD~1
  up
  assert_contains "updater fast-forwards" "updated " "$(cat "$STATE/update.log")"
  assert_eq "fast-forward reaches the new commit" "v2" "$(cat "$CLONE/VERSION")"
  assert_contains "installer ran after the update" "installed v2" \
    "$(cat "$STATE/mark" 2>/dev/null)"

  # 3. a dirty checkout is left alone.
  printf 'local edit\n' >> "$CLONE/VERSION"
  before="$(git -C "$CLONE" rev-parse HEAD)"
  git -C "$CLONE" pull -q origin "$branch" >/dev/null 2>&1 || true
  up
  assert_contains "dirty checkout is not updated" "has local changes" \
    "$(cat "$STATE/update.log")"
  assert_eq "dirty checkout keeps its HEAD" "$before" "$(git -C "$CLONE" rev-parse HEAD)"
  git -C "$CLONE" checkout -q -- VERSION

  # 4. a diverged branch (local commit) is not merged or reset.
  printf 'local\n' > "$CLONE/LOCAL"
  git -C "$CLONE" add -A
  git -C "$CLONE" commit -qm local-only
  # Advance origin separately.
  other="$UP_SBX/other"
  git clone -q "$ORIGIN" "$other" 2>/dev/null
  git -C "$other" config user.name "Test"
  git -C "$other" config user.email "test@example.invalid"
  printf 'v3\n' > "$other/VERSION"
  git -C "$other" commit -qam v3
  git -C "$other" push -q origin "$branch"
  before="$(git -C "$CLONE" rev-parse HEAD)"
  up
  assert_contains "diverged checkout is left alone" "has diverged" \
    "$(cat "$STATE/update.log")"
  assert_eq "diverged checkout keeps its local commit" "$before" \
    "$(git -C "$CLONE" rev-parse HEAD)"

  # 5. the rate limit: a second run inside the interval does nothing.
  rm -f "$STATE/last-update-check"
  up
  n1="$(wc -l < "$STATE/update.log")"
  env -i HOME="$UP_SBX" PATH="/usr/bin:/bin" TERM=dumb \
    UPDATE_MARK="$STATE/mark" \
    ZYNU_CLAUDE_STATE_DIR="$STATE" ZYNU_CLAUDE_UPDATE_CONF="$STATE/update.conf" \
    ZYNU_CLAUDE_UPDATE_LOG="$STATE/update.log" \
    bash "$REPO/scripts/zynu-claude-update.sh"
  n2="$(wc -l < "$STATE/update.log")"
  assert_eq "second run inside the interval logs nothing" "$n1" "$n2"

  # 6. opt-out and unconfigured installs are silent no-ops.
  : > "$STATE/update.log"
  printf 'ZYNU_CLAUDE_AUTO_UPDATE=0\n' > "$STATE/update.conf"
  up
  assert_eq "auto-update=0 is a no-op" "0" "$(wc -l < "$STATE/update.log")"
  rm -f "$STATE/update.conf"
  up
  assert_contains "missing config is reported, not crashed on" "not configured" \
    "$(cat "$STATE/update.log")"

  rm -rf "$UP_SBX"
fi

# The wrapper must not run the updater when told not to, and must not fail when
# the updater is absent.
section "auto-update wiring"

if grep -q 'ZYNU_CLAUDE_NO_UPDATE' "$REPO/scripts/zynu-claude"; then
  pass "wrapper honours ZYNU_CLAUDE_NO_UPDATE"
else fail "wrapper ignores ZYNU_CLAUDE_NO_UPDATE"; fi
if grep -q 'zynu-claude-update.sh' "$REPO/install.sh"; then
  pass "installer ships the updater"
else fail "installer does not ship the updater"; fi
if grep -q 'write_update_conf' "$REPO/install.sh"; then
  pass "installer records the checkout"
else fail "installer does not record the checkout"; fi
if grep -q 'zynu-claude-update.ps1' "$REPO/windows/zynu-claude.ps1"; then
  pass "windows wrapper references the updater"
else fail "windows wrapper does not reference the updater"; fi

section "update and uninstall scripts"

for s in update.sh uninstall.sh; do
  if [[ -x "$REPO/$s" ]]; then pass "$s is present and executable"
  else fail "$s is present and executable" "missing or not executable"; fi
  if bash -n "$REPO/$s" 2>/dev/null; then pass "syntax: $s"
  else fail "syntax: $s" "$(bash -n "$REPO/$s" 2>&1)"; fi
done
# update.sh only ever fast-forwards; it must never reset or force.
if grep -q 'merge --ff-only' "$REPO/update.sh" &&
   ! grep -qE 'reset --hard|push --force' "$REPO/update.sh"; then
  pass "update.sh fast-forwards and never forces"
else
  fail "update.sh must fast-forward only" "a reset/force was found"
fi
# uninstall.sh must remove the whole state directory and the shell block.
if grep -q 'rm -rf -- "\$STATE_DIR"' "$REPO/uninstall.sh" &&
   grep -q 'MARKER_BEGIN' "$REPO/uninstall.sh"; then
  pass "uninstall.sh removes state and the shell PATH block"
else
  fail "uninstall.sh is incomplete" "state dir or shell block not handled"
fi

section "bundled skills"

skill_count="$(find "$REPO/skills" -type f -name SKILL.md 2>/dev/null | wc -l)"
[[ "$skill_count" -ge 10 ]] && pass "skills present ($skill_count)" \
  || fail "skills present" "expected at least 10 SKILL.md, found $skill_count"
# Every SKILL.md must open with YAML front matter and a name.
bad=0
while IFS= read -r f; do
  head -1 "$f" | grep -q '^---$' || { bad=$((bad+1)); continue; }
  grep -q '^name:' "$f" || bad=$((bad+1))
done < <(find "$REPO/skills" -type f -name SKILL.md 2>/dev/null)
[[ "$bad" -eq 0 ]] && pass "every SKILL.md has front matter and a name" \
  || fail "some SKILL.md is malformed" "$bad bad file(s)"
# The third-party notices must credit both MIT sources.
if grep -q 'the-book-of-secret-knowledge' "$REPO/THIRD-PARTY-NOTICES.md" &&
   grep -q 'security-audit-skill' "$REPO/THIRD-PARTY-NOTICES.md"; then
  pass "third-party notices credit both sources"
else
  fail "third-party notices miss a source" "attribution is required by MIT"
fi

section "browser engines"

if [[ -x "$REPO/scripts/zynu-browse" ]]; then pass "scripts/zynu-browse is executable"
else fail "scripts/zynu-browse is executable"; fi
if bash -n "$REPO/scripts/zynu-browse" 2>/dev/null; then pass "syntax: scripts/zynu-browse"
else fail "syntax: scripts/zynu-browse"; fi
# The router must know both engines.
for needle in OBSCURA BLADE zynu-browse; do
  grep -q "$needle" "$REPO/scripts/zynu-browse" || fail "zynu-browse mentions $needle"
done
# The installer ships the router and knows how to fetch obscura.
grep -q 'zynu-browse' "$REPO/install.sh" && pass "installer ships zynu-browse" \
  || fail "installer ships zynu-browse"
grep -q 'obscura-' "$REPO/install.sh" && pass "installer fetches obscura by asset name" \
  || fail "installer fetches obscura"
# The web-browsing skill must name both engines.
if grep -qi 'obscura' "$REPO/skills/browser/web-browsing/SKILL.md" &&
   grep -qi 'bladebro' "$REPO/skills/browser/web-browsing/SKILL.md"; then
  pass "web-browsing skill names both engines"
else
  fail "web-browsing skill names both engines" "a routing skill must know its options"
fi
# Every security skill must cross-reference the set.
missing=0
while IFS= read -r f; do
  grep -q 'The skill set' "$f" || missing=$((missing+1))
done < <(find "$REPO/skills" -name SKILL.md -not -path '*/security-audit/*' -not -path '*/web-browsing/*')
[[ "$missing" -eq 0 ]] && pass "security skills cross-reference the set" \
  || fail "security skills cross-reference the set" "$missing without the map"

section "website"

for page in index features skills commands install guide contact privacy terms; do
  [[ -f "$REPO/docs/$page.html" ]] && pass "docs/$page.html present" \
    || fail "docs/$page.html present"
done
[[ -f "$REPO/docs/assets/favicon.svg" ]] && pass "favicon present" || fail "favicon present"
# GitHub Pages serves docs/ from the repo root of the site; without .nojekyll
# it runs the content through Jekyll, which rewrites anything looking like a
# template.
[[ -f "$REPO/docs/.nojekyll" ]] && pass ".nojekyll present for Pages" \
  || fail ".nojekyll present for Pages" "Jekyll would process the site"
# The prose column must be centred, not pinned left, and carry the tool's own
# palette (pink accent, plum base) so the site and the CLI look like one product.
if grep -qE '^\.prose \{' "$REPO/docs/assets/site.css" &&
   awk '/^\.prose \{/,/\}/' "$REPO/docs/assets/site.css" | grep -q 'margin-inline: auto'; then
  pass "prose column is centred"
else
  fail "prose column is centred" ".prose needs margin-inline:auto"
fi
if grep -q -- '--accent: #ff8fd8' "$REPO/docs/assets/site.css" &&
   grep -q -- '--bg: #1b1426' "$REPO/docs/assets/site.css"; then
  pass "site uses the tool palette"
else
  fail "site uses the tool palette" "expected pink #ff8fd8 and plum #1b1426"
fi
if grep -q 'max-width: 760px' "$REPO/docs/assets/site.css"; then
  pass "mobile nav breakpoint present"
else
  fail "mobile nav breakpoint present" "the menu needs to reflow on a phone"
fi

# The landing page is a split hero with a provider strip and an honest
# does/does-not block, not one centred stack.
if grep -q 'land-hero-grid' "$REPO/docs/index.html" &&
   grep -q 'id="main"' "$REPO/docs/index.html" &&
   grep -q 'class="strip"' "$REPO/docs/index.html" &&
   grep -q 'What it does not' "$REPO/docs/index.html"; then
  pass "landing page has the split hero and diff block"
else
  fail "landing page has the split hero and diff block" "old single-stack hero"
fi
# Each page must fit the viewport; nothing may widen it past 100%.
if grep -q 'overflow-x: clip' "$REPO/docs/assets/site.css"; then
  pass "pages are clamped to the viewport width"
else
  fail "pages are clamped to the viewport width" "a wide child can widen the page"
fi

# Pages must fill the width with a real layout, not a thin column, and must not
# carry duplicate sections (one shipped twice before).
if grep -q 'class="wide"' "$REPO/docs/features.html" &&
   grep -q 'class="two"\|class="three"\|class="grid-3"' "$REPO/docs/features.html"; then
  pass "content pages use the wide layout"
else
  fail "content pages use the wide layout" "a thin column leaves half the page empty"
fi
dupes=0
while IFS= read -r f; do
  n="$(grep -oE '<h2[^>]*>[^<]+' "$f" | sort | uniq -d | wc -l)"
  (( n > 0 )) && { dupes=$((dupes+n)); echo "       duplicate heading in $f"; }
done < <(find "$REPO/docs" -name '*.html')
[[ "$dupes" -eq 0 ]] && pass "no duplicate section headings" \
  || fail "no duplicate section headings" "$dupes duplicate(s)"
# Grid children must be pinned so a wide <pre> cannot widen the page.
if grep -q 'min-width: 0' "$REPO/docs/assets/site.css"; then
  pass "grid children are pinned against overflow"
else
  fail "grid children are pinned against overflow" "a wide code block would widen the page"
fi

# No em dashes or emoji (a stated product constraint).
if LC_ALL=C grep -RIqP '\x{2014}|\x{1F300}-\x{1FAFF}|\x{2600}-\x{27BF}' "$REPO/docs" "$REPO/README.md" 2>/dev/null; then
  fail "site and README carry no em dashes or emoji" "one was found"
else
  pass "site and README carry no em dashes or emoji"
fi

# ---------------------------------------------------------------- summary ---

printf '\n%s== summary%s\n' "$c_b" "$c_0"
printf '  %spassed: %d%s\n' "$c_g" "$PASS" "$c_0"
(( FAIL )) && printf '  %sfailed: %d%s\n' "$c_r" "$FAIL" "$c_0"
(( SKIP )) && printf '  %sskipped: %d%s\n' "$c_y" "$SKIP" "$c_0"
printf '\n'

(( FAIL )) && exit 1
exit 0
