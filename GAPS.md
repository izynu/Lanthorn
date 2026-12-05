# GAPS — what is left, and what was deliberately not done

2026-11-22. Scope was "route to numes ai, remove tokenjuice" plus `uninstall.sh`.
Everything outside that is listed here rather than done.

---

## Remaining defects (pre-existing, not introduced here)

### G1 — `test_install.py`: `launcher: falls back to python3 on PATH` fails

The launcher probes the chosen interpreter for `anthropic, textual, rich, yaml` before
it `exec`s. The test's fixture uses *the interpreter running the test* (the `.venv`),
which does have those dependencies, so the probe correctly succeeds and the launcher
never falls back — and the trace assertion fails.

- **Failing at `HEAD` (`3518327`) too**, proven in a clean worktree.
- **Not a product bug:** on a machine where `python3` has no dependencies, the fallback
  is exactly what happens.
- **Fix, if wanted:** give the fixture a dep-free interpreter (a bare `python3` shim
  that only answers `--version`), so the fallback path is genuinely reached. That is a
  test-only change; it was out of scope and risks asserting an artificial situation.

### G2 — `test_compact_ui.py`: `ui: the gauge is folding`

A compaction-gauge layout assertion. Red before this work and untouched by it — no
provider or command surface involved. Needs its own investigation.

### G3 — `test_crack.py` cannot run here

`FileNotFoundError: /tmp/…/real.potfile` — the crack suite needs `hashcat` and a
potfile, and neither is on this machine. Environment, not code.

### G4 — one point each in two large suites

`test_hunt.py` 575/576 and `test_phase4.py` 459/460. Both pre-existing, both outside
the routing surface. Not investigated beyond confirming the counts.

---

## Deliberately not done

### G5 — `uninstall.sh` does not remove a `PATH` line

If `install.sh` told the operator to add `export PATH="$HOME/.local/bin:$PATH"` to
`.zshrc`/`.bashrc`, `uninstall.sh` says the directory is still on `PATH` but does not
edit their shell rc. Editing a dotfile is a bigger, riskier change than removing a
program — a bad line can break every shell they open — and `~/.local/bin` is commonly
on `PATH` anyway. Reported, not edited.

### G6 — `uninstall.sh` does not touch a systemd unit

A Numes translation proxy can be installed as a systemd service. That is **not** part
of Lanthorn's install (Lanthorn speaks Chat Completions itself and needs no proxy), so
uninstalling Lanthorn correctly leaves it alone. If someone installed that proxy
separately, it is theirs to remove.

### G7 — no live Numes key was written to `~/.lanthorn`

The key that exists on this machine lives in `NUMES_API_KEY`. Lanthorn reads the environment variable (verified), and
`/numes-api-setup` would write its own profile — but no profile was created, because
that is the operator's credential to place. The route works today through
`NUMES_API_KEY` with no setup step.

### G8 — the TUI size sweep was headless, not a human terminal

The three-size sweep (80×24, 120×40, 200×60) was done: geometry and line widths were
measured from the compositor, and no rendered line exceeded the terminal at any size
(see `VERIFICATION.md` §7). What it is **not** is someone looking at a real terminal —
colours, cursor placement and scroll feel were not inspected by eye.

### G9 — `packaging/tokenjuice/` removal is a deleted directory

Recoverable from git: `git checkout HEAD -- packaging/tokenjuice`. Nothing in
`~/.lanthorn` was touched, and there was no live Token Juice installation to migrate on
this machine (§ the state directory did not exist before this session).

---

## GATE 2 items from the brief — untouched, by design

The brief's UI-gap list (`!` shell mode, session tabs, provider catalog UI, keybind
config UI, split/unified diff toggle) is **not** part of this request. The operative
instruction was the routing swap and `uninstall.sh`; adding five UI features on top
would have widened a provider change into a rewrite of an 11k-line file. None were
started, so none are half-finished. They remain as the brief describes them.
