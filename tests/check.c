#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define A "/dev/sbpipe0"
#define B "/dev/sbpipe1"
#define CAP 4096
#define BLOCK 64
#define N 4
#define CHECK(expr) do { if (!(expr)) { \
	fprintf(stderr,"FAIL %s line %d: %s (errno=%d)\n", name, __LINE__, #expr, errno); \
	exit(1); } } while (0)
static const char *name;
static unsigned char pattern[CAP+128], got[CAP+128];
static int op(const char *path, int mode)
{
	int fd = open(path, mode | O_CLOEXEC);
	CHECK(fd >= 0);
	return fd;
}
static void put(int fd, const void *p, size_t n)
{
	CHECK(write(fd,p,n) == (ssize_t)n);
}
static void take(int fd, const void *p, size_t n)
{
	CHECK(n <= sizeof got);
	CHECK(read(fd,got,n) == (ssize_t)n);
	CHECK(!memcmp(got,p,n));
}
static void mode_check(void)
{
	struct stat a,b;
	int f=op(A,O_RDWR|O_NONBLOCK), g=op(B,O_RDWR|O_NONBLOCK);
	CHECK(!fstat(f,&a) && !fstat(g,&b));
	CHECK(S_ISCHR(a.st_mode) && S_ISCHR(b.st_mode));
	CHECK(major(a.st_rdev)==major(b.st_rdev) && minor(a.st_rdev)==0 && minor(b.st_rdev)==1);
	CHECK(lseek(f,0,SEEK_SET)==-1 && errno==ESPIPE);
	CHECK(lseek(g,0,SEEK_CUR)==-1 && errno==ESPIPE);
	put(f,"X",1);
	CHECK(read(g,got,1)==-1 && errno==EAGAIN);
	put(g,"Y",1);
	take(f,"X",1); take(g,"Y",1);
	printf("major=%u minors=0,1 ESPIPE isolation=ok\n",major(a.st_rdev));
	close(f);close(g);
}
static void fifo(void)
{
	int fd=op(A,O_RDWR|O_NONBLOCK);
	CHECK(!write(fd,pattern,0) && !read(fd,got,0));
	put(fd,pattern,CAP-3);
	take(fd,pattern,CAP-7);
	put(fd,pattern+CAP-3,10);
	take(fd,pattern+CAP-7,5);
	CHECK(read(fd,got,100)==9 && !memcmp(got,pattern+CAP-2,9));
	CHECK(read(fd,got,1)==-1 && errno==EAGAIN);
	close(fd);
}
static void eof_check(void)
{
	int f=op(A,O_RDONLY|O_NONBLOCK);
	CHECK(read(f,got,1)==0);
	int w=op(A,O_WRONLY), d=dup(w), other=op(A,O_WRONLY);
	CHECK(d>=0);
	close(w); close(other);
	CHECK(read(f,got,1)==-1 && errno==EAGAIN);
	put(d,"end",3); close(d);
	take(f,"end",3);
	CHECK(!read(f,got,1));
	close(f);
}

