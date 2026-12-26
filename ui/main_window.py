"""
Main window, laid out like the Driver Fatigue Monitor: a header bar, the camera
or photo on the left with its controls underneath, and a dashboard on the right
(big prediction card, measurements, the faces in view and a log of changes).
"How the model works" swaps the dashboard for the explainer PDF.
"""

import os
from collections import Counter

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QGridLayout, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QMainWindow, QPushButton, QScrollArea,
                               QSizePolicy, QSplitter, QStackedWidget, QVBoxLayout, QWidget)

from ui.pdf_overlay import PDFOverlay
from ui.static_image_view import StaticImageView
from ui.theme import MOCHA, STYLESHEET
from ui.webcam_view import CONFIDENCE_THRESHOLD, WebcamView
from ui.widgets import (CONFIDENT, IDLE, UNCERTAIN, EventLog, Legend, MetricCard, ResultCard,
                        card)

WEBCAM, PHOTO = "webcam", "photo"
DISPLAY_NAMES = {"Boys": "Boy", "Girls": "Girl"}


def display_name(label):
    return DISPLAY_NAMES.get(label, label)


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


class MainWindow(QMainWindow):
    def __init__(self, predictor=None, pdf_path=None):
        super().__init__()
        self.predictor = predictor
        self.pdf_path = pdf_path
        self.mode = WEBCAM
        self.last_results = {WEBCAM: [], PHOTO: []}
        self._shown_key = None     # what the dashboard currently shows
        self._event_key = {WEBCAM: None, PHOTO: None}
        self._ready = False        # views may report before the dashboard exists

        self.setWindowTitle("Face Classifier")
        self.resize(1360, 820)
        self.setStyleSheet(STYLESHEET)

        self._build()
        self._shortcuts()
        self._ready = True
        self._log_change(WEBCAM, self.last_results[WEBCAM])
        self._show_results(force=True)

    # ------------------------------------------------------------------ layout
    def _build(self):
        root = QWidget()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_header())

        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self._build_left())

        # Right pane: the dashboard, or the model explainer in its place
        self.right = QStackedWidget()
        self.dashboard = self._build_right()
        self.pdf_overlay = PDFOverlay(pdf_path=self.pdf_path,
                                      on_close=lambda: self.info_btn.setChecked(False))
        self.right.addWidget(self.dashboard)
        self.right.addWidget(self.pdf_overlay)
        self.splitter.addWidget(self.right)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)

        body = QWidget()
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(16, 14, 16, 16)
        body_lay.addWidget(self.splitter)
        outer.addWidget(body, 1)
        self.setCentralWidget(root)

    def _build_header(self):
        header = QWidget()
        header.setObjectName("header")
        lay = QHBoxLayout(header)
        lay.setContentsMargins(22, 12, 22, 12)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        title = QLabel("Face Classifier")
        title.setObjectName("appTitle")
        classes = ", ".join(display_name(c) for c in self._class_names())
        subtitle = QLabel(f"Finds every face in view and classifies it as {classes}"
                          if classes else "Finds every face in view and classifies it")
        subtitle.setObjectName("appSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        lay.addLayout(titles)
        lay.addStretch(1)

        self.mode_chip = self._chip()
        self.model_chip = self._chip()
        self.model_chip.setText("TFLite model" if self.predictor else "No model loaded")
        for w in (self.mode_chip, self.model_chip):
            lay.addSpacing(10)
            lay.addWidget(w, 0, Qt.AlignVCenter)
        lay.addSpacing(18)
        self.info_btn = QPushButton("How the model works")
        self.info_btn.setCheckable(True)
        self.info_btn.setToolTip("Show the model explainer in place of the dashboard (I)")
        self.info_btn.toggled.connect(self._info_toggled)
        lay.addWidget(self.info_btn)
        return header

    @staticmethod
    def _chip():
        chip = QLabel("")
        chip.setObjectName("chip")
        return chip

    def _build_left(self):
        left = QWidget()
        lay = QVBoxLayout(left)
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(12)

        # Webcam and static image share the left pane; only one is visible.
        # Hiding WebcamView pauses its frame timer (see WebcamView.hideEvent).
        self.view_stack = QStackedWidget()
        self.webcam_view = WebcamView(on_predict=self._run_prediction,
                                      on_results=lambda r: self._on_results(WEBCAM, r))
        self.static_view = StaticImageView(on_predict=self._run_prediction,
                                           on_results=lambda r: self._on_results(PHOTO, r))
        self.view_stack.addWidget(self.webcam_view)
        self.view_stack.addWidget(self.static_view)
        lay.addWidget(self.view_stack, 1)

        controls = QHBoxLayout()
        controls.setSpacing(10)
        self.webcam_btn = QPushButton("Webcam")
        self.webcam_btn.setToolTip("Classify faces from a live camera (W)")
        self.static_btn = QPushButton("Photo")
        self.static_btn.setToolTip("Classify the faces in a still image (P)")
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        for btn in (self.webcam_btn, self.static_btn):
            btn.setCheckable(True)
            btn.setMinimumWidth(100)
            self.mode_group.addButton(btn)
            controls.addWidget(btn)
        self.webcam_btn.setChecked(True)
        self.webcam_btn.clicked.connect(self._show_webcam)
        self.static_btn.clicked.connect(self._show_static_image)

        # Each view brings its own controls (camera picker / choose image)
        self.view_controls = QStackedWidget()
        self.view_controls.addWidget(self.webcam_view.controls)
        self.view_controls.addWidget(self.static_view.controls)
        self.view_controls.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        controls.addSpacing(6)
        controls.addWidget(self.view_controls, 1)
        lay.addLayout(controls)
        return left

    def _build_right(self):
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(8, 0, 4, 0)
        lay.setSpacing(12)

        self.result_card = ResultCard()
        lay.addWidget(self.result_card)

        grid = QGridLayout()
        grid.setSpacing(12)
        self.faces_card = MetricCard("Faces in view")
        self.conf_card = MetricCard("Average confidence")
        self.sure_card = MetricCard("Confident labels")
        self.common_card = MetricCard("Most common label")
        for i, c in enumerate((self.faces_card, self.conf_card, self.sure_card, self.common_card)):
            grid.addWidget(c, i // 2, i % 2)
        lay.addLayout(grid)

        head = QWidget()
        head.setObjectName("cardHead")
        head_lay = QHBoxLayout(head)
        head_lay.setContentsMargins(0, 0, 0, 0)
        people_title = QLabel("People in view")
        people_title.setObjectName("sectionTitle")
        head_lay.addWidget(people_title)
        head_lay.addStretch(1)
        head_lay.addWidget(Legend())
        self.people = QListWidget()
        self.people.setSelectionMode(QListWidget.NoSelection)
        self.people.setFocusPolicy(Qt.NoFocus)
        self.people.setMinimumHeight(90)
        self.people.setMaximumHeight(120)
        lay.addWidget(card(head, self.people, spacing=4))

        self.events = EventLog()
        self.events.setMinimumHeight(140)
        lay.addWidget(card(self.events, title="What happened"), 1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(inner)
        scroll.setMinimumWidth(440)
        return scroll

    def _shortcuts(self):
        for keys, slot in (("W", self._show_webcam), ("P", self._show_static_image),
                           ("O", self._open_image), ("I", self.info_btn.toggle),
                           ("F11", self._toggle_fullscreen), ("Ctrl+Q", self.close)):
            QShortcut(QKeySequence(keys), self, activated=slot)

    # ------------------------------------------------------------------ modes
    def _show_webcam(self):
        self.webcam_btn.setChecked(True)
        self._set_mode(WEBCAM)

    def _show_static_image(self):
        # The first time, go straight to the file browser; cancelling it
        # leaves the current view untouched.
        if self.static_view.image_path is None and not self.static_view.prompt_for_image():
            (self.webcam_btn if self.mode == WEBCAM else self.static_btn).setChecked(True)
            return
        self.static_btn.setChecked(True)
        self._set_mode(PHOTO)

    def _open_image(self):
        if self.static_view.prompt_for_image():
            self.static_btn.setChecked(True)
            self._set_mode(PHOTO)

    def _set_mode(self, mode):
        self.mode = mode
        view = self.webcam_view if mode == WEBCAM else self.static_view
        self.view_stack.setCurrentWidget(view)
        self.view_controls.setCurrentWidget(view.controls)
        self._show_results(force=True)

    def _info_toggled(self, on):
        self.right.setCurrentWidget(self.pdf_overlay if on else self.dashboard)

    def _toggle_fullscreen(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    # ------------------------------------------------------------------ results
    def _run_prediction(self, image):
        if self.predictor is None:
            return None
        label, confidence = self.predictor.predict(image)
        return label, confidence

    def _on_results(self, source, results):
        self.last_results[source] = results
        if not self._ready:
            return
        self._log_change(source, results)
        if source == self.mode:
            self._show_results()

    def _show_results(self, force=False):
        results = self.last_results[self.mode]
        key = (self.mode, tuple(None if r is None else (r[0], round(r[1] * 100), r[2])
                                for r in results))
        if key == self._shown_key and not force:
            return       # the webcam reports every frame; only repaint on change
        self._shown_key = key

        if self.mode == WEBCAM:
            self.mode_chip.setText(f"Camera: {self.webcam_view.device_combo.currentText()}")
        else:
            path = self.static_view.image_path
            self.mode_chip.setText(f"Photo: {os.path.basename(path)}" if path else "Photo")

        scored = [r for r in results if r is not None]
        confident = [r for r in scored if r[2]]
        n = len(results)
        threshold = f"{CONFIDENCE_THRESHOLD:.0%}"

        # --- big card
        if n == 0:
            if self.mode == PHOTO and self.static_view.image_path is None:
                self.result_card.set_state("No image", "Choose a photo to classify the faces "
                                           "in it.", None, IDLE)
            elif self.mode == PHOTO:
                self.result_card.set_state("No faces", "No faces were found in this image. "
                                           "Try a clearer, front-facing photo.", None, IDLE)
            else:
                self.result_card.set_state("No face", "Nobody in view. Face the camera with "
                                           "your whole face visible.", None, IDLE)
        elif not scored:
            self.result_card.set_state("Looking...", f"Found {plural(n, 'face')}, "
                                       "classifying...", None, UNCERTAIN)
        elif n == 1:
            label, conf, ok = scored[0]
            if ok:
                self.result_card.set_state(display_name(label), f"{conf:.0%} confident",
                                           conf, CONFIDENT)
            else:
                self.result_card.set_state(
                    "Uncertain", f"Best guess {display_name(label)} at {conf:.0%}, below "
                    f"the {threshold} needed to be sure.", conf, UNCERTAIN)
        else:
            counts = Counter(display_name(r[0]) for r in confident)
            parts = [f"{c} {name}" for name, c in counts.most_common()]
            unsure = n - len(confident)
            if unsure:
                parts.append(f"{unsure} uncertain")
            avg = sum(r[1] for r in scored) / len(scored)
            self.result_card.set_state(f"{n} people", ", ".join(parts), avg,
                                       CONFIDENT if not unsure else UNCERTAIN)

        # --- metric cards
        text = MOCHA["text"]
        self.faces_card.set_metric(str(n), "face" if n == 1 else "faces",
                                   "Found by the face detector", None, text)
        if scored:
            avg = sum(r[1] for r in scored) / len(scored)
            self.conf_card.set_metric(f"{avg * 100:.0f}", "%",
                                      f"Below {threshold} shows as Uncertain", avg,
                                      CONFIDENT if avg >= CONFIDENCE_THRESHOLD else UNCERTAIN)
            frac = len(confident) / n
            self.sure_card.set_metric(f"{len(confident)}", f"of {n}",
                                      "Faces the model is sure about", frac,
                                      CONFIDENT if frac == 1 else UNCERTAIN)
        else:
            self.conf_card.set_metric("--", "", f"Below {threshold} shows as Uncertain",
                                      None, text)
            self.sure_card.set_metric("--", "", "Faces the model is sure about", None, text)
        if confident:
            top, c = Counter(display_name(r[0]) for r in confident).most_common(1)[0]
            self.common_card.set_metric(top, f"× {c}", "Among the confident labels", None,
                                        CONFIDENT)
        else:
            self.common_card.set_metric("--", "", "Among the confident labels", None, text)

        # --- per-face list
        self.people.clear()
        if not results:
            item = QListWidgetItem("No faces")
            item.setForeground(QColor(MOCHA["overlay1"]))
            self.people.addItem(item)
        for i, r in enumerate(results, 1):
            if r is None:
                item = QListWidgetItem(f"Face {i}   ·   classifying...")
                colour = UNCERTAIN
            else:
                label, conf, ok = r
                status = display_name(label) if ok else f"Uncertain (maybe {display_name(label)})"
                item = QListWidgetItem(f"Face {i}   ·   {status}   ·   {conf:.0%}")
                colour = CONFIDENT if ok else UNCERTAIN
            item.setForeground(QColor(colour))
            self.people.addItem(item)

    def _log_change(self, source, results):
        """Add a line to "What happened" when who is in view changes
        (not on every small wobble in confidence)."""
        if source == PHOTO:
            name = os.path.basename(self.static_view.image_path or "")
            key = (self.static_view.image_path,)
        else:
            name = None
            key = (len(results), tuple(sorted(r[0] for r in results if r and r[2])))
        if key == self._event_key[source]:
            return
        self._event_key[source] = key

        confident = [r for r in results if r and r[2]]
        if not results:
            text = f"{name}: no faces found" if name else "Nobody in view"
            colour = IDLE
        else:
            names = Counter(display_name(r[0]) for r in confident)
            what = ", ".join(f"{c} {n}" for n, c in names.most_common()) or "uncertain"
            unsure = len(results) - len(confident)
            if confident and unsure:
                what += f", {unsure} uncertain"
            text = f"{plural(len(results), 'face')}: {what}"
            if name:
                text = f"{name}: {text}"
            colour = CONFIDENT if confident and not unsure else UNCERTAIN
        if source == PHOTO and name:
            text = "Photo  " + text
        elif source == WEBCAM:
            text = "Camera  " + text
        self.events.add(text, colour)

    def _class_names(self):
        return list(getattr(self.predictor, "class_names", []) or [])


if __name__ == "__main__":
    import sys
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    app.setStyleSheet(STYLESHEET)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
