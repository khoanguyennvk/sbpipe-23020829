"""Tạo báo cáo tiếng Việt từ nhật ký kiểm thử. Chạy tại thư mục gốc của dự án."""
import sys, io, re, hashlib, tarfile
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from pypdf import PdfReader, PdfWriter

root=Path(__file__).resolve().parents[1]
repo_url='https://github.com/khoanguyennvk/sbpipe-23020829'
if not __debug__:
    sys.exit('Chạy Python ở chế độ thông thường để kiểm tra bằng chứng.')
out=root/'output/pdf'
out.mkdir(exist_ok=True,parents=True)
files=['run.log','dmesg.log','control.log','during.log']
src=Path(sys.argv[1]) if len(sys.argv)>1 else root/'evidence'
if src.is_file():
    # Đọc trực tiếp bốn tệp trong gói của chay_vmware.sh, không giải nén ra đĩa.
    raw={}
    copied=False
    with tarfile.open(src,'r:gz') as archive:
        for member in archive:
            n=member.name.removeprefix('./')
            if member.isdir() and n in ('.',''):
                continue
            if n=='copied-from-chat.txt':
                copied=True
                continue
            if not member.isfile() or n not in files or n in raw or member.size>32*1024*1024:
                sys.exit('Gói log không đúng định dạng của chay_vmware.sh.')
            raw[n]=archive.extractfile(member).read()
    if set(raw)!=set(files):
        sys.exit('Gói log thiếu tệp.')
else:
    if not all((src/n).is_file() for n in files):
        sys.exit('Chọn thư mục logs/run.* hoặc tệp sbpipe-run.*.tar.gz có đủ bốn nhật ký.')
    raw={n:(src/n).read_bytes() for n in files}
    copied=(src/'copied-from-chat.txt').exists()
log=raw['run.log'].decode()
if '=== production module ===' not in log or 'ALL PASS' not in log.splitlines():
    sys.exit('Bộ thử chưa hoàn thành thành công. Xem run.log để tìm bước dừng.')
control,prod=log.split('=== production module ===')
assert 'ALL PASS' in prod and 'FAIL' not in prod
assert 'FAIL T04' in control and 'PASS T16' in control
assert all(prod.splitlines().count(f'PASS T{i:02}')==1 for i in range(1,16))
assert 'wait result=-1 errno=110 expected=1' in control
assert raw['control.log'].decode().strip() in control
assert 'wait result=1 errno=0 expected=1\nPASS T04' in prod
def manifest(name):
    rows=(root/'tests'/name).read_text('ascii').splitlines()
    return {n:digest for digest,n in (s.split('  ',1) for s in rows)}
paths=['sbpipe.c','Makefile','tests/check.c','run_tests.sh']
recorded=dict((n,digest) for digest,n in re.findall(r'^([0-9a-f]{64})  (.+)$',log,re.M))
current={n:hashlib.sha256((root/n).read_bytes().replace(b'\r\n',b'\n')).hexdigest() for n in paths}
if set(recorded)!=set(paths):
    sys.exit('Thiếu mã SHA-256 của các tệp đã dùng để chạy thử.')
if recorded==manifest('4b5455f.sha256'):
    revision='4b5455f0b3ff6633f3606d6c0f6ec1c19f3262ba'
elif recorded==current==manifest('source.sha256'):
    revision='86c1546f97697dbf008651c1e5f0ae4534ba11be'
else:
    sys.exit('Bốn mã SHA-256 trong log không cùng khớp một bản nguồn đã xác định.')
source_url=repo_url+'/tree/'+revision
kernel,arch,cpus=re.search(r'kernel=(\S+) arch=(\S+) cpus=(\d+)',log).groups()
native=arch=='x86_64' and kernel.startswith('7.0.') and int(cpus)>=2
if not native and (arch!='aarch64' or cpus!='4'):
    sys.exit('Cần log Ubuntu x86-64 Linux 7.0 với nhiều CPU hoặc QEMU ARM64 với 4 CPU.')
platform_name='Ubuntu x86-64' if native else 'Linux ARM64'
platform_tag='x86-64' if native else 'ARM64'
seconds,frames,total=re.search(r'seconds=([\d.]+) frames=(\d+) bytes=(\d+)',prod).groups()
stats=re.findall(r'writer(\d)=(\d+) unique=(\d+) high=(\d+) reader\1=(\d+)',prod)
assert len(stats)==4 and float(seconds)>=60 and int(total)==64*int(frames)
assert [s[0] for s in stats]==list('0123')
assert all(w==u==h and int(w)>0 and int(r)>0 for _,w,u,h,r in stats)
assert sum(int(s[1]) for s in stats)==sum(int(s[4]) for s in stats)==int(frames)
assert 'missing=0 duplicate=0 corrupt=0' in prod.splitlines()
major=re.search(r'major=(\d+) minors',prod)[1]
stage=raw['during.log'].decode('utf8',errors='replace').splitlines()
assert stage and re.search(r'SBPIPE_BEGIN_\d+',stage[0])
assert raw['dmesg.log'].splitlines()[-len(stage):]==raw['during.log'].splitlines()
assert not re.search(r'oops|\bBUG\b|warning|kernel panic|sleeping function called|possible circular locking|held lock freed','\n'.join(stage),re.I)
events=[s for s in stage if 'sbpipe: loaded ' in s or 'sbpipe: unloaded' in s]
assert len(events)>=8 and 'capacity=97' in events[-2] and 'unloaded' in events[-1]
assert 'major='+major+' capacity=4096' in events[2]
mismatch='warning: the compiler differs' in log
warnings=[s for s in log.splitlines() if 'warning:' in s.lower()]
pages=10
def number(x):return f'{int(x):,}'.replace(',','.')
if sys.platform.startswith('linux'):
    fontdir=Path('/usr/share/fonts/truetype')
    for tag,file in [('r','Carlito-Regular'),('b','Carlito-Bold'),('code','DejaVuSansMono'),('h','Carlito-Bold')]:
        path=next(fontdir.rglob(file+'.ttf'),None)
        if path is None:
            sys.exit('Cần cài fonts-crosextra-carlito và fonts-dejavu-core.')
        fm.registerFont(TTFont(tag,str(path)))
