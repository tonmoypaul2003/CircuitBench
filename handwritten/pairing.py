"""Display a local canvas pairing link and its offline QR code."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
)


def qr_image(link):
    import segno

    qr=segno.make_qr(link,error="m")
    scale,border=7,4
    width,height=qr.symbol_size(scale=scale,border=border)
    image=QImage(width,height,QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    with QPainter(image) as painter:
        ink=QColor("black")
        for y,row in enumerate(qr.matrix):
            for x,module in enumerate(row):
                if module:
                    painter.fillRect((x+border)*scale,(y+border)*scale,scale,scale,ink)
    return image


class PairingDialog(QDialog):
    def __init__(self, links, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Pair canvas")
        self.links=links
        layout=QHBoxLayout(self)
        layout.setContentsMargins(18,18,18,18)
        layout.setSpacing(20)
        self.qr=QLabel()
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr.setAccessibleName("Canvas pairing QR code")
        layout.addWidget(self.qr)
        controls=QVBoxLayout()
        layout.addLayout(controls,1)
        instructions=QLabel("Scan the QR code or bookmark the link to reuse it. "
                            "Both devices must be on the same network.")
        instructions.setWordWrap(True)
        instructions.setMaximumWidth(295)
        controls.addWidget(instructions)
        self.address=QComboBox()
        self.address.setAccessibleName("Desktop network address")
        for address,_ in links:
            self.address.addItem(address)
        self.address.setVisible(len(links)>1)
        controls.addWidget(self.address)
        self.url=QLabel()
        self.url.setTextFormat(Qt.TextFormat.PlainText)
        self.url.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse |
                                         Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.url.setAccessibleName("Canvas pairing URL")
        controls.addWidget(self.url)
        self.copy=QPushButton("Copy link")
        self.copy.clicked.connect(self.copy_link)
        controls.addWidget(self.copy)
        done=QPushButton("Done")
        done.clicked.connect(self.accept)
        controls.addWidget(done)
        controls.addStretch()
        if links:
            self.address.currentIndexChanged.connect(self.show_link)
            self.show_link(0)
        else:
            self.qr.hide()
            self.url.setWordWrap(True)
            self.url.setText("No local network address found.")
            self.copy.setEnabled(False)

    def show_link(self, index):
        _,link=self.links[index]
        self.url.setText(link)
        self.qr.setPixmap(QPixmap.fromImage(qr_image(link)))
        self.copy.setText("Copy link")

    def copy_link(self):
        QApplication.clipboard().setText(self.url.text())
        self.copy.setText("Copied")
