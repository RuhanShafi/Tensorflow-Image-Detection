"""Display-only widgets, styled after the Driver Fatigue Monitor dashboard.
None of them know about the model; they show what they're given."""

import time

import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QProgressBar, QSizePolicy, QVBoxLayout, QWidget)

from ui.theme import MOCHA

# Colour meaning, shared by every widget: green = confident label,
# blue = face found but the model isn't sure, grey = nothing to show.
CONFIDENT = MOCHA["green"]
UNCERTAIN = MOCHA["blue"]
IDLE = MOCHA["overlay1"]


def scaled_font(font, factor, bold=False):
    """A copy of `font` `factor` times the size (works for point- and pixel-sized fonts)."""
    f = QFont(font)
    if f.pointSizeF() > 0:
        f.setPointSizeF(f.pointSizeF() * factor)
    else:
        f.setPixelSize(max(1, round(f.pixelSize() * factor)))
    f.setBold(bold)
    return f


def card(*widgets, title=None, spacing=8):
    frame = QFrame()
    frame.setObjectName("card")
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(16, 12, 16, 14)
    lay.setSpacing(spacing)
    if title:
        lab = QLabel(title)
        lab.setObjectName("sectionTitle")
        lay.addWidget(lab)
    for w in widgets:
        lay.addWidget(w)
    return frame


# --------------------------------------------------------------------------- frame view

class FrameView(QWidget):
    """An RGB picture with rounded corners, a caption pill and a coloured frame.
    Shows a placeholder message when there's no picture."""

    def __init__(self, placeholder="", parent=None):
        super().__init__(parent)
        self.setMinimumSize(320, 240)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.image = None
        self.placeholder = placeholder
        self.caption = ""
        self.border = None

    def set_image(self, rgb, caption="", border=None):
        rgb = np.ascontiguousarray(rgb)
        h, w, ch = rgb.shape
        # copy(): the numpy buffer is reused by the next camera frame
        self.image = QImage(rgb.data, w, h, ch * w, QImage.Format.Format_RGB888).copy()
        self.caption = caption
        self.border = border
        self.update()

    def clear(self, placeholder):
        self.image = None
        self.placeholder = placeholder
        self.caption = ""
        self.border = None
        self.update()

    def _target(self):
        """Where the picture goes: as large as fits, centred, aspect kept."""
        area = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        if self.image is None:
            return area
        iw, ih = self.image.width(), self.image.height()
        scale = min(area.width() / iw, area.height() / ih)
        w, h = iw * scale, ih * scale
        return QRectF(area.center().x() - w / 2, area.center().y() - h / 2, w, h)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        target = self._target()
        clip = QPainterPath()
        clip.addRoundedRect(target, 16, 16)

        if self.image is None:
            p.fillPath(clip, QColor(MOCHA["mantle"]))
            p.setPen(QColor(MOCHA["overlay1"]))
            p.setFont(scaled_font(self.font(), 1.3))
            p.drawText(target, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                       self.placeholder)
            return

        p.save()
        p.setClipPath(clip)
        p.drawImage(target, self.image)
        if self.caption:
            self._draw_caption(p, target)
        p.restore()

        if self.border:
            width = 3
            p.setPen(QPen(QColor(self.border), width))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(target.adjusted(width / 2, width / 2, -width / 2, -width / 2),
                              16, 16)

    def _draw_caption(self, p, target):
        p.setFont(scaled_font(self.font(), 0.9, bold=True))
        metrics = p.fontMetrics()
        w = metrics.horizontalAdvance(self.caption) + 20
        box = QRectF(target.x() + 12, target.y() + 12, w, metrics.height() + 10)
        bg = QColor(MOCHA["crust"])
        bg.setAlpha(190)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(box, box.height() / 2, box.height() / 2)
        p.setPen(QColor(MOCHA["text"]))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, self.caption)


# --------------------------------------------------------------------------- status card