else:
    for tag,file in [('r','calibri'),('b','calibrib'),('code','consola'),('h','segoeuib')]:
        fm.registerFont(TTFont(tag,'C:/Windows/Fonts/'+file+'.ttf'))
W,H=A4
M=45
D=W-2*M
ink='#142F43'; gray='#425C6C'; teal='#006C65'; navy='#133A52'; gold='#AE461E'
aqua='#DEEFEC'; pale='#F0F5F7'; line='#C8D7DC'; paper='#FFFFFF'
buf=io.BytesIO()
c=canvas.Canvas(buf,pagesize=A4)
c.setTitle('sbpipe | Nguyễn Văn Khoa | 23020829')
c.setAuthor('Nguyễn Văn Khoa')
def draw(x,y,s,font='r',sz=12,col=ink,align='left'):
    c.setFillColor(HexColor(col));c.setFont(font,sz)
    {'left':c.drawString,'right':c.drawRightString,'center':c.drawCentredString}[align](x,y,str(s))
def rect(x,y,w,h,fill):
    c.setFillColor(HexColor(fill));c.rect(x,y,w,h,stroke=0,fill=1)
def split(s,w,font='r',sz=12):
    ans=[]
    for unit in str(s).split('\n'):
        t=''
        for word in unit.split():
            t2=(t+' '+word).strip()
            if t and fm.stringWidth(t2,font,sz)>w:
                ans.append(t);t=word
            else:t=t2
        ans.append(t)
    for a in ans:
        if fm.stringWidth(a,font,sz)>w+1:print("WIDE",a,w)
    return ans
page=0
y=0
def head(section,title,sub='',append=False):
    global y,page
    if page:
        end()
    page+=1
    rect(M,H-37,19,5,teal)
    draw(M+28,H-39,'UET    /    ELT3297    •    '+section,'b',12,teal)
    draw(W-M,H-39,'SBPIPE    /    '+platform_tag,'b',12,gray,'right')
    draw(M,H-81,title,'h',21 if not append else 18,navy)
    y=H-108
    if sub:para(sub,'r',gray,7)
    c.bookmarkPage(f'p{page}')
    c.addOutlineEntry(title,f'p{page}')
def end():
    print(page,round(y,1))
    if y<40:print('OVERFLOW',page,round(y,1))
    rect(M,45,D,.7,line)
    draw(M,26,'Nguyễn Văn Khoa   /   23020829   /   K68CE1','b',12,gray)
    draw(W-M,26,f'{page:02}   /   {pages}' if page<=pages else f'Phụ lục   /   {page-pages:02}','b',12,teal,'right')
    c.showPage()
def para(s,font='r',color=ink,gap=10):
    global y
    for l in split(s,D,font):
        draw(M,y,l,font,12,color);y-=15.7
    y-=gap
def section(t):
    global y
    y-=6
    draw(M,y,t,'b',15,teal)
    y-=21
def code(lines):
    global y
    if isinstance(lines,str):lines=lines.splitlines()
    rect(M,y-16*len(lines)+3,D,16*len(lines)+14,navy)
    for l in lines:
        if fm.stringWidth(l,'code',12)>D-16:print("LONG CODE",l)
        draw(M+9,y-1,l,'code',12,paper);y-=16
    y-=19
def note(t,s):
    global y
    ls=split(s,D-26)
    h=len(ls)*15+34
    rect(M,y-h+11,D,h,aqua);rect(M,y-h+11,3,h,teal)
    draw(M+13,y-6,t,'b',12,teal)
    for k,l in enumerate(ls):draw(M+13,y-24-15*k,l)
    y-=h+6
def table(widths,rows,compact=False):
    global y
    widths=[w*D/sum(widths) for w in widths]
    leading=14.2 if compact else 15
    for i,row in enumerate(rows):
        data=[]
        for j,(w,s) in enumerate(zip(widths,row)):
            f='b' if i==0 or j==0 else 'r'
            col=paper if not i else teal if j==0 or s=='Đạt' else ink
            if s.startswith('~'):s=s[1:];f='code'
            data.append((split(s,w-14,f),f,col))
        h=max(len(ls) for ls,_,_ in data)*leading+(7 if compact else 10)
        rect(M,y+10-h,D,h,navy if not i else pale if i%2 else paper)
        x=M
        for w,(ls,f,col) in zip(widths,data):
            for k,l in enumerate(ls):draw(x+7,y-4-k*leading,l,f,12,col)
            x+=w
        y-=h
    rect(M,y+10,D,0.6,line);y-=11

