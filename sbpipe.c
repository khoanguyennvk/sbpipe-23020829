// SPDX-License-Identifier: GPL-2.0
/* ELT3297. sbpipe phát triển từ simplebuf với hai thiết bị trong step12.c. */
#include <linux/init.h>
#include <linux/module.h>
#include <linux/fs.h>
#include <linux/uaccess.h>
#include <linux/minmax.h>
#include <linux/cdev.h>
#include <linux/device.h>
#include <linux/mutex.h>
#include <linux/poll.h>
#include <linux/slab.h>
#include <linux/wait.h>

#define NDEVS 2
#define ATOMIC_BYTES 64U

static unsigned int capacity = 4096;
module_param(capacity, uint, 0444);
MODULE_PARM_DESC(capacity, "Ring size in bytes per minor (at least 64)");

struct sbpipe_dev {
	struct cdev cdev;
	char *data;
	size_t head, tail, count;
	unsigned int writers;
	struct mutex lock;
	wait_queue_head_t rd, wr;
};

static struct sbpipe_dev devs[NDEVS];
static dev_t base_dev;
static struct class *sb_class;

static dev_t sb_devt(int i)
{
	return MKDEV(MAJOR(base_dev), MINOR(base_dev) + i);
}

static int sbpipe_open(struct inode *inode, struct file *file)
{
	struct sbpipe_dev *dev = container_of(inode->i_cdev, struct sbpipe_dev, cdev);
	int ret = stream_open(inode, file);

	if (ret)
		return ret;
	file->private_data = dev;
	if (file->f_mode & FMODE_WRITE) {
		mutex_lock(&dev->lock);
		WRITE_ONCE(dev->writers, dev->writers + 1);
		mutex_unlock(&dev->lock);
	}
	return 0;
}

static int sbpipe_release(struct inode *inode, struct file *file)
{
	struct sbpipe_dev *dev = file->private_data;

	if (file->f_mode & FMODE_WRITE) {
		mutex_lock(&dev->lock);
		WRITE_ONCE(dev->writers, dev->writers - 1);
		mutex_unlock(&dev->lock);
		wake_up_interruptible(&dev->rd);
	}
	return 0;
}

/* Sau khi thức dậy, phải lấy lại mutex và kiểm tra lại điều kiện chờ. */
static bool readable(struct sbpipe_dev *dev)
{
	return READ_ONCE(dev->count) || !READ_ONCE(dev->writers);
}

static ssize_t sbpipe_read(struct file *file, char __user *buf,
			   size_t count, loff_t *ppos)
{
	struct sbpipe_dev *dev = file->private_data;
	size_t n, first;
	int ret;

	if (!count)
		return 0;
	for (;;) {
		if (mutex_lock_interruptible(&dev->lock))
			return -ERESTARTSYS;
		if (dev->count)
			break;
		if (!dev->writers) {
			mutex_unlock(&dev->lock);
			return 0;
		}
		if (file->f_flags & O_NONBLOCK) {
			mutex_unlock(&dev->lock);
			return -EAGAIN;
		}
#ifdef SBPIPE_DEMO
		/* DEMO=1 cố ý giữ mutex khi chờ. Giới hạn thời gian để tránh treo. */
		ret = wait_event_interruptible_timeout(dev->rd, readable(dev),
						       msecs_to_jiffies(1500));
		mutex_unlock(&dev->lock);
		if (ret <= 0)
			return ret ? ret : -ETIMEDOUT;
#else
		mutex_unlock(&dev->lock);
		ret = wait_event_interruptible(dev->rd, readable(dev));
		if (ret)
			return ret;
#endif
	}

	n = min(count, dev->count);
	first = min(n, capacity - dev->head);
	if (copy_to_user(buf, dev->data + dev->head, first) ||
	    (n > first && copy_to_user(buf + first, dev->data, n - first))) {
		mutex_unlock(&dev->lock);
		return -EFAULT;
	}
	dev->head = (dev->head + n) % capacity;
	WRITE_ONCE(dev->count, dev->count - n);
	mutex_unlock(&dev->lock);
	wake_up_interruptible(&dev->wr);
	return n;
}

