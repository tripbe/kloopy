VIA_ENABLE = yes

# Shared core lives in firmware/common (this keymap dir is a symlink into the QMK tree)
PK_COMMON_DIR := $(realpath $(KEYMAP_PATH))/../common
VPATH += $(PK_COMMON_DIR)
SRC += ploopy_kde.c