head('BÀI TẬP LỚN CUỐI HỌC PHẦN','sbpipe trên '+platform_name)
para('Đại học Quốc gia Hà Nội  /  Trường Đại học Công nghệ\nLập trình điều khiển thiết bị  •  Học kỳ I, năm học 2026–2027','b',gray)
rect(M,y-49,D,61,navy)
draw(M+14,y-10,'Nguyễn Văn Khoa','h',15,paper)
draw(M+14,y-33,'Mã sinh viên  23020829          Lớp  K68CE1','r',12,paper)
draw(W-M-14,y-15,'VMware' if native else 'QEMU','b',14,paper,'right')
draw(W-M-14,y-33,cpus+' CPU  /  '+platform_tag,'r',12,paper,'right')
y-=72
draw(M,y,'Kho mã nguồn','b',12,navy)
draw(M+90,y,repo_url,'b',12,teal)
c.linkURL(repo_url,(M+90,y-3,M+90+fm.stringWidth(repo_url,'b',12),y+12),relative=0)
y-=20
draw(M,y,'Mã đã thử','b',12,navy)
draw(M+90,y,'Git '+revision[:7]+'   /   Bốn mã SHA-256 khớp với nhật ký kiểm thử.','r',12,teal)
c.linkURL(source_url,(M+90,y-3,M+D,y+12),relative=0)
y-=26
para('Trình điều khiển sbpipe cho phép nhiều tiến trình đọc và ghi trên hai thiết bị ký tự độc lập. Mỗi thiết bị lưu dữ liệu theo thứ tự vào trước, ra trước (FIFO). Các byte đã đọc thành công được loại khỏi hàng đợi.')
note('Kết quả chính',f'Trong {seconds.replace(".",",")} giây, 4 luồng ghi đã gửi {number(frames)} bản ghi. Bốn luồng đọc nhận đủ {number(total)} byte. Bộ kiểm tra không phát hiện bản ghi mất, lặp hay sai nội dung trong lần chạy này.')
section('1. Nền tảng và cách chạy')
machine=f'Ubuntu trong VMware, {cpus} CPU ảo.' if native else f'QEMU virt, Cortex-A57, {cpus} CPU ảo, RAM 2048 MiB.'
table([130,365],[['Thành phần','Cấu hình'],['Máy khách',machine],['Kernel',f'Linux {kernel}, kiến trúc {arch}.'],['Công cụ','GCC, GNU Make, Kbuild, Bash, C và POSIX Threads.'],['Mã nền','step12.c của simplebuf với hai minor. Bản đối chiếu nằm tại reference/step12.c trong kho Git.']])
if native:
    para('Trên Ubuntu, Kbuild dùng bộ header của kernel đang chạy [6]. Ba dòng đầu kiểm tra cấu hình, biên dịch và nạp thử mô-đun. Sau khi gỡ mô-đun, lệnh cuối biên dịch và kiểm thử cả hai phiên bản.')
    matched='x86_64-linux-gnu-gcc-13 -std=gnu11' in prod
    code(['uname -r && uname -m && nproc','make -j2 && sudo insmod ./sbpipe.ko','ls -l /dev/sbpipe[01]','sudo rmmod sbpipe','bash chay_vmware.sh'+(' --khop-gcc' if matched else '')])
else:
    para('Trong máy khách, dùng quyền root để nạp thử rồi gỡ mô-đun trước khi chạy bộ kiểm thử.')
    code(['uname -r && uname -m && nproc','make -j2 && insmod ./sbpipe.ko','ls -l /dev/sbpipe[01]','rmmod sbpipe','bash run_tests.sh'])
meta = (src/'platform.txt').read_text('ascii').splitlines() if (src/'platform.txt').is_file() else []
if native:
    para('Script trả mã 0 khi bộ thử đạt. Mục 5.2 đối chiếu riêng cảnh báo lúc biên dịch và nhật ký kernel.'+(' Nguồn của bản sao nhật ký được nêu ở trang 9.' if copied else ''))
    if matched:
        para('Tùy chọn --khop-gcc đối chiếu phiên bản trình biên dịch với CONFIG_CC_VERSION_TEXT. Nếu cần, script giải nén gói GCC của Ubuntu vào thư mục riêng rồi truyền đường dẫn cho Make. Dòng gcc --version đầu nhật ký mô tả GCC mặc định của hệ thống.')
elif 'host=linux' in meta and 'tcg=multi' in meta:
    para('Trên máy chủ Linux, chay_ubuntu.sh khởi động QEMU ARM64 và thu log từ cổng nối tiếp. QEMU dùng TCG với thread=multi để mô phỏng bốn CPU ảo trên bốn luồng riêng.')
else:
    para('Máy khách QEMU ARM64 dùng bốn CPU ảo. Các lệnh trên chạy trong máy khách. Bộ kiểm thử lưu kết quả và nhật ký kernel để đối chiếu với từng yêu cầu.')

head('THIẾT KẾ','2. Hai thiết bị và bộ đệm vòng')
para('Mỗi số minor ứng với một cấu trúc sbpipe_dev. Hai thiết bị dùng chung bảng file_operations. Khi mở tệp, container_of xác định cấu trúc chứa inode->i_cdev. Trình điều khiển lưu con trỏ tới cấu trúc này trong file->private_data để các thao tác đọc, ghi và đóng tệp truy cập đúng thiết bị [2, 3].')
section('2.1. Khởi tạo và giải phóng')
para('Driver xin một major động với hai minor liên tiếp, tạo lớp sbpipe rồi cấp vùng dữ liệu riêng cho từng minor. Sau khi khởi tạo mutex và hai hàng đợi chờ, driver gọi cdev_init, gán owner, gọi cdev_add rồi mới gọi device_create. devtmpfs tạo hai node /dev/sbpipe0 và /dev/sbpipe1.')
para('Nếu device_create thất bại, driver hủy cdev vừa thêm, giải phóng vùng nhớ vừa cấp và thu hồi các thiết bị trước theo thứ tự ngược. Cuối cùng, driver hủy lớp và trả dải số. Hai trường owner giữ tham chiếu tới mô-đun trong lúc còn tệp mở.')
section('2.2. Trạng thái của một thiết bị')
para('Hình 1 minh họa 8 ô liên tiếp quanh biên của vòng 4096 byte. Tại thời điểm này có 5 byte hợp lệ. Lần đọc tiếp theo trả A, B, C, D, E theo thứ tự đó.')
x0=M+11; step=(D-22)/8
for i,s in enumerate(['4092','4093','4094','4095','0','1','2','3']):
    x=x0+i*step
    draw(x+step/2,y-5,s,'code',12,gray,'center')
    rect(x+1,y-48,step-2,35,teal if i in range(1,6) else pale)
    draw(x+step/2,y-36,['·','A','B','C','D','E','·','·'][i],'h',14,paper if i in range(1,6) else gray,'center')
    if i in [1,6]:
        rect(x+step/2,y-58,1,10,navy)
        draw(x+step/2,y-71,'head' if i==1 else 'tail','code',12,navy,'center')
