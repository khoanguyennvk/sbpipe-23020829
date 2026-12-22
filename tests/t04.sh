#!/bin/bash
# Chỉ so sánh T04 trong máy khách QEMU. Giữ nguyên bộ kiểm thử dùng cho báo cáo.
set -euo pipefail
cd "$(dirname "$0")/.."
export LC_ALL=C
[[ $EUID == 0 && ! -e /sys/module/sbpipe ]] && grep -qw sbpipe_t04 /proc/cmdline ||
    { echo 'Run bash chay_ubuntu.sh t04 from Ubuntu.' >&2; exit 2; }
mkdir -p logs
out=$(mktemp -d logs/run.XXXXXX)
exec 3>&1
exec >"$out/run.log" 2>&1
marker="SBPIPE_T04_BEGIN_$$"
loaded=0
finish() {
    rc=$?
    trap - EXIT
    set +e
    if (( loaded )); then rmmod sbpipe || rc=1; fi
    if ! dmesg >"$out/dmesg.log" ||
       ! sed -n "/$marker/,\$p" "$out/dmesg.log" >"$out/during.log" ||
       ! grep -Fq "$marker" "$out/during.log"; then
        echo 'FAIL missing kernel log'
        rc=1
    elif grep -Ei 'oops|(^|[^a-z])BUG([^a-z]|$)|warning|kernel panic|sleeping function called|possible circular locking|held lock freed' "$out/during.log"; then
        echo 'FAIL kernel diagnostics'
        rc=1
    fi
    if (( rc == 0 )); then echo 'T04 COMPARISON PASS'; else echo "T04 COMPARISON FAILED rc=$rc"; fi
    exit "$rc"
}
trap finish EXIT
echo "<6>$marker" >/dev/kmsg
echo "kernel=$(uname -r) arch=$(uname -m) cpus=$(nproc)"
sha256sum sbpipe.c Makefile tests/check.c run_tests.sh
for demo in 1 0; do
    echo "=== T04 DEMO=$demo ==="
    echo "Building T04 DEMO=$demo" >&3
    make clean
    make -j2 DEMO="$demo"
    insmod ./sbpipe.ko
    loaded=1
    for i in {1..100}; do
        [[ -c /dev/sbpipe0 && -c /dev/sbpipe1 ]] && break
        sleep 0.02
    done
    [[ -c /dev/sbpipe0 && -c /dev/sbpipe1 ]]
    if (( demo )); then
        # Chỉ chấp nhận đúng lỗi hết hạn ở T04, không bỏ qua một lỗi bất kỳ.
        ctl=0
        ./tests/check T04 >"$out/control.log" 2>&1 || ctl=$?
        cat "$out/control.log"
        if [[ $ctl != 1 ]] || ! grep -Fxq 'wait result=-1 errno=110 expected=1' "$out/control.log" ||
           ! grep -q '^FAIL T04 line ' "$out/control.log"; then
            echo "FAIL T16 unexpected T04 result rc=$ctl"
            exit 1
        fi
        echo 'PASS T16'
    else
        ./tests/check T04
    fi
    rmmod sbpipe
    loaded=0
done
