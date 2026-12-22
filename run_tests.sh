#!/bin/bash
# Chạy với quyền root trong máy ảo Linux có nhiều CPU. Không ép gỡ mô-đun.
set -euo pipefail
cd "$(dirname "$0")"
export LC_ALL=C
[[ $EUID == 0 ]] || { echo 'Run as root in the guest.' >&2; exit 2; }
[[ ! -e /sys/module/sbpipe ]] || { echo 'sbpipe already loaded' >&2; exit 2; }
mkdir -p logs
out=$(mktemp -d logs/run.XXXXXX)
echo "LOGDIR=$out"
exec 4>&1
exec >"$out/run.log" 2>&1
if [[ ${SBPIPE_PROGRESS:-0} == 1 ]]; then
    BASH_XTRACEFD=4
    PS4='+ $SECONDS '
    set -x
fi
loaded=0
marker="SBPIPE_BEGIN_$$"
fail() { echo "FAIL $*"; exit 1; }
finish() {
    rc=$?
    trap - EXIT
    set +e
    if (( loaded )); then rmmod sbpipe || rc=1; fi
    if ! dmesg >"$out/dmesg.log"; then
        echo 'FAIL T15 cannot read dmesg'; rc=1
    elif ! grep -Fq "$marker" "$out/dmesg.log"; then
        echo 'FAIL T15 marker missing'; rc=1
    elif ! sed -n "/$marker/,\$p" "$out/dmesg.log" >"$out/during.log"; then
        echo 'FAIL T15 log extraction'; rc=1
    elif grep -Ei 'oops|(^|[^a-z])BUG([^a-z]|$)|warning|kernel panic|sleeping function called|possible circular locking|held lock freed' "$out/during.log"; then
        echo 'FAIL T15 kernel diagnostics'; rc=1
    else
        echo 'PASS T15'
    fi
    if (( rc==0 )); then echo 'ALL PASS'; else echo "SUITE FAILED rc=$rc"; fi
    # mktemp tạo thư mục của root với quyền 0700. Chỉ chuyển quyền sở hữu
    # nhật ký của lượt này cho người gọi sudo để giữ riêng tư nhật ký kernel.
    if [[ ${SUDO_UID:-} =~ ^[0-9]+$ && ${SUDO_GID:-} =~ ^[0-9]+$ ]]; then
        chown -h "$SUDO_UID:$SUDO_GID" "$out"/*.log "$out" || exit 1
    fi
    exit "$rc"
}
trap finish EXIT
echo "<6>$marker" >/dev/kmsg
echo "kernel=$(uname -r) arch=$(uname -m) cpus=$(nproc)"
[[ $(nproc) -ge 2 ]] || fail 'require SMP'
gcc --version
sha256sum sbpipe.c Makefile tests/check.c run_tests.sh
load() {
    insmod ./sbpipe.ko "$@"
    loaded=1
    for i in {1..100}; do
        if [[ -c /dev/sbpipe0 && -c /dev/sbpipe1 ]]; then return; fi
        sleep 0.02
    done
    fail 'device creation'
}
unload() {
    rmmod sbpipe
    loaded=0
    for i in {1..100}; do
        if [[ ! -e /dev/sbpipe0 && ! -e /dev/sbpipe1 && ! -e /sys/class/sbpipe &&
              ! -e /sys/module/sbpipe ]] && ! grep -qw sbpipe /proc/devices; then return; fi
        sleep 0.02
    done
    fail 'resource leak'
}
echo '=== negative control (expected failure of T04) ==='
make clean
make -j2 DEMO=1
load
if ./tests/check T04 >"$out/control.log" 2>&1; then
    cat "$out/control.log"
    fail 'T16 faulty driver escaped detection'
else
    ctl=$?
    cat "$out/control.log"
    [[ $ctl == 1 ]] && grep -q 'result=-1 errno=110 expected=1' "$out/control.log" ||
        fail "T16 unexpected failure rc=$ctl"
fi
unload
echo 'PASS T16'
echo '=== production module ==='
make clean
make -j2 DEMO=0
load
[[ $(cat /sys/module/sbpipe/parameters/capacity) == 4096 ]] || fail 'default capacity'
for t in T01 T02 T03 T04 T05 T06 T07 T08; do ./tests/check "$t"; done
unload
load
for t in T09 T10 T11 T12; do ./tests/check "$t"; done
exec 9</dev/sbpipe0
if rmmod sbpipe; then fail 'T14 unexpected unload'; fi
[[ -d /sys/module/sbpipe ]] || fail 'T14 module missing'
exec 9<&-
unload
echo 'PASS T14'
if insmod ./sbpipe.ko capacity=63; then
    loaded=1
    fail 'T13 invalid size accepted'
fi
load capacity=97
[[ $(cat /sys/module/sbpipe/parameters/capacity) == 97 ]] || fail 'capacity=97'
./tests/check T13
unload
