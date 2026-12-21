# update-system

![update-system interactive terminal updater preview](docs/assets/social-preview.png)

An interactive Ubuntu/Debian command-line updater that lets you pick which **APT packages**, **Snap apps**, and optional **Antigravity** desktop releases to update—and which cleanup tasks to run—through a lightweight terminal checklist.

Zero external Python dependencies. Works out of the box with standard Python 3.10+.

---

## Features

- **Unified interactive checklist**: Browse all available `[APT]`, `[SNAP]`, and `[APP]` updates in one scrollable terminal checklist with `current -> target` versions and download sizes.
- **Selective updates**:
  - **APT**: Upgrades only the packages you check (`apt-get install`) and preserves `apt-mark auto` flags on automatically installed dependencies so `autoremove` keeps working properly.
  - **Snap**: Refreshes only the Snaps you choose (`snap refresh <names...>`), with clear hints if an app like Firefox or VS Code is currently running.
  - **Antigravity (optional)**: Automatically detected if installed at `/opt/antigravity` (or `$ANTIGRAVITY_DIR`), compares your installed version against the latest Linux release, performs an atomic directory swap with rollback on failure, preserves `chrome-sandbox` setuid permissions (`4755`), and keeps an `antigravity -> antigravity-app` symlink for launcher compatibility. Skipped silently if not installed.
- **Interactive cleanup confirmation**: Prompts before removing anything—previewing exact counts and sizes for:
  - Unused APT dependencies & old kernels (`apt-get autoremove --purge`)
  - Cached `.deb` archives in `/var/cache/apt/archives` (`apt-get clean`)
  - Superseded `disabled` Snap revisions (while protecting the current revision of any Snap you intentionally disabled)
- **Reboot status check**: Reads `/var/run/reboot-required` and lists packages requesting a restart from `/var/run/reboot-required.pkgs`.
- **Resilient & script-friendly**: Waits up to 60s on dpkg locks (`DPkg::Lock::Timeout=60`), auto-skips missing managers, and supports `--dry-run` and `-y`/`--all` for automation.

---

## Requirements

- **OS**: Ubuntu 22.04 LTS / 24.04 LTS / 26.04 LTS or Debian-based Linux (`apt-get`)
- **Python**: Python `3.10+` (standard library only; `install.sh` prefers system `/usr/bin/python3`, falls back to active version managers like `pyenv`/`conda`/`mise`/`uv` by pinning the resolved interpreter path, and installs `python3` automatically via `apt` if missing)
- **Optional**: `snapd` (for Snap updates), `curl` (for progress-bar downloads when updating Antigravity; falls back to `urllib` if absent), `sudo`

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

### Debian / Ubuntu `.deb` Package

Download `update-system_1.0.1_all.deb` from the **Releases** page and install with `apt`:

```bash
curl -fLO https://github.com/saurav-sanjay/update-system/releases/download/v1.0.1/update-system_1.0.1_all.deb
sudo apt install ./update-system_1.0.1_all.deb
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
| `-n`, `--dry-run` | Refresh APT index and print available updates & cleanup tasks without making changes |
| `-y`, `--yes`, `--all` | Non-interactive mode: install all updates and run all cleanup tasks |
| `--no-clean` | Skip the cleanup discovery and checklist |
| `--apt-only` | Only check, update, and clean APT packages |
| `--snap-only` | Only check, update, and clean Snap applications |
| `--antigravity-only` | Only check and update Antigravity |
| `--no-antigravity` | Skip checking or updating Antigravity even if installed |
| `-h`, `--help` | Show help message and exit |

### Environment Variables

| Variable | Default | Description |
| :--- | :--- | :--- |
| `ANTIGRAVITY_DIR` | `/opt/antigravity` | Override the Antigravity installation directory |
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
  [APT]  curl                         8.5.0-2 -> 8.5.0-3
  [SNAP] firefox                      161.0-1 (r9303) -> 162.0-1 (r9362) [313MB]
  [APP]  antigravity                  2.41.1 -> 2.42.0 [tarball]

==> Available Cleanup Tasks (Dry Run)
  [APT]  Clean APT .deb cache (42.3 MB in /var/cache/apt/archives)
  [SNAP] Remove old disabled revision: firefox (rev 9113, 158.0-1)

==> Reboot Status
[OK] No reboot required.

==> Summary
Elapsed time: 0m 4s
[OK] Dry run completed (no packages were upgraded or removed).
```

---

## Troubleshooting

- **`Interactive mode requires a terminal (/dev/tty)`**: You ran `update-system` without a TTY (for example in a cron job or non-interactive script). Use `update-system -y` or `update-system --dry-run`.
- **`Snap refresh failed` while an app is open**: Snap refuses to refresh applications with running processes (such as Firefox or VS Code). Close the open Snap app and re-run `update-system --snap-only`.
- **`Antigravity is currently running` warning**: The update was staged and swapped cleanly on disk; close and reopen Antigravity to launch the new version.
- **Harmless APT `N: Skipping acquire ... i386` notice**: Occurs if a third-party APT repository does not publish 32-bit packages on an `i386`-enabled Ubuntu machine; it is an informational APT notice and does not block updates.

---

## Development & Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for testing and pull request guidelines:

```bash
make lint   # Syntax and version-sync checks
make test   # Run unit and pseudo-terminal UI tests
```

## Versioning & Changelog

This project follows [Semantic Versioning](https://semver.org/). See [CHANGELOG.md](CHANGELOG.md) and [docs/releases/v1.0.0.md](docs/releases/v1.0.0.md) for release history and notes.

## License

Released under the [MIT License](LICENSE).
