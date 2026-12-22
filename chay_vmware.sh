#!/usr/bin/env bash
# Chạy bằng tài khoản thường trong máy ảo Ubuntu x86-64 dành cho thử nghiệm.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
kernel=$(uname -r)
arch=$(uname -m)
cpus=$(nproc)
echo "Ubuntu VM | $arch | Linux $kernel | $cpus CPU"
if [[ "$arch" != x86_64 || "$kernel" != 7.0.* || $cpus -lt 2 ]]; then
    echo 'Gói này dành cho máy ảo Ubuntu x86-64, Linux 7.0.x, ít nhất 2 CPU.' >&2
    exit 2
fi
if [[ $PWD =~ [[:space:]] ]]; then
    echo 'Hãy giải nén vào ~/sbpipe-vmware để Kbuild có đường dẫn không chứa khoảng trắng.' >&2
    exit 2
fi
for bin in gcc make sudo tar insmod rmmod; do
    command -v "$bin" >/dev/null || { echo "Thiếu lệnh $bin. Xem README.md." >&2; exit 2; }
done
if [[ ! -f /lib/modules/$kernel/build/Makefile ]]; then
    echo "Thiếu kernel headers. Chạy sudo apt install linux-headers-$kernel" >&2
    exit 2
fi
if [[ -e /sys/module/sbpipe ]]; then
    echo 'sbpipe đang được nạp. Đóng các đầu đọc, ghi và chạy sudo rmmod sbpipe trước khi thử lại.' >&2
    exit 2
fi
mkdir -p logs
umask 077
flags=()
case ${1:-} in
    '') ;;
    --khop-gcc)
        compiler=$(bash tools/chon_gcc.sh)
        [[ -x $compiler && $compiler != *[[:space:]]* ]] || exit 1
        flags=("MAKEFLAGS=CC=$compiler")
        ;;
    *) echo "Cách dùng: bash chay_vmware.sh [--khop-gcc]" >&2; exit 2 ;;
esac
trace=$(mktemp logs/console.XXXXXX)
echo 'Bộ thử sẽ nạp và gỡ sbpipe trong máy ảo. T12 chạy ít nhất 60 giây.'
sudo -v
set +e
sudo env SBPIPE_PROGRESS=1 "${flags[@]}" bash run_tests.sh 2>&1 | tee "$trace"
rc=${PIPESTATUS[0]}
set -e
run=$(sed -n 's/^LOGDIR=//p' "$trace" | head -n 1)
if [[ ! $run =~ ^logs/run\.[A-Za-z0-9]+$ || ! -r $run/run.log ]]; then
    echo "Chưa lấy được run.log. Xem $trace." >&2
    exit 1
fi
cat "$run/run.log"
archive="$PWD/sbpipe-${run##*/}.tar.gz"
tar -czf "$archive" -C "$run" .
echo "Log gốc: $PWD/$run"
echo "Gói log: $archive"
if (( rc != 0 )) || ! grep -qx 'ALL PASS' "$run/run.log"; then
    echo 'Chưa đạt. Giữ gói log để tìm lỗi.' >&2
    exit 1
fi
if grep -iq 'warning:' "$run/run.log"; then
    echo 'Bộ thử đạt nhưng nhật ký biên dịch có cảnh báo. Xem run.log.' >&2
    if [[ ${1:-} == --khop-gcc ]]; then exit 1; fi
fi
echo "Tạo PDF nếu đã cài các gói ở mục báo cáo: python3 tools/report.py $run"
if [[ ${1:-} == --khop-gcc ]] && python3 -c 'import reportlab, pypdf' 2>/dev/null; then
    python3 tools/report.py "$run"
fi
