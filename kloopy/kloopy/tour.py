"""A first tour of the trackball, on the Overview page: what its buttons, wheels, gestures and layers do as they
are now, one thing per step, with the part in question lit in the picture. Nothing is changed on the trackball.

The steps come from the button map that was read, so a trackball that was changed is described as it is. What
Ploopy's own firmware does and the app can't read (its gestures, what the Control layer's LED answers) is from
Ploopy's sheet for the A+ (Revision A).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence, Tuple

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import basic_words
from .basic_ui import CARD_STYLE, WrappedLabel, heading, muted
from .explain_pictures import DragScrollPicture, GesturePicture, Movie
from .hid_device import HidDeviceError
from .way_out import GESTURE_KEYS

MOUSE_BUTTONS = range(0x00D1, 0x00D9)
SCROLL_KEYS = (0x7E45, 0x7E01, 0x7E4A)  # scroll with the ball while held; 0x7E4A: a double tap locks it
MIRROR_KEY = 0x7E40
PLAY_PAUSE = 0x00AE
SPEED_KEYS = (0x7E47, 0x7E00)  # step through the pointer speeds
# what an A+ with Ploopy's firmware does for a flick, in basic_words.FLICKS' order
PLOOPY_GESTURES = ("next virtual desktop", "paste", "copy", "cut", "previous virtual desktop", "undo",
                   "play or pause music", "redo")
# what the LED answers on Ploopy's Control layer
PLOOPY_ANSWERS = {
    0x7E47: "600, 900, 1200, 1600 or 2400; the LED blinks more often for a faster pointer",
    0x7E46: "off, 25, 50, 75 or 100 %",
    0x7E41: "the LED blinks once for arrow keys, twice for scrolling",
    0x7E42: "the LED blinks once for arrow keys, twice for scrolling",
    0x7E43: "the LED blinks once for “press once”, twice for “hold”",
    MIRROR_KEY: "the LED blinks once for the left hand, twice for the right",
}


@dataclass
class Step:
    key: str
    title: str
    text: str
    cols: Tuple[int, ...] = ()  # lit in the picture
    layer: Optional[int] = None  # the layer the picture shows; None: the one the trackball starts on
    picture: Optional[type] = None  # a moving picture
    try_it: str = ""
    note: str = ""
    button_test: bool = False  # "Button test" beside "Try it"
    links: Tuple[Tuple[str, str], ...] = ()  # the last page: (text, page)


@dataclass
class Trackball:
    """What the steps are made of."""
    model: object
    keymap: Sequence[Sequence[int]]
    base: int
    cfg: object  # for the ways onto a layer
    own: bool  # Kloopy's firmware
    rows: Callable[[int], List[Tuple[int, str, str]]]  # the Overview's rows of a layer: (column, what, does)
    gestures: Optional[Sequence[int]] = None  # the eight actions, when they can be read
    name_of: Callable[[int], str] = str
    pages: Sequence[str] = ()  # the pages there are


def title(page: str) -> str:
    """A page's name as the list on the left has it."""
    from .pages import PAGES
    return next(name for key, name, *_rest in PAGES if key == page).replace("&&", "&")


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def _lines(rows: Sequence[Tuple[int, str, str]]) -> str:
    return "\n".join(f"• {what}: {does.replace(chr(10), '; ')}" for _col, what, does in rows)


