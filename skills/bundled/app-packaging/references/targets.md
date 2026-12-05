# Packaging targets — what actually works, from where

Verified on Kali GNU/Linux 2026.2, 2026-11-24. Every "works" below was executed,
not assumed.

## Windows

| Tool | Platform | Output | Status |
|---|---|---|---|
| `to-exe-installer` (NSIS 3.12) | Linux | `setup.exe` | verified: Nullsoft PE, PE32 |
| `appify --targets windows` (Go) | Linux | static PE32+, no runtime | verified: PE32+ |
| `to-exe-pyinstaller` (Wine) | Linux + Wine | PE with embedded CPython | requires one-time Wine bootstrap |
| `x86_64-w64-mingw32-gcc` | Linux | PE32+ | verified: MessageBox PE |
| `osslsigncode` 2.14 | Linux | Authenticode signature | verified: digest matches |
| electron-builder `--win` | Linux + Wine | NSIS installer | works; heavy (downloads Electron) |
| WiX / MSI | Linux + Wine | `.msi` | fragile under Wine; prefer NSIS |
| MSIX | **Windows only** | `.msix` | not possible here |

Key constraint: **PyInstaller is not a cross-compiler.** `pyinstaller` on Linux
produces an ELF. To get a Windows `.exe` from Python you must run PyInstaller
under Wine against a Windows Python — that is what `to-exe-pyinstaller` does.

Go is the cheapest reliable path: `GOOS=windows GOARCH=amd64 CGO_ENABLED=0`
gives a single static `.exe` with no DLLs and no runtime install.

## Android

| Tool | Output | Status |
|---|---|---|
| `package-to-apk` (aapt2→javac→d8→zipalign→apksigner) | signed `.apk` | verified: v2+v3 valid |
| `apktool` 2.7 | decode/rebuild existing APK | works |
| `bundletool` 1.17.2 | `.aab` → universal `.apk` | works |
| `buildozer` (Kivy/python-for-android) | `.apk` from Python | works; first build 30-60 min, ~1 GB downloads |
| `briefcase` 0.4.7 (BeeWare) | `.apk` from a Python project | works; bootstraps its own SDK |
| Capacitor + Gradle 8.14.3 | `.apk` from a web app | works; needs `gradle assembleDebug` |

Signing order is non-negotiable: **`zipalign -p -f 4` then `apksigner sign`.**
Signing first and aligning afterwards invalidates the v2 block.

Google Play requires `targetSdkVersion` >= 35 for 2026 submissions.

## iOS — read this before promising anything

An `.ipa` is a zip of `Payload/App.app`. **Assembling and validating that
structure works on Linux.** Everything that needs Apple's toolchain does not:

| Step | Linux | Notes |
|---|---|---|
| Compile Swift/ObjC → Mach-O | no | Go/Rust can cross-compile, Xcode projects cannot |
| Assemble `.ipa` from an existing `.app` | yes | `to-ipa` |
| Validate `Info.plist` + bundle layout | yes | `to-ipa` does this |
| Sign with an Apple identity | no | `codesign` is macOS-only |
| Upload to TestFlight | partial | `fastlane pilot` uploads, cannot build |
| Distribute a home-screen app | yes | PWA + `.mobileconfig` — `to-pwa` |

Three real routes to an installed iOS app from a Linux box:

1. **PWA** (`to-pwa`) — deploy static files, iPhone user taps Share → Add to
   Home Screen. No Apple account, no expiry. **This is the recommended default.**
2. **Cloud macOS CI** — GitHub Actions `macos-15` runner builds and signs, then
   uploads to TestFlight. Linux only orchestrates.
3. **Sideload** — build on CI, repack with `to-ipa`, install via Sideloadly or
   AltStore. Free Apple IDs expire the provisioning profile after 7 days.

## macOS

`.app` is a directory: `Contents/MacOS/<exe>`, `Contents/Info.plist`,
`Contents/Resources/<icon>.icns`. `appify --targets mac` produces this from
Linux with a Go Mach-O binary inside. It is **unsigned**, so Gatekeeper blocks
it until the user right-clicks → Open, or runs
`xattr -dr com.apple.quarantine App.app`. Real signing and notarization need a
Mac.

## Linux

| Format | Tool | Notes |
|---|---|---|
| AppImage | `to-appimage` (appimagetool + squashfs) | portable, single file; needs FUSE to run, or `--appimage-extract-and-run` |
| `.deb` | `to-deb` / `nfpm` 2.41 / `fpm` | verified |
| `.rpm` | `nfpm` / `rpmbuild` | works |
| raw ELF | `appify` | static, no deps |
| Snap | `snapcraft` | needs lxd/systemd — not viable headless |
| Flatpak | `flatpak-builder` | works but ~1 GB runtime |

## The generic "any file" principle

Every `appify`/`package-to-apk` call does the same three things:

1. tar/zip the source into a payload
2. embed that payload in a small launcher binary for the target platform
3. on first run, unpack to a cache dir and hand the entry file to the OS

That is why an arbitrary `.pdf`, `.csv`, a dataset, or a whole folder works with
no source-code changes. The launcher has no opinion about the file's contents.
