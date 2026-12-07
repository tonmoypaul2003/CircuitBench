"""Interactive pin layout preview for imported Verilog components."""

from PyQt6.QtGui import QBrush, QColor, QPen
from PyQt6.QtWidgets import QGraphicsScene, QGraphicsView


class PinoutView(QGraphicsView):
    """Drag a rendered pin to the nearest side of its chip outline."""

    def __init__(self, parent):
        super().__init__(parent)
        self.pinout = []
        self.widths = {}
        self.drag_pin = None
        self.setScene(QGraphicsScene(self))
        self.setMinimumHeight(260)

    def show_pins(self, name, pinout, widths):
        self.name, self.pinout, self.widths = name, pinout, widths
        scene = self.scene()
        scene.clear()
        scene.addRect(0, 0, 320, 210, QPen(QColor("#8395ad")), QBrush(QColor("#e8effa")))
        title = scene.addText(name)
        title.setPos(120, 92)
        color = QPen(QColor("#35517d"), 2)
        for index,pin in enumerate(pinout):
            x,y = {"left": (0,210*pin.position), "right": (320,210*pin.position),
                   "top": (320*pin.position,0), "bottom": (320*pin.position,210)}[pin.side]
            dx,dy = {"left": (-24,0), "right": (24,0), "top": (0,-24), "bottom": (0,24)}[pin.side]
            scene.addLine(x,y,x+dx,y+dy,color).setData(0,index)
            dot = scene.addEllipse(x+dx-5,y+dy-5,10,10,color,QBrush(QColor("#ffffff")))
            dot.setData(0,index)
            width = widths[pin.net]
            label = f"{pin.number} {pin.name}".strip() + (f" [{width} bits]" if width > 1 else "")
            label += "  ▷" if pin.clock else ""
            if pin.active_low:
                label += "  ○"
            item = scene.addText(label)
            item.setDefaultTextColor(QColor("#172b4d"))
            item.setData(0,index)
            rect = item.boundingRect()
            item.setPos(x+dx-(rect.width() if pin.side=="left" else rect.width()/2 if dx==0 else 0),
                        y+dy-(rect.height() if pin.side=="top" else rect.height()/2 if dy==0 else 0))
        scene.setSceneRect(scene.itemsBoundingRect().adjusted(-12,-12,12,12))

    def mousePressEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        self.drag_pin = None if item is None else item.data(0)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if self.drag_pin is not None:
            point = self.mapToScene(event.position().toPoint())
            x,y = point.x(), point.y()
            distances = {"left":abs(x),"right":abs(x-320),"top":abs(y),"bottom":abs(y-210)}
            side = min(distances,key=distances.__getitem__)
            pin = self.pinout[self.drag_pin]
            pin.side = side
            pin.position = max(0,min(1,y/210 if side in ("left","right") else x/320))
            self.drag_pin = None
            self.show_pins(self.name,self.pinout,self.widths)
            event.accept()
            return
        super().mouseReleaseEvent(event)
