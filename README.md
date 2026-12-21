# update-system

![update-system interactive terminal updater preview](docs/assets/social-preview.png)

An interactive command-line updater for **Linux (Ubuntu/Debian)** (`APT`, `Snap`), **macOS** (`Homebrew`, `Mac App Store`, `softwareupdate`), and **Windows 10/11** (`winget`, `Scoop`, `Chocolatey`, `Windows Update`)—plus optional **Antigravity** desktop releases—letting you pick exactly what to update and clean up through a lightweight terminal checklist.

Zero external Python dependencies. Works out of the box with standard Python 3.10+.

## Platform Support

| Platform | Status | Supported Sources |
| :--- | :--- | :--- |
| **Linux (Ubuntu / Debian)** | Supported | `APT`, `Snap`, Antigravity (`.tar.gz`) |
| **macOS (Apple Silicon & Intel)** | Supported | `Homebrew` (formulae & casks), `mas` (optional), `softwareupdate`, Antigravity (`.dmg`) |
| **Windows (10 / 11)** | Supported | `winget`, `Scoop` (optional), `Chocolatey` (optional), `Windows Update` (COM), Antigravity (`.exe`) |

---

## Features

- **Unified interactive checklist**: Browse all available updates (`[APT]`, `[SNAP]` on Linux; `[BREW]`, `[CASK]`, `[MAS]`, `[MACOS]` on macOS; `[WINGET]`, `[SCOOP]`, `[CHOCO]`, `[WIN]` on Windows; `[APP]` for Antigravity) in one scrollable terminal checklist with `current -> target` versions and details.
- **Selective updates**:
  - **APT (Linux)**: Upgrades only the packages you check (`apt-get install`) and preserves `apt-mark auto` flags on automatically installed dependencies so `autoremove` keeps working properly.
  - **Snap (Linux)**: Refreshes only the Snaps you choose (`snap refresh <names...>`), with clear hints if an app like Firefox or VS Code is currently running.
  - **Homebrew Formulae & Casks (macOS)**: Refreshes metadata (`brew update`), inspects `brew outdated --json=v2` (skipping and reporting pinned formulae; supports `--greedy` for auto-updating casks), upgrades selected formulae (`brew upgrade --formula`) and casks (`brew upgrade --cask`)—always running unprivileged (never under `sudo`).
  - **Mac App Store (macOS, optional)**: Auto-detected when `mas` is installed (`mas outdated` -> `mas upgrade <ids...>`). Skipped cleanly if `mas` is not installed.
  - **macOS System Updates (`softwareupdate`)**: Checks `softwareupdate -l`, lets you select individual updates, installs via `sudo softwareupdate -i`, warns about interactive Volume Owner auth for full macOS OS upgrades on Apple Silicon, and tracks restart requirements.
  - **winget (Windows)**: Refreshes sources (`winget source update`), parses table output (including `msstore` apps and pinned/explicit-target reporting; supports `--include-unknown`), and upgrades selected packages silently with `--exact --silent --accept-package-agreements --accept-source-agreements`.
  - **Scoop (Windows, optional)**: Auto-detected when installed; refreshes buckets (`scoop update`), inspects `scoop status --local` (skipping held apps), upgrades unprivileged, and previews/runs cleanup for old versions and download cache.
  - **Chocolatey (Windows, optional)**: Auto-detected when installed; checks `choco outdated --limit-output` (skipping pinned packages), and upgrades selected packages when run from an Administrator terminal.
  - **Windows Update (Windows, optional)**: Queries pending software updates via the built-in `Microsoft.Update.Session` COM API in PowerShell (zero external modules required; skip with `--no-winupdate`), installs selected updates when running as Administrator, and tracks reboot requirements.
  - **Antigravity (optional)**:
    - **Linux**: Automatically detected at `/opt/antigravity` (or `$ANTIGRAVITY_DIR`), swaps tarballs atomically with rollback, preserves `chrome-sandbox` setuid permissions (`4755`), and keeps an `antigravity -> antigravity-app` symlink.
    - **macOS**: Automatically detected at `/Applications/Antigravity.app` or `~/Applications/Antigravity.app` (or `$ANTIGRAVITY_DIR`), skipped automatically if managed by Homebrew Cask, reads version from `Contents/Resources/app.asar` (with `Info.plist` fallback), downloads `darwin-arm` (Apple Silicon, including under Rosetta 2) or `darwin-x64` `.dmg`, mounts via `hdiutil`, copies with `ditto`, swaps atomically with rollback, and detaches cleanly.
    - **Windows**: Automatically detected at `%LOCALAPPDATA%\Programs\Antigravity`, `%ProgramFiles%\Antigravity`, or `%ProgramFiles(x86)%\Antigravity` (or `$ANTIGRAVITY_DIR`), skipped automatically if managed by `winget`, resolves `windows-arm` (including WOW64 emulation) or `windows-x64` `.exe`, and runs the NSIS installer silently (`/S`).
