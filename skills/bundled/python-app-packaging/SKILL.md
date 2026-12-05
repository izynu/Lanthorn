---
name: python-app-packaging
description: Use when packaging a Python project into a distributable — a standalone .exe, a macOS .app, a Linux binary, or an Android/iOS app from Kivy or BeeWare — or when choosing between PyInstaller, Nuitka, Briefcase and Buildozer. Covers the cross-compilation trap and the exact flags that avoid it.
license: MIT
allowed-tools: Bash, Read, Glob, Grep
metadata:
  verified_on: Kali GNU/Linux 2026.2, 2026-11-24
---

# Python app packaging

## Choose the tool

| Goal | Tool | Why |
|---|---|---|
| Small, fast desktop binary | **Nuitka** | compiles to C, ~2-5x faster startup than PyInstaller |
| Maximum compatibility, fastest to working | PyInstaller | most hooks, widest library support |
| Desktop + mobile from one project | **Briefcase** (BeeWare) | official project scaffolding, own SDK bootstrap |
| Kivy game/app → APK | Buildozer | python-for-android under the hood |
| Windows `.exe` from Linux | PyInstaller **inside Wine** | PyInstaller cannot cross-compile |

## The trap that wastes the most time

**PyInstaller is not a cross-compiler.** Running it on Linux produces an ELF no
matter what flags you pass. There is no `--target-platform windows` that works.

If you need a Windows `.exe` from Linux, either:

```bash
# A. run PyInstaller under Wine against a Windows Python  (toolkit does this)
pack/bin/to-exe-pyinstaller main.py --name "My App"

# B. rewrite as Go/Rust — a single static exe, no Python runtime at all
```

Option B produces a 2 MB binary instead of 40-80 MB and never breaks on a
missing DLL. Use it when the app is mostly logic, not a Python-only library.

## PyInstaller flags that matter

```bash
pyinstaller --onefile --windowed \
  --name "My App" \
  --icon app.ico \
  --add-data "assets:assets" \        # ':' on Linux/macOS, ';' on Windows (6.x+)
  --hidden-import pkg_resources \
  --collect-all somepackage \
  --version-file version.txt \
  main.py
```

- `--add-data` separator is **OS-dependent**: `:` everywhere except Windows `;`.
  Getting it wrong silently omits your data files.
- `--onefile` extracts to a temp dir each run (slow start). `--onedir` starts
  fast but ships a folder. Prefer `--onedir` + a real installer.
- Missing dynamic import → `--hidden-import`. Missing whole package → `--collect-all`.
- `--windowed` / `--noconsole` on Windows; without it a console window flashes.

## Nuitka

```bash
nuitka --standalone --onefile --enable-plugin=tk-inter \
  --windows-disable-console --mingw64 \
  --windows-icon-from-ico=app.ico \
  --output-dir=dist main.py
```

`--mingw64` lets Nuitka compile on Linux with mingw instead of MSVC. It still
produces a **Linux** binary unless you are on Windows — the flag only picks the
C compiler.

## Briefcase

```bash
briefcase new            # scaffold; writes pyproject.toml
briefcase create android
briefcase build android
briefcase package android --adhoc
```

Briefcase bootstraps its own Android SDK/NDK on first run. On Linux it targets
Android and Linux only; iOS/macOS/Windows need that host OS.

## Buildozer

```bash
buildozer init
# edit buildozer.spec: title, package.name, package.domain, requirements,
#                      android.api, android.minapi, android.archs
buildozer -v android debug
```

Two failures specific to headless/root hosts:

```bash
yes | buildozer ...      # it prompts "running as root, continue?" and dies on EOF
export VIRTUAL_ENV=/opt/bz313   # else it runs `pip install --user`
```

`VIRTUAL_ENV` is subtle: buildozer checks that variable to decide whether
`--user` is allowed, and a pipx install does not set it. Without it the build
dies with *"Can not perform a '--user' install"*.

**Host Python version matters more than anything else here.** python-for-android
must build wheels tagged for the target ABI; if buildozer itself runs on a host
Python newer than p4a supports, the recipe step dies with:

```
ERROR: <pkg>-cp314-cp314-android_24_arm64_v8a.whl is not a supported wheel
ImportError: cannot import name 'capture_logging' from 'pip._internal.utils.logging'
```

Buildozer 1.6.0 is validated on **Python 3.11–3.13**. On a host whose default is
3.14+, create a dedicated 3.13 env and run buildozer from it:

```bash
/usr/bin/python3.13 -m venv /opt/bz313
/opt/bz313/bin/pip install buildozer cython
export VIRTUAL_ENV=/opt/bz313 PATH=/opt/bz313/bin:$PATH
```

**But the target and host Python must match**, and p4a's own recipes decide the
target version (3.14.2 as of release 2026.05). Pinning
`requirements = python3==3.11` fails with
`python3 should have same version as hostpython3, 3.11.9 != 3.14.2`.

When the wheel still gets rejected, the real fault is in p4a's
`run_pymodules_install`: it installs ABI-tagged wheels with a plain
`pip install`, and pip only accepts tags for its own interpreter. The fix is to
declare the platform — `bin/patch-p4a` does this and is safe to re-run:

```bash
packaging-toolkit/bin/patch-p4a PROJDIR   # adds --platform + --python-version
```

p4a re-clones itself, so re-apply after a `buildozer android clean`.

**Finally, Gradle does the packaging, and its first invocation often fails on a
network hiccup** fetching `com.android.tools.build:gradle`. buildozer reports
this as a bare `gradlew failed!` with the real cause filtered out. Recover
without rebuilding anything:

```bash
D=PROJ/.buildozer/android/platform/build-arm64-v8a/dists/<dist_name>
cd "$D" && ./gradlew assembleDebug          # produces build/outputs/apk/debug/*.apk
```

All the expensive compilation is already cached at that point; this is seconds
to minutes, and the APK is valid (verify with `apksigner verify`).

Also: **do not** set `android.sdk_path` in `buildozer.spec`. Buildozer expects
the pre-2023 SDK layout (`tools/bin/sdkmanager`) and fails against a modern
`cmdline-tools` SDK. Let it bootstrap its own.

Confirmed working end to end on 2026-11-24: Kivy app → 21 MB signed APK,
`apksigner verify` → `Verifies`, `targetSdkVersion 36`, `minSdk 24`.

## Verify before shipping

```bash
file dist/app            # ELF / PE32+ / Mach-O — must match the target
./dist/app --version     # actually runs
ldd dist/app             # 'not a dynamic executable' is the ideal answer
du -h dist/app           # a 200 MB "hello world" means a packaging mistake
```
