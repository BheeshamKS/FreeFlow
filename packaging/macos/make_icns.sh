#!/usr/bin/env bash
# Convert assets/icon.png into assets/icon.icns for the macOS app bundle.
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
SRC="${ROOT_DIR}/assets/icon.png"
OUT="${ROOT_DIR}/assets/icon.icns"

if [ ! -f "${SRC}" ]; then
    echo "[ERROR] Missing ${SRC}"
    exit 1
fi
if ! command -v iconutil >/dev/null 2>&1; then
    echo "[WARN] iconutil not found; keeping icon.png for the app bundle."
    exit 0
fi

TMP="$(mktemp -d)"
trap 'rm -rf "${TMP}"' EXIT
ICONSET="${TMP}/icon.iconset"
mkdir -p "${ICONSET}"
for size in 16 32 128 256 512; do
    sips -z "${size}" "${size}" "${SRC}" --out "${ICONSET}/icon_${size}x${size}.png" >/dev/null
    dbl=$((size * 2))
    sips -z "${dbl}" "${dbl}" "${SRC}" --out "${ICONSET}/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "${ICONSET}" -o "${OUT}"
echo "[OK] Created ${OUT}"