draw(M+D/2,y-71,'count = 5','code',12,teal,'center')
y-=96
para('Hình 1. Ba byte nằm ở cuối mảng và hai byte nằm ở đầu mảng. Đọc 4 byte sẽ đưa head về 1. Byte E vẫn ở ô 1, còn tail vẫn bằng 2.','r',gray)
section('2.3. Các bất biến')
code(['0 <= count && count <= capacity','0 <= head && head < capacity','0 <= tail && tail < capacity','tail == (head + count) % capacity'])
para('Chỉ số head xác định vị trí đọc tiếp theo, tail xác định vị trí ghi tiếp theo và count là số byte hợp lệ. Khi head trùng tail, bộ đệm rỗng nếu count bằng 0 và đầy nếu count bằng capacity.')
para('Trình điều khiển chỉ cập nhật chỉ số tương ứng sau khi sao chép thành công. Tham số capacity chỉ cho phép đọc sau khi nạp. Giá trị dưới 64 bị từ chối vì ngay cả khi rỗng, bộ đệm cũng không đủ chỗ cho một lần ghi nguyên tử 64 byte.')

head('ĐỒNG THỜI','3. Khóa, chờ và đánh thức')
table([145,140,215],[['Biến dùng chung','Cách bảo vệ','Mục đích'],['~data, head, tail','Mutex riêng của mỗi minor','Giữ liền mạch hai đoạn sao chép, tránh hai bên dùng cùng ô.'],['~count, writers','Cùng mutex khi xét và cập nhật','Điều kiện chờ đọc bằng READ_ONCE. Cập nhật bằng WRITE_ONCE.'],['~rd, wr','Cơ chế wait queue của kernel','Quản lý danh sách chờ đọc và ghi. Mỗi minor có hai hàng đợi.'],['~capacity','Chỉ đọc sau khi nạp','Không đổi trong thời gian mô-đun hoạt động.'],['~devs, base_dev, sb_class, cdev','Vòng đời mô-đun và tham chiếu owner','Khởi tạo trước khi dùng. Gỡ theo thứ tự ngược sau khi đóng tệp.']],True)
section('3.1. Vì sao dùng mutex')
para('Sao chép giữa kernel và ứng dụng có thể gây lỗi trang và làm luồng ngủ. Vì vậy vùng sao chép dùng mutex. Driver không giữ spinlock của riêng mình. Khi phải chờ phía bên kia thay đổi trạng thái, luồng luôn nhả mutex trước lúc ngủ [4].')
section('3.2. Đường đọc và đường ghi')
para('Khi có dữ liệu, luồng đọc lấy tối đa số byte yêu cầu, cập nhật head và giảm count. Sau đó, luồng đọc nhả mutex và đánh thức các luồng ghi đang chờ trên wr. Nếu bộ đệm rỗng và writers bằng 0, read trả về 0 (EOF). Nếu còn đầu ghi, luồng đọc nhả mutex rồi chờ trên rd đến khi có dữ liệu hoặc writers về 0.')
para('Với yêu cầu ghi tối đa 64 byte, bộ đệm phải đủ chỗ cho toàn bộ dữ liệu. Với yêu cầu lớn hơn, chỉ cần một ô trống. Khi chưa đủ chỗ, luồng ghi nhả mutex và chờ trên wr. Khi đủ chỗ, luồng ghi sao chép dữ liệu, cập nhật tail và count, nhả khóa rồi đánh thức các luồng đọc trên rd.')
para('Mỗi lần mở thiết bị với O_WRONLY hoặc O_RDWR làm tăng writers. Lệnh dup tạo thêm một bộ mô tả tệp (fd) trỏ tới cùng đối tượng tệp. Khi tham chiếu cuối cùng tới đối tượng này được giải phóng, release giảm writers và đánh thức các luồng đọc để kiểm tra lại EOF.')
note('Một lần thức dậy chưa đảm bảo thao tác sẽ thành công','Hai bên đọc có thể cùng thức vì một byte. Bên lấy mutex trước tiêu thụ byte đó. Bên còn lại phải kiểm tra điều kiện lần nữa dưới khóa, nếu cần thì quay lại chờ.')

