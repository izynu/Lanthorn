# Troubleshooting — error → cause → fix

Every entry below was hit and fixed on this machine while building the toolkit.

## `exec format error` running a "Linux" binary

Cause: it is a PE, not an ELF. Almost always
`go build -ldflags "-H windowsgui"` combined with a non-Windows `GOOS` — Go emits
a PE regardless of GOOS when that flag is present.

```bash
file ./app          # PE32+ means this bug
# fix: only pass -H windowsgui when GOOS=windows
```

## `appimagetool: this directory has mode 0700`

Cause: `mktemp -d` returns 0700 and appimagetool refuses anything not readable by
other users.

```bash
chmod 755 "$APPDIR"
```

## `appimagetool: .DirIcon is neither a PNG nor an XPM image`

Cause: a text placeholder at `AppDir/.DirIcon`, or no `AppDir/<Icon>.png` for the
`Icon=` value named in the `.desktop` file. appimagetool derives `.DirIcon` from
a top-level PNG.

```bash
cp icon256.png "$APPDIR/$SLUG.png"
```

## `aapt2: error: invalid file path 'res/values/strings.xml.in'`

Cause: `aapt2 compile --dir res` compiles **every** file under `res/`. Template
files must not live there.

```bash
mv res/values/strings.xml.in templates/
```

## `apksigner verify` → "does not verify" / no v2 scheme

Cause: signing and aligning in the wrong order. `zipalign` rewrites offsets, so
running it after signing invalidates the v2 signature block.

```bash
zipalign -p -f 4 unsigned.apk aligned.apk          # first
apksigner sign ... --out signed.apk aligned.apk    # second
```

## Windows PE has no icon

Cause: Go-built PEs have **no `.rsrc` section** to patch post-build. Patching a
nonexistent section silently no-ops.

```bash
# correct: compile the icon into a .syso the linker picks up
x86_64-w64-mingw32-windres -i app.rc -o rsrc_windows_amd64.syso -O coff
go build ...
```

## `wine: it looks like wine32 is missing`

Cause: a 32-bit Windows prefix is requested. **64-bit-only Wine is fine for
every target here** — modern Windows, Go, and NSIS are all amd64. Ignore the
warning unless you specifically need a 32-bit PE.

## PyInstaller on Linux produced an ELF, not an `.exe`

Cause: PyInstaller is not a cross-compiler, by design. It always builds for the
host OS it runs on.

```bash
# run it under Wine against a Windows Python instead
bin/to-exe-pyinstaller main.py --name "My App"
```

## `javac: package androidx.core.content does not exist`

Cause: `FileProvider` is not in `android.jar`; it ships in the androidx AAR.

```bash
curl -sSLO https://dl.google.com/dl/android/maven2/androidx/core/core/1.13.1/core-1.13.1.aar
unzip -o core.aar classes.jar
# add classes.jar to the javac -cp and d8 --lib paths
```

## `sdkmanager` hangs or asks for a license

```bash
yes | sdkmanager --licenses
```

## `buildozer` first build takes forever

Expected. It downloads the Android NDK, SDK, and a Python-for-Android
toolchain — roughly 1 GB and 30-60 minutes on first run. Later builds reuse the
cache in `~/.buildozer`. Do not assume it hung.

## `buildozer`: `cp314-cp314-android_24_arm64_v8a.whl is not a supported wheel`

Cause: buildozer itself is running on a host Python newer than
python-for-android supports. p4a must produce wheels tagged for the target ABI;
the recipe step shells out to the host pip, which rejects them.

```bash
/usr/bin/python3.13 -m venv /opt/bz313       # buildozer 1.6.0 supports 3.11-3.13
/opt/bz313/bin/pip install buildozer cython
export VIRTUAL_ENV=/opt/bz313 PATH=/opt/bz313/bin:$PATH
yes | buildozer android debug
```

Stale build trees keep the old interpreter's output; after switching, clear
`PROJ/.buildozer/android/platform/build-*/` but keep `~/.buildozer` (SDK/NDK).

## `buildozer`: `ImportError: cannot import name 'capture_logging'`

Same root cause — a `build/venv` created by the old host Python. Removing the
`build-arm64-v8a` tree forces a fresh venv.

## `buildozer`: `sdkmanager path ".../tools/bin/sdkmanager" does not exist`

Cause: `android.sdk_path` was set in `buildozer.spec`, but buildozer expects the
pre-2023 SDK layout. Leave it commented out and let buildozer bootstrap its own
SDK.

## `npm` / `electron` install: `ENOSPC: no space left on device`

`/tmp` is often a small tmpfs, separate from `/`. Check `df -h /tmp`, not just
`df -h /`. Move build scratch off `/tmp` or clear it.

## `.deb` installs but the menu entry has no icon

Cause: the icon must be installed under the hicolor theme path **and** named
consistently with `Icon=` in the `.desktop` file.

```
/usr/share/icons/hicolor/256x256/apps/<slug>.png
```

## macOS `.app` "is damaged and can't be opened"

Cause: unsigned bundle quarantined by Gatekeeper.

```bash
xattr -dr com.apple.quarantine App.app
# or right-click the app → Open → Open
```

## Checking whether a tool is actually installed

```bash
for t in apktool aapt2 apksigner zipalign makensis osslsigncode windres \
         nfpm appimagetool linuxdeploy go rustc pkg electron-builder; do
  printf '%-16s' "$t"; command -v "$t" >/dev/null && echo ok || echo MISSING
done
```
