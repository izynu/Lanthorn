---
name: ship-any-file
description: Use when someone says "turn this into an app", "make this installable", "package this for Windows/Mac/phone", "how do I ship this", or hands over a file/folder/project and asks how to distribute it to non-technical users. Chooses the right target and format, then delegates the actual build to the app-packaging skill.
license: MIT
allowed-tools: Bash, Read, Glob, Grep
metadata:
  verified_on: Kali GNU/Linux 2026.2, 2026-11-24
---

# Ship any file

A triage layer. It answers "what should this become?" and hands the build to
`app-packaging`.

## Step 1 — classify the input

```bash
file -b "$SRC"                 # binary? text? archive? directory?
ls -la "$SRC" 2>/dev/null
```

| Input | Target choice |
|---|---|
| A document / dataset / single data file (`.pdf`, `.csv`, `.xlsx`, `.zip` of assets) | **wrap, don't compile.** `appify` or `package-to-apk` with that file as the entry |
| A folder of static web files (`index.html`) | PWA first, then WebView APK, then desktop wrapper |
| A Python project (`setup.py`, `pyproject.toml`, `main.py`) | Nuitka/PyInstaller for desktop; Briefcase for mobile |
| A Node/Electron project (`package.json` + `electron`) | `electron-builder` |
| A Go/Rust project | native cross-compile — cheapest and smallest |
| A Kivy app | `buildozer` → APK |

## Step 2 — ask only what actually changes the build

Do not interview. Derive from the tree, and ask at most these two:

1. **Which platform must it run on first?** Windows, macOS, Android, iPhone, or
   Linux. This is the only choice that changes every command.
2. **Does it need to pass a store review, or just be handed to people?** Store
   means signing certificates and target-SDK floors; "handed to people" means an
   unsigned artifact plus install instructions.

If the answer is iPhone and there is no Mac, say so plainly and offer `to-pwa`
first — it needs no Apple account and never expires.

## Step 3 — pick the smallest thing that works

Order of preference, cheapest first:

1. **Go/Rust single binary** — no runtime, no installer machinery, ~2 MB.
2. **Static payload wrapper** (`appify`) — works for arbitrary file types.
3. **Native packager** (nfpm, NSIS, aapt2) — when the user needs a real
   installer with shortcuts and an uninstall entry.
4. **Framework packager** (electron-builder, briefcase, buildozer) — only when
   the project already requires the framework.

Never reach for Electron to wrap a PDF. That is a 150 MB answer to a 2 MB
question.

## Step 4 — always ship three extras

```bash
sha256sum dist/* > dist/SHA256SUMS
```

- `SHA256SUMS` for every artifact
- a one-paragraph `INSTALL.txt` in the user's language (what to double-click,
  what the SmartScreen/Gatekeeper warning looks like and why it is safe)
- the exact version/target-SDK used, so a rebuild is reproducible

## Hand-off

Once target and format are chosen, load `app-packaging` and use the table there.
Do not re-implement any packaging logic in this skill.
