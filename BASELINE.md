# BASELINE — before the numes-ai swap

Recorded 2026-11-22, on `main` at `3518327`, clean working tree.

## GATE 0 — runnable

```
$ python3 -m venv .venv
$ .venv/bin/pip install --upgrade pip
$ .venv/bin/pip install -r requirements.txt
```

Result: **exit 0**. Key resolutions:

| package | version |
|---|---|
| textual | 8.2.8 |
| rich | 15.0.0 |
| anthropic | 2.12.0 |
| pyyaml | 6.0.4 |
| markdown-it-py | 4.3.0 |
| lanthorn | 1.0.0 (editable) |

`litellm[proxy]` stayed out, as `requirements.txt` requires — it pins `rich<14` and
would have downgraded the 15.0.0 that `textual 8.x` needs. No resolution conflict arose.

## Test sweep

Tests are standalone scripts (`python tests/test_x.py`), not pytest. 59 scripts run.

**54 suites green.** Suites that report a non-standard trailing line:

| script | trailing line | status |
|---|---|---|
| test_ad.py | 172/172 passed | green |
| … (52 others) | N/N passed | green |

**Non-green at baseline (pre-existing, unrelated to this work):**

| script | output | classification |
|---|---|---|
| `test_compact_ui.py` | `FAILED: ui: the gauge is folding` | pre-existing UI layout assertion; not touched by a provider swap |
| `test_crack.py` | `FileNotFoundError: /tmp/…/real.potfile` | environment: needs `hashcat`'s potfile; not present on this box |
| `test_hunt.py` | `575/576 passed` | one pre-existing failure |
| `test_phase4.py` | `459/460 passed` | one pre-existing failure |

`test_install.py`, `test_macos_portability.py`, `test_requirements.py`,
`test_scope_validator.py`, `test_panes.py`, `test_opencode.py`, `test_gradient.py`
print a trailing `PASS …` / `all … checks passed` line rather than `N/M`, and are green.

## Routing suites specifically

```
test_sources          81/81 passed
test_providers        57 passed, 0 failed
test_openai_compat    178/178 passed
test_tokenjuice_key   69/69 passed
test_model_switch     25/25 passed
```

Note: `test_sources.py` reports **81/81** here, not the 80/81 the brief warned about.
No `~/.lanthorn` exists on this machine, so the environment-dependent tokenjuice-key
assertion passes. This is confirmed-by-running, not assumed.

## Machine facts relevant to the swap

- `~/.lanthorn` does **not** exist. No persisted source selection, theme or effort.
- `NUMES_API_KEY` is exported on this machine. Never printed, never copied.
- A Numes translation proxy is **running** on `127.0.0.1:4000`
  (`{"ok": true, "model": "deepseek/deepseek-v4.1-flash:free", "upstream": "https://api.numes.ai/api/v1"}`).
  Lanthorn does not need it — it speaks Chat Completions itself — but its
  `/health` confirms the upstream is reachable from this box.
- `GET https://api.numes.ai/api/v1/models` is **key-gated**: 401
  `invalid credentials` with no key, 200 with one. The authenticated catalog
  carries **308 models**, each with a real `context_length` and a real
  `pricing` block (prompt/completion per token) — richer than any other
  provider in this tree. 9 ids end in `:free` and price at 0.
