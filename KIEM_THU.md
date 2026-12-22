# Đối chiếu yêu cầu và kết quả kiểm thử

Chạy `bash chay_ubuntu.sh` để khởi động QEMU ARM64 từ Ubuntu hoặc `bash chay_vmware.sh` để thử trực tiếp trong Ubuntu x86-64 theo [README](README.md). Cả hai đều gọi cùng một [script kiểm thử](run_tests.sh) trong máy đích. Các ca chức năng dùng bộ đệm rỗng, dung lượng ban đầu 4096 byte, trừ khi có ghi chú riêng. Mỗi lần gọi [tests/check.c](tests/check.c) có giới hạn 15 giây, riêng T12 có giới hạn 150 giây. Một phép so sánh sai hoặc quá thời gian làm ca kiểm thử thất bại.

## Các ca kiểm thử

| Mã | Yêu cầu và cách thực hiện | Tiêu chí đạt |
| --- | --- | --- |
| T01 | Mở cả hai thiết bị, thử `lseek`, ghi X vào thiết bị 0, kiểm tra thiết bị 1 rồi ghi Y vào đó. | Cùng major, minor 0 và 1. Cả hai trả `ESPIPE` khi định vị. Dữ liệu hai thiết bị độc lập. |
| T02 | Thử độ dài 0. Ghi 4093 byte, đọc 4089, ghi thêm 10, đọc 5 rồi yêu cầu 100. | FIFO giữ đúng thứ tự qua biên vòng. Lần cuối trả 9 byte. Đọc tiếp báo `EAGAIN`. |
| T03 | Đọc khi chưa có đầu ghi. Mở hai đầu ghi, dùng `dup`, đóng hai fd gốc. Ghi `end` rồi đóng fd còn lại. | Ban đầu trả EOF. Khi còn bản sao và chưa có dữ liệu, trả `EAGAIN`. Đọc đủ `end` rồi nhận EOF. |
| T04 | Giữ đầu ghi mở, chờ luồng đọc ngủ trên bộ đệm rỗng rồi ghi Z. | Bản chuẩn trả đúng 1 byte Z. |
| T05 | Khi bên đọc đang chờ, đóng đầu ghi cuối mà không ghi thêm dữ liệu. | Bên đọc thức dậy và trả 0. |
| T06 | Mở `O_NONBLOCK`, thử đọc rỗng. Ghi 4033 byte, thử ghi 64 và 65 byte, sau đó thử ghi khi đầy. | Đọc rỗng và ghi 64 byte khi còn 63 ô báo `EAGAIN`. Ghi 65 nhận 63. Ghi khi đầy báo `EAGAIN`. Dữ liệu đọc lại khớp cả 4096 byte. |
| T07 | Ghi đầy rồi cho luồng khác ghi 64 byte. Đọc bớt 63 byte, đợi 80 ms, đọc thêm 1 byte. | Bên ghi vẫn chờ ở mốc 63 ô trống. Khi đủ 64 ô, ghi trọn 64 byte theo đúng thứ tự. |
| T08 | Dùng `SIGUSR1` khi chờ đọc rỗng và khi chờ ghi đầy. Không bật `SA_RESTART`. | Hai lần gọi trả -1 và `errno=EINTR` ở ứng dụng. Dữ liệu cũ còn nguyên. |
| T09 | Nạp lại mô-đun. Dùng `mprotect` tạo trang cấm truy cập. Thử đọc và ghi với địa chỉ không hợp lệ hoặc vượt biên trang. | Bốn lần báo `EFAULT`. Sau khi dùng lại địa chỉ hợp lệ, đọc đúng 16 byte và hàng đợi rỗng. |
| T10 | Kiểm tra `poll` khi rỗng, có 1 byte, đầy, giải phóng 1 ô và đọc cạn. Thử chờ riêng `POLLIN` và `POLLOUT`. | Mặt nạ lần lượt là OUT, IN+OUT, IN, IN+OUT, OUT. Cả hai lần chờ thức dậy trong 4 giây. |
| T11 | Hai tiến trình con cùng ghi, mỗi tiến trình ghi 2000 khối 17 byte. Tiến trình cha đọc và đối chiếu. | Đủ 4000 khối, đúng nội dung và thứ tự riêng của từng bên ghi. Hai tiến trình con thoát với mã 0. |
| T12 | Đồng bộ 4 luồng ghi và 4 luồng đọc. Ghi bản ghi 64 byte trong ít nhất 60 giây, đóng các đầu ghi và đọc cạn. | Cả 8 luồng có tiến triển. Tổng đọc bằng tổng ghi, không mất, lặp hay sai nội dung. |
| T13 | Thử nạp với `capacity=63` rồi `capacity=97`. Ghi 200, đọc 70, ghi 64 và đọc hết. | Từ chối 63, chấp nhận 97. Lần đầu ghi 97 byte, lần cuối đọc đúng 91 byte. |
| T14 | Giữ fd 9 mở rồi gọi `rmmod`. Đóng fd, gỡ lại và kiểm tra tài nguyên. | Lần đầu bị từ chối. Lần sau không còn node, lớp, mô-đun hoặc major đã đăng ký. |
| T15 | Ghi dấu mốc trước khi nạp bản gây lỗi. Sau lượt thử, đọc `dmesg` và quét từ dấu mốc đến cuối. | Đọc được nhật ký, còn mốc bắt đầu và không có Oops, BUG, WARNING hay các lỗi khóa đã quy định trong script. |
| T16 | Biên dịch `DEMO=1`, chạy T04 rồi gỡ. Biên dịch lại `DEMO=0` để chạy bản chuẩn. | Bản gây lỗi phải trượt T04 với `errno=110`. T04 trên bản chuẩn phải đạt độc lập. |

