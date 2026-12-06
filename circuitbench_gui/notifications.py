"""Nonmodal desktop notifications anchored to the active work area."""
from PyQt6.QtCore import QEvent, QSize, QTimer, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel,
                             QToolButton, QVBoxLayout, QWidget)

from .desktop_theme import action_icon


class Notification(QWidget):
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.setObjectName("notificationOverlay")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 8, 15, 18)
        self.card = QFrame()
        self.card.setObjectName("notificationCard")
        layout.addWidget(self.card)
        shadow = QGraphicsDropShadowEffect(self.card)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 7)
        shadow.setColor(QColor(25, 38, 63, 75))
        self.card.setGraphicsEffect(shadow)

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
        self.timer.timeout.connect(self.hide)
        self.duration = 0
        host.installEventFilter(self)
        self.hide()

    def notify(self, title, message, level):
        glyph = "warning" if level == "error" else level
        self.icon.setPixmap(action_icon(f"Notice {glyph}", "#FFFFFF").pixmap(QSize(15, 15)))
        self.icon.setAccessibleName(level.capitalize())
        self.icon.setProperty("severity", level)
        style = self.icon.style()
        style.unpolish(self.icon)
        style.polish(self.icon)
        self.title.setText(title)
        self.message.setText(message)
        self.setAccessibleName(title)
        self.setAccessibleDescription(message)
        self.duration = 6500 if level in ("success", "info") else 0
        self.timer.stop()
        self.reposition()
        self.show()
        self.raise_()
        if self.duration and not self.underMouse():
            self.timer.start(self.duration)

    def reposition(self):
        self.setFixedWidth(min(390, max(0, self.host.width() - 12)))
        self.layout().activate()
        self.resize(self.width(), self.layout().totalHeightForWidth(self.width()))
        self.move(max(0, self.host.width() - self.width() - 6), 4)

    def eventFilter(self, watched, event):
        if watched is self.host and event.type() == QEvent.Type.Resize and self.isVisible():
            self.reposition()
        return super().eventFilter(watched, event)

    def enterEvent(self, event):
        self.timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event):
        if self.duration:
            self.timer.start(self.duration)
        super().leaveEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)
