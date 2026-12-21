# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.3.0] - 2026-12-21

### Added
- **Windows 10/11 support**:
  - `winget` (`[WINGET]`): refreshes sources (`winget source update`), parses fixed-width table output with ANSI/spinner stripping and pinned/explicit-target footer reporting, supports `--include-unknown` (and `--winget-only`), and upgrades selected packages silently (`winget upgrade --id <id> --exact --silent --accept-package-agreements --accept-source-agreements`), including `msstore` apps.
  - Optional **Scoop** (`[SCOOP]`): refreshes buckets (`scoop update`), checks `scoop status --local` (skipping/reporting held apps), upgrades selected apps unprivileged, and previews/runs cleanup for old app versions (`scoop cleanup *`) and download cache (`scoop cache rm *`).
  - Optional **Chocolatey** (`[CHOCO]`): checks `choco outdated --limit-output` (skipping/reporting pinned packages) and upgrades selected packages when running elevated as Administrator (warns and skips cleanly when non-elevated).
  - Optional **Windows Update** (`[WIN]`): queries pending software updates via the built-in `Microsoft.Update.Session` COM API in PowerShell (zero external modules required; `--winupdate-only` / `--no-winupdate`), installs selected updates when running as Administrator, and tracks reboot requirements.
  - **Antigravity Desktop on Windows** (`[APP] antigravity`): auto-detects `%LOCALAPPDATA%\Programs\Antigravity`, `%ProgramFiles%\Antigravity`, or `%ProgramFiles(x86)%\Antigravity` (or `$ANTIGRAVITY_DIR`), skips when managed by `winget`, resolves `windows-arm` (including WOW64 emulation via `PROCESSOR_ARCHITEW6432`) vs `windows-x64` `.exe`, checks running processes via `tasklist`, and runs the NSIS installer silently (`/S`).
  - **Windows Console & Core Runtime**: conditional POSIX/Windows stdlib imports, `ENABLE_VIRTUAL_TERMINAL_PROCESSING` VT100 setup, `msvcrt` interactive checklist backend, UTF-8 safe `subprocess` decoding, `ctypes` Administrator detection (`IsUserAnAdmin`), and `winreg` reboot-pending detection (CBS & Windows Update keys).
  - **PowerShell installer & uninstaller**: added `install.ps1` (supports local `-Link`/`-Prefix` and remote `irm | iex`, skips Windows Store Python stub aliases, pins concrete Python `3.10+` in `update-system.cmd`, optionally installs Python via `winget`, manages User `PATH`) and `uninstall.ps1`.
- Cross-platform Windows unit tests and a `windows-latest` GitHub Actions CI job.
- Updated `Makefile` `dist` target to bundle `install.ps1` and `uninstall.ps1`.

## [1.2.0] - 2026-12-21

### Added
- `--self-update` flag (also supports `--dry-run` / `-n`): checks GitHub's latest release, displays release-note highlights and the full release URL, detects install layout (standalone copy, git symlink/checkout, or `.deb` package), verifies shebang + syntax + version on downloaded scripts, preserves your pinned Python shebang, and atomically replaces standalone installs (elevating via `sudo` only when required).
- Non-blocking background release check during normal and `--dry-run` runs that prints an end-of-run notice with release-note highlights and the right upgrade command whenever a newer `update-system` release is available.
- `UPDATE_SYSTEM_NO_UPDATE_CHECK=1` environment variable to opt out of passive update checks.
- Unit tests for release JSON parsing, release-note summarization, shebang preservation, script verification, dry-run/replace flows, and git-symlink detection.

## [1.1.1] - 2026-12-21

### Added
- Live `StatusSpinner` with elapsed timer, terminal-width truncation, and slow-step hints (e.g., `softwareupdate -l` displays `can take 15-60s; use --no-macos to skip` after 4s) on interactive TTYs, with plain `[INFO]`/`[OK]` lines on non-TTY output.
- Progress and elapsed-time summaries for APT/Homebrew index refreshes, all update checks (`APT`, `Snap`, `Homebrew`, `mas`, `softwareupdate`, `Antigravity`, Homebrew cask ownership check), cleanup discovery (`APT`, `Snap`, `Homebrew`), and macOS Antigravity `.dmg` mount/copy/detach steps.
- Unit and PTY tests covering `StatusSpinner` in both non-TTY and interactive TTY modes.

## [1.1.0] - 2026-12-21