def steps(t: Trackball) -> List[Step]:
    model, base = t.model, t.base
    keys = list(t.keymap[base][:model.real_cols])
    rows = {col: (what, does) for col, what, does in t.rows(base)}
    press = lambda col: basic_words.button_words(model, col)  # noqa: E731
    out: List[Step] = []

    clicks = [c for c, code in enumerate(keys) if code in MOUSE_BUTTONS]
    if clicks:
        out.append(Step(
            "buttons", "The buttons",
            "These are the mouse buttons, lit in the picture:\n" + _lines([(c, *rows[c]) for c in clicks]),
            tuple(clicks), try_it="press each one. A button you found goes dark in the picture; if nothing "
                                  "happens here, the button test shows what the trackball reports.",
            button_test=True))

    scroll = [c for c, code in enumerate(keys) if code in SCROLL_KEYS]
    if scroll:
        col = scroll[0]
        text = (f"Hold {press(col)} and roll the ball: the page scrolls and the pointer stays where it is. "
                "Let go, and the ball moves the pointer again.")
        if keys[col] == 0x7E4A:
            text += " Tap it twice, and scrolling stays on until the next tap."
        out.append(Step("scroll", "Scrolling with the ball", text, (col,), picture=DragScrollPicture,
                        try_it="in any long page or document."))

    wheels = [c for c in range(model.real_cols) if model.has_wheels and "Wheel" in model.buttons[c].name]
    if wheels:
        out.append(Step("wheels", "The two wheels" if len(wheels) == 2 else "The wheel",
                        "A wheel can be turned and pressed:\n" + _lines([(c, *rows[c]) for c in wheels]),
                        tuple(wheels), try_it="turn each one in a wide page or a spreadsheet."))

    starter = next((c for c, code in enumerate(keys) if code in GESTURE_KEYS), None)
    if starter is not None:
        how = "Hold" if keys[starter] in GESTURE_KEYS[:2] else "Press"
        known = [t.name_of(code) for code in t.gestures] if t.gestures else (
            list(PLOOPY_GESTURES) if model.model_id == "aplus" and not t.own else None)
        music = t.gestures[6] == PLAY_PAUSE if t.gestures else bool(known)
        text = f"{how} {press(starter)}, flick the ball in one direction and let go: that is a gesture."
        if known:
            text += " Yours:\n" + "\n".join(
                f"• {_sentence(basic_words.FLICKS[d])}: {known[d]}" for d in (6, 7, 0, 1, 2, 3, 4, 5)
                if known[d] and known[d] != "Nothing")
        note = ("" if t.own else "The two desktop gestures send the shortcut of KDE Plasma and Windows; elsewhere "
                "they may do nothing. The LED blinks when a gesture was understood.")
        out.append(Step("gestures", "Gestures", text, (starter,), picture=GesturePicture, note=note,
                        try_it="flick up" + (": your music should stop or start." if music
                                            else " and see what happens.")))

    settings = set(basic_words.SETTING_KEYS) | set(SPEED_KEYS)
    control = next((n for n, layer in enumerate(t.keymap) if n != base and any(
        code in basic_words.SETTING_KEYS for code in layer[:model.real_cols])), None)
    if control is not None:
        into, back = basic_words.layer_ways(t.keymap, model, t.cfg, control)
        name = basic_words.layer_word(control)
        on = [(c, what, does) for c, what, does in t.rows(control)
              if t.keymap[control][c] in settings and t.keymap[control][c] != MIRROR_KEY]
        if not t.own:
            on = [(c, what, f"{does} ({PLOOPY_ANSWERS[t.keymap[control][c]]})" if t.keymap[control][c] in PLOOPY_ANSWERS
                   else does) for c, what, does in on]
        ring = "the ring changes its colour, and " if t.own and getattr(model, "has_leds", True) else ""
        text = ((f"{_sentence(into)}: {ring}the buttons now change the trackball itself.\n" if into else f"On the {name} the buttons change the trackball itself.\n") + _lines(on)
                + (f"\nBack: {back}." if back else ""))
        out.append(Step("control", _sentence(name), text, tuple(c for c, _w, _d in on), control,
                        note="What you change there is kept when the trackball is unplugged."))
        mirror = next((c for c in range(model.real_cols) if t.keymap[control][c] == MIRROR_KEY), None)
        if mirror is not None:
            out.append(Step(
                "hand", "The other hand",
                f"Left-handed? On the {name}, {press(mirror)} swaps the buttons: left click, and all the others, "
                "move to the other side. Pressed again, they move back."
                + ("" if t.own else f" ({_sentence(PLOOPY_ANSWERS[MIRROR_KEY])}.)"), (mirror,), control))
    if "hand" not in [s.key for s in out] and t.own and "pointer" in t.pages and model.real_cols > 1:
        out.append(Step("hand", "The other hand",
                        f"Left-handed? “{title('pointer')}” has a switch that swaps the buttons, so that left "
                        "click and all the others move to the other side.", links=((title("pointer"), "pointer"),)))

    out.append(Step(
        "stuck", "When nothing works",
        "Unplug the trackball and plug it in again: it starts on its first layer, with nothing held.\n"
        "If the pointer doesn't move after that and a drive named RPI-RP2 appears, a button was held while plugging "
        "in: that starts the loader for new firmware. Unplug it again, and plug it in without touching a button."))

    links = [(f"{title(page)}: {what}", page) for page, what in (
        ("buttons", "change what a button does"),
        *((("gestures", "choose your own gestures"), ("pointer", "the pointer's speed, and how it scrolls")) if t.own
          else (("firmware", "what Kloopy's firmware adds: your own gestures, speeds and colours"),)),
    ) if page in t.pages]
    out.append(Step("next", "That was the tour",
                    ("Everything you saw can be changed." if t.own else
                     "The buttons can be changed here; gestures, speeds and colours need Kloopy's firmware.")
                    + " The Overview page shows it again at any time: click a line there to change it.",
                    links=tuple(links)))
    return out


