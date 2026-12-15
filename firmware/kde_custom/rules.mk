VIA_ENABLE = yes

# Shared core lives in firmware/common (this keymap dir is a symlink into the QMK tree)
PK_COMMON_DIR := $(realpath $(KEYMAP_PATH))/../common
include $(PK_COMMON_DIR)/common.mk

# Build-time options from the configurator's "Build & Flash" dialog (git-ignored)
-include $(realpath $(KEYMAP_PATH))/build_opts.mk
