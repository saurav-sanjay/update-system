#!/usr/bin/env bash
set -euo pipefail

TARGET_DIR="${HOME}/.local/bin"
SYSTEM_UNINSTALL=false
ALL_UNINSTALL=false
CUSTOM_PREFIX=""

usage() {
    cat <<'EOF'
Usage: ./uninstall.sh [OPTIONS]

Remove update-system from your PATH.

Options:
  --system        Remove from /usr/local/bin (uses sudo if needed)
  --all           Remove from both ~/.local/bin and /usr/local/bin
  --prefix DIR    Remove from DIR instead of ~/.local/bin
  -h, --help      Show this help message and exit
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --system)
            SYSTEM_UNINSTALL=true
            shift
            ;;
        --all)
            ALL_UNINSTALL=true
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

remove_target() {
    local dir="$1"
    local path="${dir}/update-system"
    if [[ -e "$path" || -L "$path" ]]; then
        if [[ -w "$dir" || ${EUID} -eq 0 ]]; then
            rm -f "$path"
        else
            sudo rm -f "$path"
        fi
        echo "Removed ${path}"
    else
        echo "Not found: ${path}"
    fi
}

if [[ "$ALL_UNINSTALL" == true ]]; then
    remove_target "${HOME}/.local/bin"
    remove_target "/usr/local/bin"
elif [[ "$SYSTEM_UNINSTALL" == true ]]; then
    remove_target "/usr/local/bin"
elif [[ -n "$CUSTOM_PREFIX" ]]; then
    remove_target "$CUSTOM_PREFIX"
else
    remove_target "$TARGET_DIR"
fi
