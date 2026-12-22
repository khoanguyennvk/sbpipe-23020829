"""Chạy máy khách QEMU ARM64 không ổ đĩa, không mạng và thu nhật ký gốc."""
from pathlib import Path
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import argparse
import base64
import gzip
import os
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

VM = Path(__file__).resolve().parent
ROOT = VM.parent
URL = "https://dl-cdn.alpinelinux.org/alpine/v3.23/main/aarch64/"
SOURCES = ["Makefile", "sbpipe.c", "tests/check.c", "run_tests.sh"]


class Archive:
    """Ghi initramfs theo định dạng newc. Không giải nén cây tệp máy khách vào máy chủ."""
    def __init__(self, out):
        self.out = out
        self.names = set()

    def pad(self):
        self.out.write(b'\x00' * (-self.out.tell() % 4))

    def add(self, name, mode, content=b'', device=(0, 0)):
        if name in self.names:
            return
        if name.startswith('/') or '..' in name.split('/'):
            raise ValueError(name)
        if '/' in name:
            self.add(name.rsplit('/',1)[0], 0o40755)
        self.names.add(name)
        path = name.encode() + b'\0'
        fields = [len(self.names), mode, 0, 0, 1, 0, len(content),
                  0, 0, *device, len(path), 0]
        self.out.write(b'070701' + b''.join(b'%08x' % n for n in fields) + path)
        self.pad()
        self.out.write(content)
        self.pad()

    def end(self):
        self.add("TRAILER!!!",0)
        self.out.write(b'\x00' * (-self.out.tell() % 512))


def obtain(pair, folder):
    digest, filename = pair
    path = folder / filename
    if path.is_file() and sha256(path.read_bytes()).hexdigest() == digest:
        return path
    print("Downloading", filename, flush=True)
    with urllib.request.urlopen(URL + filename, timeout=180) as src:
        data = src.read()
    if sha256(data).hexdigest() != digest:
        raise RuntimeError("SHA-256 mismatch for " + filename)
    path.write_bytes(data)
    return path


def build(folder):
    manifest = (VM/'packages.sha256').read_bytes()
    key = sha256(manifest + b'rootfs-v2').hexdigest()
    stamp = folder/'image.stamp'
    base, kernel = folder/'root.cpio', folder/'Image'
    if all(p.is_file() for p in (base,kernel,stamp)) and stamp.read_text()==key:
        return
    pairs = [line.split() for line in manifest.decode().splitlines()]
    with ThreadPoolExecutor(max_workers=4) as pool:
        files = list(pool.map(lambda p: obtain(p, folder), pairs))
    print("Building guest root from",len(files),"verified packages",flush=True)
    with (folder/'new.cpio').open('wb') as out:
        a = Archive(out)
        for name in 'dev sys proc run tmp root etc bin sbin usr/bin usr/sbin var/log'.split():
            a.add(name,0o40755)
        a.add("dev/console",0o20600,device=(5,1))
        for path in files:
            with gzip.open(path, 'rb') as raw, tarfile.open(
                    fileobj=raw,mode='r|',ignore_zeros=True) as tar:
                for entry in tar:
                    n = entry.name.rstrip('/')
                    if not n or n.startswith(('.', 'usr/share/doc/', 'usr/share/man/')):
                        continue
                    if '/arch/' in n and not re.search(r'/arch/(arm64|arm|x86)(/|$)',n):
                        continue
                    if n.startswith(('usr/share/locale/', 'usr/share/perl5/', 'usr/lib/perl5/')):
                        continue
                    if n=='boot/vmlinuz-virt':
                        blob=tar.extractfile(entry).read()
                        offset,length=struct.unpack_from('<II',blob,8)
                        arm=gzip.decompress(blob[offset:offset+length])
                        if arm[56:60]!=b'ARM\x64':
                            raise RuntimeError("Invalid ARM64 kernel")
                        kernel.write_bytes(arm)
                    if path.name.startswith("linux-virt-6") and not n.startswith('boot/config-'):
                        continue
                    if entry.isdir():
                        a.add(n,0o40755)
                    elif entry.issym():
                        a.add(n,0o120777,entry.linkname.encode())
                    elif entry.islnk():
                        a.add(n,0o120777,('/'+entry.linkname).encode())
                    elif entry.isfile():
                        a.add(n,0o100000|(entry.mode&0o777),tar.extractfile(entry).read())
        a.end()
        for item in ['bin/busybox','bin/bash','bin/sh','usr/bin/make','usr/bin/gcc']:
            if item not in a.names:
                raise RuntimeError('Missing '+item)
    (folder/'new.cpio').replace(base)
    stamp.write_text(key)


