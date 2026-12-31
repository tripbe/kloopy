"""Kloopy's own icons (data/icons) in the order the chooser shows them, with the words they are found by."""

from __future__ import annotations

from typing import Dict, List

_GROUPS = """
up: arrow scroll north
down: arrow scroll south
left: arrow west
right: arrow east
up-left: arrow diagonal
up-right: arrow diagonal
down-left: arrow diagonal
down-right: arrow diagonal
up-down: arrow vertical scroll height
left-right: arrow horizontal scroll width
move: arrows drag all directions
page-up: arrow scroll
page-down: arrow scroll
top: arrow start first beginning scroll
bottom: arrow end last scroll
line-start: arrow home first beginning
line-end: arrow end last
swipe-up: gesture flick arrow
swipe-down: gesture flick arrow
swipe-left: gesture flick arrow
swipe-right: gesture flick arrow
rotate-left: turn counterclockwise anticlockwise
rotate-right: turn clockwise
back: arrow previous browser left
forward: arrow next browser right
desktop-next: arrow right workspace screen space
desktop-prev: arrow left workspace screen space previous
desktop-up: arrow above workspace screen space
desktop-down: arrow below workspace screen space
show-desktop: screen peek
overview: windows task view expose mission control
apps: grid launcher start menu programs
window: app program
switch-window: arrows swap change alt tab task
tile-left: window snap half dock
tile-right: window snap half dock
tile-top: window snap half dock upper
tile-bottom: window snap half dock lower
grid: layout tiles
maximize: window full screen bigger
minimize: window smaller restore
close: window quit exit x cancel
pin: window keep on top fix
layers: stack trackball
layer-in: stack push hold
layer-out: stack pop
tab-new: browser plus open
tab-close: browser x
tab-next: browser arrow right
tab-prev: browser arrow left previous
reload: refresh browser again update
home: house start
search: find magnifier loupe look
zoom-in: magnifier bigger plus
zoom-out: magnifier smaller minus
zoom-reset: magnifier actual size 100
copy: clipboard duplicate
cut: scissors clipboard
paste: clipboard insert
clipboard-list: history
select-all: mark everything
undo: back arrow revert
redo: again arrow repeat
save: disk store floppy
print: printer paper
delete: trash bin remove waste
backspace: delete erase key
enter: return key newline
bold: text format
italic: text format
text-size: font letter format
list: text lines menu
pencil: edit write draw
eraser: rubber draw delete
brush: paint draw art
palette: colour color paint art
color-picker: colour pipette eyedropper
photo: picture image
crop: picture image cut
play-pause: media music video start
stop: media music end
record: media capture
next-track: media music skip
prev-track: media music previous
volume-up: sound audio louder speaker
volume-down: sound audio quieter speaker
mute: sound audio silent speaker off
music: note song audio media
video: film movie camera media
headphones: audio music sound
microphone: mic record voice talk
microphone-off: mic mute voice
camera: photo webcam
screenshot: capture picture screen region snip
screen-share: present cast display
brightness-up: display screen lighter sun
brightness-down: display screen darker dim sun
sleep: moon night suspend standby
power: off shutdown shut down
logout: sign out leave exit
lock: password secure screen
unlock: password open
browser: web internet world globe website
mail: email letter envelope
message: chat talk speech bubble
phone: call telephone
calendar: date day appointment
clock: time watch hour
calculator: math numbers
terminal: console shell command prompt konsole
code: programming developer brackets
folder: files directory explorer finder dolphin
file: document paper
games: gamepad controller play
map: pin place location
settings: gear cog preferences options
monitor: activity system performance pulse
keyboard: keys type
mouse: click scroll
pointer: cursor arrow mouse
click: pointer mouse press
hand-click: finger tap press touch
hand-grab: drag hold pan
target: aim precision sniper
crosshair: aim precision sniper focus
wifi: network wireless internet
bluetooth: wireless
bell: notification alarm alert
bell-off: notification silent do not disturb
eye: show view see
eye-off: hide hidden invisible
emoji: smile face smiley
help: question support
info: information about
check: ok yes done tick
plus: add new more
minus: remove less
star: favourite favorite
heart: like love favourite favorite
bookmark: favourite favorite save
flag: mark
tag: label
link: chain url
open-link: external new window
download: arrow save get
upload: arrow send
share: send
history: time recent past
filter: funnel sort
rocket: launch start fast
bolt: lightning fast energy power
bulb: light idea lamp
robot: ai assistant bot
sparkles: ai magic new
translate: language
user: person account
users: people group team
cloud: online sync weather
cube: 3d cad box model
rotate-3d: 3d cad orbit cube
ruler: measure size
magnet: snap
number-0: layer digit zero
number-1: layer digit one
number-2: layer digit two
number-3: layer digit three
number-4: layer digit four
number-5: layer digit five
number-6: layer digit six
number-7: layer digit seven
number-8: digit eight
number-9: digit nine
"""

WORDS: Dict[str, str] = dict(line.split(": ", 1) for line in _GROUPS.strip().splitlines())


def in_order(names: List[str]) -> List[str]:
    """The names as the chooser shows them: by group; one this list doesn't know comes last."""
    place = {name: i for i, name in enumerate(WORDS)}
    return sorted(names, key=lambda n: (place.get(n, len(place)), n))


def matches(name: str, search: str) -> bool:
    """Every word typed is the beginning of one of the icon's words."""
    have = [*name.split("-"), *WORDS.get(name, "").split()]
    return all(any(h.startswith(w) for h in have) for w in search.lower().replace("-", " ").split())
