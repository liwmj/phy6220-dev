CPRE := @
ifeq ($(V),1)
CPRE :=
VERB := --verbose
endif

.PHONY:startup
startup: all

all:
	@echo "Build Solution by $(BOARD)"
	$(CPRE) scons $(VERB) --board=phy6220_evb -j1
	@echo YoC SDK Done

.PHONY:clean
clean:
	$(CPRE) rm -rf yoc_sdk binary out yoc.* generated