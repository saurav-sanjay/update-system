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

cleanup() {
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

if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 is required (>= 3.10)." >&2
    exit 1
fi

if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
    echo "Error: Python 3.10 or newer is required (found $(python3 --version))." >&2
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
        python3 -c '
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
    python3 -m py_compile "$SRC_BIN"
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
    "${USE_SUDO[@]}" install -m 0755 "$SRC_BIN" "$DEST_BIN"
    echo "Installed ${DEST_BIN}"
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
