<div align="center">

<h1>Zynu-Claude</h1>

<p><strong>Claude Code, pointed at any provider. By Zynu.</strong></p>

<p>Same flags, same subcommands, same interactive UI as <code>claude</code>.<br>
It talks to Numes, NVIDIA, Groq, Logfare and the rest instead of Anthropic.</p>

<p>
<a href="https://github.com/izynu"><img alt="Zynu on GitHub" src="https://img.shields.io/badge/github-izynu-161b22?style=flat-square&logo=github"></a>
<a href="https://izynu.github.io/Zynu-Claude/"><img alt="Website" src="https://img.shields.io/badge/website-live-2ea043?style=flat-square"></a>
<a href="https://github.com/izynu/Zynu-Claude/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/izynu/Zynu-Claude?style=flat-square&color=2ea043"></a>
<a href="#install"><img alt="Platforms" src="https://img.shields.io/badge/platform-linux%20%7C%20macos%20%7C%20windows-555?style=flat-square"></a>
<a href="#providers"><img alt="Providers" src="https://img.shields.io/badge/providers-nine-555?style=flat-square"></a>
<a href="#bundled-skills"><img alt="Skills" src="https://img.shields.io/badge/skills-ten-555?style=flat-square"></a>
<a href="#two-browser-engines"><img alt="Browsers" src="https://img.shields.io/badge/browsers-two-555?style=flat-square"></a>
</p>

</div>

<p align="center">
  <img src="docs/hero.svg" alt="A terminal session: zynu-claude selects a provider, picks a model, and starts a proxied session" width="820">
</p>

---

## What it is

A drop-in replacement for `claude`. Every flag and subcommand passes through untouched:

```bash
zynu-claude                                  # interactive session
zynu-claude --dangerously-skip-permissions   # any claude flag works
zynu-claude -p "explain this function"       # non-interactive
zynu-claude mcp list                         # any claude subcommand works
zynu-claude mcp add demo -- npx -y some-mcp  # arguments pass through untouched
```

The wrinkle is the protocol. **OpenAI-compatible providers speak the Chat Completions
API; Claude Code speaks only the Anthropic Messages API.** Such a provider deliberately
has no `/v1/messages` route, so pointing `ANTHROPIC_BASE_URL` at it gives a 404 on every
turn. `zynu-claude` therefore runs one small proxy per provider for the session, points
one `claude` process at it, and stops it when the session ends.

For an OpenAI provider the proxy translates both ways. For a native-Anthropic provider it
passes the request through unchanged. In both cases it absorbs rate limits and transient
errors, so the session sees a reply rather than a wall.

```
  Claude Code  Anthropic Messages   zynu-claude proxy   Chat Completions   provider   the model you picked
  zynu-claude                       (127.0.0.1, one per session)            (one key)
```

| Provider | Kind | What the proxy does |
|---|---|---|
| Numes, NVIDIA, Groq | OpenAI | Translates messages, tools and streaming |
| Logfare, Coarena, TokenHarbor, OpenRouter, Kenari, Crowllm | Native | Passes through, absorbs rate limits |

There is no system-wide daemon, no config file and no shell-profile mutation. The proxy
is a child of the wrapper, listens on loopback only, and is killed when `claude` exits. A
plain `claude` in another terminal is untouched.

## The Zynu look

Zynu-Claude draws Claude Code with `dark-ansi`, so every accent, tool glyph and
selection takes its colour from your terminal's 16-colour palette instead of Claude
Code's hardcoded one.

```bash
./install.sh --theme      # writes the pink/purple palette into Terminator,
                          # xfce4-terminal or kitty (backs up what it changes)
```

The palette is pink and violet on a deep plum base:

| Slot | Colour | Used for |
|---|---|---|
| background | `#241b2f` | deep plum, not grey |
| mag / bright-mag | `#ff8fd8` / `#ffb3e6` | the accent, tool glyphs, selections |
| blue / bright-blue | `#b388ff` / `#c9a7ff` | secondary accents |
| red / bright-red | `#ff5c8a` / `#ff89ad` | errors, still unmistakably red |
| green | `#a2e8c8` | confirmations, kept mint so "ok" never reads as pink |
| foreground | `#f6e6f4` | warm off-white |

`--theme` is opt-in because it rewrites your terminal's colours, which is a change to
your whole desktop rather than to this tool. Zynu-Claude works without it, it just uses
whatever palette the terminal already has. Override the theme per run with
`ZYNU_CLAUDE_THEME`.

## Providers

Pick one from the menu when you run `zynu-claude`, or pin one with its shim.

