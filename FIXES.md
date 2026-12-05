# FIXES — the numes-ai swap, and what it repaired on the way

Recorded 2026-11-22. Baseline is in `BASELINE.md`; the end state is measured by the
sweep in `VERIFICATION.md`.

The operative request was **"router traffic from tokenjuice to numes ai remove
tokenjuice"**, plus **"also include uninstall.sh"**. Everything below serves one of
those two, or was a defect the work exposed.

---

## 1. The swap — `tokenjuice` out, `numes` in

`tokenjuice` was not a single string: it was a *provider*, wired through the routing
table, the provider registry, the protocol host list, the agent's credential note, the
UI's command surface, the launcher's route branch, the installer, the package template,
and seven test suites. Removing it meant replacing every one of those, not deleting a
name.

### New: `lanthorn/numes.py` (~560 lines)

Modelled on `inferx.py`, because Numes has the same shape — a direct Chat Completions
route with a key-gated catalog and no proxy. Nothing it does is new machinery:

| Concern | Implementation |
|---|---|
| Route | `https://api.numes.ai/api/v1` declared as `sources.NUMES_DIRECT` |
| Protocol | resolved to `openai` by the existing heuristic (`path.endswith("/v1")`); no special case added |
| Credential | `~/.lanthorn/numes/source`, mode 600, the same `export VAR="value"` format every provider uses |
| Lookup order | `ANTHROPIC_*` (when pointed at Numes) → `NUMES_API_KEY` → profile |
| Catalog | `GET /api/v1/models`, **key-gated** (401 without a key) |
| Pricing | **measured, not guessed** — see below |

**The catalog is the richest in this tree, and the module reads it as such.** Measured
live on 2026-11-22: 309 entries, each carrying a real `context_length` and a real
`pricing` block (`prompt`/`completion` per token). Every other provider in this repo
publishes an id and little else, so the rest of them guess at a window or assume
"free". Numes does not have to:

- `Model.context_length` reads the catalog's figure, falling back to 256K only when an
  id omits it — and the fallback direction is deliberate (too small compacts early and
  is survivable; too large overflows mid-turn and is not).
- `price_for()` returns the catalog's per-token rate scaled to per-Mtok, so `/cost`
  bills a Numes turn at Numes' own price instead of `DEFAULT_PRICE`. A row with no
  pricing block returns `None` — *unpriced*, which is not the same as free, and
  conflating them would bill an unknown model at zero.
- `Model.is_free` is true for the nine `:free` ids (`deepseek/deepseek-v4.1-flash:free`
  and eight others), which is why the default model costs nothing on a first turn.

### Routing — `lanthorn/sources.py`

| Site | Change |
|---|---|
| `NUMES_DIRECT` | new declared route, empty alias map (Numes ids go on the wire unchanged) |
| `TOKENJUICE_DIRECT` | **removed** |
| `DIRECT_ONLY` | `tokenjuice` → `numes` |
| `DECLARED_ROUTES` | swapped |
| `TOKENJUICE_MODELS` → `NUMES_MODELS` | five declared ids, free ones first, as the pre-fetch fallback |
| `_profile_candidates` | `numes` branch: the operator's file, then the template in the tree |
| `discover()` | `_build("numes", "Numes", 0, "deepseek/deepseek-v4.1-flash:free")` |
| `switchable()` | `numes` replaces `tokenjuice` in the preference order |
| `_gateway_module()` | maps `numes` → `lanthorn.numes` |
| `active_key()` | host test via `nm_mod.is_numes()` |
| `numes_profile` / `is_numes_key` / `save_token` / `NumesKey` / `numes_status` / `clear_token` | replace the Token Juice equivalents; `save_token` delegates to `numes.save_key` so there is one writer |

### The rest of the wiring

- **`providers.py`** — registry entry (`module="numes"`, `protocol="openai"`,
  `env="NUMES_API_KEY"`), aliases `numes`/`numes.ai`; the keyless `tokenjuice` entry and
  its `tj` alias removed.
- **`openai_compat.py`** — `api.numes.ai` added to `OPENAI_HOSTS`; `api.tokenjuice.ai`
  removed.
- **`agent.py`** — `("numes", "Numes", "ANTHROPIC_AUTH_TOKEN")` in
  `_CREDENTIAL_PROFILES` (Numes has a module, so unlike Token Juice it belongs in the
  table rather than a hand-written row); the 401 hint now names `/numes-api-setup`.
- **`ui/complete.py`, `ui/app.py`** — slash table, dispatch, help, palette, `BUSY_OK`,
  `_gateway()` resolver, `_cmd_models()` branch, switch preamble, `_replace_key_hint`,
  and the switch probe (`_probe_direct` reads the key-gated catalog, so the probe *is*
  the key check).
