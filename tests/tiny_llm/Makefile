NAME = cie2026-tiny-llm
MODEL_MAIN ?= main.c
ifeq ($(MODEL_MAIN),prompts.c)
NAME = cie2026-prompts
endif
SRCS = $(MODEL_MAIN) project64.S reuse128.S scores.S post.S scale.S mix.S rvv_wide.S dot_tree.S

include $(AM_HOME)/Makefile.app
