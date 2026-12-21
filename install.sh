#!/usr/bin/env bash
set -euo pipefail

DEFAULT_REPO="saurav-sanjay/update-system"
DEFAULT_REF="main"

SCRIPT_SOURCE="${BASH_SOURCE[0]:-}"
REPO_DIR=""
SRC_BIN=""
if [[ -n "$SCRIPT_SOURCE" && -f "$SCRIPT_SOURCE" ]]; then
    REPO_DIR="$(cd -- "$(dirname -- "$SCRIPT_SOURCE")" && pwd)"
    if [[ -f "${REPO_DIR}/bin/update-system" ]]; then
        SRC_BIN="${REPO_DIR}/bin/update-system"
    fi
fi

TARGET_DIR="${HOME}/.local/bin"
if [[ ${EUID} -eq 0 ]]; then
    TARGET_DIR="/usr/local/bin"
fi

SYSTEM_INSTALL=false
USE_LINK=false
CUSTOM_PREFIX=""
REPO_SLUG="${UPDATE_SYSTEM_REPO:-$DEFAULT_REPO}"
REF="${UPDATE_SYSTEM_REF:-$DEFAULT_REF}"
CUSTOM_URL="${UPDATE_SYSTEM_URL:-}"
TMP_DIR=""
STAGED_BIN=""

cleanup() {
    if [[ -n "$STAGED_BIN" && -f "$STAGED_BIN" ]]; then
        rm -f "$STAGED_BIN"
    fi
    if [[ -n "$TMP_DIR" && -d "$TMP_DIR" ]]; then
        rm -rf "$TMP_DIR"
    fi
}
trap cleanup EXIT

