VIA_ENABLE = yes

# Shared core lives in firmware/common (this keymap dir is a symlink into the QMK tree)
PK_COMMON_DIR := $(realpath $(KEYMAP_PATH))/../common
include $(PK_COMMON_DIR)/common.mk