static ssize_t sbpipe_write(struct file *file, const char __user *buf,
			    size_t count, loff_t *ppos)
{
	struct sbpipe_dev *dev = file->private_data;
	size_t need = count <= ATOMIC_BYTES ? count : 1;
	size_t n, first;
	int ret;

	if (!count)
		return 0;
	for (;;) {
		if (mutex_lock_interruptible(&dev->lock))
			return -ERESTARTSYS;
		if (capacity - dev->count >= need)
			break;
		mutex_unlock(&dev->lock);
		if (file->f_flags & O_NONBLOCK)
			return -EAGAIN;
		ret = wait_event_interruptible(dev->wr,
				capacity - READ_ONCE(dev->count) >= need);
		if (ret)
			return ret;
	}

	/* Chỉ ghi vào ô trống. Nếu có lỗi EFAULT, cả hai đoạn vẫn nằm ngoài FIFO. */
	n = min(count, capacity - dev->count);
	first = min(n, capacity - dev->tail);
	if (copy_from_user(dev->data + dev->tail, buf, first) ||
	    (n > first && copy_from_user(dev->data, buf + first, n - first))) {
		mutex_unlock(&dev->lock);
		return -EFAULT;
	}
	dev->tail = (dev->tail + n) % capacity;
	WRITE_ONCE(dev->count, dev->count + n);
	mutex_unlock(&dev->lock);
	wake_up_interruptible(&dev->rd);
	return n;
}

static __poll_t sbpipe_poll(struct file *file, poll_table *pt)
{
	struct sbpipe_dev *dev = file->private_data;
	__poll_t mask = 0;

	poll_wait(file, &dev->rd, pt);
	poll_wait(file, &dev->wr, pt);
	mutex_lock(&dev->lock);
	if (dev->count)
		mask |= EPOLLIN | EPOLLRDNORM;
	if (dev->count < capacity)
		mask |= EPOLLOUT | EPOLLWRNORM;
	mutex_unlock(&dev->lock);
	return mask;
}

static const struct file_operations sbpipe_fops = {
	.owner   = THIS_MODULE,
	.open    = sbpipe_open,
	.release = sbpipe_release,
	.read    = sbpipe_read,
	.write   = sbpipe_write,
	.poll    = sbpipe_poll,
};

static void sbpipe_remove(int n)
{
	while (--n >= 0) {
		device_destroy(sb_class, sb_devt(n));
		cdev_del(&devs[n].cdev);
		kvfree(devs[n].data);
	}
}

static int __init sbpipe_init(void)
{
	struct device *d;
	int ret, i;

	if (capacity < ATOMIC_BYTES)
		return -EINVAL;
	ret = alloc_chrdev_region(&base_dev, 0, NDEVS, "sbpipe");
	if (ret)
		return ret;
	sb_class = class_create("sbpipe");
	if (IS_ERR(sb_class)) {
		ret = PTR_ERR(sb_class);
		goto err_unregister;
	}
	for (i = 0; i < NDEVS; i++) {
		struct sbpipe_dev *dev = &devs[i];

		dev->data = kvmalloc(capacity, GFP_KERNEL);
		if (!dev->data) {
			ret = -ENOMEM;
			goto err_devices;
		}
		mutex_init(&dev->lock);
		init_waitqueue_head(&dev->rd);
		init_waitqueue_head(&dev->wr);
		cdev_init(&dev->cdev, &sbpipe_fops);
		dev->cdev.owner = THIS_MODULE;
		ret = cdev_add(&dev->cdev, sb_devt(i), 1);
		if (ret)
			goto err_free;
		d = device_create(sb_class, NULL, sb_devt(i), NULL, "sbpipe%d", i);
		if (IS_ERR(d)) {
			ret = PTR_ERR(d);
			goto err_cdev;
		}
	}
	pr_info("sbpipe: loaded %d minors, major=%u capacity=%u\n",
		NDEVS, MAJOR(base_dev), capacity);
	return 0;

err_cdev:
	cdev_del(&devs[i].cdev);
err_free:
	kvfree(devs[i].data);
err_devices:
	sbpipe_remove(i);
	class_destroy(sb_class);
err_unregister:
	unregister_chrdev_region(base_dev, NDEVS);
	return ret;
}

static void __exit sbpipe_exit(void)
{
	sbpipe_remove(NDEVS);
	class_destroy(sb_class);
	unregister_chrdev_region(base_dev, NDEVS);
	pr_info("sbpipe: unloaded\n");
}

module_init(sbpipe_init);
module_exit(sbpipe_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("sbpipe: two independent bounded FIFO character devices");