/* Confirm that the helper actually sleeps in the syscall before unblocking it. */
struct job {
	int fd, events, saved;
	size_t size;
	atomic_int tid, done;
	ssize_t result;
	unsigned char out[BLOCK];
	pthread_t thread;
};
static void *perform(void *arg)
{
	struct job *j=arg;
	struct pollfd p={.fd=j->fd,.events=j->events};
	atomic_store(&j->tid,syscall(SYS_gettid));
	if (j->events) {
		j->result=poll(&p,1,4000);
		if (j->result==1 && p.revents!=p.events) j->result=-2;
	} else if (j->size) j->result=write(j->fd,pattern,j->size);
	else j->result=read(j->fd,j->out,1);
	j->saved=errno;
	atomic_store(&j->done,1);
	return NULL;
}
static void start(struct job *j,int fd,size_t n,int ev)
{
	*j=(struct job){.fd=fd,.size=n,.events=ev};
	CHECK(!pthread_create(&j->thread,NULL,perform,j));
	for (int i=0;i<500;i++) {
		usleep(2000);
		CHECK(!atomic_load(&j->done));
		int tid=atomic_load(&j->tid);
		if (!tid) continue;
		char path[80],line[256];
		snprintf(path,sizeof path,"/proc/self/task/%d/stat",tid);
		FILE *f=fopen(path,"r");
		CHECK(f && fgets(line,sizeof line,f));
		fclose(f);
		char *s=strrchr(line,')');
		if (s && s[2]=='S') return;
	}
	CHECK(0 && "no sleeping task");
}
static void finish(struct job *j,ssize_t expected)
{
	CHECK(!pthread_join(j->thread,NULL));
	printf("wait result=%zd errno=%d expected=%zd\n",j->result,
	       j->result<0?j->saved:0,expected);
	CHECK(j->result==expected);
	if (expected<0) CHECK(j->saved==EINTR);
}
static void blocked_read(int eof)
{
	int r=op(A,O_RDONLY),w=op(A,O_WRONLY);
	struct job j;
	start(&j,r,0,0);
	if (!eof) put(w,"Z",1);
	close(w);
	finish(&j,!eof);
	if (!eof) CHECK(j.out[0]=='Z');
	close(r);
}
static void limits(void)
{
	int f=op(A,O_RDWR|O_NONBLOCK);
	CHECK(read(f,got,1)==-1 && errno==EAGAIN);
	put(f,pattern,CAP-63);
	CHECK(write(f,pattern,64)==-1 && errno==EAGAIN);
	CHECK(write(f,pattern+CAP-63,65)==63);
	CHECK(write(f,pattern,1)==-1 && errno==EAGAIN);
	CHECK(write(f,pattern,80)==-1 && errno==EAGAIN);
	take(f,pattern,CAP);
	close(f);
}
static void blocked_write(void)
{
	int f=op(A,O_RDWR);
	struct job j;
	put(f,pattern,CAP);
	start(&j,f,64,0);
	take(f,pattern,63);
	usleep(80000);
	CHECK(!atomic_load(&j.done));
	take(f,pattern+63,1);
	finish(&j,64);
	take(f,pattern+64,CAP-64); take(f,pattern,64);
	close(f);
}
static void interrupt(int sig) { (void)sig; }
static void signals(void)
{
	struct sigaction sa={.sa_handler=interrupt};
	sigemptyset(&sa.sa_mask);
	CHECK(!sigaction(SIGUSR1,&sa,NULL));
	int f=op(A,O_RDWR);
	struct job j;
	start(&j,f,0,0); CHECK(!pthread_kill(j.thread,SIGUSR1)); finish(&j,-1);
	put(f,pattern,CAP);
	start(&j,f,1,0); CHECK(!pthread_kill(j.thread,SIGUSR1)); finish(&j,-1);
	take(f,pattern,CAP);
	close(f);
}
static void faults(void)
{
	/* Reload before T09 so both cursors start at zero. */
	int f=op(B,O_RDWR|O_NONBLOCK);
	size_t page=(size_t)sysconf(_SC_PAGESIZE);
	unsigned char *m=mmap(NULL,2*page,PROT_READ|PROT_WRITE,
			       MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
	CHECK(m!=MAP_FAILED && !mprotect(m+page,page,PROT_NONE));
	put(f,pattern,CAP-4);
	take(f,pattern,CAP-8);
	CHECK(write(f,m+page,1)==-1 && errno==EFAULT);
	CHECK(write(f,m+page-4,12)==-1 && errno==EFAULT);
	put(f,pattern+CAP-4,12);
	CHECK(read(f,m+page,1)==-1 && errno==EFAULT);
	CHECK(read(f,m+page-8,16)==-1 && errno==EFAULT);
	take(f,pattern+CAP-8,16);
	CHECK(read(f,got,1)==-1 && errno==EAGAIN);
	munmap(m,page*2); close(f);
}
static void ready(int fd,int want)
{
	struct pollfd p={.fd=fd,.events=POLLIN|POLLOUT};
	CHECK(poll(&p,1,0)==1 && p.revents==want);
}
static void polling(void)
{
	int f=op(A,O_RDWR);
	struct job j;
	ready(f,POLLOUT);
	start(&j,f,0,POLLIN);
	put(f,pattern,1);finish(&j,1);
	ready(f,POLLIN|POLLOUT);
	put(f,pattern+1,CAP-1);
	ready(f,POLLIN);
	start(&j,f,0,POLLOUT);
	take(f,pattern,1);finish(&j,1);
	ready(f,POLLIN|POLLOUT); take(f,pattern+1,CAP-1);
	ready(f,POLLOUT);
	close(f);
}
static void custom(void)
{
	int f=op(A,O_RDWR|O_NONBLOCK);
	CHECK(write(f,pattern,200)==97);
	take(f,pattern,70);
	put(f,pattern+97,64);
	take(f,pattern+70,91);
	CHECK(read(f,got,1)==-1 && errno==EAGAIN);
	close(f);
}

/* Reconstruct each byte independently from a thread id and sequence number. */
struct record { uint32_t id,seq; unsigned char payload[56]; };
_Static_assert(sizeof(struct record)==BLOCK,"64 byte frames");
static struct record frame(uint32_t id,uint32_t seq)
{
	struct record r={.id=id,.seq=seq};
	uint32_t x=0xbada5511U ^ (id*0x9e3779b9U) ^ seq;
	for (size_t k=0;k<sizeof r.payload;k++) {
		x^=x<<13; x^=x>>17; x^=x<<5;
		r.payload[k]=(unsigned char)(x>>24);
	}
	return r;
}
struct worker { int fd; uint32_t id; uint64_t total; };
struct ledger { unsigned char *bits; size_t bytes; uint64_t distinct, high; };
static struct ledger book[N];
static pthread_mutex_t book_lock=PTHREAD_MUTEX_INITIALIZER;
static pthread_barrier_t gate;
static atomic_int stop;
static void verify(struct record r)
{
	CHECK(r.id<N);
	struct record ref=frame(r.id,r.seq);
	CHECK(!memcmp(&r,&ref,sizeof r));
	/* Only the verifier is serialized. No test lock is held during I/O. */
	CHECK(!pthread_mutex_lock(&book_lock));
	struct ledger *b=&book[r.id];
	size_t k=r.seq/8;
	if (k>=b->bytes) {
		size_t cap=(k/8192+1)*8192;
		unsigned char *p=realloc(b->bits,cap);
		CHECK(p!=NULL);
		memset(p+b->bytes,0,cap-b->bytes);
		b->bits=p; b->bytes=cap;
	}
	unsigned char mask=1U<<(r.seq%8);
	CHECK(!(b->bits[k]&mask));
	b->bits[k]|=mask; b->distinct++;
	if ((uint64_t)r.seq+1>b->high) b->high=(uint64_t)r.seq+1;
	CHECK(!pthread_mutex_unlock(&book_lock));
}
static void *producer(void *arg)
{
	struct worker *w=arg;
	pthread_barrier_wait(&gate);
	while (!atomic_load(&stop)) {
		CHECK(w->total<UINT32_MAX);
		struct record r=frame(w->id,(uint32_t)w->total);
		put(w->fd,&r,sizeof r); w->total++;
	}
	close(w->fd);return NULL;
}
static void *consumer(void *arg)
{
	struct worker *w=arg;
	struct record r;
	pthread_barrier_wait(&gate);
	for (;;) {
		ssize_t n=read(w->fd,&r,sizeof r);
		if (!n) break;
		CHECK(n==sizeof r);
		verify(r); w->total++;
	}
	close(w->fd);return NULL;
}
static double now(void)
{
	struct timespec t;
	CHECK(!clock_gettime(CLOCK_MONOTONIC,&t));
	return t.tv_sec+t.tv_nsec/1e9;
}
static void stress(void)
{
	struct worker wr[N]={0},rd[N]={0};
	pthread_t w[N],r[N];
	CHECK(!pthread_barrier_init(&gate,NULL,2*N+1));
	for (int i=0;i<N;i++) {
		wr[i].id=i; wr[i].fd=op(A,O_WRONLY); rd[i].fd=op(A,O_RDONLY);
		CHECK(!pthread_create(w+i,NULL,producer,wr+i));
		CHECK(!pthread_create(r+i,NULL,consumer,rd+i));
	}
	pthread_barrier_wait(&gate);
	double t=now();
	while (now()-t<60.0) usleep(100000);
	atomic_store(&stop,1);
	double seconds=now()-t;
	uint64_t sum=0,received=0;
	for (int i=0;i<N;i++) {
		CHECK(!pthread_join(w[i],NULL)); CHECK(!pthread_join(r[i],NULL));
	}
	for (int i=0;i<N;i++) {
		printf("writer%d=%llu unique=%llu high=%llu reader%d=%llu\n",
			i,(unsigned long long)wr[i].total,(unsigned long long)book[i].distinct,
			(unsigned long long)book[i].high,i,(unsigned long long)rd[i].total);
		CHECK(wr[i].total && rd[i].total);
		CHECK(book[i].distinct==wr[i].total && book[i].high==wr[i].total);
		sum+=wr[i].total; received+=rd[i].total; free(book[i].bits);
	}
	CHECK(sum==received && seconds>=60.0);
	printf("4W+4R seconds=%.3f frames=%llu bytes=%llu\n",seconds,
	       (unsigned long long)sum,(unsigned long long)(sum*BLOCK));
	printf("missing=0 duplicate=0 corrupt=0\n");
	pthread_barrier_destroy(&gate);
}
static void processes(void)
{
	/* Separate processes write short records, exactly one syscall per record. */
	int f=op(A,O_RDONLY),hold=op(A,O_WRONLY);
	pid_t pid[2];
	for (int i=0;i<2;i++) {
		pid[i]=fork(); CHECK(pid[i]>=0);
		if (!pid[i]) {
			close(f); close(hold);
			int w=op(A,O_WRONLY);
			for (int j=0;j<2000;j++) {
				struct record r=frame(i,j);
				put(w,&r,17);
			}
			close(w); _exit(0);
		}
	}
	unsigned next[2]={0};
	for (int i=0;i<4000;i++) {
		struct record r={0};
		CHECK(read(f,&r,17)==17 && r.id<2);
		struct record want=frame(r.id,next[r.id]++);
		CHECK(!memcmp(&r,&want,17));
	}
	for (int i=0;i<2;i++) {
		int status=0;
		CHECK(waitpid(pid[i],&status,0)==pid[i] && WIFEXITED(status) && !WEXITSTATUS(status));
		CHECK(next[i]==2000);
	}
	close(hold);CHECK(read(f,got,1)==0);close(f);
	puts("fork writers=2 frames=4000 size=17 FIFO=ok");
}
int main(int argc,char **argv)
{
	if (argc!=2) return 2;
	name=argv[1];
	setvbuf(stdout,NULL,_IONBF,0);
	for (size_t i=0;i<sizeof pattern;i++) pattern[i]=(i*113+i/251)&255;
	alarm(!strcmp(name,"T12")?150:15);
	if (!strcmp(name,"T01")) mode_check();
	else if (!strcmp(name,"T02")) fifo();
	else if (!strcmp(name,"T03")) eof_check();
	else if (!strcmp(name,"T04")) blocked_read(0);
	else if (!strcmp(name,"T05")) blocked_read(1);
	else if (!strcmp(name,"T06")) limits();
	else if (!strcmp(name,"T07")) blocked_write();
	else if (!strcmp(name,"T08")) signals();
	else if (!strcmp(name,"T09")) faults();
	else if (!strcmp(name,"T10")) polling();
	else if (!strcmp(name,"T11")) processes();
	else if (!strcmp(name,"T12")) stress();
	else if (!strcmp(name,"T13")) custom();
	else return 2;
	printf("PASS %s\n",name);
	return 0;
}
