NAME = cie2026-tiny-llm
MODEL_MAIN ?= main.c
ifeq ($(MODEL_MAIN),prompts.c)
NAME = cie2026-prompts
endif
SRCS = $(MODEL_MAIN) project64.S reuse128.S scores.S post.S scale.S mix.S rvv_wide.S dot_tree.S vdot16_kernels.S

RVV_QK ?= 1
RMS_SUM_PAIR ?= 1
USE_VDOT16 ?= 1

ifeq ($(RVV_QK),1)
SRCS += scores_rvv.S
CFLAGS += -DRVV_QK=1
endif

ifeq ($(RMS_SUM_PAIR),1)
SRCS += sum_pair.S
CFLAGS += -DRMS_SUM_PAIR=1
endif

ifeq ($(USE_VDOT16),1)
CFLAGS += -DUSE_VDOT16=1
endif

ifeq ($(MODEL_IMAGE),1)
CFLAGS += -DMODEL_IMAGE=1
endif

include $(AM_HOME)/Makefile.app
