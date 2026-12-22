#!/usr/bin/env bash
# Chạy trên Ubuntu bên ngoài QEMU. Chỉ nạp sbpipe vào máy khách ARM64.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
mode=${1:-test}
case "$mode" in
    test|shell|prepare|t04) ;;
    *) echo 'Cách dùng: bash chay_ubuntu.sh [prepare|shell|test|t04]' >&2; exit 2 ;;
esac
command -v python3 >/dev/null || { echo 'Cần cài python3 trên Ubuntu.' >&2; exit 2; }
if [[ $mode != prepare ]]; then
    command -v qemu-system-aarch64 >/dev/null || {
        echo 'Chạy trên Ubuntu: sudo apt install qemu-system-arm' >&2
        exit 2
    }
    qemu-system-aarch64 --version
fi
args=(--tcg-thread multi)
if [[ -d offline ]]; then
    echo 'Kiểm tra các gói ARM64 trong thư mục offline.'
    (cd offline && sha256sum --check --quiet ../vm/packages.sha256)
    args+=(--cache "$PWD/offline")
fi
case "$mode" in
    prepare) args+=(--prepare) ;;
    shell) args+=(--shell) ;;
    t04) args+=(--t04) ;;
esac
python3 -u vm/run.py "${args[@]}"
if [[ $mode == prepare ]]; then echo 'Đã chuẩn bị máy khách ARM64.'; fi