### Added
- **macOS support** (Apple Silicon & Intel, macOS 12+):
  - Homebrew formulae (`[BREW]`) and casks (`[CASK]`) via `brew update`, `brew outdated --json=v2` (skipping/reporting pinned formulae; optional `--greedy` for auto-updating casks), selective `brew upgrade`, and unprivileged cleanup (`brew autoremove`, `brew cleanup`).
  - Optional Mac App Store integration (`[MAS]`) via `mas outdated` and `mas upgrade <ids...>`.
  - macOS system updates (`[MACOS]`) via `softwareupdate -l` and `sudo softwareupdate -i`, with Apple Silicon Volume Owner auth warnings and restart tracking (`--macos-only`, `--no-macos`).
  - Antigravity macOS `.app` / `.dmg` updater (`[APP] antigravity`): auto-detects `/Applications/Antigravity.app` or `~/Applications/Antigravity.app`, skips when managed by Homebrew Cask, reads version from `Contents/Resources/app.asar` (with `Info.plist` fallback), supports `darwin-arm` (including under Rosetta 2) and `darwin-x64`, mounts via `hdiutil attach -plist`, copies with `ditto`, swaps atomically with rollback, and always detaches cleanly.
- New CLI flags: `--brew-only`, `--mas-only`, `--macos-only`, `--no-macos`, and `--greedy`.
- Cross-platform macOS unit tests and `macos-latest` GitHub Actions CI job.
- `install.sh`: macOS Python `3.10+` discovery (Homebrew & python.org paths without triggering Xcode CLT GUI prompt), stable Homebrew symlink pinning, Homebrew `python3` auto-install fallback, Bash 3.2 `set -u` empty-array safety, and `zsh` (`~/.zshrc`) PATH hint.

### Fixed
- `install.sh`: Walk up to the nearest existing ancestor directory before deciding whether `sudo` is needed, avoiding unnecessary `sudo` prompts when `~/.local` does not yet exist.

## [1.0.1] - 2026-12-21

### Fixed
- `install.sh`: Automatically install `python3` via `apt-get` on minimal Ubuntu/Debian systems when Python `3.10+` is missing.
- `install.sh` & `.deb` package: Prefer system `/usr/bin/python3` when available, fall back to resolved version-manager interpreters (`pyenv`, `conda`, `mise`, `asdf`, `uv`), and pin the concrete Python path in the installed shebang so switching environments never breaks `update-system`.

## [1.0.0] - 2026-12-21

### Added
- Interactive inline terminal checklist (`termios` / `/dev/tty`) with `↑`/`↓`/`j`/`k`, `PgUp`/`PgDn`, `Home`/`End`, `Space`, `a` (toggle all), `n` (clear all), `Enter`, and `q`/`Esc` controls.
- Selective APT package updates (`apt-get install`) that preserve `apt-mark auto` flags on auto-installed dependencies and wait up to 60s for dpkg locks (`DPkg::Lock::Timeout=60`).
- Selective Snap application updates (`snap refresh <names...>`).
- Optional Antigravity 2.0 Linux tarball updater (`[APP] antigravity`): reads installed version from `app.asar`, checks `antigravity.google/download`, extracts both flat and nested archives (`antigravity` or `antigravity-app`), creates an `antigravity -> antigravity-app` compatibility symlink when needed, preserves directory ownership and `chrome-sandbox` (`4755`) permissions, performs an atomic directory swap with rollback, and reminds you to restart if running.
- Interactive cleanup confirmation for `apt-get autoremove --purge`, `/var/cache/apt/archives` `.deb` cleanup, and superseded `disabled` Snap revisions (protecting the current revision of any manually disabled Snap).
- System reboot check via `/var/run/reboot-required` and `/var/run/reboot-required.pkgs`.
- CLI flags: `-V`/`--version`, `-y`/`--yes`/`--all`, `-n`/`--dry-run`, `--no-clean`, `--apt-only`, `--snap-only`, `--antigravity-only`, `--no-antigravity`, and `-h`/`--help`.
- Environment overrides: `ANTIGRAVITY_DIR` and `NO_COLOR`.
- `install.sh` (supports local installs, `--link`, `--system`, and piped `curl | bash` remote installs), `uninstall.sh`, `Makefile` (`deb` & `dist` packaging), `VERSION`, `unittest` + PTY test suite, and GitHub Actions CI & release workflows.
