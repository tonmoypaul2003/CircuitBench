"""Nonmodal desktop notifications anchored to the active work area."""
from PyQt6.QtCore import QEvent, QPropertyAnimation, QRectF, QSize, QTimer, Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
                             QToolButton, QVBoxLayout, QWidget)

from .desktop_theme import action_icon


POSITIONS = {
    "bottom-left": "Bottom left",
    "bottom-right": "Bottom right",
    "top-left": "Top left",
    "top-right": "Top right",
}
DEFAULT_POSITION = "bottom-left"
DEFAULT_DELAY_MS = 2000


class Notification(QWidget):
    def __init__(self, host, placement=DEFAULT_POSITION):
        super().__init__(host)
        self.host = host
        self.placement = placement
        self.setObjectName("notificationOverlay")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 8, 15, 18)
        self.card = QFrame()
        self.card.setObjectName("notificationCard")
        layout.addWidget(self.card)

        row = QHBoxLayout(self.card)
        row.setContentsMargins(13, 11, 9, 12)
        row.setSpacing(10)
        self.icon = QLabel()
        self.icon.setObjectName("notificationIcon")
        self.icon.setFixedSize(23, 23)
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignTop)
        copy = QVBoxLayout()
        copy.setSpacing(5)
        self.title = QLabel()
        self.title.setObjectName("notificationTitle")
        self.message = QLabel()
        self.message.setObjectName("notificationMessage")
        for label in (self.title, self.message):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            copy.addWidget(label)
        self.action = QToolButton()
        self.action.setObjectName("notificationAction")
        self.action.clicked.connect(self.activate_action)
        self.action.installEventFilter(self)
        copy.addWidget(self.action, 0, Qt.AlignmentFlag.AlignLeft)
        self.callback = None
        row.addLayout(copy, 1)
        close = QToolButton()
        close.setObjectName("notificationDismiss")
        close.setText("×")
        close.setToolTip("Dismiss notification")
        close.setAccessibleName("Dismiss notification")
        close.setFixedSize(28, 28)
        close.clicked.connect(self.hide)
        row.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)

        self.timer = QTimer(self, singleShot=True)
        self.opacity = QGraphicsOpacityEffect(self, opacity=1.0)
        self.setGraphicsEffect(self.opacity)
        self.fade = QPropertyAnimation(self.opacity, b"opacity", self)
        self.fade.setDuration(180)
        self.fade.setStartValue(1.0)
        self.fade.setEndValue(0.0)
        self.fade.finished.connect(self.hide)
        self.timer.timeout.connect(self.fade.start)
        self.duration = 0
        host.installEventFilter(self)
        self.hide()

    def activate_action(self):
        callback = self.callback
        self.hide()
        if callback is not None:
            callback()

    def notify(self, title, message, level, delay_ms=DEFAULT_DELAY_MS, action=None):
        glyph = "warning" if level == "error" else level
        self.icon.setPixmap(action_icon(f"Notice {glyph}", "#FFFFFF").pixmap(QSize(15, 15)))
        self.icon.setAccessibleName(level.capitalize())
        self.icon.setProperty("severity", level)
        style = self.icon.style()
        style.unpolish(self.icon)
        style.polish(self.icon)
        self.title.setText(title)
        self.message.setText(message)
        label, self.callback = action or ("", None)
        self.action.setText(label)
        self.action.setAccessibleName(label)
        self.action.setVisible(self.callback is not None)
        self.setAccessibleName(title)
        self.setAccessibleDescription(message)
        self.duration = delay_ms if level in ("success", "info") else 0
        self.timer.stop()
        self.fade.stop()
        self.opacity.setOpacity(1.0)
        self.ensurePolished()
        self.show()
        self.refresh_geometry()
        QTimer.singleShot(0, self.refresh_geometry)
        self.start_dismiss_timer()

    def set_placement(self, placement):
        self.placement = placement
        if self.isVisible():
            self.reposition()

    def refresh_geometry(self):
        if self.isVisible():
            self.layout().invalidate()
            self.reposition()
            self.raise_()

    def reposition(self):
        self.setFixedWidth(min(390, max(0, self.host.width() - 12)))
        self.layout().activate()
        height = self.layout().totalHeightForWidth(self.width())
        self.resize(self.width(), max(self.layout().minimumSize().height(), height))
        x = self.host.width() - self.width() - 6 if self.placement.endswith("right") else 6
        y = self.host.height() - self.height() - 4 if self.placement.startswith("bottom") else 4
        self.move(max(0, x), max(0, y))

    def paintEvent(self, event):
        # Draw the shadow in the same pass as the overlay so the opacity
        # effect applies uniformly to the card, text and shadow.
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        rect = QRectF(self.card.geometry()).translated(0, 5)
        for spread, alpha in ((9, 6), (6, 9), (3, 14), (0, 25)):
            painter.setBrush(QColor(25, 38, 63, alpha))
            painter.drawRoundedRect(rect.adjusted(-spread, -spread, spread, spread), 11, 11)
        painter.end()

    def start_dismiss_timer(self):
        if (self.duration and self.isVisible() and self.host.isActiveWindow()
                and not self.underMouse() and not self.action.hasFocus()):
            self.timer.start(self.duration)

    def eventFilter(self, watched, event):
        if watched is self.host and self.isVisible():
            if event.type() == QEvent.Type.Resize:
                self.reposition()
            elif event.type() == QEvent.Type.WindowDeactivate:
                self.timer.stop()
                self.fade.stop()
                self.opacity.setOpacity(1.0)
            elif event.type() == QEvent.Type.WindowActivate:
                QTimer.singleShot(0, self.start_dismiss_timer)
        if watched is self.action and event.type() == QEvent.Type.FocusIn:
            self.timer.stop()
            self.fade.stop()
            self.opacity.setOpacity(1.0)
        elif watched is self.action and event.type() == QEvent.Type.FocusOut:
            self.start_dismiss_timer()
        return super().eventFilter(watched, event)

    def enterEvent(self, event):
        self.timer.stop()
        self.fade.stop()
        self.opacity.setOpacity(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.start_dismiss_timer()
        super().leaveEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        self.fade.stop()
        super().hideEvent(event)