def save_logs(folder, serial, t04=False):
    for name, digest, encoded in re.findall(
            rb'^==FILE ([a-z]+\.log) ([0-9a-f]{64})\r?\n(.*?)^==END\r?$',
            serial, flags=re.M|re.S):
        data=base64.b64decode(b''.join(encoded.split()),validate=True)
        if sha256(data).hexdigest().encode()!=digest:
            raise RuntimeError("Serial checksum mismatch")
        (folder/name.decode()).write_bytes(data)
    ok=all((folder/name).exists() for name in
           ('run.log','control.log','during.log','dmesg.log'))
    if not ok or b'==EXIT 0' not in serial:
        return 1
    log=(folder/'run.log').read_bytes().splitlines()
    if t04:
        control=(folder/'control.log').read_bytes().splitlines()
        return int(not (
            b'wait result=-1 errno=110 expected=1' in control and
            any(line.startswith(b'FAIL T04 line ') for line in control) and
            b'PASS T16' in log and b'wait result=1 errno=0 expected=1' in log and
            b'PASS T04' in log and log[-1:]==[b'T04 COMPARISON PASS']))
    return int(b'ALL PASS' not in log or any(
        b'PASS T%02d'%i not in log for i in range(1,17)))


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--cache',type=Path,default=Path.home()/'.cache'/'sbpipe-arm64')
    p.add_argument('--qemu',default='qemu-system-aarch64')
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--prepare',action='store_true')
    mode.add_argument('--shell',action='store_true')
    mode.add_argument('--t04',action='store_true',
                      help='Chỉ so sánh T04 trên bản lỗi và bản đã sửa')
    p.add_argument('--tcg-thread', choices=('single', 'multi'), default='single',
                   help='Use multi on a Linux host to give each virtual CPU its own thread')
    p.add_argument('--timeout', type=int, default=None,
                   help='Optional host time limit in seconds for automatic runs')
    p.add_argument('--report', action='store_true',
                   help='Regenerate the PDF after all tests have passed')
    args=p.parse_args()
    if args.report and (args.t04 or args.shell or args.prepare):
        p.error('--report cần kết quả đầy đủ của 16 ca kiểm thử.')
    folder=args.cache.resolve()
    folder.mkdir(parents=True,exist_ok=True)
    build(folder)
    if args.prepare:
        return 0
    exe=shutil.which(args.qemu)
    if not exe:
        raise SystemExit("Set --qemu to your qemu-system-aarch64 executable.")
    output=ROOT/'logs'/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    output.mkdir(parents=True)
    print("Logs:", output, flush=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        initrd=Path(tmp)/'boot.cpio'
        shutil.copyfile(folder/'root.cpio',initrd)
        with initrd.open('ab') as f:
            a=Archive(f)
            a.add("init",0o100755,(VM/'init').read_bytes().replace(b'\r\n',b'\n'))
            for name in SOURCES + (['tests/t04.sh'] if args.t04 else []):
                a.add('project/'+name,0o100755 if name.endswith('.sh') else 0o100644,
                      (ROOT/name).read_bytes().replace(b'\r\n',b'\n'))
            a.end()
        cmd=[exe,'-machine','virt,gic-version=3','-cpu','cortex-a57',
             '-accel','tcg,thread='+args.tcg_thread,'-smp','4','-m','2048',
             '-display','none','-monitor','none','-nic','none','-no-reboot',
             '-serial','stdio','-kernel',str(folder/'Image'),'-initrd',str(initrd),
             '-append','console=ttyAMA0 rdinit=/init panic=1 loglevel=7 nokaslr'+
             (' sbpipe_shell' if args.shell else ' sbpipe_t04' if args.t04 else '')]
        (output/'platform.txt').write_text(
            'host='+sys.platform+'\ntcg='+args.tcg_thread+'\n', encoding='ascii')
        if args.shell:
            return subprocess.call(cmd)
        print('QEMU ARM64 | 4 CPUs | 2048 MiB | TCG '+args.tcg_thread,flush=True)
        print('Progress: tail -f "' + str(output/'console.log') + '"',flush=True)
        with (output/'console.log').open('wb') as log:
            try:
                proc=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=args.timeout)
            except subprocess.TimeoutExpired:
                print("Time limit reached. Partial console log:", output/'console.log')
                return 124
        raw=(output/'console.log').read_bytes()
        print(raw.split(b'==FILE ')[0].decode(errors='replace'))
        status=save_logs(output,raw,args.t04) or proc.returncode
        if not status and args.report:
            return subprocess.call([sys.executable, str(ROOT/'tools'/'report.py'), str(output)])
        return status


if __name__=='__main__':
    sys.exit(main())
