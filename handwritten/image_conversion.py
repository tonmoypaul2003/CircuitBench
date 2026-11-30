"""Read and normalize a handwritten circuit image."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage, QImageReader, QPainter


IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff")
IMAGE_FILTER = "Images (" + " ".join("*" + suffix for suffix in IMAGE_SUFFIXES) + ")"


def read_image(path):
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and max(size.width(), size.height()) > 2200:
        reader.setScaledSize(size.scaled(2200, 2200, Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        raise ValueError(reader.errorString())
    source = QImage(image.size(), QImage.Format.Format_RGB32)
    source.fill(QColor("white"))
    with QPainter(source) as painter:
        painter.drawImage(0, 0, image)
    return source