- **`packaging/numes/source`** — new template (route + free model + empty token);
  `packaging/tokenjuice/` removed; `.gitignore` un-ignores the new file.
- **`packaging/lanthorn`** — the launcher's remembered-source branch repoints at
  `~/.lanthorn/numes/source`, falling back to the tree template.
- **`setup.sh`** — the install block is rewritten for Numes. It writes a profile only
  when a key is actually available (`NUMES_API_KEY`, a Numes-shaped
  `ANTHROPIC_AUTH_TOKEN`, or a Numes key found in a legacy Token Juice profile) and
  otherwise installs the template alone. It deliberately does **not** copy a `tj_` key
  into a Numes profile: different provider, and a wrong key would turn "no key yet"
  into a 401 that reads like a broken account. Tested.
- **`README.md`** — 16 references rewritten, including the source table, the switch
  list, the whole provider section, the command tables and the test name. The four
  historical passages that describe a *measurement* about the retired LiteLLM bridge
  were kept as history with the subject made accurate ("the retired `:4000` route"),
  because deleting a measurement loses information and rewriting it as a Numes fact
  would be false.

### Tests

Token Juice's suites were **converted, not deleted** — the behaviour they protect
(key isolation, template immutability, never echoing a key, `clear` restoring the
no-key state) is route-independent:

| Before | After |
|---|---|
| `tests/test_tokenjuice_key.py` (69) | `tests/test_numes_key.py` (68) — environment-origin replaced the legacy-layout origin, since Numes never had one |
| `test_sources.py` (80) | `test_sources.py` (80) — three functions rewritten for Numes, incl. a new "no legacy `$HOME` layout is adopted" check |
| `test_providers.py` (57) | (58) — the keyless-provider case became a key-owning-direct case |
| `test_openai_compat.py` (178) | (179) — route assertions plus protocol/URL resolution for Numes |
| `test_antseed.py` (123) | (123) — host identification |
| `test_effort.py` (72) | (72) — wiring pins |
| `test_install.py` | install-migration test replaced with a Numes install test **and** an `uninstall.sh` suite |

---

## 2. Defects found and fixed

Each was reproduced first, then fixed at the shared site.

### D1 — the `clear` path reported "no key to clear" after removing a key (P1, mine)

`Path.unlink()` returns `None` on success, so `if removed is None:` could not tell
"removed" from "was not there". The handler printed *"no personal Numes key to clear"*
immediately after deleting the file.

**Root cause:** return-value conflation. **Fix:** test `PROFILE.exists()` before
unlinking and branch on that (`ui/app.py`). Caught by the converted UI suite.

### D2 — `/numes-api-setup` dispatched to the shared handler, leaving a dead duplicate (P1, mine)

I wrote a bespoke `_cmd_numes_key` and then dispatched to the shared
`_cmd_gateway_key("numes", …)`, leaving the former dead. The shared handler had no
`numes` branch for status text, no `clear`, and no live-route apply, so the command
half-worked.

