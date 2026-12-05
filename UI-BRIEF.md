# LANTHORN — UI WORK BRIEF (Claude Code, verified against the repo)

**Operative request for this session:** route traffic from `tokenjuice` to **numes ai**, and remove
`tokenjuice`.

---

You are a senior engineer working in `/root/Tools/Lanthorn`. Use your tools — inspect, edit, run.
Do not reply with a plan alone.

## What this repo actually is (verified, not assumed)
- A **Python 3.11+ terminal agent** on the **Textual** framework (plus `rich`, `markdown-it-py`).
  ~100k lines, ~90 modules in `lanthorn/`, 68 files in `tests/`.
- Its agent identity is autonomous **security reconnaissance**: `AGENTS.md` is a 17KB
  scope-and-authorization doctrine (Tier 1 passive work runs unattended; Tier 2 intrusive work needs
  one authorization). `README.md` is 162KB and the real specification — read its `## Layout`,
  `## Slash commands`, `## Modes`, `## Tools`, `## Tests` sections.
- The UI is `lanthorn/ui/app.py`: **10,995 lines, one `LanthornApp` class with 215 methods**, plus six
  `ModalScreen`s (`PermissionModal`, `ReconOverlay`, `WaveOverlay`, `ScopePasteScreen`,
  `FindingsPanel`, `CommandPalette`).
- **`lanthorn/opencode.py` is NOT an OpenCode UI and NOT a backend to port.** It is a 985-line
  proxy-rotation wrapper that shells out to the *external* `opencode` binary (`/source-opencode`, the
  `opencode-lanthorn` shim). It fetches free-HTTP proxy lists, validates them with real turns, and
  persists a pool. Deleting, "reimplementing" or "modernising" it breaks a working feature and a
  1,000-line test file. Leave it alone unless a bug is proven in it.

## Non-negotiables
- **Preserve the agent seam.** The UI consumes `Agent.run_turn()` as an async generator
  (`lanthorn/agent.py:1215`) at `lanthorn/ui/app.py:2236`. It yields typed events: `text`, `thinking`,
  `tool_call`, `tool_result`, `usage`, `compacting`, `compacted`, `iteration_cap`, `continuing`,
  `turn_end`, `refused`, `reasoning_exhausted`, `nudged`, `deliverable`, `blocked`, `truncated`,
  `error`. Any UI change renders from these events. Do not invent events, do not refactor the
  generator, do not add a second event path.
- **Never touch user data or credentials.** `$LANTHORN_HOME` defaults to `~/.lanthorn` and is a
  **live install** on this machine. It contains `<provider>/source` credential files (mode 600),
  `sessions/`, `AGENTS.md`, `start-litellm.sh` scripts, and `current-source`. Read through the
  existing loaders; never write, delete, or echo these. Never print a key.
- **Permission enforcement stays in the backend.** `PermissionModal` approves; it does not decide. A
  UI change must never make an action look authorised when the backend has not approved it.
- **No fake features.** If a control is not wired end-to-end, it does not ship visible.
- When "add this feature" conflicts with "break nothing", preservation wins and you log the conflict.

## GATE 0 — Make it runnable first (blocking; nothing else is verifiable until this is done)
This checkout **cannot currently be tested or launched as a UI**:
- No `.venv` exists. `textual` is **not installed** (system Python is 3.13.12; `rich` 15.0.0 and
  `markdown-it-py` 4.2.0 are present globally).
- Consequence: every UI test dies at import (`ModuleNotFoundError: No module named 'textual'`) — 22 of
  68 test files are uncollectable under pytest, and `tests/test_mentions.py`, `test_spinner.py`,
  `test_connect_ui.py`, `test_compact_ui.py`, `test_deliverable_ui.py`, `test_help.py`,
  `test_boot.py` etc. cannot run at all.

Do this, in order:
1. Read `install.sh`, `packaging/lanthorn`, `run.sh`, `setup.sh` to learn the intended bootstrap.
   **`packaging/lanthorn` never creates a venv** — it prefers `$LANTHORN_ROOT/.venv`, then
   `$VIRTUAL_ENV`, then `python3` on PATH.