head('ĐỒNG THỜI','3.3. Xử lý các trường hợp biên')
section('Ghi nguyên tử và ghi một phần')
para('Khi bộ đệm chỉ còn 63 ô trống, một lệnh ghi 64 byte phải chờ đủ 64 ô. Nếu tệp mở ở chế độ không chặn, driver trả EAGAIN và giữ nguyên trạng thái. Lệnh ghi 65 byte được phép trả 63. Ứng dụng tự gửi tiếp 2 byte còn lại.')
code(['need = count <= ATOMIC_BYTES ? count : 1;','n = min(count, capacity - dev->count);','first = min(n, capacity - dev->tail);'])
para('Hai đoạn sao chép cùng nằm trong một lần giữ mutex. Một luồng khác chỉ nhìn thấy số byte mới sau khi dữ liệu của cả hai đoạn đã sẵn sàng. Đọc được phép tách một bản ghi nhỏ thành nhiều phần vì thiết bị là luồng byte.')
section('Không làm mất dữ liệu khi sao chép lỗi')
para('Lúc ghi, driver chỉ chạm các ô trống. Nếu copy_from_user lỗi ở đoạn hai, các ô đã chép ở đoạn một vẫn nằm ngoài miền hợp lệ. Lúc đọc, khi copy_to_user lỗi, head và count chưa thay đổi. Ứng dụng có thể đọc lại toàn bộ dữ liệu bằng con trỏ hợp lệ.')
section('Kết quả quan sát qua lời gọi hệ thống')
table([151,166,183],[['Tình huống','Driver','Ứng dụng quan sát'],['Không muốn chờ','Trả -EAGAIN nếu cần ngủ vì thiếu dữ liệu hoặc chỗ.','Giá trị -1, errno bằng EAGAIN. EOF vẫn trả 0.'],['Tín hiệu khi chờ','Trả -ERESTARTSYS từ hàng đợi chờ.','Nhận EINTR nếu bắt tín hiệu và không bật SA_RESTART.'],['Địa chỉ không hợp lệ','Trả -EFAULT khi sao chép thất bại.','Nhận EFAULT. Đọc lại để kiểm tra FIFO.'],['Định vị trên luồng','open gọi stream_open, không cung cấp llseek.','lseek trả -1 với errno bằng ESPIPE.']])
section('Theo dõi khả năng đọc và ghi')
para('poll_wait đăng ký cả rd và wr trước khi kiểm tra trạng thái. Có dữ liệu thì bật POLLIN, còn chỗ thì bật POLLOUT. Đây là trạng thái tại thời điểm kiểm tra. Luồng khác có thể làm thay đổi nó trước khi ứng dụng gọi read hoặc write [5].')

head('THIẾT KẾ KIỂM THỬ','4. Thiết kế kiểm thử đọc và ghi')
para('Quy ước R1 đến R11 đánh số từ trên xuống theo bảng hành vi bắt buộc trong đề [1]. Các ca dưới đây bắt đầu với FIFO rỗng, dung lượng 4096 byte. Mỗi hàng mô tả điều kiện bổ sung. Sai bất kỳ phép so sánh nào hoặc quá thời hạn đều tính là trượt.')
table([48,110,181,161],[['Mã','Yêu cầu','Chuẩn bị và thao tác','Tiêu chí đạt'],
['T01','Hai minor, stream','Mở cả hai node ở chế độ đọc ghi, không chặn. Gọi lseek. Ghi X vào 0, kiểm tra 1 rồi ghi Y vào 1.','Major bằng nhau, minor 0 và 1. Cả hai báo ESPIPE. Node 1 còn rỗng trước Y. Đọc đúng X và Y.'],
['T02','R1, R4. FIFO và biên vòng','Thử độ dài 0. Ghi 4093 byte, đọc 4089, ghi thêm 10. Đọc 5 rồi yêu cầu 100 byte.','Lần cuối nhận đúng 9 byte. Nội dung từng lần khớp dãy mẫu, đọc tiếp báo EAGAIN.'],
['T03','R3, R7. EOF và đếm đầu ghi','Đọc khi chưa có đầu ghi. Mở hai đầu ghi, nhân đôi một fd, đóng hai fd gốc. Ghi end rồi đóng fd còn lại.','Đầu tiên trả 0. Khi còn fd nhân đôi, trả EAGAIN. Sau đó đọc đủ end rồi trả 0.'],
['T04','R2. Chờ dữ liệu','Mở đầu đọc và đầu ghi. Đợi luồng đọc ngủ khi FIFO rỗng. Ghi Z.','Luồng đọc thức, trả đúng 1 byte Z trong giới hạn 15 giây.'],
['T05','R2, R3. Đóng đầu ghi','Để bên đọc ngủ như T04 rồi đóng đầu ghi cuối, không ghi byte nào.','Bên đọc thức và trả 0. Không cần ghi thêm dữ liệu.'],
['T06','R4, R6, R7. Không chặn','Mở O_RDWR và O_NONBLOCK. Đọc rỗng. Ghi 4033 byte, thử ghi 64 rồi 65. Thử ghi 1 và 80 khi đầy.','Đọc rỗng và ghi 64 báo EAGAIN. Ghi 65 nhận 63. Cả hai lần ghi khi đầy báo EAGAIN. Kiểm tra đủ 4096 byte.'],
['T07','R5, R6. Đầy và ghi nguyên tử','Ghi đầy. Cho bên ghi 64 byte ngủ. Đọc 63 byte, đợi 80 ms, đọc thêm 1 byte.','Chưa xong ở mốc 63. Sau byte thứ 64, ghi đủ 64. Dữ liệu cũ và mới đúng thứ tự.']],True)
note('Xác nhận luồng thực sự chờ','Bộ thử lấy TID của luồng phụ rồi kiểm tra trạng thái S trong /proc/self/task/<tid>/stat trước khi tác động. Tín hiệu và sự kiện đánh thức chỉ được gửi sau bước này.')

