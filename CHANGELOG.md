# Changelog

All notable changes to Lanthorn. Versions follow [Semantic Versioning](https://semver.org/).

## [1.2.0] — 2026-11-30

A maintenance and cleanup release.

### Removed

- **The retired proxy route.** The whole second path is deleted from
  `zynu-claude` — `scripts/start-litellm.sh`, `config/`,
  `claude-desktop-integration/`, the desktop-gateway Windows pieces
  (`start-proxies.*`, `verify.*`), and the flags that only served it
  (`--start`, `--no-venv`, `--port`, `-SkipDesktop`, `-NoStart`).
  `zynu-claude` now installs only the CLI, its translation proxy and its
  per-provider shims.
- **The legacy mode alias.** Only `auto-run` remains.
- **The legacy state-directory adoption**, and the environment fallback that
  went with it.
- **The screenshots** in the `zynu-claude` package and their README embeds.

### Fixed

- **Windows argument pass-through (critical).** `zynu-claude.ps1` bound its
  arguments in a way that claimed every flag-shaped token, so `-p "..."`, `-c`,
  `-d` and `--debug` never reached `claude`. A bare `$args` forwards them
  verbatim.
- **Windows auto-update.** The updater passed a flag the installer no longer
  defines, so every successful update died on parameter binding; and the
  self-update launched a spaced `-File` path unquoted, silently disabling
  auto-update when the profile path contained a space.
- **Windows installer state.** The state file appended a row per install while
  the reader took the first one, so from the third install onward files read as
  user-modified. One row per path now, newest wins, and a row without `sha256`
  no longer throws under `Set-StrictMode`.
- **Python floor.** The Windows wrapper and installer disagreed (3.8 vs 3.10);
  both now require 3.8, which is all the stdlib-only proxy needs.
- **Test suite.** Fixed four long-standing failures (a stale reasoning
  assertion, a missing dependency stub in the PATH-python fallback, an
  over-broad NVIDIA key scan) and added guards for each Windows defect above.

### Changed

- The version is now derived from one place (`lanthorn.__version__`) by the MCP
  client and the README graphics generator, rather than repeated as literals.

## [1.0.0]

Initial release.
