"""Compact digital signal lanes using CircuitBench plot colors and one time axis."""

from bisect import bisect_left, bisect_right

from PyQt6.QtCore import QPointF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPen, QPolygonF
from PyQt6.QtWidgets import QApplication, QGraphicsView

from circuitbench.digital import format_bits
from .desktop_theme import desktop_colors
from .plotting import Waveform
from .preferences import pref


def time_text(ps):
    for unit,scale in (("s",1e12),("ms",1e9),("µs",1e6),("ns",1000)):
        if abs(ps)>=scale:
            return f"{ps/scale:.6g} {unit}"
    return f"{ps:.6g} ps"


def rows(traces, expanded, query=""):
    """Yield lane labels, samples, bus widths and their parent identifiers."""
    for name,events in traces.items():
        if query and query not in name.casefold():
            continue
        bits = max((len(value) for _,value in events),default=1)
        yield name,events,bits,None
        if bits>1 and name in expanded:
            for index in range(bits):
                values = [(at,value[index]) for at,value in events]
                compact = [point for i,point in enumerate(values) if not i or point[1]!=values[i-1][1]]
                yield f"{name}[{bits-1-index}]",compact,1,name


class SignalLaneView(QGraphicsView):
    gutter = 214
    header = 55
    pitch = 32

    def __init__(self, scene, editor, refresh):
        super().__init__(scene)
        self.editor = editor
        self.refresh = refresh
        self.expanded = set()
        self.cursor = None
        self.cursor_line = None
        self.cursor_changed = lambda _: None
        self.visible_names = []
        self.range = (0,1)
        self.chart_width = 700
        self.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMouseTracking(True)
        self.redraw_timer = QTimer(self,singleShot=True,interval=0)
        self.redraw_timer.timeout.connect(refresh)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.redraw_timer.start()

    def mousePressEvent(self,event):
        point = self.mapToScene(event.position().toPoint())
        if event.button()==Qt.MouseButton.LeftButton:
            if point.x()<self.gutter and point.y()>=self.header:
                index = int((point.y()-self.header)//self.pitch)
                if 0<=index<len(self.visible_names):
                    name = self.visible_names[index]
                    if name:
                        self.expanded.symmetric_difference_update({name})
                        self.refresh()
                        return
            elif self.gutter<=point.x()<=self.gutter+self.chart_width:
                start,stop = self.range
                self.cursor = start+(point.x()-self.gutter)/self.chart_width*(stop-start)
                self.update_cursor()
                return
        elif event.button()==Qt.MouseButton.RightButton and self.cursor is not None:
            self.cursor = None
            self.update_cursor()
            return
        super().mousePressEvent(event)

    def update_cursor(self):
        start, stop = self.range
        cursor = self.cursor if self.cursor is not None and start <= self.cursor <= stop else None
        if self.cursor_line is not None:
            self.cursor_line.setVisible(cursor is not None)
            if cursor is not None:
                self.cursor_line.setX(self.gutter + (cursor-start)*self.chart_width/(stop-start))
            selection = stop if cursor is None else cursor
            for events, item in self.value_items:
                sample = bisect_right(events, selection, key=lambda event: event[0])-1
                state = format_bits(events[sample][1], self.radix).upper() if sample >= 0 else "—"
                item.setText(self.metrics.elidedText(state, Qt.TextElideMode.ElideRight, 52))
                item.setToolTip(state)
        self.cursor_changed(cursor)
        return cursor

    def draw(self, traces, query, duration, *, radix, zoom, position):
        scene = self.scene()
        scene.clear()
        self.value_items = []
        self.radix = radix
        palette = desktop_colors(bool(QApplication.instance().property("circuitbenchDark")))
        ink,muted = QColor(palette["ink"]),QColor(palette["mute"])
        grid = QColor(palette["line"])
        grid.setAlpha(115)
        grid_pen = QPen(grid,1)
        scene.setBackgroundBrush(QColor(palette["sheet"]))
        settings = getattr(self.editor, "theme_settings", None)
        tick_spacing = pref("wave_ticks", 35, settings)
        label_states = pref("logic_level_labels", False, settings)
        full = max(1,duration)
        span = full/zoom
        start = (full-span)*position/1000
        stop = start+span
        self.range = start,stop
        self.chart_width = max(180,self.viewport().width()-self.gutter-18)
        left,right = self.gutter,self.gutter+self.chart_width
        height = self.pitch
        header = self.header
        lanes = list(rows(traces,self.expanded,query))
        self.visible_names = [name if width>1 and parent is None else None
                              for name,_,width,parent in lanes]
        bottom = header+max(1,len(lanes))*height
        scene.setSceneRect(0,0,right+8,bottom+12)
        font = QFont(QApplication.font())
        font.setPointSize(9)
        self.metrics = QFontMetrics(font)

        def label(text,x,y,color=ink,tip=None):
            item = scene.addSimpleText(text,font)
            item.setBrush(color)
            item.setPos(x,y)
            if tip:
                item.setToolTip(tip)
            return item

        def xpos(t):
            return left+(t-start)*self.chart_width/span

        for index in range(max(1,len(lanes))):
            y = header+index*height
            if index%2==0:
                scene.addRect(0,y,right,height,QPen(Qt.PenStyle.NoPen),QColor(palette["well"]))
            scene.addLine(0,y,right,y,grid_pen)
        scene.addRect(0,0,right,header,QPen(Qt.PenStyle.NoPen),QColor(palette["panel"]))
        label("Time",12,5)
        label("Events",12,27,muted,"Zero-based indices of distinct times with recorded transitions.")
        label("Value",157,27,muted)
        scene.addLine(left,0,left,bottom,grid_pen)
        count = max(2,int(self.chart_width//100))
        for i in range(count+1):
            t = start+span*i/count
            x = xpos(t)
            scene.addLine(x,22,x,bottom,grid_pen)
            item = label(time_text(t),x+4,4,muted)
            if i==count:
                item.setX(x-item.boundingRect().width()-3)

        event_times = sorted({at for _,events,_,parent in lanes if parent is None for at,_ in events})
        lo,hi = bisect_left(event_times,start),bisect_right(event_times,stop)
        last = left-tick_spacing-5
        for index in range(lo,hi):
            x = xpos(event_times[index])
            if x-last>=tick_spacing and x<right-12:
                label(str(index),x+4,28,muted)
                scene.addLine(x,43,x,header,grid_pen)
                last = x

        for row,(name,events,bits,parent) in enumerate(lanes):
            y = header+row*height
            prefix = "▾ " if bits>1 and name in self.expanded else "▸ " if bits>1 else ""
            offset = 25 if parent else 12
            text = QFontMetrics(font).elidedText(prefix+name,Qt.TextElideMode.ElideRight,138-offset)
            label(text,offset,y+7,ink,name)
            if parent:
                scene.addLine(17,y+1,17,y+16,grid_pen)
                scene.addLine(17,y+16,23,y+16,grid_pen)
            if not events:
                label("—",157,y+7,muted)
                continue
            self.value_items.append((events, label("—",157,y+7,muted)))
            color = QColor(palette[Waveform.trace_palette[row%len(Waveform.trace_palette)]])
            i = max(0,bisect_right(events,start,key=lambda event:event[0])-1)
            end = bisect_right(events,stop,key=lambda event:event[0])
            for index in range(i,end):
                at,value = events[index]
                until = events[index+1][0] if index+1<len(events) else stop
                x,z = xpos(max(start,at)),xpos(min(stop,until))
                if z<=x:
                    continue
                pen = QPen(color,1.6)
                if value=="x":
                    pen.setColor(QColor(palette["traceberry"]))
                    pen.setStyle(Qt.PenStyle.DashLine)
                elif value=="z":
                    pen.setColor(muted)
                    pen.setStyle(Qt.PenStyle.DotLine)
                tip = f"{name} = {value} from {at} ps"
                if bits>1:
                    cap = min(4,(z-x)/4)
                    points = [QPointF(x,y+16),QPointF(x+cap,y+7),QPointF(z-cap,y+7),
                              QPointF(z,y+16),QPointF(z-cap,y+25),QPointF(x+cap,y+25)]
                    shade = QColor(color)
                    shade.setAlpha(23)
                    scene.addPolygon(QPolygonF(points),pen,shade).setToolTip(tip)
                    text = format_bits(value,radix).upper()
                    if QFontMetrics(font).horizontalAdvance(text)+12<z-x:
                        item = label(text,x+7,y+7,color,tip)
                        item.setZValue(1)
                else:
                    def level(bit):
                        return y+(7 if bit=="1" else 24 if bit=="0" else 16)
                    h = level(value)
                    scene.addLine(x,h,z,h,pen).setToolTip(tip)
                    if index and at>=start:
                        before = level(events[index-1][1])
                        if before!=h:
                            edge = scene.addLine(x,before,x,h,pen)
                            edge.setToolTip(f"{name} → {value} at {at} ps")
                    if (label_states or value in "xz") and z-x>20:
                        label(value.upper(),x+4,y+1,muted,tip)
        if not lanes:
            label("No matching signals",left+16,header+8,muted)
        self.cursor_line = scene.addLine(0,0,0,bottom,QPen(QColor(palette["highlight"]),1.5))
        self.cursor_line.setZValue(2)
        return self.update_cursor()