head('THIẾT KẾ KIỂM THỬ','4.1. Lỗi, tải đồng thời và vòng đời')
table([48,107,184,161],[['Mã','Yêu cầu','Chuẩn bị và thao tác','Tiêu chí đạt'],
['T08','R8. Ngắt lúc chờ','Bắt SIGUSR1 không bật SA_RESTART. Gửi tới luồng chờ đọc rỗng, sau đó tới luồng chờ ghi đầy.','Hai lần trả -1, errno bằng EINTR. Đọc lại đúng dữ liệu ban đầu.'],
['T09','R9. Lỗi sao chép','Nạp lại. Chặn trang thứ hai bằng mprotect. Đặt đầu và cuối gần biên vòng. Thử địa chỉ cấm và địa chỉ vượt trang khi đọc, ghi.','Cả bốn lần báo EFAULT. Ghi hợp lệ rồi đọc lại đúng 16 byte, sau đó rỗng.'],
['T10','R10. poll','Dùng fd đọc ghi. Kiểm tra rỗng, có 1 byte, đầy, đọc bớt 1 byte và xả hết. Chờ POLLIN, POLLOUT ở luồng phụ.','Mặt nạ lần lượt OUT, IN và OUT, IN, IN và OUT, OUT. Hai lần đợi đều thức trong 4 giây.'],
['T11','R6. Nhiều tiến trình','Hai tiến trình con cùng ghi 2000 bản ghi 17 byte mỗi bên. Tiến trình cha đọc từng khối 17 byte.','Đủ 4000 khối. Khớp nội dung và số thứ tự riêng từng bên. Hai con thoát 0.'],
['T12','R6. Toàn vẹn dữ liệu','Đồng bộ 4 luồng ghi và 4 luồng đọc. Ghi khối 64 byte trong ít nhất 60 giây. Đóng đầu ghi và đọc cạn.','Cả 8 luồng có tiến triển. Dữ liệu đúng từng byte, không trùng, không thiếu. Tối đa 150 giây.'],
['T13','Tham số','Sau khi gỡ, thử 63 rồi 97. Ghi 200, đọc 70, ghi 64, đọc phần còn lại.','Từ chối 63. Với 97, lần đầu ghi 97 và lần cuối đọc đúng 91 byte.'],
['T14','R11. Gỡ mô-đun','Giữ fd 9, gọi rmmod. Đóng fd rồi gỡ lại. Kiểm tra node, lớp, mô-đun và major.','Bị từ chối khi mở. Sau đóng, gỡ thành công, không còn tài nguyên đã đăng ký.'],
['T15','Nhật ký kernel','Đánh dấu trước thử, đọc toàn bộ dmesg sau gỡ. Quét từ dấu mốc đến cuối.','Dấu mốc còn nguyên. Không có Oops, BUG, WARNING hoặc lỗi khóa đã liệt kê.'],
['T16','Khả năng phát hiện lỗi','Biên dịch DEMO=1, chạy T04 rồi gỡ. Biên dịch bản chuẩn và thử lại.','Bản lỗi phải trượt với errno 110. Bản chuẩn phải đọc đúng Z.']],True)
para('Với T09, bộ thử cố tình gây lỗi sau khi sao chép được một phần. Việc kiểm tra nội dung sau lỗi giúp phát hiện cả trường hợp driver trả đúng mã lỗi nhưng đã làm thay đổi FIFO.','r',gray)

head('THIẾT KẾ KIỂM THỬ','4.2. Đối chiếu yêu cầu và phép thử')
table([57,270,173],[['Mã','Yêu cầu trong đề','Ca kiểm tra'],
['A','Hai thiết bị, major động, capacity, stream','T01, T13, T14 và kiểm tra mã'],
['R1','Đọc tối đa số byte yêu cầu theo FIFO','T02, T09, T11'],
['R2','Đọc rỗng khi còn đầu ghi','T04, T05, T08'],
['R3','Đọc rỗng khi hết đầu ghi','T03, T05, T12'],
['R4','Ghi tối đa khi còn chỗ','T02, T06, T13'],
['R5','Ghi đầy phải chờ','T07, T08'],
['R6','Ghi tối đa 64 byte không bị xen kẽ','T06, T07, T11, T12'],
['R7','Chế độ O_NONBLOCK','T01, T03, T06'],
['R8','Chờ bị ngắt do tín hiệu','T08'],
['R9','Lỗi con trỏ không đổi FIFO','T09'],
['R10','Khả năng đọc và ghi qua poll','T10'],
['R11','Từ chối gỡ khi mở, thu hồi khi đóng','T14'],
['C1','Đọc đúng một lần dưới tải đồng thời','T11, T12'],
['C2','Không giữ khóa cản trở bên đánh thức','T04, T05, T07, T08, T15, T16'],
['C3','Không có lỗi kernel trong dmesg','T15']],True)
section('Cách phát hiện mất, lặp hoặc trộn byte')
para('Mỗi khối 64 byte gồm mã luồng 4 byte, số thứ tự 4 byte và 56 byte tạo theo hai trường đầu. Sau khi đọc, bộ thử dựng lại cả khối rồi so sánh từng byte. Một khối bị cắt ngắn hoặc sai nội dung làm phép thử dừng ngay.')
para('Mỗi luồng ghi có một bảng bit riêng. Số thứ tự đã xuất hiện lần thứ hai là lỗi trùng. Khi hệ thống đọc cạn, số phần tử phân biệt và số thứ tự lớn nhất cộng một đều phải bằng số lần ghi thành công của luồng tương ứng. Như vậy không có khoảng trống trong dãy từ 0 đến N trừ 1.')
note('Giới hạn suy luận','Khóa của bộ kiểm tra chỉ bảo vệ bảng bit, không bao quanh read hoặc write. Phép thử phát hiện sai lệch trên lịch thực thi đã quan sát. Lập luận về khóa và bất biến vẫn cần thiết cho các lịch khác.')

