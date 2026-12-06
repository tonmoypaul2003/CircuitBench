"""Colors, Qt styles and toolbar glyphs for the desktop workbench."""
from functools import lru_cache
from pathlib import Path
import re
import sys

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QAction, QColor, QIcon, QPainter, QPalette, QPen, QPixmap, QPolygonF


glyphs = {
    "New":[[(5,2),(13,2),(19,8),(19,21),(5,21),(5,2)],[(13,2),(13,8),(19,8)]],
    "Open":[[(3,7),(9,7),(11,9),(21,9),(18,19),(3,19),(3,7)]],
    "Save":[[(4,3),(18,3),(20,5),(20,21),(4,21),(4,3)],[(8,3),(8,9),(15,9),(15,3)],[(8,21),(8,14),(16,14),(16,21)]],
    "Run":[[(8,4),(20,12),(8,20),(8,4)]],
    "Analysis setup":[[(3,6),(21,6)],[(3,12),(21,12)],[(3,18),(21,18)],[(8,3),(8,9)],[(15,9),(15,15)],[(10,15),(10,21)]],
    "Select":[[(5,3),(19,13),(12,14),(9,21),(5,3)]],
    "Wire":[[(3,18),(3,11),(12,11),(12,5),(21,5)]],
    "Junction":[[(3,12),(21,12)],[(12,3),(12,21)]],
    "Part":[[(2,12),(5,12),(7,8),(10,16),(13,8),(16,16),(18,12),(22,12)]],
    "Ground":[[(12,3),(12,11)],[(4,11),(20,11)],[(7,15),(17,15)],[(10,19),(14,19)]],
    "Label":[[(3,5),(17,5),(21,12),(17,19),(3,19),(3,5)],[(6,12),(14,12)]],
    "Cancel run":[[(6,6),(18,6),(18,18),(6,18),(6,6)]],
    "Fit schematic":[[(3,9),(3,3),(9,3)],[(15,3),(21,3),(21,9)],
                     [(21,15),(21,21),(15,21)],[(9,21),(3,21),(3,15)]],
    "Rotate":[[(20,10),(18,5),(13,3),(8,4),(4,8),(3,13),(5,18),(10,21),(15,20),(19,17)],
              [(15,9),(20,10),(21,5)]],
    "Netlist":[[(5,3),(19,3),(19,21),(5,21),(5,3)],[(8,8),(16,8)],[(8,12),(16,12)],[(8,16),(13,16)]],
    "Show schematic readings":[[(2,12),(6,7),(12,5),(18,7),(22,12),(18,17),(12,19),(6,17),(2,12)],
                               [(9,12),(12,9),(15,12),(12,15),(9,12)]],
    "Undo":[[(10,5),(4,10),(10,15)],[(4,10),(15,10),(19,13),(19,17),(16,20)]],
    "Redo":[[(14,5),(20,10),(14,15)],[(20,10),(9,10),(5,13),(5,17),(8,20)]],
    "Delete selection":[[(5,6),(19,6)],[(8,6),(8,3),(16,3),(16,6)],[(6,6),(7,21),(17,21),(18,6)],
                         [(10,10),(10,17)],[(14,10),(14,17)]],
    "Text annotation…":[[(4,5),(20,5)],[(12,5),(12,20)],[(8,20),(16,20)]],
    "Voltage":[[(4,6),(12,18),(20,6)]],
    "Differential voltage":[[(3,7),(9,7)],[(6,4),(6,10)],[(15,7),(21,7)],[(5,15),(19,15)]],
    "Current into pin":[[(4,12),(20,12)],[(14,6),(20,12),(14,18)]],
    "Power into component":[[(13,2),(5,13),(11,13),(10,22),(19,10),(13,10),(13,2)]],
    "Simulation options…":[[(4,6),(20,6)],[(4,12),(20,12)],[(4,18),(20,18)],[(8,4),(8,8)],[(15,10),(15,14)],[(10,16),(10,20)]],
    "Automatic waveform measurements…":[[(3,18),(6,11),(9,15),(13,6),(17,12),(21,7)],[(3,21),(21,21)]],
    "Compare saved runs":[[(4,18),(8,9),(13,12),(20,4)],[(4,21),(10,16),(15,18),(20,12)]],
    "Export simulation report":[[(5,3),(17,3),(17,10)],[(5,3),(5,21),(13,21)],[(12,15),(21,15)],[(18,12),(21,15),(18,18)]],
    "Canvas dots":[[(5,5),(5,6)],[(12,5),(12,6)],[(19,5),(19,6)],[(5,12),(5,13)],[(12,12),(12,13)],[(19,12),(19,13)],[(5,19),(5,20)],[(12,19),(12,20)],[(19,19),(19,20)]],
    "Live DC":[[(2,12),(8,12),(11,4),(15,20),(18,12),(22,12)]],
    "Show current flow":[[(3,8),(10,8),(7,5)],[(10,8),(7,11)],[(13,16),(21,16),(18,13)],[(21,16),(18,19)]],
    "Light":[[(12,2),(12,5)],[(12,19),(12,22)],[(2,12),(5,12)],[(19,12),(22,12)],[(12,7),(17,12),(12,17),(7,12),(12,7)]],
    "Dark":[[(16,3),(9,5),(5,11),(6,18),(12,21),(19,19),(14,16),(12,10),(16,3)]],
    "Accent color…":[[(5,5),(20,5),(20,19),(5,19),(5,5)],[(8,15),(12,10),(17,15)]],
    "Sidebar collapse":[[(3,4),(21,4),(21,20),(3,20),(3,4)],[(9,4),(9,20)],[(16,9),(13,12),(16,15)]],
    "Sidebar expand":[[(3,4),(21,4),(21,20),(3,20),(3,4)],[(9,4),(9,20)],[(13,9),(16,12),(13,15)]],
    "Workspace Draw":[[(3,20),(7,20),(20,7),(17,4),(4,17),(3,20)],[(14,7),(17,10)]],
    "Workspace Components":[[(3,6),(11,6),(11,12),(3,12),(3,6)],[(13,6),(21,6),(21,12),(13,12),(13,6)],
                            [(3,14),(11,14),(11,20),(3,20),(3,14)],[(13,14),(21,14),(21,20),(13,20),(13,14)]],
    "Workspace History":[[(5,7),(8,4),(15,4),(20,9),(20,16),(15,20),(8,20),(4,16)],
                         [(4,4),(4,9),(9,9)],[(12,7),(12,13),(16,13)]],
    "Plots":[[(3,3),(3,21),(22,21)],[(5,15),(9,8),(13,12),(17,6),(22,11)]],
}
def action_icon(name,color):
    pix = QPixmap(48,48)
    pix.setDevicePixelRatio(2)
    pix.fill(Qt.GlobalColor.transparent)
    pen = QPen(QColor(color),1.7,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(pen)
    if name in ("Run", "Cancel run"):
        painter.setBrush(QColor(color))
    for line in glyphs[name]:
        polygon = QPolygonF([QPointF(*p) for p in line])
        if name in ("Run", "Cancel run"):
            painter.drawPolygon(polygon)
        else:
            painter.drawPolyline(polygon)
    if name == "Junction":
        painter.setBrush(QColor(color))
        painter.drawEllipse(QPointF(12,12),2.4,2.4)
    painter.end()
    return QIcon(pix)


THEME_FILE = Path(__file__).with_name("CircuitBench.qss")
_theme_text = ""
_themes = {}
_accent = ""


def read_theme(path):
    source = path.read_text(encoding="utf-8-sig")
    colors = {}
    for mode in ("light", "dark"):
        match = re.search(r"/\* "+mode+r" (.*?) \*/",source)
        if not match:
            raise ValueError(f"Missing {mode} palette")
        colors[mode] = dict(re.findall(r"([a-z]+)=(#[0-9a-fA-F]{6})\b",match[1]))
        required = set(re.findall(r"@([a-z]+)@",source)) | {"panel","well","ink","mute","line","active","net","copper","sheet","grid",
                    "boundary","selection","marker","highlight","current","traceviolet","traceberry","traceolive"}
        if required-colors[mode].keys():
            raise ValueError(f"Incomplete {mode} palette")
    return source,colors


def reload_theme():
    global _theme_text,_themes
    override = Path(sys.executable).with_name(THEME_FILE.name) if getattr(sys,"frozen",False) else THEME_FILE.parent.parent / THEME_FILE.name
    try:
        _theme_text,_themes = read_theme(override)
    except (OSError,ValueError):
        if override==THEME_FILE:
            raise
        _theme_text,_themes = read_theme(THEME_FILE)


def mix(first,second,amount):
    return QColor.fromRgbF(*(a+(b-a)*amount for a,b in zip(first.getRgbF()[:3],second.getRgbF()[:3])))


def accent_palette(colors,accent,dark):
    base = QColor(accent)
    if not base.isValid():
        return colors
    white,black = QColor("#ffffff"),QColor("#000000")
    result = colors.copy()
    weights = {
        "panel": .12, "sheet": .07, "well": .05, "line": .28, "grid": .24,
        "disabled": .14, "hover": .20, "active": .32, "mute": .17,
        "ink": .09, "boundary": .34,
    }
    for key,weight in weights.items():
        if key in result:
            result[key] = mix(QColor(colors[key]),base,weight).name()
    result["focus"] = mix(base,white if dark else black,.38).name()
    result["run"] = mix(base,black,.48).name()
    result["runhover"] = mix(base,black,.57).name()
    result["net"] = result["focus"]
    hue,saturation,_,_ = base.getHslF()
    hue = 0. if hue<0 else hue
    for key,shift in {"selection":.43,"copper":.43,"marker":.18,"current":.34,
                      "traceviolet":.20,"traceberry":.76,"traceolive":.58}.items():
        result[key] = QColor.fromHslF((hue+shift)%1,max(.42,saturation*.7),.71 if dark else .34).name()
    result["highlight"] = result["focus"]
    return result


@lru_cache(maxsize=2)
def desktop_colors(dark):
    if not _themes:
        reload_theme()
    return accent_palette(_themes["dark" if dark else "light"],_accent,dark)


def apply_desktop_theme(window, dark, accent=""):
    global _accent
    reload_theme()
    _accent = accent
    desktop_colors.cache_clear()
    colors = desktop_colors(dark)
    palette = QPalette(window.palette())
    for role, key in (
        ("Window", "panel"), ("WindowText", "ink"), ("Base", "well"),
        ("AlternateBase", "panel"), ("Text", "ink"), ("Button", "panel"),
        ("ButtonText", "ink"), ("Highlight", "active"), ("HighlightedText", "ink"),
        ("ToolTipBase", "well"), ("ToolTipText", "ink"), ("Mid", "line"), ("Link", "focus"),
    ):
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(colors[key]))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(colors["mute"]))
    window.setPalette(palette)
    if hasattr(window, "plot_window"):
        window.plot_window.setPalette(palette)
    qss = _theme_text
    for key, value in colors.items():
        qss = qss.replace(f"@{key}@", value)
    window.setStyleSheet(qss)
    if hasattr(window, "plot_window"):
        window.plot_window.setStyleSheet(qss)
    for action in window.findChildren(QAction):
        name = {"Open…":"Open", "Analysis setup…":"Analysis setup", "Part…":"Part",
                "Show plot":"Plots", "Reset zoom":"Fit schematic", "Inspector":"Analysis setup",
                "Simulation output":"Netlist", "Component library":"Part",
                "Inserted components":"Part", "Session History":"Open", "Session History…":"Open"}.get(action.text(), action.text())
        if name in glyphs:
            action.setIcon(action_icon(name, "#FFFFFF" if name == "Run" else colors["ink"]))
            action.setIconVisibleInMenu(True)
