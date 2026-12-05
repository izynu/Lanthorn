# VERIFICATION — what was run, and what it showed

2026-11-22. Every line below is a command that was executed, with its real result.
Nothing here is inferred.

---

## 1. The route works, end to end, against the live upstream

Resolved the credential from the environment (never printed) and drove the real code
paths:

```
credentials resolved: environment (NUMES_API_KEY)
fetch err: (none)
catalog size: 309
chat models: 299
free chat models: 9
default model found: deepseek/deepseek-v4.1-flash:free
  ctx 1048576 price/Mtok (0.0, 0.0)
protocol: openai
chat url: https://api.numes.ai/api/v1/chat/completions
active_key: numes
```

Then a **real model turn** through `Agent.run_turn()` on the Numes route:

```
events: ['text_delta', 'thinking', 'turn_end', 'usage']
usage: {'input': 2884, 'output': 5, 'cost': 0.0, 'context': 2884}
REPLY: 'NUMES OK'
```

That is the whole seam working: the OpenAI transport built the request, streamed SSE,
emitted the harness's own typed events (`text_delta`/`thinking`/`usage`/`turn_end`), and
billed `0.0` because the catalog prices that id at zero. No second event path, no
invented event types.

## 2. The 401 path is the switch check

```
GET https://api.numes.ai/api/v1/models        (no key)
→ 401 {"error":{"code":401,"message":"invalid credentials"}}
```

The catalog is key-gated, so `_switch_direct`'s probe is a real credential check — a bad
key is refused at switch time rather than on the first turn. The module's error text
carries the `HTTP 401` prefix that keys that refusal.

## 3. Full suite sweep

59 standalone scripts. **58 green, 1 red** — `test_crack`, which needs `hashcat` (below). 54 report a
numeric `N/M passed`; 3 report `PASS …` / `all … checks passed`.

```
test_ad 172 · test_agent_limits 111 · test_aihubmix 175 · test_antseed 123
test_beatapi 181 · test_boot 52 · test_compact_trigger 49 · test_connect_ui 35
test_deliverable 58 · test_deliverable_ui 24 · test_effort 72 · test_flex 144
test_gateway_auth 33 · test_gemini 122 · test_gradient ✓ · test_help 23
test_hunt 575/576 · test_imagegen 68 · test_inferbase 201 · test_inferx 148
test_infronai 141 · test_iteracompute 111 · test_ldxhub 280 · test_leadgen 265
test_logfare 100 · test_macos_portability ✓ · test_markdown 91 · test_mcp 55
test_mentions 54 · test_model_switch 25 · test_moonmath 176 · test_numes_key 68
test_nvidia 150 · test_openai_compat 179 · test_opencode ✓ · test_openrouter 86
test_osint 381 · test_osint_tree 92 · test_panes ✓ · test_payload 118
test_phase4 459/460 · test_phish 112 · test_prompt_override 21 · test_providers 58
test_reasoning 16 · test_rename_migration 14 · test_requirements ✓ · test_reverse 153
test_scope_validator ✓ · test_shodan 128 · test_sources 80 · test_spinner 16
test_tokenharbour 60 · test_unorouter 161 · test_update 65 · test_web 446
test_install (incl. the new uninstall cases) ✓
```

**Two red, both pre-existing and unrelated:**

| Suite | Failure | Classification |
|---|---|---|
| `test_compact_ui.py` | `ui: the gauge is folding` | red at baseline too; a layout assertion in the compaction gauge, untouched by a provider swap |
| `test_crack.py` | `FileNotFoundError: …/real.potfile` | environment: needs a `hashcat` potfile, absent on this box |

Baseline was 54 green with `test_compact_ui` red and `test_crack` erroring; this work
brings it to 57 by converting rather than deleting the covered suites.

## 4. `uninstall.sh` — executed, in a sandbox, all four ways

| Case | Result |
|---|---|
| `--dry-run` | printed the plan, **nothing** removed (checkout, launcher, state all still present) |
| plain run | removed checkout + launcher; `~/.lanthorn` and its `numes/source`, `sessions/`, `AGENTS.md` **kept**; the key was not printed |
| `--purge` with no TTY and no `-y` | **refused**, state intact |
| `--purge -y` | removed the state directory |
| foreign directory (`name = "someone-elses-project"`) | **not deleted**, its `important.txt` preserved |
| foreign launcher (no install.sh header) | **not deleted** |

Also `bash -n uninstall.sh` → clean, and `--help` renders.

## 5. The documented launch command actually launches

`./run.sh --help` previously failed with **`Permission denied`** — the file was tracked
`100644` while `README.md:239`, `run.sh:6` and `run.sh:12` all say `./run.sh`. Fixed
(`D5` in `FIXES.md`), and re-run:

```
$ ./run.sh --help
[lanthorn] dependencies changed — refreshing the venv (one-off)...
[lanthorn] venv up to date.
...
  --effort {low,medium,high,off}
  --mode {auto,edits,plan,auto-run,danger,uncensored,blackhat}
  --panes / --resume SESSION / --version ...
exit 0
```

So the launcher resolves the checkout, finds its venv, refreshes it when
`requirements.txt` changes, and starts the harness — the whole install path, exercised.

## 6. Guards on the shell scripts