- **Interactive cleanup confirmation**: Prompts before removing anything—previewing exact counts and sizes for:
  - Unused APT dependencies & old kernels (`apt-get autoremove --purge`)
  - Cached `.deb` archives in `/var/cache/apt/archives` (`apt-get clean`)
  - Superseded `disabled` Snap revisions (while protecting the current revision of any Snap you intentionally disabled)
  - Unused Homebrew formula dependencies (`brew autoremove`)
  - Old Homebrew Cellar/Caskroom versions and stale cache (`brew cleanup`)
  - Old Scoop app versions (`scoop cleanup *`) and download cache (`scoop cache rm *`)
- **Reboot status check**: Reads `/var/run/reboot-required` (Linux), tracks `Action: restart` updates installed via `softwareupdate` (macOS), or checks pending Windows reboot registry keys (`winreg`) and WUA install results (Windows).
- **Resilient & script-friendly**: Waits up to 60s on dpkg locks (`DPkg::Lock::Timeout=60`), auto-skips missing managers, and supports `--dry-run` and `-y`/`--all` for automation.

---

## Requirements

- **OS**:
  - **Linux**: Ubuntu 22.04 LTS / 24.04 LTS / 26.04 LTS or Debian-based Linux (`apt-get`)
  - **macOS**: macOS 12+ (Apple Silicon or Intel)
  - **Windows**: Windows 10 / 11 (x64 or ARM64)
- **Python**: Python `3.10+` (standard library only)
  - On **Linux**, `install.sh` prefers `/usr/bin/python3`, falls back to active version managers (`pyenv`/`conda`/`mise`/`uv`) by pinning the resolved interpreter path, and installs `python3` via `apt` if missing.
  - On **macOS**, `install.sh` checks Homebrew (`/opt/homebrew/bin`, `/usr/local/bin`) and python.org framework installs first (avoiding triggering the Xcode CLT GUI popup on `/usr/bin/python3`), keeps stable Homebrew symlink paths, and auto-installs `python3` via Homebrew if available.
  - On **Windows**, `install.ps1` detects `py -3`, standard Python installs, and `PATH` interpreters (ignoring Microsoft Store stub aliases), pins the concrete `python.exe` path in `update-system.cmd`, and can auto-install Python 3.12 via `winget`.
- **Optional**: `snapd` (Linux), `brew` / `mas` (macOS), `scoop` / `choco` (Windows), `curl` (progress-bar downloads for Antigravity; falls back to `urllib` if absent), `sudo`

---

## Installation

### Quick Install (One-Line Command — Recommended)

