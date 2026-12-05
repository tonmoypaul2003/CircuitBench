"""Draw a source's configured waveform independently of simulation results."""
import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import QWidget

from circuitbench.model import number


def preview_points(mode, text, dc):
    if mode == "None":
        value = number(dc or "0")
        return [(0, value), (1, value)]
    values = [number(token) for token in text.replace(",", " ").split()]
    if mode == "PWL":
        points = list(zip(values[::2], values[1::2]))
        if len(values) < 4 or len(values) % 2 or any(a[0] > b[0] for a, b in zip(points, points[1:])):
            raise ValueError("Enter ordered time/value pairs.")
        return points
    if mode == "PULSE":
        low, high, delay, rise, fall, width, period = values
        if period <= 0 or min(delay, rise, fall, width) < 0 or rise + fall + width > period:
            raise ValueError("Check the pulse timing and period.")
        points = [(0, low)]
        for cycle in range(2):
            start = delay + cycle * period
            points.extend([(start, low), (start + rise, high), (start + rise + width, high),
                           (start + rise + width + fall, low)])
        return points + [(delay + 2 * period, low)]
    if mode == "SIN":
        offset, amplitude, freq, delay, damping, degrees = values
        if freq <= 0 or min(delay, damping) < 0:
            raise ValueError("Enter a positive frequency and nonnegative delay and damping.")
        phase = math.radians(degrees)
        period = 1 / freq
        points = [(0, offset + amplitude * math.sin(phase))]
        for i in range(129):
            elapsed = period * (i / 64)
            points.append((delay + elapsed, offset + amplitude * math.exp(-damping * elapsed)
                           * math.sin(math.tau * (i / 64) + phase)))
        return points
    initial, pulsed, rise_delay, rise_tau, fall_delay, fall_tau = values
    if min(rise_tau, fall_tau) <= 0 or not 0 <= rise_delay <= fall_delay:
        raise ValueError("Check the exponential timing.")
    duration = fall_delay + 5 * max(rise_tau, fall_tau)
    def step(time, delay, tau):
        return -math.expm1(-max(0, time - delay) / tau)
    times = {0, rise_delay, fall_delay}
    times.update(duration * (i / 128) for i in range(129))
    return [(t, initial + (pulsed - initial) * (step(t, rise_delay, rise_tau) - step(t, fall_delay, fall_tau)))
            for t in sorted(times)]


class SourcePreview(QWidget):
    def __init__(self, unit):
        super().__init__()
        self.unit = unit
        self.mode = "None"
        self.points = []
        self.setMinimumHeight(105)
        self.setAccessibleName("Source preview")

    def update_source(self, mode, fields, dc):
        self.mode = mode
        try:
            self.points = preview_points(mode, " ".join(fields), dc)
            if not all(math.isfinite(value) for point in self.points for value in point):
                self.points = []
        except (ValueError, ArithmeticError):
            self.points = []
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        palette = self.palette()
        area = QRectF(self.rect()).adjusted(5, 5, -5, -20)
        painter.fillRect(area, palette.base())
        painter.setPen(palette.mid().color())
        painter.drawRect(area)
        if not self.points:
            painter.setPen(palette.text().color())
            painter.drawText(area.adjusted(8, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, "Preview unavailable")
            return
        x, y = zip(*self.points)
        left, right = min(x), max(x)
        low, high = min(y), max(y)
        if not math.isfinite(right - left) or not math.isfinite(high - low):
            return
        graph = area.adjusted(5, 7, -5, -7)
        vertices = [
            QPointF(graph.left() + ((t - left) / (right - left) if right > left else .5) * graph.width(),
                    graph.bottom() - ((v - low) / (high - low) if high > low else .5) * graph.height())
            for t, v in self.points
        ]
        painter.setPen(QPen(palette.highlight().color(), 2))
        painter.drawPolyline(QPolygonF(vertices))
        painter.setPen(palette.text().color())
        time = f"  ·  {right:.3g} s" if self.mode != "None" else ""
        level = f"{low:.3g} {self.unit}" if low == high else f"{low:.3g} to {high:.3g} {self.unit}"
        painter.drawText(QPointF(5, self.height() - 4), level + time)