2. Create `./.venv` and `pip install -r requirements.txt` (it ends in `-e .`). `requirements.txt`
   carries a hard constraint: **`litellm[proxy]` must stay out** (it pins `rich<14`, which conflicts
   with `textual`'s `rich>=14.2`). Do not "fix" that by adding it.
3. Record the exact commands and their real output in `/root/Tools/Lanthorn/BASELINE.md`.
4. **Tests are standalone scripts with their own `check()` and `main()` — not pytest.** Run them as
   `python tests/test_x.py` and read the `N/M checks passed` line. Do **not** judge the suite by
   `pytest`: it collects nothing meaningful here and reports "22 errors during collection". If you
   want a sweep, loop the scripts and tally.
5. Re-run after step 2 and record which suite is still red.

Known starting state (confirm, do not assume it is still true): `tests/test_sources.py` reports
**80/81**, failing `tokenjuice: status reports no key rather than a blank one` — that is
**environment-dependent** (a real tokenjuice profile exists on this machine), not a code defect.
Classify it; do not "fix" it by deleting the assertion.

## GATE 1 — Defects, then reset (scoped, evidence-based)
**"Fix all bugs" is not executable.** Replace it with this:
1. Establish scope from `BASELINE.md` plus the repo's own issue surface: anything red, plus anything
   the README documents that the code does not do.
2. For each defect, in severity order: reproduce → name the root cause → minimal fix at the **shared**
   site → re-run the affected scripts → one line in `FIXES.md`.
3. Grep every caller before editing shared code (`lanthorn/tools.py`, `lanthorn/config.py`,
   `lanthorn/agent.py` are load-bearing across ~90 modules).
4. **Stop after 15 fixes or when no P0/P1 defect remains**, whichever comes first. Report what is
   left. Do not refactor for tidiness.
5. Ask before: deleting files, changing anything under `~/.lanthorn`, adding a dependency, or
   touching provider/permission logic.

**"Reset the terminal UI" — exact meaning here.** The only persisted *appearance* state is:
- `~/.lanthorn/current-theme` (`theme.set_current_theme` / `clear_current_theme`, `lanthorn/theme.py:188-229`)
- `~/.lanthorn/effort` (`effort.persist`, `lanthorn/effort.py:188-220`)
- optionally `~/.lanthorn/current-source` (`sources` — the remembered upstream; resetting this
  silently repoints the endpoint, so **ask first**)

Resetting means deleting at most `current-theme` and `effort` (both have a supported clear path —
prefer calling the existing functions over `rm`). It does **not** mean touching `sessions/`, any
`*/source` credential file, `AGENTS.md`, or `start-litellm.sh`. If the operator meant something else
by "reset", ask; do not infer a destructive action.

## GATE 2 — Close the real UI gaps (additive; this is not a rewrite)
Do **not** reimplement what already exists. These are present and working — verify, then leave them
alone:
- **`/` slash menu** — `SLASH_COMMANDS` in `lanthorn/ui/complete.py:31` (~60 commands) with a
  filtering popup.
- **`@` file mention picker** — `_at_token` / `CompletionPopup` in `lanthorn/ui/complete.py`, with
  ordering tests in `tests/test_mentions.py`.
- **Command palette** — `Ctrl+K` → `action_palette` (`app.py:10762`), fuzzy-searchable, entries
  derived from the same table `/` dispatches on.
- **Themes** — `plain | green | amber | cyan | system` with OSC 11/4 terminal detection
  (`termcolors.py`, `termbg.py`) and a remembered choice.
- **Permission prompts** — `PermissionModal` with `y/ n/ a/ esc/ enter` and an "always" path.
- **Sessions** — `save / load / list_sessions` in `lanthorn/session.py`.
- **Multi-agent panes** — `lanthorn/panes.py` (tmux, `--panes`, peer messaging).
- **Token/cost, compaction, agent modes, diff rendering** — `renderers.diff_panel`
  (`renderers.py:720`), `/cost`, auto-compact events.
- **Existing keybinds** — `ctrl+c` interrupt, `ctrl+d` quit, `ctrl+l` clear, `ctrl+k` palette,
  `ctrl+t` rails, `shift+tab` mode cycle. Any new binding must not collide; OpenCode also uses
  `ctrl+p` for its palette, but **`ctrl+k` is Lanthorn's** — do not add a second palette key.

Confirmed **absent** (these are the honest work items):
1. **`!` shell mode** — nothing in `lanthorn/ui/` handles a leading `!`. Implement it against the
   existing shell tool and the existing approval path; show cwd, real stdout/stderr, exit status;
   make exiting without running obvious. Do not bypass approval.
2. **Session tabs / concurrent open sessions** — `session.py` is save/load/list only. This is a real
   architectural addition, not styling: scope it with the operator before building.
3. **Provider catalog UI** — `/connect` stores a key; there is no browse/test/disconnect/reconnect
   surface. Build it from the existing `sources.py` registry and existing credential loaders, never a
   parallel copy.
4. **Keybind configuration UI** — bindings are hardcoded in `BINDINGS`. Adding a live rebind surface
   is optional; a documented table is not.
5. **Split/unified diff toggle** — `diff_panel` renders one form.

For each item: wire it to existing interfaces, keep the shortest diff that fully works, follow the
surrounding code's patterns (this codebase explains *why* in docstrings — match that register), and
add **no** dependency without asking. Verify each in the running app (`./run.sh`) before starting the
next.

**Do not widen scope beyond this list without asking.** The 11k-line `app.py` and 215-method class
mean every unrequested refactor is a regression risk with no payoff.

## GATE 3 — Verify and report
- Launch with `./run.sh` and exercise: `/` menu, `@` picker, `!` mode, `ctrl+k` palette, theme
  switch, permission prompt, model switch, session save/load, a tool call that renders a diff, and
  the token footer. Check each existing suite you touched still passes.
- Terminal sizes: this is a TUI, so test at **80×24, 120×40 and 200×60** — wrapping, truncation,
  rail/drawer widths, scroll and focus.
- Report only what you executed. Never claim a test, launch or integration works unless you ran it; if
  you could not, name it and say why.
- Deliver: files changed · gaps closed · defects fixed with root causes · what you verified and how ·
  what remains in `GAPS.md` · remaining limitations.
