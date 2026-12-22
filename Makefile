ifneq ($(KERNELRELEASE),)
obj-m := sbpipe.o
ccflags-y += -Werror
ifeq ($(DEMO),1)
ccflags-y += -DSBPIPE_DEMO
endif
else
KDIR ?= /lib/modules/$(shell uname -r)/build
.PHONY: all module clean
all: module tests/check

module:
	$(MAKE) -C "$(KDIR)" M="$(CURDIR)" DEMO=$(DEMO) modules

tests/check: tests/check.c
	$(CC) -std=gnu11 -O2 -Wall -Wextra -Werror -pthread -o $@ $<

clean:
	$(MAKE) -C "$(KDIR)" M="$(CURDIR)" clean
	$(RM) tests/check
endif