head('THỰC NGHIỆM','5. Kết quả kiểm thử')
para(f'Linux {kernel}, {cpus} CPU ảo. Bản chuẩn đạt cả 15 ca. T16 xác nhận bộ thử phát hiện lỗi cố ý. Bảng dưới đây đối chiếu kết quả trong phụ lục với các điều kiện kiểm tra trong mã.')
table([49,72,379],[['Mã','Kết quả','Bằng chứng hoặc điều kiện đã kiểm chứng']]+[[f'T{i:02}','Đạt',v] for i,v in enumerate([
f'Major {major}, hai minor 0 và 1. ESPIPE và dữ liệu riêng đúng.',
'FIFO qua biên, đọc ngắn 9 byte và không còn dữ liệu thừa.',
'Bản sao fd còn giữ đầu ghi. Sau khi đọc cạn, kết quả là EOF.',
'Bản chuẩn nhận Z, kết quả đọc bằng 1.',
'Đóng đầu ghi cuối làm luồng đang ngủ trả 0.',
'Ghi 64 bị từ chối khi trống 63. Ghi 65 nhận 63 byte.',
'Bên ghi chỉ hoàn tất sau khi giải phóng đủ 64 ô.',
'Hai lần chờ bị ngắt với errno 4, tức EINTR.',
'Bốn lần EFAULT, dữ liệu sau lỗi vẫn khớp 16 byte.',
'Hai luồng chờ poll đều trả 1 và đúng mặt nạ yêu cầu.',
'Hai tiến trình ghi 4000 khối 17 byte theo đúng thứ tự riêng.',
f'{number(frames)} khối 64 byte, không mất, lặp hay sai nội dung.',
'Từ chối capacity=63. Vòng 97 byte vẫn hoạt động đúng.',
'Lần gỡ khi còn fd thất bại. Đóng fd rồi gỡ và kiểm tra sạch.',
'Thấy dấu mốc, không phát hiện lỗi kernel trong khoảng thử.',
'T04 thất bại đúng lỗi hết thời gian trên bản giữ khóa.'],1)],True)
section('5.1. Số liệu của từng luồng trong T12')
table([78,135,141,146],[['Chỉ số','Khối đã ghi','Số thứ tự riêng biệt','Khối đã đọc']]+[[i,number(w),number(u),number(r)] for i,w,u,_,r in stats],True)
para('Chỉ số cùng hàng chỉ hai luồng khác nhau. Mỗi luồng đọc có thể nhận dữ liệu của bất kỳ luồng ghi nào. Chỉ tổng số khối đọc và ghi cần bằng nhau.','r',gray)
code([next(l for l in prod.splitlines() if l.startswith('4W+4R')), next(l for l in prod.splitlines() if l.startswith('missing='))])

head('THỰC NGHIỆM','5.2. Nhật ký hệ thống và biên dịch')
section('Phạm vi kiểm tra của T15')
para('Bộ thử ghi dấu mốc trước khi nạp bản cố ý gây lỗi và lấy dmesg sau khi gỡ bản chuẩn. Đoạn trích ghi lại mốc bắt đầu, lần nạp cho T01, lần nạp với vòng 97 byte và lần gỡ cuối cùng.')
code([stage[0], events[2], events[-2],events[-1]])
para('Trong khoảng thử có bốn lần nạp và bốn lần gỡ. T15 không phát hiện Oops, BUG hay WARNING. Phụ lục B giữ cả các thông báo khởi động và những lần nạp trước dấu mốc.' if len(events)==8 else 'T15 không phát hiện Oops, BUG hay WARNING trong khoảng thử. Toàn bộ dmesg nằm ở phụ lục B.')
section('Vì sao có hai thông báo ERROR')
table([65,185,250],[['Ca','Thông báo','Giải thích'],
    ['T14','Module sbpipe is in use','Đầu đọc số 9 còn mở nên kernel từ chối gỡ. Sau khi đóng, bộ thử gỡ được mô-đun và kiểm tra tài nguyên.'],
    ['T13','Invalid parameters','Vòng 63 byte không đủ cho một lệnh ghi nguyên tử 64 byte. Driver trả EINVAL. Lần nạp với 97 byte thành công.']],True)
section('Đánh giá yêu cầu biên dịch')
if mismatch:
    built=re.search(r'The kernel was built by:\s*([^\n]+)',log)[1]
    using=re.search(r'You are using:\s*([^\n]+)',log)[1]
    table([112,388],[['Thành phần','Trình biên dịch theo Kbuild'],['Kernel',built],['Mô-đun',using]],True)
    para('Kbuild so sánh toàn bộ chuỗi phiên bản [7]. Cả hai lần biên dịch đều có cảnh báo khác trình biên dịch. Bộ thử đạt 16/16 nhưng lần chạy này chưa đáp ứng trọn vẹn yêu cầu biên dịch không cảnh báo. Cần thử lại với đúng trình biên dịch của kernel.')
elif warnings:
    para('Nhật ký biên dịch còn cảnh báo. Xem phụ lục A để xác định nguyên nhân trước khi kết luận về tiêu chí biên dịch.')
else:
    para('Không tìm thấy dòng warning: trong nhật ký biên dịch. Makefile bật -Werror cho cả mô-đun và chương trình kiểm thử.')
if 'Skipping BTF generation' in log:
    para('Do thiếu vmlinux, Kbuild bỏ qua bước tạo thông tin kiểu BTF. Tệp sbpipe.ko vẫn được tạo và nạp thành công.','r',gray,5)
if copied:
    note('Nguồn dữ liệu','Phụ lục A chép lại nội dung run.log từ văn bản đã định dạng. Phụ lục B dùng tệp dmesg nhận được. Cần đối chiếu với các tệp trong máy ảo để xác nhận từng byte của bản gốc.')
else:
    note('Đối chiếu dữ liệu',f'Bốn mã SHA-256 trong run.log khớp với sbpipe.c, Makefile, tests/check.c và run_tests.sh tại commit {revision[:7]}. PDF đính kèm bốn tệp nhật ký, giữ nguyên từng byte.')