## Cách phát hiện mất, lặp và trộn dữ liệu

Trong T12, 4 byte đầu là mã luồng, 4 byte tiếp theo là số thứ tự và 56 byte còn lại được tạo từ hai trường đầu. Bên đọc dựng lại bản ghi để so sánh từng byte. Mỗi luồng ghi có một bảng bit để phát hiện số thứ tự trùng. Sau khi đọc cạn, số bản ghi phân biệt và số thứ tự lớn nhất cộng một phải cùng bằng số lần ghi thành công của từng luồng.

Khóa trong bộ thử chỉ bảo vệ thao tác kiểm tra bảng bit. Các luồng vẫn gọi `read` và `write` đồng thời. Số bản ghi của một luồng đọc không nhất thiết bằng số bản ghi của luồng ghi cùng chỉ số.

## Lỗi cố ý và giới hạn của phép thử

Trong [sbpipe.c](sbpipe.c), nhánh `SBPIPE_DEMO` chờ trên hàng đợi đọc khi vẫn giữ mutex mà bên ghi cần. Sau khoảng 1,5 giây, nhánh này trả lỗi hết thời gian để tránh chờ vô hạn. Bản chuẩn nhả mutex trước khi chờ rồi lấy lại khóa và kiểm tra điều kiện sau khi thức dậy.

T04, T05, T07 và T08 kiểm tra các trường hợp chờ và đánh thức. T15 kiểm tra nhật ký kernel. Kết quả chạy trên một máy ảo chỉ phản ánh các lịch thực thi đã quan sát, nên cần đối chiếu thêm các đường đi của khóa trong mã nguồn.

<a id="t04"></a>
## Thực hành T04 trên QEMU

Để chạy tự động và lưu nhật ký trên Ubuntu, dùng `bash chay_ubuntu.sh t04`. Nếu muốn quan sát từng bước khi trình bày, chạy `bash chay_ubuntu.sh shell` từ thư mục dự án trên Ubuntu. Chờ máy khách hiện dấu nhắc Bash. Tất cả lệnh bên dưới chạy **bên trong QEMU**, máy khách đã có quyền root. Kiểm tra thấy `aarch64` và 4 CPU trước khi nạp mô-đun. Nếu một lệnh biên dịch, nạp hoặc gỡ thất bại thì dừng để kiểm tra lỗi.

### 1. Bản lỗi

```bash
cd /project
uname -m
uname -r
nproc
make clean && make -j2 DEMO=1
insmod ./sbpipe.ko
ls -l /dev/sbpipe0 /dev/sbpipe1
./tests/check T04
echo $?
rmmod sbpipe
```

Kết quả dự kiến gồm `wait result=-1 errno=110 expected=1`, `FAIL T04 line 135` và mã thoát 1. Trong [sbpipe.c dòng 97–103](sbpipe.c#L97-L103), bên đọc đợi 1.500 ms khi còn giữ mutex. [Bên ghi](sbpipe.c#L137) phải lấy chính mutex đó mới đưa được Z vào FIFO. Hết thời gian chờ, bên đọc trả lỗi `ETIMEDOUT`. Dòng `FAIL` có thể in `errno=0` của luồng kiểm tra. Giá trị 110 của bên đọc được [lưu riêng](tests/check.c#L106-L107).

### 2. Bản đã sửa

```bash
make clean && make -j2 DEMO=0
insmod ./sbpipe.ko
./tests/check T04
echo $?
rmmod sbpipe
dmesg | grep sbpipe
exit
```

Kết quả dự kiến gồm `wait result=1 errno=0 expected=1`, `PASS T04` và mã thoát 0. [Bên đọc nhả mutex trước khi chờ](sbpipe.c#L105-L108), lấy lại khóa và [kiểm tra điều kiện](sbpipe.c#L85-L89) sau khi thức. Bên ghi nhả mutex và đánh thức bên đọc ở [dòng 160–161](sbpipe.c#L158-L161). [T04 kiểm tra cả số byte và giá trị Z](tests/check.c#L138-L147).

Gõ `echo $?` ngay sau từng lần gọi T04. Khi chạy thủ công, bạn tự đối chiếu hai kết quả. Dòng `PASS T16` do script tự động in ra. Lệnh `exit` tắt máy khách và xóa dữ liệu trong RAM. Chế độ shell không tự lưu nhật ký về Ubuntu.
