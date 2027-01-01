# Included by each device keymap's rules.mk after it sets PK_COMMON_DIR.
VPATH += $(PK_COMMON_DIR)
SRC += ploopy_kde.c pk_gestures.c pk_events.c dragscroll_straighten.c task_switch.c pk_taphold.c pk_terminal.c pk_midi.c pk_sysinfo.c pk_more.c pk_bootguard.c pk_pointer.c pk_leds.c pk_via.c pk_wiggle.c