| Provider | Kind | Key variable | Shim |
|---|---|---|---|
| Numes | OpenAI (proxy) | `NUMES_API_KEY` | `zynu-numes` |
| NVIDIA | OpenAI (proxy) | `NVIDIA_API_KEY` | `zynu-nvidia` |
| Groq | OpenAI (proxy) | `GROQ_API_KEY` | `zynu-groq` |
| Coarena | native Anthropic | `COARENA_API_KEY` | `zynu-coarena` |
| TokenHarbor | native Anthropic | `TOKENHARBOR_API_KEY` | `zynu-tokenharbor` |
| OpenRouter | native Anthropic | `OPENROUTER_API_KEY` | `zynu-openrouter` |
| Kenari | native Anthropic | `KENARI_API_KEY` | `zynu-kenari` |
| Crowllm | native Anthropic | `CROWLLM_API_KEY` | `zynu-crowllm` |
| Logfare | native Anthropic | `LOGFARE_API_KEY` | `zynu-logfare` |

Keys go in one file, `~/.config/zynu-claude/api-keys.env` (mode 600), or the
provider's conventional variable can be exported. A key typed at the prompt is
cached per provider in `~/.local/share/zynu-claude/<provider>.key`.

### Free-only, and providers with no free tier

`f` in the model picker toggles **free-only** (models priced $0 in and $0 out).
That preference is remembered across launches *and across providers*. Coarena and
Groq publish priced catalogs with no free ids, so with free-only on the list comes
up empty, the wrapper then names the cheapest model and its price and asks
`start a session on the paid catalogue for THIS run only?`. Answering `y` proceeds
without changing the saved setting; anything else exits and you can pick another
provider. Nothing is billed without that confirmation.

## Numes

