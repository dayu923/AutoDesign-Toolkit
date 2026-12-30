#!/bin/sh
# Run via sh so a ZIP extractor need not retain executable permissions.
set -eu
umask 077
root=$(CDPATH='' cd -P "$(dirname "$0")" && pwd)
export AUTODESIGN_HOME="${AUTODESIGN_HOME:-$HOME/.local/share/auto-design-3d}"
case "$AUTODESIGN_HOME" in /*) ;; *) echo "AUTODESIGN_HOME must be absolute" >&2; exit 2;; esac
mkdir -p "$AUTODESIGN_HOME"
uv="$AUTODESIGN_HOME/uv-0.12.6"
if [ ! -x "$uv" ]; then
    if command -v uv >/dev/null && [ "$(uv --version | cut -d' ' -f2)" = 0.12.6 ]; then
        uv=$(command -v uv)
    else
        case "$(uname -s)-$(uname -m)" in
          Darwin-arm64) target=aarch64-apple-darwin; hash=14b459d51ea2e71eeba28c45a268c922bdf8607fc6455e3f40b4e082895d160d;;
          Darwin-x86_64) target=x86_64-apple-darwin; hash=2a26ea71bbeff1c7e12c2cc40245c96a041deff276bc921e7038e304d5d3e04c;;
          Linux-x86_64) target=x86_64-unknown-linux-gnu; hash=8681d8921e7d520fb368991dcf5f9c1905b80f5bf2a265a0ed085c8d8e342477;;
          *) echo "Unsupported OS or CPU" >&2; exit 2;;
        esac
        echo "AutoDesign · 正在安装 uv 0.12.6" >&2
        tmp=$(mktemp -d "$AUTODESIGN_HOME/uv.XXXXXXXX")
        trap 'rm -rf "$tmp"' EXIT
        curl -q -fsSL --retry 2 --proto '=https' --max-time 300 -o "$tmp/uv.tgz" "https://github.com/astral-sh/uv/releases/download/0.12.6/uv-$target.tar.gz"
        if command -v sha256sum >/dev/null; then
            sum=$(sha256sum < "$tmp/uv.tgz")
        else
            sum=$(shasum -a 256 < "$tmp/uv.tgz")
        fi
        [ "${sum%% *}" = "$hash" ] || { echo "uv SHA256 mismatch" >&2; exit 2; }
        tar -xzf "$tmp/uv.tgz" -C "$tmp" "uv-$target/uv"
        mv "$tmp/uv-$target/uv" "$uv"
        rm -rf "$tmp"
        trap - EXIT
    fi
fi
export UV_PROJECT_ENVIRONMENT="$AUTODESIGN_HOME/python312"
"$uv" sync --no-config --project "$root" --frozen --no-install-project --no-build --extra live --python 3.12
exec "$UV_PROJECT_ENVIRONMENT/bin/python" -I -B "$root/start.py" "$@"