head('PHÂN TÍCH VÀ NGUỒN','6. Lỗi giữ mutex trong lúc chờ')
section('Hiện tượng và cách tái hiện')
para('Trong bản DEMO=1, T04 mở hai đầu, xác nhận bên đọc đang ngủ rồi ghi một byte Z. Lệnh đọc không nhận được byte. Sau khoảng 1,5 giây, nhánh thử nghiệm chủ động thoát chờ để máy ảo có thể tiếp tục chạy. Bản chuẩn trả đúng một byte.')
code([next(l for l in control.splitlines() if 'wait result=-1' in l), next(l for l in prod.splitlines() if 'wait result=1 ' in l)])
section('Khoanh vùng nguyên nhân')
para('Dòng 135 trong tests/check.c so sánh kết quả sau khi luồng đọc đã kết thúc. errno 110 là lỗi hết hạn của luồng đọc. errno 0 ở dòng FAIL thuộc luồng kiểm tra. Ở dòng 97 đến 103 của sbpipe.c, nhánh SBPIPE_DEMO chờ trên rd trước khi nhả mutex. Luồng ghi cần chính mutex đó ở dòng 137 để tăng count. Nếu không giới hạn thời gian, hai bên sẽ chờ nhau.')
section('Cách sửa và thử lại')
para('Bản chuẩn nhả mutex tại dòng 105 rồi gọi wait_event_interruptible tại dòng 106. Khi thức dậy, vòng lặp lấy khóa và kiểm tra lại. T16 chỉ đạt khi T04 phát hiện đúng lỗi trên bản thử. T04 ở bản chuẩn phải thành công độc lập.')
if b'BUG: soft lockup' in raw['dmesg.log']:
    note('Giới hạn của lần thử','Có thông báo BUG: soft lockup trong lúc khởi động, trước khi nạp driver và trước mốc SBPIPE_BEGIN. T15 chỉ xét khoảng kiểm thử. Xem toàn văn ở phụ lục B. Nên đối chiếu thêm trên máy chạy nhiều CPU vật lý.')
else:
    note('Giới hạn của lần thử','T04 phát hiện được lỗi giữ mutex đã tạo ra. Kết quả của một lần chạy chưa đủ để loại trừ mọi tranh chấp dữ liệu trên các lịch thực thi khác.')
section('7. Tài liệu tham khảo')
for ref in [
'[1] UET. Bài tập lớn cuối học phần Lập trình điều khiển thiết bị, học kỳ I năm học 2026–2027, trang 1–3.',
'[2] UET. LDD05, Character devices II, trang 16, 19, 23, 29 và 31. Lab 5, Modern Character Driver, phần đăng ký thiết bị.',
'[3] ELT3297. Mã simplebuf hai thiết bị, step12.c, bản lưu trong reference/.',
'[4] Linux Kernel. Driver basics, wait queues và Kbuild, external modules.',
'[5] Linux man-pages. poll(2) và signal(7).',
('[6] Canonical. Ubuntu kernel source tree and packaging, phần linux-headers.' if native else
 '[6] QEMU. Arm virt machine. Alpine Linux 3.23, các gói ARM64 trong vm/packages.sha256.'),
 '[7] Linux 7.0. Makefile, dòng 1811 đến 1816, kiểm tra phiên bản trình biên dịch.']:
    para(ref,gap=3)
draw(M,y-2,'Mã nguồn và bộ kiểm thử tại Git '+revision[:7]+'   /   '+repo_url,'b',12,teal)
c.linkURL(source_url,(M,y-5,M+D,y+10),relative=0)
y-=22
links=[
    ('Kbuild','https://docs.kernel.org/kbuild/modules.html'),
    ('Wait queues','https://docs.kernel.org/driver-api/basics.html#c.wait_event_interruptible'),
    ('poll(2)','https://man7.org/linux/man-pages/man2/poll.2.html'),
    ('signal(7)','https://man7.org/linux/man-pages/man7/signal.7.html')]
if native:
    links.append(('Ubuntu','https://ubuntu.com/kernel/docs/reference/ubuntu-kernel-source-packaging/'))
else:
    links.extend([('QEMU virt','https://www.qemu.org/docs/master/system/arm/virt.html'),
                  ('Alpine','https://dl-cdn.alpinelinux.org/alpine/v3.23/main/aarch64/')])
links.append(('Makefile','https://github.com/torvalds/linux/blob/v7.0/Makefile#L1811-L1816'))
for i,(label,url) in enumerate(links):
    x=M+i*D/len(links)
    draw(x,y-5,label,'b',12,teal)
    c.linkURL(url,(x,y-8,x+80,y+8),relative=0)
y-=20

# Đính kèm nguyên tệp. Chỉ ngắt dòng khi hiển thị cho vừa chiều rộng trang.
for k,fn in enumerate(['run.log','dmesg.log']):
    data=raw[fn]
    lines=data.decode('utf8',errors='replace').splitlines()
    limit=int(D/fm.stringWidth('0','code',12))
    wrapped=[]
    for s in lines:
        s=s.expandtabs(8)
        wrapped.extend([s[i:i+limit] for i in range(0,len(s),limit)] or [''])
    batch=43
    count=(len(wrapped)+batch-1)//batch
    for j in range(count):
        head('PHỤ LỤC '+('A' if k==0 else 'B'),fn+'    /    '+str(j+1)+' trên '+str(count),append=True)
        if j==0:
            draw(M,y,('Bản sao từ nội dung đã cung cấp.' if copied else 'Bản gốc đính kèm PDF.')+' Các dòng dài tự xuống hàng khi in.','r',12,gray)
            y-=19
        for s in wrapped[j*batch:(j+1)*batch]:
            draw(M,y,s,'code',12,ink);y-=15.4
end()
c.save()
buf.seek(0)
w=PdfWriter(clone_from=buf)
for fn,data in raw.items():w.add_attachment(fn,data)
path=out/('Bao_cao_sbpipe_23020829_doi_chieu.pdf' if copied else 'Bao_cao_sbpipe_Nguyen_Van_Khoa_23020829.pdf')
with path.open('wb') as dst:w.write(dst)
reader=PdfReader(path)
assert len(reader.pages)==page
for fn,data in raw.items():assert reader.attachments[fn][0]==data
print(path, page,'pages, attachments match input bytes')