[Numes](https://numes.ai) is a marketplace for AI inference: independent providers
serve the models, and you call all of them through one OpenAI-compatible endpoint with
one key. Pricing is per token and charged against a prepaid balance in the key's chosen
currency (USD or BTC).

Not every model is paid. The catalogue currently lists **six genuinely free,
tool-capable models**, `$0` input and `$0` output:

| Model id | Name | Context |
|---|---|---|
| `deepseek/deepseek-v4.1-flash` | DeepSeek V4.1 Flash | 1M |
| `moonshotai/kimi-k3.1-pro` | Kimi K3.1 Pro | 1M |
| `nvidia/nemotron-3-ultra-550b-a55b` | Nemotron 3 Ultra | 200k |
| `dealignai/deepseek-v4.1-flash-uncensored-fp8` | DeepSeek V4.1 Flash Uncensored FP8 | 1M |
| `dealignai/glm-5.3-flash-uncensored-fp8` | GLM 5.3 Flash Uncensored FP8 | 1M |
| `dealignai/glm-5.3-uncensored-fp8` | GLM 5.3 Uncensored FP8 | 1M |

The model picker prints each model's price beside its name and lists free models first,
so the distinction is visible rather than implied. It defaults to the free DeepSeek
V4.1 Flash. `ZYNU_CLAUDE_FREE_ONLY=1` narrows the list to those $0 models.

"Free" here means a `$0` token price, not an unlimited account: paid models draw down
the key's balance, and the picker prints the remaining budget from `GET /key` above the
list. If the balance is exhausted, paid models fail with a 402 while free models keep
working.

### Get a Numes key

1. Create one at [numes.ai/dashboard/keys](https://numes.ai/dashboard/keys). Pick its
   currency (USD or BTC), it cannot be changed later.
2. Either paste it at the first prompt, it is cached at
   `~/.local/share/zynu-claude/numes.key` (mode 600), or export `NUMES_API_KEY=sk-…`
   and keep it in your shell profile.
3. Pin a model with `ZYNU_CLAUDE_MODEL=deepseek/deepseek-v4.1-flash` to skip the picker.

The key is asked for **once**. After that every run reads the cached copy. A key from
the environment is never written to disk.

### What a run actually does

Seven steps, in order. Each one exists because of something a provider does differently
from Anthropic, and each is worth knowing when something goes wrong. Numes is used as
the example; the flow is the same for every OpenAI-compatible provider.

**1. The API root is `https://api.numes.ai/api/v1`.**

Chat lives at `/chat/completions`; key metadata at `/key`; the catalogue at `/models`.
There is no Anthropic Messages route. That is why the wrapper starts the translation
proxy rather than exporting the upstream URL directly.

**2. The key is validated against `/key`, not `/models`.**

`/key` is the credential probe: it answers `401` for a bad key and `200` for a good one,
and it carries the key's limit, remaining balance and usage. The catalogue is a second
request because it is a different thing, `/key` carries the budget, `/models` carries
the lineup. (`/credits` exists too, but it requires a *management* key, not an inference
key.)

**3. The catalogue is filtered to models that can drive Claude Code.**

The wrapper fetches
`/models?output_modalities=text&supported_parameters=tools&sort=pricing-low-to-high`.
Claude Code is entirely tool-driven: a model without tool calling can answer prose but
cannot read files, run commands or edit code. Filtering on `tools` keeps unusable rows
out of the picker; sorting by price puts the free models at the top. If a key can see no
tool-capable model, the wrapper retries unfiltered and warns.

**4. A model is chosen, and the choice is remembered.**

The picker shows the model id, display name, price and context length, and defaults to
last session's model when the catalogue still lists it. A fresh install starts on
`deepseek/deepseek-v4.1-flash`. `ZYNU_CLAUDE_MODEL` skips the picker entirely, which is
what a script wants.

**5. A session settings file puts every model in `/model`.**

Claude Code's built-in `/model` list knows nothing about the catalogue's ids. The wrapper
writes a `modelPicker` file and passes it with `--settings`, so `/model` lists **every
model in the catalogue** under its real name, for that session only.

**6. The local proxy starts on a free loopback port.**

It is
[`scripts/zynu-claude-proxy`](scripts/zynu-claude-proxy), a stdlib-only Python
program. It translates system prompts, user/assistant turns, images, `tool_use` /
`tool_result` blocks, tool schemas, `tool_choice`, `max_tokens`, sampling parameters and
streaming SSE. Tool calls are native: the providers support them, so there is no
prompt-emulated tool protocol to drift. The wrapper reads the port from a private file,
health-checks it, and passes `--parent-pid` so the proxy exits if the wrapper is killed.

**7. `claude` runs with `ANTHROPIC_*` scoped to that process, then the proxy stops.**

Nothing is written to your shell profile, and nothing is exported globally. When
`claude` exits its status is passed through unchanged, the proxy is stopped and the
port file is removed.

### Switching models with `/model`

`/model` inside Claude Code lists Claude Code's built-in lineup, which knows nothing
about the catalogue's ids. `zynu-claude` fixes that by writing a `modelPicker` settings
file and passing it with `--settings`, so `/model` lists every model under its real
name:

```
/model
  → DeepSeek V4.1 Flash, Kimi K3.1 Pro, GPT-6 Luna, Claude Opus 5.5,
    Gemini 4 Argon, Mistral Nemo, …
```

Four details worth knowing:

* **Nothing is written to `~/.claude/settings.json`.** These models only exist while
  routed through the provider, so a plain `claude` in another terminal must not inherit
  them. The file lives at `~/.local/share/zynu-claude/claude-settings.json`.
* **Your own `--settings` wins.** If you pass one, the wrapper steps aside and says so.
* **`ZYNU_CLAUDE_NO_PICKER=1`** turns the whole thing off, including on a machine that
  has already run once and left a settings file behind.
* **The proxy honours the id.** A `/model` pick containing `/` (every catalogue id) is
  sent upstream as-is. Anthropic tier names Claude Code invents for background calls are
  mapped to the session's model, because the provider has no such ids.

Claude Code's own gateway discovery (`CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY=1`) is
*not* used, deliberately: it keeps only ids containing `claude` or `anthropic`, which
would hide every non-Claude model, most of the catalogue.

### The context window, and why it needs two settings

This is the least obvious part of the integration, and getting it wrong is silent until
a long session dies.

Claude Code ships a catalog of the models it knows. Every catalogue id, including
`anthropic/claude-opus-5.5`, which is not the id Claude Code knows, is **not in that
catalog**. For an unknown model Claude Code does not refuse to run; it guesses, and its
guess is a **1M-token window**. Several models are **128k** or **200k**. That
guess is too generous, and the consequence is not cosmetic: auto-compact waits for 1M
tokens of history before it fires, so the request hits the model's real limit and
**400s on length long before compaction ever runs**. The session dies instead of
compacting.

On top of that, every run printed a warning:

```
Claude Code doesn't recognize the model "deepseek/deepseek-v4.1-flash", so it assumes a
context window of 1m tokens.
```

Two separate settings fix the two separate halves of this, and **neither one alone is
enough**:

| Setting | What it fixes | What it does not |
|---|---|---|
| `behavesAs` on the `modelPicker` row | the warning, and the client-side handling (prompt profile, capability and effort defaults) | the window, it inherits the borrowed model's 200k |
| `CLAUDE_CODE_AUTO_COMPACT_WINDOW` | the window Claude Code actually plans against | the warning |

So the wrapper does both. Every row gets `"behavesAs": "claude-sonnet-4-5"`, a stable
id, and the closest match for a general tool-calling model, and
`CLAUDE_CODE_AUTO_COMPACT_WINDOW` is set to the **catalog's own `context_length`** for
the model you picked, not to a number hardcoded in the wrapper. If a provider changes a
model's window, the wrapper follows it on the next run.

Claude Code caps the value it accepts at 1,000,000 and warns above it, so the wrapper
clamps a larger catalogue figure (some models advertise 1,048,576) to 1M. Only
the last 48k of those models goes unused, and the session stays quiet.

`CLAUDE_CODE_MAX_CONTEXT_TOKENS` is *not* the lever here, though it looks like one. It
silences the prose but leaves the 1M assumption in place and still emits the
`[claude-code:unrecognized_model]` telemetry line.

The result is a session that is quiet and correctly bounded:

```
$ zynu-claude -p "/context"
## Context Usage
**Model:** deepseek/deepseek-v4.1-flash
**Tokens:** 20.5k / 1M (2%)
```

### The default model

A fresh install starts on **DeepSeek V4.1 Flash** (`deepseek/deepseek-v4.1-flash`), a
free, tool-capable 1M-context entry. It is a speed and cost choice: the model is `$0` in
and `$0` out. For heavier agentic work, `/model` to `anthropic/claude-sonnet-5.5` or
`anthropic/claude-opus-5.5`, which draw on the account balance.

### Keys from other providers are refused

A key from a provider this key cannot belong to cannot work, and sending it to the
provider would read as "your key is broken". The wrapper names the real reason instead:

| Situation | What happens |
|---|---|
| `ZYNU_CLAUDE_API_KEY` holds a `coa_…` key | refused, that is a Coarena key, not a Numes one |
| `ZYNU_CLAUDE_API_KEY` holds a `lfa_…` key | refused, that is a Logfare app ID, not an API key |
| `ZYNU_CLAUDE_BASE_URL` names an unsupported route | refused, with the reason |
| No key anywhere, terminal available | prompts once, then caches it |
| No key anywhere, no terminal | exits 2 and names `NUMES_API_KEY` |

### The translation proxy

`zynu-claude` is self-contained. The provider directory's `zynu-claude-proxy` is the
only external process it needs, it ships in the repo, and the installer puts it beside
the wrapper. There is no separate gateway, no extra pip install, and no config file
outside the repo: the wrapper owns every route it uses.

---

## Bundled skills

Ten skills ship with the package and install by default into Claude Code's skills
directory (`~/.claude/skills`). Every entry in the source catalogue was read and
scored; the best per category are kept, and each skill names the others so a task
that spans phases uses the whole set:

| Category | Skill | Covers |
|---|---|---|
| `reconnaissance` | security-recon | Subdomain enumeration, DNS, live hosts, HTTP fingerprinting |
| `web-application` | web-security-testing | Injection, XSS, access control, CORS, auth |
| `network-security` | network-security | Ports, services, packet capture, TLS posture |
| `host-hardening` | host-hardening | Sudo, permissions, rootkits, audit logging |
| `binary-analysis` | binary-analysis | Disassembly, debugging, fuzzing, crash triage |
| `payloads-and-wordlists` | payloads-wordlists | Payload lists, wordlists, exploit references |
| `containers-and-cloud` | containers-cloud | Container, orchestration and cloud security |
| `practice-labs` | practice-labs | Deliberately vulnerable apps and CTFs |
| `browser` | web-browsing | Live pages through Obscura or Bladebro |
| `audit-workflow` | security-audit | A full six-phase audit: recon, hunting, validation, reporting |

The security skills are built from trimstray/the-book-of-secret-knowledge and
cloudflare/security-audit-skill (both MIT), credited in `THIRD-PARTY-NOTICES.md`.
`install.sh` installs them; `--no-skills` skips them; `uninstall.sh` removes them
by name.

---

## Two browser engines

The `web-browsing` skill and the `zynu-browse` command front two engines, and pick
the cheaper one that still works:

| Engine | What it is | Reach for it when |
|---|---|---|
| **Obscura** | A Rust engine that runs JavaScript in V8 with no Chromium process | Reading many pages, static extraction, speed and cost |
| **Bladebro** | Drives a real Chromium over the DevTools protocol | Clicks, forms, signed-in sessions, JavaScript only a full browser runs |

```bash
zynu-browse read https://example.com          # Obscura: fast read
zynu-browse scrape https://a.example ...      # Obscura: many at once
zynu-browse interact https://example.com      # Bladebro: open a real browser
zynu-browse act e5 click                      # Bladebro: interact
zynu-browse which                             # which engines are installed
```

---

## Install

<table>
<tr><th align="left">Linux · macOS · WSL</th><th align="right">Windows</th></tr>
<tr><td>

<pre><code>git clone &lt;this repo&gt; zynu-claude
cd zynu-claude
./install.sh</code></pre>

</td><td>

<pre><code>git clone &lt;this repo&gt; zynu-claude
cd zynu-claude\windows
win-install.bat</code></pre>

</td></tr>
</table>

That's it. Open a new terminal and run `zynu-claude`.

The installer does not ask for a key, it installs the command and the translation
proxy, records the checkout for auto-update, and leaves everything else alone. Run
`zynu-claude` and it asks for a key once, then caches it (see [Numes](#numes)).

### Which installer do I run?

| Installer | Platform | What it sets up | Run it with |
|---|---|---|---|
| `install.sh` | Linux · macOS · WSL | the `zynu-claude` command, its proxy and its per-provider shims | `./install.sh` |
| `windows\win-install.bat` | Windows | the same command, proxy and shims | `win-install.bat` |

> **On Windows, `win-install.bat` is the entry point**, it forwards every flag to
> `win-install.ps1`, which holds the logic. It is a `.bat` so it can be double-clicked
> and so it still runs when the machine's execution policy would refuse a bare `.ps1`.

---

## Requirements

`zynu-claude` needs `claude`, `bash`, `curl`, `base64` and **Python 3.8+**. The installer
checks for each and offers to install anything missing. **Nothing is installed without
you answering `y`.**

| Tool | If missing |
|---|---|
| `bash`, `curl`, `base64` | required, the installer reports and exits |
| `python3` 3.8+ | required for the translation proxy, the installer reports the platform's install command |
| Claude Code (`claude`) | offers `curl -fsSL https://claude.ai/install.sh \| bash` |

**Python is part of the route, not an optional extra.** Claude Code itself does not need
Python; the translation proxy does. On a machine without Python the CLI cannot complete a
turn, so the installer treats a missing `python3` as a failed prerequisite rather than a
note. Windows requires Python 3.8+ too (the installer offers
`winget install Python.Python.3.12`).

Claude Code uses Anthropic's official installer rather than `npm install -g`: no Node
dependency, and it sets up the launcher and shell integration itself. It is run
**without sudo**, it installs under `$HOME` and exits with an explicit error if it
detects sudo, so running it under sudo would guarantee failure.

<details>
<summary><b><code>zynu-claude: command not found</code> right after installing</b></summary>

The installer is a subprocess and cannot change the `PATH` of the shell that launched it.
A new terminal picks up `~/.local/bin` automatically; to fix the shell you are already in:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

(`hash -r` will not help, it clears bash's command-lookup cache and never adds a
directory to `PATH`.)

</details>

### What it puts where

| Path | Purpose |
|---|---|
| `~/.local/bin/zynu-claude` | the command |
| `~/.local/bin/zynu-claude-proxy` | the per-session proxy: translates for OpenAI providers, passes through for native ones, absorbs rate limits |
| `~/.local/bin/zynu-<provider>` | one shim per provider, so a session can skip the menu |
| `~/.local/bin/zynu-claude-update.sh` | background self-updater (also runnable by hand) |
| `~/.local/share/zynu-claude/<provider>.key` | your provider key, cached after the first prompt (mode 600) |
| `~/.local/share/zynu-claude/claude-settings.json` | the `modelPicker` file that puts the whole catalogue in `/model` (mode 600) |
| `~/.local/share/zynu-claude/last-model` | the model you picked last time, the picker's default |
| `~/.local/share/zynu-claude/<provider>-proxy.log` | what the translation proxy said (rotated at 256 KB) |
| `~/.local/share/zynu-claude/update.conf` | which checkout and branch the updater tracks |
| `~/.local/share/zynu-claude/update.log` | what the updater did, last few hundred KB |
| `~/.local/share/zynu-claude/` | install state + backups (mode 700) |
| `~/.claude/skills/<category>/<skill>/` | the bundled skills (one directory per skill) |

Anything it would overwrite is backed up first, under
`~/.local/share/zynu-claude/backups/<timestamp>/`.

### Installer flags

```
./install.sh                install
./install.sh --dry-run      print every action, change nothing
./install.sh --uninstall    remove what the installer created
./install.sh --force        overwrite files you have hand-edited (still backs up)
./install.sh --no-rc        don't touch ~/.bashrc
./install.sh --no-skills    don't install the Claude Code skills
./install.sh --theme        also write the Zynu pink/purple palette into your terminal
```

Re-running `install.sh` is safe and idempotent: it compares file contents and skips
anything already up to date.

`--uninstall` removes the files it installed, but **only if you haven't edited them**.
Your cached provider keys and `/model` settings are yours and stay put.

### Updating and removing

Two scripts beside the installer handle the rest of the lifecycle:

```
./update.sh            fetch, fast-forward, and reinstall now
./update.sh --check    say whether an update exists, change nothing
./uninstall.sh         remove everything it installed
./uninstall.sh --keep-keys   keep your cached provider keys
```

`update.sh` is the manual counterpart to the background self-updater. It fast-forwards
only, leaves a dirty or diverged checkout alone, and re-installs from the updated code.
`uninstall.sh` removes the command, the proxy, the shims, the bundled skills (by name,
so a skill you installed yourself stays), the state directory and the shell PATH block.
An edited file is reported and left in place unless you pass `--force`.

### The shell config

The installer adds exactly one thing to `~/.bashrc`: a small marker block that puts
`~/.local/bin` on `PATH`. It writes no `ANTHROPIC_*` export and rewrites nothing else.
If your shell already exports an `ANTHROPIC_*` variable, that is reported (never
changed), `zynu-claude` overrides it for its own process only.

### Auto-update

`zynu-claude` keeps itself current. Each time it starts, it launches
`zynu-claude-update.sh` **in the background** and then hands off to `claude` immediately -
the updater can never delay, block or fail a session. It costs a fork, and the health
check is unaffected.

The updater is deliberately conservative:

| Rule | Why |
|---|---|
| At most once an hour | a fetch on every invocation would be noise |
| Locked | two sessions starting at once cannot update together |
| Clean checkout only | a dirty tree is reported and skipped, never stashed |
| Fast-forward only | never `reset`, `force` or merge; a diverged branch is left alone |
| `--no-venv --no-rc` | no surprise downloads, no rewriting your shell config |
| Never restarts a running session | a running session keeps its proxy and config |

It only works from a git checkout on a named branch, an unpacked tarball has nothing to
pull from, and the installer records `auto-update: disabled` in that case. Point it at a
different checkout by re-running `./install.sh` from that checkout.

```bash
zynu-claude-update.sh          # update now, ignoring the interval
```

Configure or disable it with environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `ZYNU_CLAUDE_NO_UPDATE` | `0` | set to `1` to never auto-update |
| `ZYNU_CLAUDE_UPDATE_INTERVAL` | `3600` | seconds between checks (`0` = every run) |
| `ZYNU_CLAUDE_UPDATE_FORCE` | `0` | set to `1` to ignore the interval |
| `ZYNU_CLAUDE_UPDATE_TIMEOUT` | `20` | seconds allowed for `git fetch` |

The log is at `~/.local/share/zynu-claude/update.log` (rotated at 256 KB). Every outcome -
updated, already current, dirty, diverged, fetch failed, is a line there.

---

## Windows

Windows gets its own installer under `windows/`. It is **native**, no WSL, no Git Bash,
no Node, and no Administrator rights.

`zynu-claude` routes to the same providers here too. The same Python translation proxy is
installed beside the wrapper (`zynu-claude-proxy.py`), so **Python 3.8+ is
required**.

It installs the same `zynu-claude` command you get on Linux, into
`%USERPROFILE%\.local\bin`:

```bat
zynu-claude                                  :: interactive session
zynu-claude --dangerously-skip-permissions   :: any claude flag works
zynu-claude -p "explain this function"       :: non-interactive
zynu-claude mcp list                         :: any claude subcommand works
```

The command works identically from `cmd.exe` and from PowerShell. Every argument is
forwarded to `claude.exe` untouched, and its exit code passes through, so
`zynu-claude -p "x" && next-step` behaves the way you'd expect.

### Windows flags

```
win-install.bat                 install the CLI
win-install.bat -DryRun         print every action, change nothing
win-install.bat -Force          overwrite hand-edited files (backed up first)
win-install.bat -Uninstall      remove what the installer created
```

Start with `-DryRun` to review every action before anything changes.

Same guarantees as the Linux installer: it backs up anything it would overwrite,
compares contents so a re-run is a no-op, and never rewrites your shell profile beyond
the PATH entry.

Windows gets the same auto-update as Linux: `zynu-claude` starts
`zynu-claude-update.ps1` in a hidden background process and hands off immediately. It
reads `%USERPROFILE%\.local\share\zynu-claude\update.json`, writes its log to
`...\update.log`, and runs `win-install.bat` after a fast-forward. Run
`zynu-claude-update` (the `.cmd` shim) to update by hand, or set `ZYNU_CLAUDE_NO_UPDATE=1`
to disable it.

### Windows requirements

| Tool | If missing |
|---|---|
| Python 3.8+ | required for the translation proxy; offers `winget install Python.Python.3.12` |
| Claude Code | offers Anthropic's native installer, `irm https://claude.ai/install.ps1 \| iex` |

Claude Code on Windows needs **no** WSL, Node, or Administrator rights. It installs to
`%USERPROFILE%\.local\bin\claude.exe`. [Git for Windows](https://git-scm.com/downloads/win)
is optional, Claude Code only needs it for its Bash tool.

`install.sh` at the repo root remains the Linux/macOS/WSL installer and is unchanged.

---

## Configuration

`zynu-claude` takes no flags of its own, every argument goes to `claude`. Configure it
through environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `ZYNU_CLAUDE_API_KEY` | (unset) | your key; skips the prompt and is never cached (`NUMES_API_KEY` works too) |
| `ZYNU_CLAUDE_MODEL` | `deepseek/deepseek-v4.1-flash` | pin a model id to skip the picker |
| `ZYNU_CLAUDE_BASE_URL` | `https://api.numes.ai/api/v1` | the API root; naming an old provider is refused |
| `ZYNU_CLAUDE_BIN` | `claude` on `PATH` | which claude to run |
| `ZYNU_CLAUDE_STATE_DIR` | `~/.local/share/zynu-claude` | cached key, last pick and the settings file |
| `ZYNU_CLAUDE_NO_PICKER` | `0` | set to `1` to leave `/model` alone (and stop passing `--settings`) |
| `ZYNU_CLAUDE_NO_UPDATE` | `0` | set to `1` to never auto-update |
| `ZYNU_CLAUDE_FREE_ONLY` | `0` | set to `1` to offer only `$0` input/output models |
| `ZYNU_CLAUDE_PROXY_URL` | (unset) | use an existing translation proxy at this URL instead of starting the bundled one |
| `ZYNU_CLAUDE_PROXY_BIN` | beside the wrapper | the translation proxy to run |
| `ZYNU_CLAUDE_PYTHON` | `python3`/`python` | the interpreter for the proxy |

`zynu-claude` also sets two variables for the `claude` process it starts, both derived
from the catalog rather than hardcoded: `CLAUDE_CODE_AUTO_COMPACT_WINDOW` (the model's
real `context_length`, clamped to Claude Code's 1M ceiling) and, inside the settings
file, `behavesAs` on each row. See
[the context window](#the-context-window-and-why-it-needs-two-settings).

Scripted use, no prompts at all:

```bash
NUMES_API_KEY=sk-… ZYNU_CLAUDE_MODEL=deepseek/deepseek-v4.1-flash \
  zynu-claude -p "explain this function"
```

With `ZYNU_CLAUDE_FREE_ONLY=1`:

```bash
NUMES_API_KEY=sk-… ZYNU_CLAUDE_FREE_ONLY=1 zynu-claude
```

---

## Troubleshooting

**It asks for a Numes API key.**
That is the first-run prompt. Paste a key from
[numes.ai/dashboard/keys](https://numes.ai/dashboard/keys) and it is cached at
`~/.local/share/zynu-claude/numes.key` (mode 600), you are not asked again.

**It exits 2 saying there is no terminal to ask on.**
Prompts need a TTY. In a script, CI or a piped install, say what you want up front:
`NUMES_API_KEY=sk-… ZYNU_CLAUDE_MODEL=deepseek/deepseek-v4.1-flash`.

**`python3 is required for the translation proxy.`**
Numes is OpenAI-compatible; Claude Code is Anthropic-only. The translation layer is
Python. Install Python 3.8+ (`sudo apt install python3`, `sudo pacman -S python`,
`sudo dnf install python3`), or set `ZYNU_CLAUDE_PYTHON`.

**`that is a Coarena key (coa_…)` / `that is a Logfare app ID (lfa_…)`.**
`ZYNU_CLAUDE_API_KEY` (or the cached key) holds a key of the wrong shape for the route it
would be sent to. It cannot work there, so it is refused rather than sent and reported as
a bad key. Use the provider's own variable (see [Providers](#providers)).

**`Numes rejected ZYNU_CLAUDE_API_KEY (HTTP 401)` / `Rotate it at …`.**
The key is wrong, revoked, or belongs to a different Numes deployment. Create a new one
at [numes.ai/dashboard/keys](https://numes.ai/dashboard/keys).

**`Numes cannot fund this request: the account is on a funding hold.`**
A 402 from Numes. Add credits at [numes.ai/dashboard/billing](https://numes.ai/dashboard/billing),
or choose a free model (`ZYNU_CLAUDE_FREE_ONLY=1`).

**`no Numes endpoint could serve this model with the requested features.`**
A 503. The model may be unavailable, or the endpoint may not support tool calling. Pick
another tool-capable model from the picker; the catalogue moves.

**The translation proxy did not start.**
The wrapper prints the tail of `~/.local/share/zynu-claude/<provider>-proxy.log`. The usual
causes are a missing/too-old Python, a missing proxy file after an upgrade (re-run
`./install.sh`), or a port problem. Run the proxy by hand to see its stderr:

```bash
python3 ~/.local/bin/zynu-claude-proxy --port 0 --upstream https://api.numes.ai/api/v1
```

**`/model` does not list the models.**
Either you passed your own `--settings` (the wrapper steps aside and says so), or
`ZYNU_CLAUDE_NO_PICKER=1` is set. Check
`~/.local/share/zynu-claude/claude-settings.json` exists and is valid JSON.

**It prints `Claude Code doesn't recognize the model "…"`.**
That warning means a `behavesAs` row did not reach Claude Code, usually because you
passed your own `--settings`, which replaces the wrapper's file wholesale. The session
still works, but Claude Code is assuming a 1M-token window instead of the model's real
one, so a long session will 400 on length before auto-compact fires. Either drop your
`--settings` or add `behavesAs` to your own `modelPicker` rows.

**A long session dies with a length error instead of compacting.**
Same cause: the window Claude Code planned against was too large. Check that
`CLAUDE_CODE_AUTO_COMPACT_WINDOW` is set in the session (`/context` shows the window it
is using) and that the catalog still advertises a `context_length` for the model.

**It warns `ignoring inherited ANTHROPIC_BASE_URL=...`.**
Your shell exports an `ANTHROPIC_BASE_URL`, often another tool's profile, a leftover
proxy, or Coarena. `zynu-claude` replaces it for its own process only, so plain `claude`
is unaffected. The warning is informational; drop the export to silence it.

**`zynu-claude -p "x"` output won't pipe into `jq`.**
All of `zynu-claude`'s own diagnostics go to stderr, so stdout stays clean:

```bash
zynu-claude -p "hi" --output-format json 2>/dev/null | jq .
```

**Windows: `... is not digitally signed. You cannot run this script on the current system.`**
Windows is refusing the script on execution policy. Run the `.cmd`/`.bat` next to it
instead of the `.ps1` by name, `win-install.bat`, `zynu-claude.cmd`,
`zynu-claude-update.cmd`. Each passes `-ExecutionPolicy Bypass` for its own invocation
only, so your machine's policy is never changed. Invoking `.\some-script.ps1` directly
skips that bypass and is subject to whatever policy applies.

If a `.cmd` shim is *also* refused, the policy is set by **Group Policy**, which
overrides the command-line bypass, PowerShell's own documentation is explicit that the
session policy "doesn't take precedence over the execution policy set by using a Group
Policy." Check with:

```powershell
Get-ExecutionPolicy -List
```

A non-`Undefined` value in `MachinePolicy` or `UserPolicy` means Group Policy owns it and
only an administrator can change it.

Files that arrived in a downloaded ZIP also carry the mark-of-the-web, which
`RemoteSigned` refuses even for unsigned local scripts. `Unblock-File .\script.ps1`
clears that. A `git clone` never sets it in the first place.

**Windows: `win-install.bat` dies with `Missing closing '}'` or `Unexpected token`.**
Windows PowerShell 5.1 reads a BOM-less `.ps1` using the machine's ANSI codepage, not
UTF-8. A character like an em dash is three UTF-8 bytes, and `0x94` decodes to a curly
quote that PowerShell accepts as a string terminator, so one character inside a string
ends it early, desynchronises every quote after it, and the parser reports a brace error
hundreds of lines from the real cause. `cmd.exe` misreads its own files the same way.
Everything under `windows/` is therefore kept pure ASCII, which `tests/run-tests.sh`
enforces.

---

## Notes for maintainers

**The translation proxy is load-bearing, not a convenience.** Numes has no
`/v1/messages` route (it answers 404), so there is no direct `ANTHROPIC_BASE_URL` that
works. `scripts/zynu-claude-proxy` must translate messages, tools, tool results,
streaming SSE, errors and usage. The unit/integration tests in
`tests/test-proxy-engine.py` cover each direction; run them directly with
`python3 tests/test-proxy-engine.py`.

**Tool calls are native.** The OpenAI-compatible providers support `tools` and emit
`tool_calls`, so the proxy must not fall back to prompt-emulated tool markup. Claude Code
is entirely tool-driven; a model that cannot call tools cannot drive it. The catalogue
query filters on `supported_parameters=tools` for exactly that reason.

**Prices are decimal strings, per token.** The picker multiplies by 1,000,000 for
display. Do not convert them to floating point and back when displaying the free/paid
distinction: `0` in both fields is the only definition of "free", and rounding a tiny
paid price to `$0.00` would lie.

**`ANTHROPIC_API_KEY=""` is load-bearing.** Claude Code prefers
`ANTHROPIC_AUTH_TOKEN` (sent as `Authorization: Bearer`) and falls back to
`ANTHROPIC_API_KEY` (`x-api-key`). The fallback check is a truthiness test, so an empty
string means the auth token wins, and it also clears any real `ANTHROPIC_API_KEY`
inherited from the shell. Deleting that line breaks authentication.

**The package is self-contained.** There is no external proxy library, no gateway, no
external config directory and no credential profile to place. Anything that reintroduces one contradicts
the design: the wrapper starts one proxy per provider, and the proxy either translates
for an OpenAI provider or passes through for a native-Anthropic one.

**An old virtualenv is never shipped and is cleaned up on upgrade.** The previous
build helper is gone; `--uninstall` still removes a virtualenv that an older version left
behind, keyed on its marker file, so an upgrade is clean.

**The Numes key is not shipped and must never be.** It is cached at
`~/.local/share/zynu-claude/numes.key` (mode 600) and only read from there or from
`NUMES_API_KEY` / `ZYNU_CLAUDE_API_KEY`. The repository's tests run against a stub key and
a fake upstream.

**Line endings are pinned in `.gitattributes`.** Git for Windows defaults to
`core.autocrlf=true`, which would rewrite the bash scripts on checkout and make their
shebangs unrunnable. The repo is pinned to LF and `.bat`/`.cmd` are handed CRLF for
cmd.exe's parser.

**The `windows/` scripts must stay pure ASCII.** Both shims invoke `powershell`, which
on Windows is 5.1, not `pwsh` 7, and 5.1 decodes a BOM-less script with the ANSI
codepage rather than UTF-8. Under CP1252 an em dash's `0x94` byte becomes a curly closing
quote, which PowerShell treats as a string terminator: the string ends early, every
quote after it flips, and the file fails with `Missing closing '}'` at a line nowhere
near the offending character. A UTF-8 BOM would also fix the decoding, but it breaks the
`@echo off` in the `.bat`/`.cmd` shims, so ASCII is the rule for every file here. Adding
one is caught by `tests/run-tests.sh`.

**Tests:**

```bash
./tests/run-tests.sh
python3 tests/test-proxy-engine.py   # proxy only, faster
```

Runs everything against a throwaway sandbox `$HOME`; your real config is never touched.
Covers the installer round-trip, idempotency, the argument pass-through matrix (spaces,
`--`, empty args, newlines), environment handling, the model picker, `/model` settings,
fail-closed behaviour, auto-update, and the Anthropic ↔ OpenAI translation layer (unit
and live-loopback integration).