usage() {
    cat <<'EOF'
Usage: install.sh [OPTIONS]

Install update-system into your PATH. Works both from a local clone/release
directory and when piped directly via curl | bash.

Options:
  --system          Install system-wide to /usr/local/bin (uses sudo if needed)
  --link            Symlink to local bin/update-system (local checkout only)
  --prefix DIR      Install into DIR instead of ~/.local/bin
  --version REF     Git tag or branch to fetch when installing remotely (default: main)
  --repo OWNER/REPO GitHub repository slug when installing remotely
  -h, --help        Show this help message and exit
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --system)
            SYSTEM_INSTALL=true
            shift
            ;;
        --link)
            USE_LINK=true
            shift
            ;;
        --prefix)
            if [[ $# -lt 2 ]]; then
                echo "Error: --prefix requires a directory argument." >&2
                exit 2
            fi
            CUSTOM_PREFIX="$2"
            shift 2
            ;;
        --version)
            if [[ $# -lt 2 ]]; then
                echo "Error: --version requires a tag or branch argument." >&2
                exit 2
            fi
            REF="$2"
            shift 2
            ;;
        --repo)
            if [[ $# -lt 2 ]]; then
                echo "Error: --repo requires an OWNER/REPO argument." >&2
                exit 2
            fi
            REPO_SLUG="$2"
            shift 2
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

if [[ "$SYSTEM_INSTALL" == true && -n "$CUSTOM_PREFIX" ]]; then
    echo "Error: Cannot combine --system and --prefix." >&2
    exit 2
fi

if [[ "$SYSTEM_INSTALL" == true ]]; then
    TARGET_DIR="/usr/local/bin"
elif [[ -n "$CUSTOM_PREFIX" ]]; then
    TARGET_DIR="$CUSTOM_PREFIX"
fi

is_python_310_plus() {
    local bin="$1"
    [[ -x "$bin" ]] || return 1
    "$bin" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1
}

resolve_real_python() {
    local bin="$1"
    "$bin" -c 'import os, sys; print(os.path.realpath(sys.executable))' 2>/dev/null || printf '%s\n' "$bin"
}

find_python_310_plus() {
    local candidate
    # Prefer system Python first so pyenv/conda/mise/venv env switches never break the installed CLI.
    for candidate in \
        /usr/bin/python3 \
        /usr/bin/python3.14 /usr/bin/python3.13 /usr/bin/python3.12 /usr/bin/python3.11 /usr/bin/python3.10 \
        /usr/local/bin/python3.14 /usr/local/bin/python3.13 /usr/local/bin/python3.12 /usr/local/bin/python3.11 /usr/local/bin/python3.10; do
        if is_python_310_plus "$candidate"; then
            if [[ "$candidate" == /usr/bin/python3 ]]; then
                printf '%s\n' "/usr/bin/python3"
            else
                resolve_real_python "$candidate"
            fi
            return 0
        fi
    done

    # Fall back to active PATH python3 (e.g., pyenv, conda, mise, asdf, uv) and pin its real binary.
    if command -v python3 >/dev/null 2>&1; then
        candidate="$(command -v python3)"
        if is_python_310_plus "$candidate"; then
            resolve_real_python "$candidate"
            return 0
        fi
    fi

    return 1
}

install_system_python() {
    if [[ "${UPDATE_SYSTEM_NO_APT_PYTHON:-0}" == "1" ]]; then
        return 1
    fi
    if ! command -v apt-get >/dev/null 2>&1; then
        return 1
    fi

    local apt_sudo=()
    if [[ ${EUID} -ne 0 ]]; then
        if ! command -v sudo >/dev/null 2>&1; then
            return 1
        fi
        apt_sudo=(sudo)
    fi

    echo "Python 3.10+ not found; installing system python3 via apt..."
    "${apt_sudo[@]}" env DEBIAN_FRONTEND=noninteractive apt-get update
    "${apt_sudo[@]}" env DEBIAN_FRONTEND=noninteractive apt-get install -y python3
}

PYTHON_BIN=""
if ! PYTHON_BIN="$(find_python_310_plus)"; then
    if install_system_python; then
        PYTHON_BIN="$(find_python_310_plus || true)"
    fi
fi

if [[ -z "$PYTHON_BIN" ]]; then
    echo "Error: Python 3.10 or newer is required and could not be installed automatically." >&2
    exit 1
fi

download_script() {
    local url="$1"
    local dest="$2"
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL -o "$dest" "$url"
    elif command -v wget >/dev/null 2>&1; then
        wget -qO "$dest" "$url"
    else
        "$PYTHON_BIN" -c '
import sys, urllib.request
req = urllib.request.Request(sys.argv[1], headers={"User-Agent": "update-system-installer"})
with urllib.request.urlopen(req, timeout=30) as resp, open(sys.argv[2], "wb") as out:
    out.write(resp.read())
' "$url" "$dest"
    fi
}

if [[ -z "$SRC_BIN" ]]; then
    if [[ "$USE_LINK" == true ]]; then
        echo "Error: --link requires a local repository checkout." >&2
        exit 1
    fi

    if [[ -n "$CUSTOM_URL" ]]; then
        FETCH_URL="$CUSTOM_URL"
    else
        if [[ "$REPO_SLUG" == *"<"* || "$REPO_SLUG" != */* ]]; then
            echo "Error: GitHub repository slug is not configured (got '${REPO_SLUG}')." >&2
            echo "Pass --repo OWNER/update-system or set UPDATE_SYSTEM_REPO=OWNER/update-system." >&2
            exit 1
        fi
        FETCH_URL="https://raw.githubusercontent.com/${REPO_SLUG}/${REF}/bin/update-system"
    fi

    TMP_DIR="$(mktemp -d)"
    SRC_BIN="${TMP_DIR}/update-system"
    echo "Downloading update-system from ${FETCH_URL}..."
    download_script "$FETCH_URL" "$SRC_BIN"
    chmod 0755 "$SRC_BIN"
    "$PYTHON_BIN" -m py_compile "$SRC_BIN"
fi

DEST_BIN="${TARGET_DIR}/update-system"
USE_SUDO=()
if [[ ${EUID} -ne 0 && ( "$SYSTEM_INSTALL" == true || ( ! -w "$TARGET_DIR" && ! -w "$(dirname "$TARGET_DIR")" ) ) ]]; then
    USE_SUDO=(sudo)
fi

"${USE_SUDO[@]}" mkdir -p "$TARGET_DIR"

if [[ "$USE_LINK" == true ]]; then
    "${USE_SUDO[@]}" ln -sfn "$SRC_BIN" "$DEST_BIN"
    echo "Linked ${DEST_BIN} -> ${SRC_BIN}"
else
    STAGED_BIN="$(mktemp "${TMP_DIR:-/tmp}/update-system-stage.XXXXXX")"
    cp "$SRC_BIN" "$STAGED_BIN"
    if [[ "$PYTHON_BIN" != *[[:space:]]* ]]; then
        "$PYTHON_BIN" -c '
import pathlib, sys
p = pathlib.Path(sys.argv[1])
py = sys.argv[2]
lines = p.read_text(encoding="utf-8").splitlines(keepends=True)
if lines and lines[0].startswith("#!"):
    lines[0] = f"#!{py}\n"
    p.write_text("".join(lines), encoding="utf-8")
' "$STAGED_BIN" "$PYTHON_BIN"
    fi
    "${USE_SUDO[@]}" install -m 0755 "$STAGED_BIN" "$DEST_BIN"
    rm -f "$STAGED_BIN"
    STAGED_BIN=""
    echo "Installed ${DEST_BIN} (Python: ${PYTHON_BIN})"
fi

"$DEST_BIN" --version

case ":${PATH}:" in
    *":${TARGET_DIR}:"*)
        echo "Ready! Run: update-system"
        ;;
    *)
        echo ""
        echo "Note: ${TARGET_DIR} is not currently in your PATH."
        echo "Run this in your current shell (or open a new terminal after adding to ~/.bashrc):"
        echo "  export PATH=\"${TARGET_DIR}:\$PATH\""
        ;;
esac