No `git` clone needed. Installs directly to `/usr/local/bin/update-system` so you can run `update-system` immediately in any terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/saurav-sanjay/update-system/main/install.sh | sudo bash
```

Prefer a user-local install without `sudo` (`~/.local/bin/update-system`)? Run:

```bash
curl -fsSL https://raw.githubusercontent.com/saurav-sanjay/update-system/main/install.sh | bash
```

### Quick Install (Windows — PowerShell)

No `git` clone needed. Installs to `%LOCALAPPDATA%\Programs\update-system\bin` and adds it to your User `PATH`:

```powershell
irm https://raw.githubusercontent.com/saurav-sanjay/update-system/main/install.ps1 | iex
```

From a local clone on Windows:

```powershell
.\install.ps1 -Link   # Points update-system.cmd shim at the repo
```

### Debian / Ubuntu `.deb` Package

Download `update-system_1.3.0_all.deb` from the **Releases** page and install with `apt`:

```bash
curl -fLO https://github.com/saurav-sanjay/update-system/releases/download/v1.3.0/update-system_1.3.0_all.deb
sudo apt install ./update-system_1.3.0_all.deb
```

Remove anytime with `sudo apt remove update-system`.

### From Source (Developers)

```bash
git clone https://github.com/saurav-sanjay/update-system.git
cd update-system
./install.sh --link   # Symlinks ~/.local/bin/update-system to the repo
```

Other local install options:

```bash
./install.sh          # Copy to ~/.local/bin/update-system
./install.sh --system # Copy to /usr/local/bin/update-system
./install.sh --prefix /path/to/bin
```

### Uninstall

```bash
# If installed via .deb:
sudo apt remove update-system

# If installed via install.sh:
./uninstall.sh          # Remove ~/.local/bin/update-system
./uninstall.sh --system # Remove /usr/local/bin/update-system
./uninstall.sh --all    # Remove both
```

```powershell
# On Windows (PowerShell):
.\uninstall.ps1
```

---

## Usage

Run `update-system` in your terminal:

```bash
update-system
```

### Interactive Checklist Controls

| Key | Action |
| :--- | :--- |
| `↑` / `↓` or `k` / `j` | Move cursor up / down |
| `PgUp` / `PgDn` | Scroll by page |
| `Home` / `End` | Jump to first / last item |
| `Space` | Toggle current item |
| `a` | Toggle all items on / off |
| `n` | Clear all selections |
| `Enter` | Confirm selection (`0` selected skips upgrades / cleanup) |
| `q` or `Esc` | Quit (on update prompt) or skip (on cleanup prompt) |

### CLI Options

| Flag | Description |
| :--- | :--- |
| `-V`, `--version` | Print version and exit |
| `-n`, `--dry-run` | Refresh package indexes and print available updates & cleanup tasks without making changes |
| `-y`, `--yes`, `--all` | Non-interactive mode: install all updates and run all cleanup tasks |
| `--no-clean` | Skip the cleanup discovery and checklist |
| `--apt-only` | Only check, update, and clean APT packages (Linux) |
| `--snap-only` | Only check, update, and clean Snap applications (Linux) |
| `--brew-only` | Only check, update, and clean Homebrew formulae and casks (macOS) |
| `--mas-only` | Only check and update Mac App Store apps via `mas` (macOS) |
| `--macos-only` | Only check and update macOS system updates via `softwareupdate` (macOS) |
| `--no-macos` | Skip macOS `softwareupdate` system updates |
| `--greedy` | Include auto-updating and `:latest` Homebrew casks (macOS) |
| `--winget-only` | Only check and update `winget` packages (Windows) |
| `--scoop-only` | Only check, update, and clean Scoop apps (Windows) |
| `--choco-only` | Only check and update Chocolatey packages (Windows) |
| `--winupdate-only` | Only check and update Windows Update OS updates (Windows) |
| `--no-winupdate` | Skip Windows Update OS updates (Windows) |
| `--include-unknown` | Include `winget` packages with unknown installed versions (Windows) |
| `--antigravity-only` | Only check and update Antigravity |
| `--no-antigravity` | Skip checking or updating Antigravity even if installed |
| `--self-update` | Check for and install a newer release of `update-system` itself (preserving your pinned Python shebang; detects git-link and `.deb` installs) |
| `-h`, `--help` | Show help message and exit |

### Environment Variables

| Variable | Default | Description |
| :--- | :--- | :--- |
| `ANTIGRAVITY_DIR` | `/opt/antigravity` (Linux) / `/Applications/Antigravity.app` (macOS) / `%LOCALAPPDATA%\Programs\Antigravity` (Windows) | Override the Antigravity installation directory |
| `UPDATE_SYSTEM_NO_UPDATE_CHECK` | *(unset)* | Set to `1` to disable the background check/notice for newer `update-system` releases |
| `NO_COLOR` | *(unset)* | Disable ANSI color output when set to any non-empty value |

---

## Example Output

Dry run preview:

```text
$ update-system --dry-run

