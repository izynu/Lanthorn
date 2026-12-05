---
name: app-packaging
description: Use when someone wants to turn any file, folder, script, dataset or web app into installable software — a Windows .exe or Setup.exe, an Android .apk, a macOS .app, an iOS .ipa or home-screen web app, or a Linux AppImage/.deb — or asks how to package, ship, distribute, sign or install an app on a device. Covers what is possible from Linux and what genuinely requires macOS or Windows.
license: MIT
allowed-tools: Bash, Read, Write, Edit, Glob, Grep
metadata:
  toolkit: ~/Claude-Workspace/packaging-toolkit
  verified_on: Kali GNU/Linux 2026.2, 2026-11-24
---

# App packaging

Turns an arbitrary file or folder into an installable artifact for every major
platform, on a Linux host, with no Windows or Mac machine.

## Decide the target first

| Goal | Command | Output |
|---|---|---|
| Windows double-click app | `appify SRC --name N --targets windows` | `N.exe` (icon + version embedded) |
| Windows installer | `to-exe-installer DIR --name N --launch app.exe` | `N-setup.exe` (NSIS: shortcuts, uninstaller) |
| Windows from a Python project | `to-exe-pyinstaller main.py --name N` | real PE, built inside Wine |
| Android installable app | `package-to-apk DIR --name N --package com.x.y --entry index.html` | signed `N.apk` |
| macOS app bundle | `appify SRC --name N --targets mac` | `N.app` (unsigned) |
| iPhone (no Mac) | `to-pwa DIR --name N --url https://...` | PWA + `install.mobileconfig` |
| iPhone from an existing build | `to-ipa App.app` | `<slug>.ipa` (unsigned) |
| Linux portable / package | `appify SRC --name N --targets linux` | `N` ELF + `N-x86_64.AppImage` + `N.deb` |

Everything lives in `~/Claude-Workspace/packaging-toolkit/bin/`. They are on
`PATH` via `/etc/profile.d/packaging-toolchain.sh`.

## The one rule that matters

**An `.apk` or a macOS `.app` is just a zip with a specific layout.** You do not
need Xcode or Android Studio to *assemble* them. What you cannot do on Linux is
*code-sign with Apple identities* or run *xcodebuild*. Never tell the user iOS is
impossible — give them `to-pwa` (works everywhere, no Apple account) or
`to-ipa` on a CI-built bundle, and name the macOS step they still need.

## Verification is mandatory

Never report success without running the verifier for the artifact:

```bash
apksigner verify --print-certs app.apk          # must print "Verifies"
osslsigncode verify app.exe                     # Authenticode digest match
file app.exe                                    # must be PE32+/PE32, not ELF
unzip -l app.apk | grep classes.dex             # dex really inside
python3 -c "import plistlib;plistlib.load(open('App.app/Contents/Info.plist','rb'))"
dpkg-deb -I app.deb                             # control fields parse
```

A Linux-hosted `.exe` that runs is proof of format; it is *not* proof it runs on
Windows. Say so when the distinction matters.

## Traps that have already bitten on this machine

- `go build -ldflags "-H windowsgui"` while `GOOS=linux` silently emits a **PE**.
  The flag is Windows-only and lives inside the windows branch for that reason.
- `mktemp -d` is mode 0700; `appimagetool` refuses and aborts. Always `chmod 755`.
- `aapt2 compile --dir res` compiles every file under `res/`, so template files
  named `*.in` must live outside it.
- Sign order is fixed: `zipalign` → `apksigner`. Reversing it voids v2/v3.
- appimagetool needs a real PNG `.DirIcon`; a text placeholder fails the check.
- Go-built Windows PEs have **no `.rsrc` section** to patch afterwards. The icon
  must go in at link time via a `windres`-compiled `.syso`.
- PyInstaller is not a cross-compiler. On Linux it emits ELF. Use Wine.

## Reference

- `references/targets.md` — per-platform detail, exact tool chains, limits
- `references/signing.md` — keystores, Authenticode, what is macOS-only
- `references/troubleshooting.md` — error message → cause → fix
