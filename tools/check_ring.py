"""Independent arithmetic check for the design. Does not load a kernel module."""
from collections import deque
from random import Random

def check(capacity):
    buf = bytearray(capacity)
    head = tail = count = wrapped = 0
    fifo = deque()
    rand = Random(capacity)
    for step in range(20000):
        ask = rand.choice([0, 1, 17, 63, 64, 65, 97, capacity+1])
        write = rand.randrange(2)
        fault = rand.randrange(13) == 0
        pos = tail if write else head
        if write:
            free = capacity-count
            need = ask if ask <= 64 else 1
            n = min(ask,free) if free >= need else 0
            assert ask>64 or n in (0,ask)
            assert n == (0 if ask<=64 and ask+len(fifo)>capacity
                         else min(ask,capacity-len(fifo)))
        else:
            n = min(ask,count)
            assert n == min(ask,len(fifo))
        first = min(n,capacity-pos)
        assert 0<=first<=n and n-first<=pos
        if n>first:
            wrapped += 1
        if write:
            block = rand.randbytes(n)
            buf[pos:pos+first] = block[:first]
            if not fault:
                buf[:n-first] = block[first:]
                tail = (tail+n)%capacity
                count += n
                fifo.extend(block)
        elif not fault:
            block = buf[pos:pos+first] + buf[:n-first]
            assert block == bytes(fifo.popleft() for _ in range(n))
            head = (head+n)%capacity
            count -= n
        assert len(fifo)==count and 0<=count<=capacity
        assert 0<=head<capacity and 0<=tail<capacity
        assert tail==(head+count)%capacity
        assert (buf[head:]+buf[:head])[:count]==bytes(fifo)
    assert wrapped
    print(f'capacity={capacity} transitions={step+1} wraps={wrapped} OK')

if __name__ == '__main__':
    if not __debug__:
        raise SystemExit("Run without -O, assertions are required")
    print('Python arithmetic model only. No kernel or driver execution.')
    for size in (64,65,97,4096):
        check(size)
