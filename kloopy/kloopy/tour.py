"""A first tour of the trackball, in a window of its own: what its buttons, wheels, gestures and layers do as
they are now, one thing per step, with the part in question lit in the window's picture. Nothing is changed on the
trackball, and the main window stays as it is.

The steps come from the button map that was read, so a trackball that was changed is described as it is. What
Ploopy's own firmware does and the app can't read (its gestures, what the Control layer's LED answers) is from
Ploopy's sheet for the A+ (Revision A).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence, Tuple

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import basic_words
from .basic_ui import CARD_STYLE, WrappedLabel
from .canvas import TrackballCanvas
from .devices import buttons_only, key_in_effect, names_in_effect
from .explain_pictures import DragScrollPicture, GesturePicture, Movie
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
    button_test: bool = False  # the window listens for these buttons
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
            tuple(clicks), try_it="click in this window with each one.", button_test=True))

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
          else (("firmware", "what Kloopy's firmware adds"),)),
    ) if page in t.pages]
    out.append(Step("next", "That was the tour",
                    ("Everything you saw can be changed." if t.own else
                     "The buttons can be changed here; gestures, speeds and colours need Kloopy's firmware.")
                    + " The Overview page shows it again at any time: click a line there to change it.",
                    links=tuple(links)))
    return out


# what Qt calls the mouse buttons a trackball sends
QT_BUTTONS = {Qt.MouseButton.LeftButton: 0x00D1, Qt.MouseButton.RightButton: 0x00D2, Qt.MouseButton.MiddleButton: 0x00D3,
              Qt.MouseButton.BackButton: 0x00D4, Qt.MouseButton.ForwardButton: 0x00D5}
CLICK_WORDS = {0x00D1: "Left click", 0x00D2: "Right click", 0x00D3: "Middle click", 0x00D4: "Back", 0x00D5: "Forward"}
PICTURE_SIZE = (400, 430)
MOVIE_HEIGHT = 250  # a moving picture wants 190 of it, its caption and button the rest
WINDOW_STYLE = """
QDialog#tour { background: palette(base); }
QLabel#tourTitle { font-size: 24pt; font-weight: 600; }
QLabel#tourLead { font-size: 11.5pt; }
QLabel#tourQuiet { color: palette(placeholder-text); }
QLabel#tourHeard { color: palette(highlight); font-weight: 600; }
QPushButton#tourNext { background: palette(highlight); color: palette(highlighted-text); border: none;
                       border-radius: 8px; padding: 8px 26px; font-weight: 600; }
QPushButton#tourNext:focus { border: 2px solid palette(text); padding: 6px 24px; }
QPushButton#tourFlat { background: transparent; border: none; color: palette(link); padding: 8px 10px; }
QPushButton#tourFlat:disabled { color: palette(mid); }
QPushButton#tourFlat:hover, QPushButton#tourFlat:focus { text-decoration: underline; }
QPushButton#tourLink { background: palette(alternate-base); border: 1px solid palette(midlight); border-radius: 10px;
                       padding: 10px 16px; text-align: left; }