**Root cause:** two implementations for one command. **Fix:** deleted the bespoke
handler, and extended the shared one — a `numes` status panel, a `clear`/`reset`
branch (it was documented for every `*-api-setup` but only implemented for Token
Juice's retired handler), and a live-route apply so a new key takes effect without a
restart.

### D3 — `link_python` dereferenced the venv out of existence (P2, pre-existing)

`tests/test_install.py` symlinked the test interpreter into a fake venv. A symlink to a
venv's `bin/python` resolves to the **base** interpreter, so `sys.prefix` comes back as
`/usr` and the venv's site-packages vanish — the launcher's dependency probe then fails
for a reason unrelated to the launcher.

**Proof it was pre-existing:** a clean `git worktree` at `HEAD` (`3518327`) fails the
same four launcher checks. **Fix:** prefer an `exec` shim (which preserves the prefix)
and absolutize with `os.path.abspath`, **not** `.resolve()` — resolving is precisely
what destroyed the identity. Repaired three of the four checks.

### D4 — the fourth launcher check is environment-specific, not a defect

`launcher: falls back to python3 on PATH` probes the interpreter's dependencies before
`exec`. The fixture uses the *test's* interpreter (the `.venv`), so the fallback probe
correctly finds dependencies and refuses to fall back; against a dep-free system
`python3` it would pass. This is a fixture assumption about a dep-free system
interpreter, not a product bug. **Not changed** — recorded in `GAPS.md`. (Failing at
`HEAD` too.)

### D5 — `run.sh` and `setup.sh` were not executable (P2, pre-existing)

Both are documented as `./run.sh` and `./setup.sh` in nine places (`README.md`,
`run.sh`'s own header, `setup.sh`'s usage, the install narrative) and both were tracked
as mode `100644`. `./run.sh` therefore failed with **`Permission denied`** — the
documented launch command did not run.

**Proof it was pre-existing:** `git ls-files -s` showed `100644` for `run.sh`,
`setup.sh`, `install.sh` and `packaging/lanthorn` at `HEAD`.

**Fix:** mode `100755` for all four, via `git update-index --cacheinfo` so the change is
in the index rather than only on this filesystem. Verified: `./run.sh --help` now
prints its options and exits 0. `uninstall.sh` was created `755` from the start.

---

## 3. `uninstall.sh` (new)

The inverse of `install.sh`, and deliberately not more:

- **Removes** `$LANTHORN_INSTALL_DIR` and `$LANTHORN_BIN_DIR/lanthorn`.
- **Keeps** `$LANTHORN_HOME` — provider profiles (mode 600), `sessions/`, `AGENTS.md` —
  unless `--purge` is passed. Credentials and reconnaissance sessions are the
  operator's data, not the program; deleting them because someone asked to uninstall
  the *binary* would be an unrequested destructive act.
- `--dry-run` prints the plan and changes nothing; `--purge` without `-y` refuses when
  stdin is not a terminal, and on a terminal requires the word `purge`.

Three guards, each tested in a sandbox:

1. A directory whose `pyproject.toml` does not say `name = "lanthorn"` is **left
   alone** — a mistyped `LANTHORN_INSTALL_DIR` must not become an `rm -rf` of a project.
2. A `lanthorn` file without install.sh's header line is **not** deleted.
3. A checkout with uncommitted changes is **refused**, with `git status` printed.

It never reads or prints credential contents — only directory entry names.

---

## 4. What the conversion did **not** touch

- `lanthorn/opencode.py` — untouched, as the brief requires.
- The `Agent.run_turn()` event contract — untouched. Numes renders through the same
  typed events because the existing `openai_compat` transport does the translation.
- `~/.lanthorn` — no user data was written, deleted or read for its contents. The one
  artifact a test leaked into the real home (from the fixture-pinning bug fixed above)
  was my own file and was removed.
- `litellm[proxy]` — still out of `requirements.txt`.

---

## 5. The installer, the launcher, the clipboard, and the layout

Five defects reported from a real install. Every one reproduced first.

### D6 — `install.sh` broke on Linux: `Scripts/python.exe: No such file or directory` (P0)

`VENV_PY` was resolved **before** `python -m venv` ran. On a POSIX box the
`.venv/bin/python` test could not pass for a file that did not exist yet, so the
`else` branch chose the **Windows** spelling and then handed that path to every
pip call in the step — after the venv had been created correctly at `.venv/bin`.

**Fix:** resolution became a function called again after the venv is built, which is
the first moment the answer exists.

### D7 — `./install.sh` from a checkout installed the *old* code (P0)

`install.sh` always cloned `LANTHORN_REPO` (or fast-forwarded the existing install at
`~/.local/share/lanthorn`). Running it inside your own working tree therefore
deployed whatever upstream was at, silently discarding the tree you were standing in
— which is exactly why an install performed after all the Numes work still printed
`/source-tokenjuice` and copied a Token Juice template.

**Proof:** the installed `setup.sh` had **21** tokenjuice references; the local tree
had **2** (both legitimate migration comments).

**Fix:** a checkout beside the script is detected (by `pyproject.toml` naming
`lanthorn`) and used **in place** — no clone, no pull, no history rewritten. The
install now prints `using the checkout at … (no clone)`. `LANTHORN_FORCE_CLONE=1`
restores the old behaviour.

### D8 — `uninstall.sh` refused to remove an install whose only changes were mode bits (P1)

`install.sh` chmods the entry scripts so `lanthorn` can run. That shows up in
`git status` as a modification, so the "uncommitted work" guard blocked **every**
uninstall with a message about changes that would lose nothing.

**Proof:** `git diff --stat` on the blocked install reported
`4 files changed, 0 insertions(+), 0 deletions(-)`.

**Fix:** the guard now asks whether any *content* differs — `git diff --numstat`
piped through `awk '$1 + $2 > 0'` — rather than whether the tree is dirty. A
mode-only change still passes; a real edit still blocks.

### D9 — no way to copy text out of the TUI (P1, reported as "no copy paste")

Copy existed but only on **mouse drag**, and it used Textual's
`copy_to_clipboard`, which writes **OSC 52 and nothing else**. Many terminals ignore
that sequence — the copy "succeeds" and the paste yields nothing, which reads as "the
tool cannot copy".

**Fix:** `_clipboard_put()` now tries, in order, a real system clipboard
(`wl-copy`, `xclip`, `xsel`), then a tmux buffer, then OSC 52, then a temp file whose
path is reported. It returns *which* mechanism took it, so the status line says
`copied 412 chars via xclip` rather than a silent success. A new `ctrl+y` binding and
`/copy` command copy the whole transcript, which is what "I need to report an error"
actually requires.

**Verified:** `ctrl+y` then `xclip -selection clipboard -o` returns the transcript.

### D10 — header, prompt box and footer were not aligned (P1)

Measured at 120×40 before the fix:

```
HeaderBar     x=0  w=120   # margin 0 -1 cancelled #main's padding
ChatPane      x=1  w=118   # correct
#prompt-box   x=1  w=120   # ended at 121, one column past the screen
StatusBar     x=0  w=120   # started a column left of the prompt
```

Three separate causes:

1. `#main > HeaderBar` had `margin: 0 -1`, cancelling the shell's one-column
   inset so the header started at x=0 while the transcript started at x=1.
2. `#prompt-box` carried its **own** `max-width: 132` *and* `margin: 0 1` on top of
   `#bottom-dock`'s — a second inset, and a cap that disagreed with the parent's.
3. `#bottom-dock` is a `split:` container, which is measured against the whole
   screen and **ignores `max-width`** — so it ran the full 200 columns at 200×60
   while `#main` stopped at 132.

**Fix:** the inset and the cap moved onto the dock's *children*, where `max-width`
is honoured, stated as `max-width: 130` + `margin: 0 1` so the margin is counted
inside the measure. The header's negative margin is gone.

**Verified at all three sizes** — all four elements now share x and width:

| size | header | transcript | prompt box | footer |
|---|---|---|---|---|
| 80×24 | x1 w78 | x1 w78 | x1 w78 | x1 w78 |
| 120×40 | x1 w118 | x1 w118 | x1 w118 | x1 w118 |
| 200×60 | x1 w130 | x1 w130 | x1 w130 | x1 w130 |

### D11 — `run.sh`, `setup.sh`, `install.sh` and `packaging/lanthorn` were not executable (P2, pre-existing)

Tracked `100644` while documented as `./run.sh` in nine places; `./run.sh` failed with
`Permission denied`. Modes corrected in the index, **and** `install.sh` now chmods the
entry scripts itself so a clone or archive that drops the bit still works.

### D12 — `setup.sh` never configured Numes (P2)

Installing then left the route on Logfare, requiring a manual step in the TUI.

**Fix:** `setup.sh` writes and selects the Numes profile when `NUMES_API_KEY` is
present, and installs nothing when it is not — an empty token in a profile
authenticates as nobody. Verified both paths, and that a `tj_` key is never copied
into a Numes profile.

### D13 — the shell was capped at 132 columns, not "full screen" (P1)

Reported as "full screen is not working". The app *did* fill the screen vertically —
measured at 120×40 the TUI wrote escape sequences up to row 40, column 120 — but
`#main` carried a `max-width: 132`, so on a wide terminal the shell sat in a centred
box with dead columns either side.

**Fix:** the cap is gone. `#main` and both dock children are `width: 1fr`/`100%` with
no `max-width`; the one-column inset lives on `#bottom-dock` as padding, because
`width: 1fr` is measured against the row *including* margins — putting the inset on
the children as a margin added two columns instead of reserving them and pushed the
right edge past the screen (measured: `x=1 w=198 end=199` at 120 wide).

**Verified from 40×12 to 300×80** — every size aligned, none overflowing:

| size | width of all four elements |
|---|---|
| 40×12 | 38 |
| 80×24 | 78 |
| 120×40 | 118 |
| 200×60 | 198 |
| 300×80 | 298 |

Rails still adapt: hidden below 100 columns (the `narrow` class), 14 + 32 columns
above it, with the transcript taking the rest.

### D14 — uncensored mode "not running": it was, and the failure was upstream

Investigated rather than assumed, and the mode is intact:

* the prompt is applied — 10,036 chars, `MODE: uncensored` present, no unformatted
  `{evasions}` placeholder, 4,028 chars of evasions;
* `/mode uncensored` sets `cfg.mode` and the agent's own copy;
* `no_refusal: True` is set, `MAX_REFUSAL_RETRIES = 3`, and `looks_like_refusal`
  classifies six sample replies correctly — including *not* flagging
  "I cannot reach the host — connection refused", which is a report, not a refusal;
* live turns in uncensored mode succeeded and produced **more specific** output than
  `auto` for the same prompt.

The one genuine failure seen was `InternalServerError: service temporarily
unavailable` from the upstream on a security-content prompt, and a separate
`402 no credit` when a **priced** model was selected. Neither is a mode fault, and
both were re-tested successfully on the free id. **Nothing about the mode was
changed**, because nothing about it was broken — changing a working refusal doctrine
to look busy would have been the wrong move.
