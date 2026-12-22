#!/usr/bin/env bash
# Report the compiler path on stdout. Do the download and dry build as the VM user.
set -euo pipefail
exec 3>&1
exec >&2
export LC_ALL=C
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
die() { printf '%s\n' "$*" >&2; exit 1; }
[[ $EUID != 0 ]] || die 'Chạy bằng tài khoản thường, không dùng sudo ở bước chọn GCC.'
[[ $PWD != *[[:space:]]* ]] || die 'Đường dẫn dự án cần viết liền.'
kernel=$(uname -r)
cfg=/lib/modules/$kernel/build/include/config/auto.conf
[[ -r $cfg ]] || die "Thiếu $cfg, hãy kiểm tra linux-headers-$kernel."
want=$(sed -n 's/^CONFIG_CC_VERSION_TEXT=//p' "$cfg" | tr -d '"')
[[ -n $want ]] || die 'Không đọc được CONFIG_CC_VERSION_TEXT.'
echo "Kernel yêu cầu $want"
mkdir -p logs
tmp=$(mktemp -d "$PWD/logs/cc.XXXXXX")
matches() {
    local v
    v=$("$1" --version | sed -n '1p') || return 1
    [[ $v == "$want" ]]
}
cc=''
for exe in x86_64-linux-gnu-gcc-13 gcc-13 gcc; do
    if command -v "$exe" >/dev/null && matches "$exe"; then
        cc=$(command -v "$exe")
        break
    fi
done
if [[ -z $cc ]]; then
    ver='13.3.0-6ubuntu2~24.04.1'
    [[ $want == "x86_64-linux-gnu-gcc-13 (Ubuntu $ver) 13.3.0" ]] ||
        die 'Chưa có GCC khớp với kernel này. Dừng trước khi nạp mô-đun.'
    grep -qx 'VERSION_CODENAME=noble' /etc/os-release &&
        [[ $(dpkg --print-architecture) == amd64 ]] ||
        die 'Gói GCC riêng chỉ dành cho Ubuntu 24.04 amd64.'
    echo "Tải GCC $ver vào $tmp bằng APT, giữ nguyên các gói hệ thống."
    pkgs=("gcc-13-x86-64-linux-gnu=$ver" "cpp-13-x86-64-linux-gnu=$ver" "libgcc-13-dev=$ver")
    (
        cd "$tmp"
        mkdir -p gcc lists/partial cache/archives/partial debs
        cd debs
        if ! apt-get download "${pkgs[@]}"; then
            echo 'Thử kho lưu trữ Ubuntu tháng 4/2026 với chỉ mục và khóa xác thực của Ubuntu.'
            printf '%s\n' 'deb [arch=amd64 signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] https://snapshot.ubuntu.com/ubuntu/20260401T000000Z/ noble-security main' >"$tmp/noble.list"
            opts=(-o "Dir::Etc::sourcelist=$tmp/noble.list" -o Dir::Etc::sourceparts=-
                  -o "Dir::State::lists=$tmp/lists" -o "Dir::Cache=$tmp/cache"
                  -o Acquire::Languages=none -o APT::Get::List-Cleanup=0)
            apt-get "${opts[@]}" update
            apt-get "${opts[@]}" download "${pkgs[@]}"
        fi
        for pkg in ./*.deb; do
            [[ $(dpkg-deb -f "$pkg" Version) == "$ver" ]] || die "Sai phiên bản $pkg"
            dpkg-deb -x "$pkg" "$tmp/gcc"
        done
    )
    cc="$tmp/gcc/usr/bin/x86_64-linux-gnu-gcc-13"
fi
matches "$cc" || die 'Chuỗi phiên bản chưa khớp. Dừng trước khi nạp mô-đun.'
mkdir -p "$tmp/project/tests"
cp Makefile sbpipe.c "$tmp/project/"
cp tests/check.c "$tmp/project/tests/"
echo "Biên dịch thử bằng $cc"
MAKEFLAGS="CC=$cc" make -C "$tmp/project" -j2 DEMO=0 2>&1 | tee "$tmp/build.log"
if grep -iq 'warning:' "$tmp/build.log"; then
    die "Còn cảnh báo. Xem $tmp/build.log. Chưa nạp mô-đun."
fi
grep -Fq "$cc" "$tmp/build.log" || die 'Không xác nhận được trình biên dịch trong lệnh make.'
printf '%s\n' "$cc" >&3