QPushButton#tourLink:hover, QPushButton#tourLink:focus { border-color: palette(highlight); }
"""


class TourWindow(QDialog):
    """One step at a time: a picture of the trackball with the step's part lit, a large title, a few words.
    "Continue", "Back", and "Skip tour" at every step. It shows; TourMixin fills the picture."""

    stepShown = pyqtSignal(int)
    finished_ = pyqtSignal()  # skipped, closed, or "Done" on the last page
    pageChosen = pyqtSignal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("tour")
        self.setWindowTitle("Tour of Your Trackball")
        self.setStyleSheet(WINDOW_STYLE)
        self.setMinimumSize(920, 600)
        self.resize(960, 640)
        self.steps: List[Step] = []
        self.index = 0
        self.found: set = set()  # the step's buttons that were clicked
        self.codes: dict = {}  # a mouse button's key code -> its column, for the step that listens
        outer = QVBoxLayout(self)
        outer.setContentsMargins(32, 24, 32, 18)
        outer.setSpacing(10)
        cols = QHBoxLayout()
        cols.setSpacing(28)
        self.picture = TrackballCanvas()
        self.picture.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)  # only to look at
        self.picture.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.picture.set_show_codes(False)
        self.picture.setFixedSize(*PICTURE_SIZE)
        self.picture.setAccessibleName("Your trackball, with the part this step is about lit")
        cols.addWidget(self.picture, alignment=Qt.AlignmentFlag.AlignVCenter)
        v = QVBoxLayout()
        v.setSpacing(10)
        v.addStretch(1)
        self.title = QLabel("")
        self.title.setObjectName("tourTitle")
        self.title.setWordWrap(True)
        v.addWidget(self.title)
        self.lead = WrappedLabel("")
        self.lead.setObjectName("tourLead")
        self.lead.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.lead)
        lists = QHBoxLayout()  # a long list stands in two columns
        lists.setSpacing(18)
        self.text = WrappedLabel("")
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        lists.addWidget(self.text, stretch=1)
        self.text2 = WrappedLabel("")
        self.text2.setTextFormat(Qt.TextFormat.PlainText)
        lists.addWidget(self.text2, stretch=1)
        v.addLayout(lists)
        self._movie_slot = QVBoxLayout()
        v.addLayout(self._movie_slot)
        self.movie: Optional[Movie] = None
        self.lbl_try = WrappedLabel("")
        self.lbl_try.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.lbl_try)
        self.lbl_heard = WrappedLabel("")
        self.lbl_heard.setObjectName("tourHeard")
        self.lbl_heard.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.lbl_heard)
        self.lbl_note = WrappedLabel("")
        self.lbl_note.setObjectName("tourQuiet")
        self.lbl_note.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.lbl_note)
        self._links = QVBoxLayout()
        self._links.setSpacing(8)
        v.addLayout(self._links)
        self.links: List[QPushButton] = []
        v.addStretch(2)
        cols.addLayout(v, stretch=1)
        outer.addLayout(cols, stretch=1)
        v = outer
        self.dots = QLabel("")
        self.dots.setObjectName("tourQuiet")
        self.dots.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.dots.setAccessibleName("Steps")
        v.addWidget(self.dots)
        nav = QHBoxLayout()
        self.btn_cancel = self._flat("Skip tour")
        self.btn_cancel.setToolTip("Close it. “Take the tour” on the Overview page and in the Help menu starts it again")
        self.btn_cancel.clicked.connect(self.close)
        nav.addWidget(self.btn_cancel)
        nav.addStretch(1)
        self.btn_back = self._flat("Back")
        self.btn_back.clicked.connect(lambda: self.show_step(self.index - 1))
        nav.addWidget(self.btn_back)
        self.btn_next = QPushButton("Continue")
        self.btn_next.setObjectName("tourNext")
        self.btn_next.setDefault(True)
        self.btn_next.clicked.connect(self._next)
        nav.addWidget(self.btn_next)
        v.addLayout(nav)

    @staticmethod
    def _flat(text: str) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("tourFlat")
        b.setAutoDefault(False)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        return b

    def start(self, steps_: List[Step], index: int = 0) -> None:
        self.steps = steps_
        self.show_step(index)

    @property
    def step(self) -> Optional[Step]:
        return self.steps[self.index] if self.steps else None

    def _next(self) -> None:
        if self.index + 1 >= len(self.steps):
            self.close()
        else:
            self.show_step(self.index + 1)

    def closeEvent(self, event) -> None:  # noqa: N802
        super().closeEvent(event)
        self.finished_.emit()

    def reject(self) -> None:  # Esc
        self.close()

    def show_step(self, index: int) -> None:
        if not self.steps:
            return
        self.index = max(0, min(index, len(self.steps) - 1))
        step, count = self.steps[self.index], len(self.steps) - 1  # the last page isn't a step
        last = self.index == count
        self.found = set()
        self.dots.setText("" if last else "  ".join("●" if n == self.index else "○" for n in range(count)))
        self.dots.setAccessibleDescription("" if last else f"Step {self.index + 1} of {count}")
        self.setWindowTitle("Tour of Your Trackball" if last else f"Tour of Your Trackball · {self.index + 1} of {count}")
        self.title.setText(step.title)
        lead, _, rest = step.text.partition("\n")
        self.lead.setText(lead)
        lines = rest.split("\n") if rest else []
        short = len(lines) > 6 and all(len(line) < 34 for line in lines)
        half = (len(lines) + 1) // 2 if short else len(lines)
        self.text.setText("\n".join(lines[:half]))
        self.text.setVisible(bool(rest))
        self.text2.setText("\n".join(lines[half:]))
        self.text2.setVisible(short)
        if self.movie is not None:
            self._movie_slot.removeWidget(self.movie)
            self.movie.setParent(None)
            self.movie.deleteLater()
            self.movie = None
        if step.picture is not None:
            self.movie = Movie(step.picture())
            self.movie.setFixedHeight(MOVIE_HEIGHT)
            self._movie_slot.addWidget(self.movie)
        self.lbl_try.setText(f"Try it: {step.try_it}" if step.try_it else "")
        self.lbl_try.setVisible(bool(step.try_it))
        self.heard("")
        self.lbl_note.setText(step.note)
        self.lbl_note.setVisible(bool(step.note))
        for old in self.links:
            self._links.removeWidget(old)
            old.setParent(None)
            old.deleteLater()
        self.links = []
        for text, page in step.links:
            b = QPushButton(text.replace("&", "&&") + "  ›")
            b.setObjectName("tourLink")
            b.setAutoDefault(False)
            b.setAccessibleName(text)
            b.clicked.connect(lambda _on=False, p=page: self.pageChosen.emit(p))
            self._links.addWidget(b)
            self.links.append(b)
        self.btn_back.setEnabled(self.index > 0)
        self.btn_next.setText("Done" if last else "Continue")
        self.btn_cancel.setVisible(not last)
        self.stepShown.emit(self.index)
        self.fit()

    def fit(self) -> None:
        """A step with more words than the window has room for (a larger font, a long list): the window grows."""
        self.layout().activate()
        need = self.layout().minimumSize()
        if need.height() > self.height() or need.width() > self.width():
            self.resize(max(self.width(), need.width()), max(self.height(), need.height()))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        QTimer.singleShot(0, self.fit)  # wrapped labels know their height only at their new width

    def heard(self, text: str) -> None:
        self.lbl_heard.setText(text)
        self.lbl_heard.setVisible(bool(text))

    def light(self) -> None:
        step = self.step
        cols = [c for c in step.cols if c not in self.found] if step is not None else []
        self.picture.set_pressed_cols([c in cols for c in range(len(self.picture._pressed_cols))])

    # ---- the step about the mouse buttons: which click arrived ----
    def mousePressEvent(self, event) -> None:  # noqa: N802
        """A click anywhere in the window that no button took. It comes from the system, so it works with any
        firmware, but it can't tell which mouse or trackball sent it: the words name the click, not the button."""
        step = self.step
        code = QT_BUTTONS.get(event.button())
        if step is None or not step.button_test or code is None:
            super().mousePressEvent(event)
            return
        self.clicked(code)
        event.accept()

    def clicked(self, code: int) -> None:
        step = self.step
        col = self.codes.get(code)
        if col is not None and col in step.cols:
            self.found.add(col)
        left = [c for c in step.cols if c not in self.found]
        self.heard(f"{CLICK_WORDS[code]} arrived. "
                   + ("None of this trackball's buttons sends it now. " if col is None else "")
                   + ("You found them all." if not left else f"{len(left)} more to find."))
        self.light()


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