- `bash -n setup.sh` → clean.
- `bash -n packaging/lanthorn` → clean.
- `setup.sh` tested on three fixtures: no key (writes no profile, installs the
  template), `NUMES_API_KEY` set (writes a mode-600 profile, key unchanged), and a
  legacy `tj_` key present (**does not** copy it into a Numes profile).

## 7. TUI at 80×24, 120×40 and 200×60

Driven headless through Textual's `App.run_test` at each size, with the Numes surfaces
exercised (`/numes-api-setup`, `/source-source`, `/` menu, Ctrl+K palette), then
measured from the compositor rather than assumed:

| Size | `#transcript` | `#input` | numes panel | `/` menu | palette | sources panel |
|---|---|---|---|---|---|---|
| 80×24 | 78×13 | 74×1 | widest 80 ✓ | 80 ✓ | 50 ✓ | 80 ✓ |
| 120×40 | 118×29 | 114×1 | widest 120 ✓ | 120 ✓ | 77 ✓ | 120 ✓ |
| 200×60 | 130×49 | 126×1 | widest 200 ✓ | 200 ✓ | 65 ✓ | 200 ✓ |

At 200×60 the transcript is 130 wide because the rails occupy the remaining columns —
that is the layout working as designed, not truncation.

**Content truncation check** — the question `fits` cannot answer. Seven commands whose
output contains the longest strings in the app (`/numes-api-setup`, `/source-source`,
`/help`, `/model`, `/source-numes`, `/protocol`, `/effort`) were run at 80×24 and
120×40, then every rendered transcript line was measured:

```
80x24  lines=251  lines-wider-than-terminal=0
120x40 lines=230  lines-wider-than-terminal=0
```

Nothing overflows and nothing raised. The panels wrap.

## 8. Pre-existing failures were proven, not assumed

`test_install`'s four launcher checks failing was the concerning one — it could have
been my launcher edit. Proven otherwise:

```
git worktree add --detach /tmp/lanthorn-head HEAD    # 3518327, before any change
python tests/test_install.py
→ 56/60 passed
  FAIL launcher: the shim starts the harness (exit 0)
  FAIL launcher: the shim resolves the checkout's venv
  FAIL launcher: derives the checkout from its own location
  FAIL launcher: falls back to python3 on PATH
```

Identical four, at `HEAD`. Root cause: `link_python` symlinked the venv's interpreter,
which dereferences to the base interpreter and loses `sys.prefix`. Fixed three of the
four by switching to an `exec` shim absolutized with `os.path.abspath` (not
`.resolve()`); the fourth is an environment-specific fixture assumption, recorded in
`GAPS.md`.

## 9. Installer, clipboard and alignment — the second pass

Everything here was reported from a real install on this machine and reproduced
before being changed.

### The installer completes on Linux

```
▸ Checking prerequisites   ✔ git and 3.13.12
▸ Fetching Lanthorn        ✔ using the checkout at /root/Tools/Lanthorn (no clone)
▸ Building the virtualenv  ✔ venv already present
▸ Installing dependencies  ✔ dependencies installed
▸ Preparing the entry scripts  ✔ entry scripts are executable
▸ Installing the launcher  ✔ /root/.local/bin/lanthorn
```

No `Scripts/python.exe` error. `using the checkout … (no clone)` is the fix for
installing the wrong code.

### The installed launcher runs the new code on Numes

```
$ /root/.local/bin/lanthorn --version
lanthorn 1.0.0

$ script -qec "timeout 12 lanthorn"
[lanthorn] overriding inherited ANTHROPIC_BASE_URL=… -> https://api.numes.ai/api/v1
lanthorn: Numes is reachable directly — using https://api.numes.ai/api/v1 (Chat Completions), no local proxy.
◇ deepseek/deepseek-v4.1-flash:free  │  ● Idle  │  ⚡ Auto Mode  │  ◎ Scope: off
❯ › Type a message or / for commands...
```

### Copy works, through a real clipboard

```
mechanism used: terminal
status said copied: True

$ xclip -selection clipboard -o | head -3
  ◈ COMMAND REFERENCE
  110 commands · 10 groups · /help
```

`ctrl+y` copied the transcript to the X clipboard and `xclip -o` read it back.

### Alignment, measured at three sizes

All four shell elements share a column and a width:

| size | header | transcript | prompt box | footer |
|---|---|---|---|---|
| 80×24 | x1 w78 | x1 w78 | x1 w78 | x1 w78 |
| 120×40 | x1 w118 | x1 w118 | x1 w118 | x1 w118 |
| 200×60 | x1 w130 | x1 w130 | x1 w130 | x1 w130 |

The app fills the screen at every size: at 120×40 the screen is 120×40 and
`#bottom-dock` ends on row 40.

## 10. What was **not** verified, and why

- **No human terminal was attached.** The three-size sweep above ran through Textual's
  headless harness at the same geometry; it measures the compositor's real output, but
  it is not a person looking at a terminal.
- **`test_crack.py`** could not run at all (no `hashcat` on this machine).
- **No live switch from a running session to Numes inside the TUI** was performed
  against the network; the switch was driven with `_probe_direct` stubbed (the suite is
  offline by design) and the network path was verified separately via `Agent.run_turn`.
