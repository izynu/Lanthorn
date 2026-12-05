# Signing

## Android

```bash
# one-time keystore (RSA 2048, 30 years)
keytool -genkeypair -keystore release.jks -storepass android -keypass android \
  -alias release -dname "CN=Your Name, O=Your Org" -keyalg RSA -keysize 2048 -validity 10950

# sign (AFTER zipalign)
zipalign -p -f 4 unsigned.apk aligned.apk
apksigner sign --ks release.jks --ks-pass pass:android --key-pass pass:android \
  --v1-signing-enabled true --v2-signing-enabled true --out signed.apk aligned.apk

# verify
apksigner verify --print-certs --verbose signed.apk
```

- v1 (JAR) is needed only for API < 24. v2 covers 24+ and is what Play checks.
- v3 adds key rotation. v4 is for `adb install --incremental` only.
- **A signed APK cannot be re-signed with a different key** without uninstalling
  first — the OS rejects the update.
- Play App Signing: Google holds the real key; your keystore becomes the upload
  key. Back it up — losing it means you cannot publish updates.

## Windows (Authenticode)

```bash
# self-signed for internal distribution
openssl req -x509 -newkey rsa:2048 -keyout key.pem -out cert.pem -days 365 -nodes \
  -subj "/CN=Your Org"

osslsigncode sign -certs cert.pem -key key.pem -n "App Name" \
  -i https://example.com -ts -t http://timestamp.digicert.com \
  -in app.exe -out app-signed.exe

osslsigncode verify app-signed.exe
```

- **Self-signed certificates do not stop SmartScreen warnings.** Only an
  OV/EV certificate from a trusted CA, with accumulated reputation, does.
- Always timestamp (`-ts`). Without it the signature dies when the certificate
  expires.
- `signtool.exe` is the Windows-native equivalent; `osslsigncode` is the Linux
  port and produces byte-compatible output.

## macOS / iOS

- `codesign`, `notarytool`, `stapler`, `altool` — all **macOS only**. There is
  no Linux implementation that produces a valid Apple signature.
- An unsigned `.app` from `to-appbundle` runs after
  `xattr -dr com.apple.quarantine App.app` (or right-click → Open).
- An unsigned `.ipa` installs only through Sideloadly/AltStore, which re-sign
  with a free or paid Apple ID on the device side.
- Notarization requires a paid Apple Developer account ($99/yr) and a Mac or a
  macOS CI runner.

## Integrity, independent of platform signing

```bash
sha256sum dist/* > SHA256SUMS
minisign -Sm dist/app.apk          # or: cosign sign-blob
syft dist/app.apk -o spdx-json > sbom.json
```

Ship `SHA256SUMS` next to every artifact. It is the only provenance signal that
works identically on all five platforms.