class TourMixin:
    """MainWindow's part: the steps of this trackball, the window's picture, the offer, and where the tour starts."""

    _tour_on = False
    _tour_for: tuple = ()  # what it was started with; anything else ends it

    def _build_tour(self) -> None:
        page = self.start_page
        self.tour_window = self.tour_panel = TourWindow(self)
        self.tour_window.stepShown.connect(self._tour_step)
        self.tour_window.finished_.connect(self._end_tour)
        self.tour_window.pageChosen.connect(self._tour_to_page)
        page.offer.accepted.connect(self.start_tour)
        page.offer.declined.connect(lambda: (self._tour_offered(), self._refresh_start()))
        page.btn_tour.clicked.connect(self.start_tour)

    def _tour_seen(self) -> List[str]:
        seen = self.profile_store.load_ui_state().get("tour_seen")
        return [m for m in seen if isinstance(m, str)] if isinstance(seen, list) else []

    def _tour_offered(self) -> None:
        """Offered once for a kind of trackball: taken or declined, the line doesn't come again."""
        seen = self._tour_seen()
        if self.model.model_id not in seen:
            self.profile_store.update_ui_state(tour_seen=seen + [self.model.model_id])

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
        """From the Overview page, its offer, or the Help menu."""
        if self._no_trackball:
            self._report("The tour needs a trackball, or the preview of one.")
            return
        self._tour_on = True
        self._tour_offered()
        self._tour_for = self._tour_state()
        win = self.tour_window
        win.picture.set_model(buttons_only(self.model))
        win.picture.setFixedSize(*PICTURE_SIZE)  # set_model gives it a smallest size of its own
        win.picture.set_label_overrides(dict(getattr(self.canvas, "_label_overrides", {})))
        win.picture.set_custom_ring_colors(dict(getattr(self.canvas, "_custom_ring_colors", {})))
        win.picture.set_wheel_turn_labels("", "")
        win.picture._selected_col = -1
        win.start(self._tour_steps())
        win.show()
        win.raise_()
        win.activateWindow()
        win.btn_next.setFocus()
        self._refresh_start()  # the offer goes

    def _tour_state(self) -> tuple:
        return (id(self.device), self.model.model_id, self._preview is not None, self._no_trackball)

    def _tour_check(self) -> None:
        """Another trackball, a preview that starts or ends, the trackball unplugged: the steps were about what was
        there before, so the tour ends. "Take the tour" starts it again."""
        if self._tour_on and self._tour_state() != self._tour_for:
            self._end_tour()

    def _tour_step(self, _index: int) -> None:
        """The window's picture: the step's layer, as basic mode names things, and its buttons lit."""
        win = self.tour_window
        step = win.step
        if step is None or not self._tour_on:
            return
        base, keymap = self._base_layer(), self.keymap
        layer = base if step.layer is None else step.layer
        win.picture.set_layer_state(layer, list(keymap[layer]),
                                    [key_in_effect(keymap, layer, c, base)[0] for c in range(len(keymap[layer]))])
        win.picture.set_button_names(names_in_effect(keymap, layer, self.layer_action_names, base))
        names = [n.split(": ", 1)[-1] for n in self.layer_names]
        win.picture.set_layer_word(names[layer] if layer < len(names) else "")
        win.codes = {}
        for col in range(self.model.real_cols):
            win.codes.setdefault(key_in_effect(keymap, base, col, base)[0], col)
        win.light()

    def _tour_to_page(self, page: str) -> None:
        self._end_tour()
        self.show_page(page)
        self._to_front(self)

    def _end_tour(self) -> None:
        if not self._tour_on:
            return
        self._tour_on = False
        self.tour_window.hide()
        self._refresh_start()