==> Checking APT Updates
[INFO] Refreshing APT package lists...
...

==> Checking Snap Updates
[INFO] Querying Snap Store for available updates...

==> Checking Antigravity Updates
[INFO] Checking antigravity.google/download for latest release...

==> Available Updates (Dry Run)
  [APT]    curl                         8.5.0-2 -> 8.5.0-3
  [SNAP]   firefox                      161.0-1 (r9303) -> 162.0-1 (r9362) [313MB]
  [APP]    antigravity                  2.41.1 -> 2.42.0 [tarball]

==> Available Cleanup Tasks (Dry Run)
  [APT]  Clean APT .deb cache (42.3 MB in /var/cache/apt/archives)
  [SNAP] Remove old disabled revision: firefox (rev 9113, 158.0-1)

==> Reboot Status
[OK] No reboot required.

==> Summary
Elapsed time: 0m 4s
[OK] Dry run completed (no packages were upgraded or removed).
```

Windows dry-run preview:

```text
PS> update-system --dry-run

==> Checking winget Updates
[OK] Refreshing winget sources — Sources refreshed (1.8s)
[OK] Checking outdated winget packages — 1 package(s) available (2.4s)

==> Checking Scoop Updates
[OK] Refreshing Scoop & buckets — Buckets refreshed (1.2s)
[OK] Checking outdated Scoop apps — 1 app(s) available (0.5s)

==> Checking Windows Updates
[OK] Querying Windows Update — 1 update(s) available (6.2s)

==> Available Updates (Dry Run)
  [WINGET] PowerShell                   7.4.6 -> 7.5.0
  [SCOOP]  jq                           1.7.0 -> 1.7.1
  [WIN]    2026-12 Cumulative Update    KB5048667 [50.0 MB, restart]
```

---

## Troubleshooting

- **`Interactive mode requires a terminal (/dev/tty)`**: You ran `update-system` without a TTY (for example in a cron job or non-interactive script). Use `update-system -y` or `update-system --dry-run`.
- **`Snap refresh failed` while an app is open**: Snap refuses to refresh applications with running processes (such as Firefox or VS Code). Close the open Snap app and re-run `update-system --snap-only`.
- **`Antigravity is currently running` warning**: The update was staged and swapped cleanly on disk; close and reopen Antigravity to launch the new version.
- **`Do not run update-system with sudo on macOS`**: Homebrew refuses to run as `root`, and Mac App Store (`mas`) updates require your logged-in user session. Run `update-system` normally without `sudo`; it will prompt for `sudo` only when needed (such as `softwareupdate -i` or a root-owned `/Applications/Antigravity.app`).
- **`~/.local/bin` not on `PATH` on macOS**: Add `export PATH="$HOME/.local/bin:$PATH"` to `~/.zshrc`, or install system-wide to `/usr/local/bin` using `./install.sh --system`.
- **Windows Administrator warnings for Chocolatey / Windows Update**: `update-system` runs unprivileged by default so `winget` and `Scoop` work without elevation prompts. Listing `choco` and Windows Updates still works as a normal user; re-run from an **Administrator** PowerShell/Terminal to install them.
- **Harmless APT `N: Skipping acquire ... i386` notice**: Occurs if a third-party APT repository does not publish 32-bit packages on an `i386`-enabled Ubuntu machine; it is an informational APT notice and does not block updates.

---

## Development & Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for testing and pull request guidelines:

```bash
make lint   # Syntax and version-sync checks
make test   # Run unit and pseudo-terminal UI tests
```

## Versioning & Changelog

This project follows [Semantic Versioning](https://semver.org/). See [CHANGELOG.md](CHANGELOG.md) and [docs/releases/v1.3.0.md](docs/releases/v1.3.0.md) for release history and notes.

## License

Released under the [MIT License](LICENSE).
