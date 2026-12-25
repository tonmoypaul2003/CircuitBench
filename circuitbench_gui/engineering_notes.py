"""Non-electrical callouts stored with ordinary schematic annotations."""
import re

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPen, QPolygonF
from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QSpinBox

KINDS = {"current": "Current arrow", "voltage": "Voltage polarity",
         "resistance": "Looking-in resistance", "stage": "Shaded stage", "math": "Math label"}
DEFAULTS = {"current": "I_C", "voltage": "V_o", "resistance": "r_o", "stage": "Gain stage", "math": "V_CC"}
SUBSCRIPTS = str.maketrans("0123456789aehi jklmnoprstuvx", "₀₁₂₃₄₅₆₇₈₉ₐₑₕᵢ ⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ")


def caption(text):
    def subscript(match):
        suffix = match[1].lower().translate(SUBSCRIPTS)
        return suffix if all(ord(ch) > 127 for ch in suffix) else "_" + match[1]
    return re.sub(r"_([a-zA-Z0-9]+)", subscript, text)


def configure(editor, kind, index=None):
    note = editor.project.annotations[index] if index is not None else None
    style = note[3].copy() if note else {}
    dialog = QDialog(editor)
    dialog.setWindowTitle(KINDS[kind])
    form = QFormLayout(dialog)
    label = QLineEdit(note[2] if note else DEFAULTS[kind])
    label.setMaxLength(120)
    form.addRow("Label (e.g. V_CC)", label)
    values = []
    if kind != "math":
        for title, initial in zip(("Horizontal span", "Vertical span"),
                                  style.get("span", [8, 5] if kind == "stage" else [3, 0])):
            spin = QSpinBox()
            spin.setRange(-100, 100)
            spin.setValue(initial)
            spin.setSuffix(" grid units")
            form.addRow(title, spin)
            values.append(spin)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    if not dialog.exec() or not label.text().strip():
        return
    span = [spin.value() for spin in values] or [0, 0]
    if (kind != "math" and span == [0, 0]) or (kind == "stage" and 0 in span):
        editor.error("Give the annotation a nonzero span.")
        return
    style.update(engineering=kind, span=span)
    if note is not None:
        editor.checkpoint()
        note[2:] = [label.text().strip(), style]
        editor.refresh()
    else:
        editor.pending_note = (label.text().strip(), style)
        editor.set_mode("Engineering")
        editor.canvas.setFocus()


def place(editor, point):
    editor.checkpoint()
    editor.project.annotations.append([*point, *editor.pending_note])
    editor.select(None)
    editor.canvas.annotation_index = len(editor.project.annotations) - 1
    editor.set_mode("Select")
    editor.update_inspector_heading()
    editor.refresh()


def paint(painter, note, cell, color, selected):
    x, y, text, style = note
    kind = style["engineering"]
    dx, dy = style["span"]
    painter.save()
    painter.translate(x, y)
    painter.scale(1 / cell, 1 / cell)
    target = QPointF(dx * cell, dy * cell)
    start = QPointF()
    pen = QColor(style.get("color", color))
    painter.setPen(QPen(pen, 1.6))
    font = painter.font()
    font.setPixelSize(style.get("size", 13))
    font.setItalic(kind != "stage" or style.get("italic", False))
    font.setBold(style.get("bold", False))
    painter.setFont(font)
    label = caption(text)
    if kind == "stage":
        box = QRectF(start, target).normalized()
        shade = QColor(pen)
        shade.setAlpha(28)
        painter.fillRect(box, shade)
        painter.drawRect(box)
        anchor = box.topLeft() + QPointF(5, -4)
    elif kind == "math":
        anchor = start
    else:
        direction = target / (target.x() ** 2 + target.y() ** 2) ** .5
        normal = QPointF(-direction.y(), direction.x())
        if kind == "voltage":
            painter.drawText(start + QPointF(-4, 4), "+")
            painter.drawText(target + QPointF(-4, 4), "−")
        else:
            painter.drawLine(start, target)
            if kind == "resistance":
                painter.drawLine(start - normal * 5, start + normal * 5)
            base = target - direction * 9
            painter.setBrush(pen)
            painter.drawPolygon(QPolygonF([target, base + normal * 4, base - normal * 4]))
        anchor = target * .5 + QPointF(5, -6)
    if kind != "stage" and "_" in label:
        main, sub = label.split("_",1)
        painter.drawText(anchor, main)
        width = painter.fontMetrics().horizontalAdvance(main)
        font.setPixelSize(max(6, int(font.pixelSize()*.75)))
        painter.setFont(font)
        painter.drawText(anchor+QPointF(width,3),sub)
    else:
        painter.drawText(anchor, label)
    if selected:
        painter.drawLine(anchor + QPointF(0, 3),
                         anchor + QPointF(painter.fontMetrics().horizontalAdvance(label), 3))
    painter.restore()