class TourPanel(QFrame):
    """One step at a time: "Back", "Next", and "Cancel tour" at every step."""

    stepShown = pyqtSignal(int)
    finished = pyqtSignal()  # cancelled, or "Done" on the last page
    pageChosen = pyqtSignal(str)
    buttonTestRequested = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.setStyleSheet(CARD_STYLE)
        self.steps: List[Step] = []
        self.index = 0
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        self.lbl_count = muted("")
        top.addWidget(self.lbl_count, stretch=1)
        self.btn_cancel = QPushButton("Cancel tour")
        self.btn_cancel.setToolTip("Back to the Overview. The tour can be started again there")
        self.btn_cancel.clicked.connect(self.finished.emit)
        top.addWidget(self.btn_cancel)
        v.addLayout(top)
        self.title = heading("")
        v.addWidget(self.title)
        self.text = WrappedLabel("")
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(self.text)
        self._picture_slot = QVBoxLayout()
        v.addLayout(self._picture_slot)
        self.movie: Optional[Movie] = None
        row = QHBoxLayout()
        self.lbl_try = WrappedLabel("")
        self.lbl_try.setTextFormat(Qt.TextFormat.PlainText)
        row.addWidget(self.lbl_try, stretch=1)
        self.btn_test = QPushButton("Button test")
        self.btn_test.clicked.connect(self.buttonTestRequested.emit)
        row.addWidget(self.btn_test)
        v.addLayout(row)
        self.lbl_heard = WrappedLabel("")  # what was pressed, where the trackball tells
        self.lbl_heard.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_heard.hide()
        v.addWidget(self.lbl_heard)
        self.lbl_note = WrappedLabel("")
        self.lbl_note.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_note.setStyleSheet("color: gray;")
        v.addWidget(self.lbl_note)
        self._links = QVBoxLayout()
        v.addLayout(self._links)
        self.links: List[QPushButton] = []
        v.addStretch(1)
        nav = QHBoxLayout()
        self.btn_back = QPushButton("Back")
        self.btn_back.clicked.connect(lambda: self.show_step(self.index - 1))
        nav.addWidget(self.btn_back)
        self.dots = QLabel("")
        self.dots.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.dots.setAccessibleName("Steps")
        nav.addWidget(self.dots, stretch=1)
        self.btn_next = QPushButton("Next")
        self.btn_next.setDefault(True)
        self.btn_next.clicked.connect(self._next)
        nav.addWidget(self.btn_next)
        v.addLayout(nav)

    def start(self, steps_: List[Step], index: int = 0) -> None:
        self.steps = steps_
        self.show_step(index)

    @property
    def step(self) -> Optional[Step]:
        return self.steps[self.index] if self.steps else None

    def _next(self) -> None:
        if self.index + 1 >= len(self.steps):
            self.finished.emit()
        else:
            self.show_step(self.index + 1)

    def show_step(self, index: int) -> None:
        if not self.steps:
            return
        self.index = max(0, min(index, len(self.steps) - 1))
        step, count = self.steps[self.index], len(self.steps) - 1  # the last page isn't a step
        last = self.index == count
        self.lbl_count.setText("Tour" if last else f"Tour · step {self.index + 1} of {count}")
        self.dots.setText("" if last else " ".join("●" if n == self.index else "○" for n in range(count)))
        self.dots.setAccessibleDescription("" if last else f"Step {self.index + 1} of {count}")
        self.title.setText(step.title)
        self.text.setText(step.text)
        if self.movie is not None:
            self._picture_slot.removeWidget(self.movie)
            self.movie.setParent(None)
            self.movie.deleteLater()
            self.movie = None
        if step.picture is not None:
            self.movie = Movie(step.picture())
            self.movie.setMaximumHeight(230)
            self._picture_slot.addWidget(self.movie)
        self.lbl_try.setText(f"Try it: {step.try_it}" if step.try_it else "")
        self.lbl_try.setVisible(bool(step.try_it))
        self.btn_test.setVisible(step.button_test)
        self.heard("")
        self.lbl_note.setText(step.note)
        self.lbl_note.setVisible(bool(step.note))
        for old in self.links:
            self._links.removeWidget(old)
            old.setParent(None)
            old.deleteLater()
        self.links = []
        for text, page in step.links:
            b = QPushButton(text.replace("&", "&&"))
            b.setAccessibleName(text)
            b.clicked.connect(lambda _on=False, p=page: self.pageChosen.emit(p))
            self._links.addWidget(b)
            self.links.append(b)
        self.btn_back.setEnabled(self.index > 0)
        self.btn_next.setText("Done" if last else "Next")
        self.btn_cancel.setVisible(not last)
        self.stepShown.emit(self.index)


    def heard(self, text: str) -> None:
        self.lbl_heard.setText(text)
        self.lbl_heard.setVisible(bool(text))


