/* ELT3297. simplebuf là trình điều khiển thiết bị ký tự dùng bộ nhớ.
 * Mô-đun quản lý hai thiết bị. */
#include <linux/init.h>
#include <linux/module.h>
#include <linux/fs.h>
#include <linux/uaccess.h>
#include <linux/minmax.h>
#include <linux/cdev.h>
#include <linux/device.h>

#define BUF_SIZE	128
#define NDEVS		2

static int trace;
module_param(trace, int, 0444);
MODULE_PARM_DESC(trace, "log each callback: 0 = off, 1 = on");

struct simplebuf_dev {
	char	data[BUF_SIZE];		/* Vùng lưu dữ liệu. */
	size_t	len;			/* Số byte hợp lệ. */
	struct cdev cdev;		/* Mục đăng ký thiết bị ký tự. */
};

static struct simplebuf_dev devs[NDEVS];	/* Mỗi thiết bị có trạng thái riêng. */
static dev_t base_dev;			/* Số thiết bị đầu tiên do kernel cấp. */
static struct class *sb_class;		/* /sys/class/simplebuf */

static dev_t sb_devt(int i)		/* Số hiệu của thiết bị thứ i. */
{
	return MKDEV(MAJOR(base_dev), MINOR(base_dev) + i);
}

static int simplebuf_open(struct inode *inode, struct file *file)
{
	struct simplebuf_dev *dev =		/* Tìm cấu trúc thiết bị. */
		container_of(inode->i_cdev, struct simplebuf_dev, cdev);

	file->private_data = dev;		/* Lưu con trỏ cho các thao tác sau. */
	if (trace)
		pr_info("simplebuf: open, minor %u (dev %td)\n",
			iminor(inode), dev - devs);
	return 0;
}

static int simplebuf_release(struct inode *inode, struct file *file)
{
	struct simplebuf_dev *dev = file->private_data;

	if (trace)
		pr_info("simplebuf: release, dev %td\n", dev - devs);
	return 0;
}

static ssize_t simplebuf_read(struct file *file, char __user *buf,
			      size_t count, loff_t *ppos)
{
	struct simplebuf_dev *dev = file->private_data;	/* Lấy lại con trỏ thiết bị. */
	size_t n;

	if (*ppos >= dev->len)				/* Đã đọc hết dữ liệu. */
		return 0;
	n = min_t(size_t, count, dev->len - *ppos);	/* Giới hạn số byte đọc. */
	if (copy_to_user(buf, dev->data + *ppos, n))	/* Chép sang vùng nhớ người dùng. */
		return -EFAULT;
	*ppos += n;					/* Dịch vị trí đọc. */
	return n;					/* Trả số byte đã đọc. */
}

static ssize_t simplebuf_write(struct file *file, const char __user *buf,
			       size_t count, loff_t *ppos)
{
	struct simplebuf_dev *dev = file->private_data;

	if (count > sizeof(dev->data))
		return -ENOSPC;			/* Từ chối yêu cầu vượt dung lượng. */
	if (count == 0)
		return 0;			/* Giữ nguyên dữ liệu cũ. */
	dev->len = 0;				/* Tạm đánh dấu bộ đệm rỗng. */
	if (copy_from_user(dev->data, buf, count))
		return -EFAULT;
	dev->len = count;			/* Ghi nhận số byte hợp lệ. */
	if (trace)
		pr_info("simplebuf: write %zu bytes to dev %td: %.*s",
			count, dev - devs, (int)dev->len, dev->data);
	return count;				/* Trả số byte đã ghi. */
}

static loff_t simplebuf_llseek(struct file *file, loff_t off, int whence)
{
	struct simplebuf_dev *dev = file->private_data;
	loff_t pos;					/* Vị trí dự kiến. */

	switch (whence) {
	case SEEK_SET: pos = off;               break;
	case SEEK_CUR: pos = file->f_pos + off; break;
	case SEEK_END: pos = dev->len + off;    break;
	default:       return -EINVAL;
	}
	if (pos < 0 || pos > sizeof(dev->data))		/* Kiểm tra giới hạn. */
		return -EINVAL;
	file->f_pos = pos;				/* Cập nhật vị trí. */
	return pos;
}

/* Các thiết bị dùng chung bảng thao tác và có trạng thái riêng. */
static const struct file_operations simplebuf_fops = {
	.owner		= THIS_MODULE,	/* Giữ tham chiếu mô-đun khi còn tệp mở. */
	.open		= simplebuf_open,
	.release	= simplebuf_release,
	.read		= simplebuf_read,
	.write		= simplebuf_write,
	.llseek		= simplebuf_llseek,
};

static int __init simplebuf_init(void)
{
	struct device *d;
	int ret, i;			/* i có dấu vì vòng lặp thu hồi giảm i xuống dưới 0. */

	pr_info("simplebuf: init started\n");
	if (trace != 0 && trace != 1) {
		pr_err("simplebuf: trace must be 0 or 1, got %d\n", trace);
		return -EINVAL;		/* Kernel sẽ không gọi hàm thoát. */
	}
	ret = alloc_chrdev_region(&base_dev, 0, NDEVS, "simplebuf");
	if (ret)
		return ret;		/* Chưa cấp tài nguyên nào cần thu hồi. */

	sb_class = class_create("simplebuf");
	if (IS_ERR(sb_class)) {
		ret = PTR_ERR(sb_class);
		goto err_unregister;
	}

	for (i = 0; i < NDEVS; i++) {
		cdev_init(&devs[i].cdev, &simplebuf_fops);
		devs[i].cdev.owner = THIS_MODULE;	/* Gán sau cdev_init vì hàm này xóa giá trị cũ. */
		ret = cdev_add(&devs[i].cdev, sb_devt(i), 1);	/* Thiết bị bắt đầu nhận yêu cầu mở. */
		if (ret)
			goto err_devices;

		/* Tạo tệp thiết bị sau cdev_add vì có thể có tiến trình mở ngay. */
		d = device_create(sb_class, NULL, sb_devt(i), NULL, "simplebuf%d", i);
		if (IS_ERR(d)) {
			ret = PTR_ERR(d);
			goto err_cdev;
		}
	}

	pr_info("simplebuf: loaded, %d devices at %u:%u (trace=%d)\n",
		NDEVS, MAJOR(base_dev), MINOR(base_dev), trace);
	return 0;

err_cdev:
	cdev_del(&devs[i].cdev);	/* Hủy phần đã đăng ký của thiết bị i. */
err_devices:
	while (--i >= 0) {		/* Thu hồi từ thiết bị i-1 về 0. */
		device_destroy(sb_class, sb_devt(i));
		cdev_del(&devs[i].cdev);
	}
	class_destroy(sb_class);
err_unregister:
	unregister_chrdev_region(base_dev, NDEVS);
	return ret;
}

static void __exit simplebuf_exit(void)
{
	int i = NDEVS;

	while (--i >= 0) {		/* Thu hồi lần lượt từ thiết bị cuối. */
		device_destroy(sb_class, sb_devt(i));	/* Xóa tệp thiết bị. */
		cdev_del(&devs[i].cdev);		/* Ngăn các lần mở mới. */
	}
	class_destroy(sb_class);
	unregister_chrdev_region(base_dev, NDEVS);	/* Trả lại đúng dải số đã cấp. */
	pr_info("simplebuf: unloaded\n");
}

module_init(simplebuf_init);
module_exit(simplebuf_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("simplebuf: memory-backed character device (LDD demo)");
