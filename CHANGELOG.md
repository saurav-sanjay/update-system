# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