class TourOffer(QFrame):
    """The line on the Overview page for a trackball that is seen for the first time."""

    accepted = pyqtSignal()
    declined = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.setStyleSheet(CARD_STYLE)
        row = QHBoxLayout(self)
        self.label = WrappedLabel("New here? A short tour shows what the buttons, the ball and the layers do as "
                                  "they are now. It changes nothing.")
        row.addWidget(self.label, stretch=1)
        self.btn_take = QPushButton("Take the tour")
        self.btn_take.clicked.connect(self.accepted.emit)
        row.addWidget(self.btn_take)
        self.btn_later = QPushButton("Not now")
        self.btn_later.setToolTip("The tour stays beside the page's title, and in the Help menu")
        self.btn_later.clicked.connect(self.declined.emit)
        row.addWidget(self.btn_later)


PRESS_MS = 100  # how often the step about the buttons asks which ones are pressed


class TourMixin:
    """MainWindow's part: the steps of this trackball, the picture, the offer, and where the tour is started."""

    _tour_on = False
    _tour_starting = False
    _tour_for: tuple = ()  # what it was started with; anything else ends it
    _tour_from: Tuple[str, int] = ("", 0)  # the page and layer before it

    def _build_tour(self) -> None:
        page = self.start_page
        self.tour_panel = page.tour
        page.tour.stepShown.connect(self._tour_step)
        page.tour.finished.connect(self._end_tour)
        page.tour.pageChosen.connect(self._tour_to_page)
        page.tour.buttonTestRequested.connect(self._open_button_test)
        page.offer.accepted.connect(self.start_tour)
        page.offer.declined.connect(lambda: (self._tour_offered(), self._refresh_start()))
        page.btn_tour.clicked.connect(self.start_tour)
        self._tour_timer = QTimer(self)
        self._tour_timer.setInterval(PRESS_MS)
        self._tour_timer.timeout.connect(self._tour_listen)

    def _tour_seen(self) -> List[str]:
        seen = self.store.load_ui_state().get("tour_seen")
        return [m for m in seen if isinstance(m, str)] if isinstance(seen, list) else []

    def _tour_offered(self) -> None:
        """Offered once for a kind of trackball: taken or declined, the line doesn't come again."""
        seen = self._tour_seen()
        if self.model.model_id not in seen:
            self.store.update_ui_state(tour_seen=seen + [self.model.model_id])

    def _tour_wanted(self) -> bool:
        return not self._no_trackball and not self._tour_on and self.model.model_id not in self._tour_seen()

    def _tour_steps(self) -> List[Step]:
        panel = self.custom_fw_panel
        names = self.layer_action_names
        gestures = None
        if self._has_custom_fw and self._page_available("gestures") and panel.cfg.gestures.enabled:
            gestures = list(panel.cfg.gestures.keycodes)

        def rows(layer: int):
            was, self.current_layer = self.current_layer, layer
            try:
                return self._start_rows()
            finally:
                self.current_layer = was

        from .basic_ui import basic_name
        return steps(Trackball(
            self.model, self.keymap, self._base_layer(), self._layer_key_cfg(), self._has_custom_fw, rows, gestures,
            lambda code: (self._macro_name(code) or basic_name(code, names.get(self._base_layer()))),
            [key for key in self.page_index if self._page_available(key)]))

    def start_tour(self) -> None:
        """From the Overview page, its offer, or the Help menu (in expert mode the page is there while it runs)."""
        if self._no_trackball:
            self._report("The tour needs a trackball, or the preview of one.")
            return
        if not self._tour_on:
            self._tour_from = (self.page, self.current_layer)
        self._tour_on = self._tour_starting = True
        self._tour_offered()
        try:
            self._refresh_pages()
            self.show_page("overview")
        finally:
            self._tour_starting = False
        self._tour_for = self._tour_state()
        self.start_page.show_tour(True)
        self.tour_panel.start(self._tour_steps())
        self.tour_panel.btn_next.setFocus()

    def _tour_state(self) -> tuple:
        return (id(self.device), self.model.model_id, self._preview is not None, self._no_trackball, self.ui_mode)

    def _tour_check(self) -> None:
        """Another page, trackball or mode, a preview that starts or ends, the trackball unplugged: the tour ends.
        "Take the tour" starts it again."""
        if not self._tour_on or self._tour_starting:
            return
        if self._tour_state() != self._tour_for:
            self._end_tour(stay=True, layer=False)  # its steps were another trackball's
        elif self.page != "overview":
            self._end_tour(stay=True)

    def _tour_step(self, _index: int) -> None:
        step = self.tour_panel.step
        if step is None or not self._tour_on:
            return
        layer = self._base_layer() if step.layer is None else step.layer
        if layer != self.current_layer and layer < self.layer_combo.count():
            self.layer_combo.setCurrentIndex(layer)
        self._tour_held, self._tour_found = None, set()
        if step.button_test and self.device.connected and self._preview is None:
            self._tour_timer.start()
        else:
            self._tour_timer.stop()
        self._tour_light()

    _tour_held: Optional[List[bool]] = None  # pressed at the last look; None: not looked yet
    _tour_found: set = set()

    def _tour_listen(self) -> None:
        """The step about the buttons: say which one was pressed. Only reads; firmware that doesn't tell (Ploopy's
        may not) leaves the step as it is, with the button test beside it."""
        step = self.tour_panel.step if self._tour_on else None
        if step is None or not step.button_test:
            self._tour_timer.stop()
            return
        if self._button_test is not None or self.current_layer != self._base_layer():
            return  # that window shows them itself
        try:
            state = list(self.device.get_matrix_state())
        except (HidDeviceError, OSError):
            self._tour_timer.stop()
            return
        before, self._tour_held = self._tour_held, state
        if before is None:
            return  # held since before, such as the click on "Next": not a press
        rows = {col: (what, does) for col, what, does in self._start_rows()}
        for col in range(self.model.real_cols):
            if state[col] and not before[col] and col in rows:
                self._tour_found.add(col)
                left = [c for c in step.cols if c not in self._tour_found]
                what, does = rows[col]
                self.tour_panel.heard(
                    f"That was {what[0].lower()}{what[1:]}: {does.splitlines()[0]}. "
                    + ("" if col in step.cols else "It isn't one of the mouse buttons. ")
                    + ("You found them all." if not left else f"{len(left)} more to find."))
        lit = [c in step.cols and c not in self._tour_found or state[c] for c in range(self.model.cols)]
        self.canvas.set_pressed_cols(lit)

    def _tour_light(self) -> None:
        """The step's buttons, lit as pressed ones are."""
        step = self.tour_panel.step if self._tour_on else None
        shown = step is not None and self.page == "overview" and self.current_layer == (
            self._base_layer() if step.layer is None else step.layer)
        cols = step.cols if shown else ()  # another layer's tab was clicked: the step isn't about its buttons
        if shown and step.button_test:
            cols = [c for c in cols if c not in self._tour_found]  # the ones still to find
        self.canvas.set_pressed_cols([c in cols for c in range(self.model.cols)])

    def _tour_to_page(self, page: str) -> None:
        self._end_tour(to=page)

    def _end_tour(self, to: str = "", stay: bool = False, layer: bool = True) -> None:
        """`stay`: on the page that is shown now. `layer`: back on the layer from before."""
        if not self._tour_on:
            return
        self._tour_on = False
        self._tour_timer.stop()
        self.canvas.set_pressed_cols([False] * self.model.cols)
        self.start_page.show_tour(False)
        page, before = self._tour_from
        if layer and before < self.layer_combo.count():
            self.layer_combo.setCurrentIndex(before)
        self._refresh_pages()
        if to:
            self.show_page(to)
        elif not stay and not self._page_available("overview"):  # expert mode: back where it was started
            self.show_page(page if page and self._page_available(page) else "buttons")
        self._refresh_start()
