# Contributing to `update-system`

Thank you for your interest in contributing!

## Principles

1. **Zero external runtime dependencies**: `bin/update-system` must run using only the Python 3.10+ standard library and standard Linux/macOS/Windows CLI tools.
2. **Safe defaults**: Never silently remove user packages or overwrite system state without clear confirmation or explicit `-y`/`--all` opt-in.
3. **Clean terminal restoration**: Any interactive UI changes must always restore terminal `termios` state and cursor visibility (`\033[?25h`), even on `Esc` or `Ctrl+C`.

## Local Development Setup

```bash
git clone https://github.com/saurav-sanjay/update-system.git
cd update-system
./install.sh --link
```

## Running Checks

```bash
make lint   # Syntax checks, bash syntax checks, and VERSION sync verification
make test   # Runs the full unittest + PTY suite in tests/
```

## Versioning & Releases

We use [Semantic Versioning](https://semver.org/) (`MAJOR.MINOR.PATCH`):

1. Update `VERSION` and `__version__` in `bin/update-system`.
2. Update `CHANGELOG.md` and add release notes at `docs/releases/vX.Y.Z.md`.
3. Verify `make lint && make test && make dist`.
4. Commit, tag (`git tag -a vX.Y.Z -m "Release vX.Y.Z"`), and push with `--follow-tags`.