class ResultCard(QFrame):
    """The big "what does the model see" panel."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("statusCard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 18, 24, 20)
        lay.setSpacing(4)
        self.caption = QLabel("PREDICTION")
        self.caption.setObjectName("statusCaption")
        self.title = QLabel("Waiting")
        self.title.setObjectName("statusTitle")
        self.title.setWordWrap(True)
        self.detail = QLabel("")
        self.detail.setObjectName("statusDetail")
        self.detail.setWordWrap(True)
        self.detail.setMinimumHeight(48)
        self.detail.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        lay.addWidget(self.caption)
        lay.addWidget(self.title)
        lay.addWidget(self.detail)
        lay.addWidget(self.progress)
        self._colour = None
        self.set_state("Waiting", "Looking for faces...", None, IDLE)

    def set_state(self, title, detail, fraction, colour):
        self.title.setText(title)
        self.detail.setText(detail)
        self.progress.setVisible(fraction is not None)
        if fraction is not None:
            self.progress.setValue(int(fraction * 100))
        if colour != self._colour:
            self._colour = colour
            tint = QColor(colour)
            rgba = f"rgba({tint.red()},{tint.green()},{tint.blue()},22)"
            self.setStyleSheet(
                f"QFrame#statusCard {{ border-color: {colour}; background-color: {rgba}; }}"
                f"QLabel#statusTitle, QLabel#statusCaption {{ color: {colour}; }}"
                f"QProgressBar::chunk {{ background-color: {colour}; }}")


# --------------------------------------------------------------------------- metric card

class MetricCard(QFrame):
    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(2)
        self.title = QLabel(title)
        self.title.setObjectName("cardTitle")
        row = QHBoxLayout()
        row.setSpacing(4)
        self.value = QLabel("--")
        self.value.setObjectName("metricValue")
        self.unit = QLabel("")
        self.unit.setObjectName("metricUnit")
        row.addWidget(self.value, 0, Qt.AlignmentFlag.AlignBaseline)
        row.addWidget(self.unit, 0, Qt.AlignmentFlag.AlignBaseline)
        row.addStretch(1)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.hint = QLabel("")
        self.hint.setObjectName("metricHint")
        self.hint.setWordWrap(True)
        lay.addWidget(self.title)
        lay.addLayout(row)
        lay.addWidget(self.bar)
        lay.addWidget(self.hint)
        lay.addStretch(1)
        self._colour = None
        self.set_metric("--", "", "", None, MOCHA["text"])

    def set_metric(self, value, unit, hint, fraction, colour):
        self.value.setText(value)
        self.unit.setText(unit)
        self.hint.setText(hint)
        self.bar.setVisible(fraction is not None)
        if fraction is not None:
            self.bar.setValue(int(fraction * 100))
        if colour != self._colour:
            self._colour = colour
            self.setStyleSheet(f"QLabel#metricValue {{ color: {colour}; }}"
                               f"QProgressBar::chunk {{ background-color: {colour}; }}")


# --------------------------------------------------------------------------- legend / log

class Legend(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        for colour, text in ((CONFIDENT, "Confident"), (UNCERTAIN, "Uncertain")):
            dot = QLabel("●")
            dot.setStyleSheet(f"color: {colour}; background: transparent;")
            lab = QLabel(text)
            lab.setObjectName("metricHint")
            lay.addWidget(dot)
            lay.addWidget(lab)
            lay.addSpacing(8)
        lay.addStretch(1)


class EventLog(QListWidget):
    """Newest first. Each change gets a time, a colour and a plain sentence."""

    def __init__(self, limit=200, parent=None):
        super().__init__(parent)
        self.limit = limit
        self.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWordWrap(True)

    def add(self, text, colour=None):
        item = QListWidgetItem(f"{time.strftime('%H:%M:%S')}   {text}")
        item.setForeground(QColor(colour or MOCHA["subtext0"]))
        self.insertItem(0, item)
        while self.count() > self.limit:
            self.takeItem(self.count() - 1)
