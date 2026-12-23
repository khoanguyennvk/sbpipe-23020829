# sbpipe trên QEMU ARM64 

**Nguyễn Văn Khoa · 23020829 · K68CE1**

ELT3297 · Lập trình điều khiển thiết bị · Học kỳ I, năm học 2026–2027

`sbpipe.ko` cung cấp hai thiết bị ký tự độc lập, `/dev/sbpipe0` và `/dev/sbpipe1`. Mỗi thiết bị chuyển dữ liệu theo thứ tự FIFO, có bộ đệm vòng riêng, một mutex và hai hàng đợi chờ. Mỗi lần đọc thành công lấy dữ liệu ra khỏi hàng đợi. Mỗi lần ghi tối đa 64 byte phải ghi trọn vẹn, kể cả khi dữ liệu đi qua biên mảng.

## Chạy lại trên QEMU ARM64

Báo cáo sử dụng QEMU `virt`, 4 CPU Cortex-A57, 2048 MiB RAM, Alpine Linux ARM64, kernel `6.18.68-0-virt`. Bốn tệp đầu vào trong [danh sách SHA-256](tests/source.sha256) trùng với [mã đã thử](https://github.com/khoanguyennvk/sbpipe-23020829/tree/86c1546). Trên máy chủ Windows có Python 3 và QEMU trong PATH, chạy `python vm/run.py --tcg-thread multi`. Có thể chỉ định `--qemu` và `--cache` để dùng đường dẫn riêng.

Trên Ubuntu, kể cả Ubuntu chạy trong VMware, mở Terminal. Nếu đây là lần đầu lấy mã, chạy các lệnh sau.

```bash
sudo apt update
sudo apt install -y git python3 qemu-system-arm
git clone https://github.com/khoanguyennvk/sbpipe-23020829.git
cd sbpipe-23020829
sha256sum -c tests/source.sha256
```

Nếu đã clone kho, mở Terminal trong thư mục chứa `chay_ubuntu.sh`, chạy `git pull --ff-only` khi đang ở nhánh `main` rồi chạy `sha256sum -c tests/source.sha256`. Cần có bốn dòng `OK`. Nếu đang dùng bản ZIP cũ thì tải bản mới hoặc clone ra thư mục riêng. Giữ nguyên thư mục bài làm cũ.

Nếu bạn đã có bản ZIP kèm thư mục `offline/`, hãy giải nén vào thư mục mới, mở Terminal tại nơi có `chay_ubuntu.sh` rồi chạy `sha256sum -c tests/source.sha256`. Chỉ cần có Python 3 và `qemu-system-aarch64` trên Ubuntu. Script sẽ kiểm tra các gói ARM64 trước khi dùng. Lệnh `bash chay_ubuntu.sh prepare` chuẩn bị sẵn máy khách mà chưa chạy thử.

### Chạy riêng T04 trên cả hai phiên bản

Chạy lệnh này **trong Terminal Ubuntu bên ngoài QEMU**, từ thư mục gốc của dự án.

```bash
bash chay_ubuntu.sh t04
echo $?
```

Lệnh khởi động một máy khách QEMU mới, chạy [tests/t04.sh](tests/t04.sh) trong máy khách rồi tự tắt. Mỗi lượt biên dịch lại từ đầu. Thời gian biên dịch có thể kéo dài vài phút, nhất là khi Ubuntu cũng đang chạy trong VMware. Dòng `Logs:` cho biết thư mục lưu kết quả. Mở một Terminal khác và dùng lệnh `tail -f` in sau `Progress:` nếu muốn xem tiến độ.

| Giai đoạn | Điều kiện thành công |
| --- | --- |
| Bản lỗi `DEMO=1` | T04 trả mã 1, in `wait result=-1 errno=110 expected=1` rồi `FAIL T04`. Bên đọc giữ mutex khi chờ khiến bên ghi không thể ghi byte Z. |
| Kiểm tra lỗi cố ý | `PASS T16` xác nhận đúng lỗi hết hạn. Mọi lỗi khác đều làm phép so sánh thất bại. |
| Bản đã sửa `DEMO=0` | T04 trả mã 0, in `wait result=1 errno=0 expected=1` rồi `PASS T04`. Chương trình cũng so sánh byte đã nhận với Z. |
| Kết thúc | `T04 COMPARISON PASS` và mã thoát của lệnh ngoài Ubuntu bằng 0. |

`run.log` chứa kết quả của cả hai phiên bản, `control.log` chứa riêng lần thất bại dự kiến. `dmesg.log` ghi nhật ký kernel và `during.log` ghi phần từ dấu mốc kiểm thử. Để xem từng lệnh biên dịch và nạp mô-đun, đọc [hướng dẫn thực hành T04](KIEM_THU.md#t04).

Trên Windows có sẵn Python và QEMU, lệnh tương ứng là `python vm/run.py --tcg-thread multi --t04`. Với bản ZIP có sẵn gói ARM64, thêm `--cache offline`.

### Chạy đầy đủ để lấy nhật ký cho báo cáo

```bash
bash chay_ubuntu.sh
echo $?
```

Chỉ lượt đầy đủ chạy T01 đến T16, bao gồm T12 và dòng kết luận `ALL PASS`. Bảng kết quả có 17 dòng cho 16 mã vì T04 chạy trên cả hai phiên bản. Số dòng trong nhật ký có thể khác giữa các lần chạy. Không dùng nhật ký chạy riêng T04 để tạo báo cáo.

[Chương trình khởi động](vm/run.py) cần truy cập mạng lần đầu để tải các gói theo [danh sách cố định](vm/packages.sha256), trừ khi đã có đủ gói trong bộ nhớ đệm hoặc thư mục `offline`. QEMU dùng TCG đa luồng. Máy khách chạy từ RAM, không gắn ổ đĩa và không dùng mạng. [Tệp khởi động](vm/init) gọi `bash run_tests.sh` bằng quyền root trong máy khách. Hai lần biên dịch có thể mất vài phút. Không cần nạp mô-đun vào máy chủ.

Khi máy khách tắt, kiểm tra mã thoát 0, dòng `ALL PASS` và thư mục mà chương trình in ở dòng `Logs`. Tệp `console.log` ghi cổng nối tiếp. Chương trình so sánh SHA-256 của từng nhật ký với giá trị máy khách gửi trước khi ghi ra đĩa. Xem [mô tả các ca thử](KIEM_THU.md). Để chạy thủ công trong máy khách, dùng `bash chay_ubuntu.sh shell`, chạy `bash run_tests.sh` rồi nhập `exit`.

Lượt QEMU trong báo cáo đạt cả 16 ca. T12 chạy 60,002 giây với 4 luồng ghi và 4 luồng đọc, xử lý 1.389.518 bản ghi tương ứng 88.929.152 byte. Bộ thử không phát hiện mất, trùng hoặc sai nội dung. Cả hai bản đều biên dịch không có cảnh báo. T04 hết hạn ở bản cố ý giữ khóa và đạt ở bản chuẩn.



## 3. Biên dịch và kiểm tra bằng tay

## Biên dịch và nạp thủ công

Trong Terminal Ubuntu (VMware), mở máy khách QEMU:

```bash
bash chay_ubuntu.sh shell
```

Các lệnh sau chạy **bên trong máy khách QEMU**:

```bash
uname -r && uname -m && nproc
make -j2
insmod ./sbpipe.ko
ls -l /dev/sbpipe0 /dev/sbpipe1
printf 'ABCDEF' > /dev/sbpipe0
head -c 2 /dev/sbpipe0; echo
cat /dev/sbpipe0; echo
rmmod sbpipe
exit
```

## 5. Tạo báo cáo từ nhật ký

Thay `logs/run.XXXXXX` bằng đường dẫn đến thư mục đã chạy đạt. Với QEMU, đây là `logs/<ngày-giờ>` ghi ở dòng `Logs`. Chạy với tài khoản thường trong thư mục gốc của kho.

```bash
sudo apt install -y python3-reportlab python3-pypdf fonts-crosextra-carlito fonts-dejavu-core
python3 tools/report.py logs/run.XXXXXX
```

Nếu chỉ còn gói nén, chạy `python3 tools/report.py sbpipe-run.XXXXXX.tar.gz` với tên gói thực tế. Tệp .tar.gz là dữ liệu đầu vào cho Python. Không chạy tệp nén như một lệnh.

PDF nằm trong `output/pdf/`. Trang đầu có liên kết kho GitHub và phiên bản khớp với bốn mã SHA-256 trong log. Công cụ nhận nhật ký của [bản trước khi dịch chú thích](https://github.com/khoanguyennvk/sbpipe-23020829/tree/4b5455f) hoặc [bản tiếng Việt](https://github.com/khoanguyennvk/sbpipe-23020829/tree/86c1546). Nếu không khớp trọn bộ, công cụ dừng. Nhật ký và PDF có thể chứa thông tin máy ảo. Các tệp này được lưu cục bộ để nộp báo cáo riêng.

## 6. Cấu trúc mã nguồn

| Tệp | Nội dung |
| --- | --- |
| [sbpipe.c](sbpipe.c) | Trình điều khiển và nhánh thử lỗi `SBPIPE_DEMO`. |
| [Makefile](Makefile) | Biên dịch mô-đun bằng Kbuild và chương trình kiểm thử bằng GCC với pthreads. |
| [tests/check.c](tests/check.c) | Kiểm tra lời gọi hệ thống, dữ liệu, tín hiệu, poll, tiến trình và luồng. |
| [run_tests.sh](run_tests.sh) | Điều phối các ca T01 đến T16, nạp, gỡ và kiểm tra nhật ký kernel. |
| [chay_ubuntu.sh](chay_ubuntu.sh) | Khởi động QEMU từ Ubuntu và chọn chạy đầy đủ hoặc chỉ T04. |
| [tests/t04.sh](tests/t04.sh) | So sánh hai phiên bản bằng cùng chương trình kiểm tra T04 trong QEMU. |
| [chay_vmware.sh](chay_vmware.sh) | Điểm bắt đầu cho Ubuntu, in kết quả và đóng gói nhật ký. |
| [reference/step12.c](reference/step12.c) | Mã simplebuf hai thiết bị dùng làm cơ sở đối chiếu. |
| [tools/check_ring.py](tools/check_ring.py) | Mô hình kiểm tra chỉ số vòng bằng Python, chạy độc lập với kernel. |
| [tools/report.py](tools/report.py) | Dựng báo cáo PDF từ nhật ký của một lượt chạy. |
