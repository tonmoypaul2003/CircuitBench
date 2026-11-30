"""Editable SVG interchange for the vector shapes emitted by Studio."""
import math
import re
from collections import defaultdict
from xml.etree.ElementTree import ParseError, fromstring
from zipfile import BadZipFile, ZipFile

from PyQt6.QtCore import QPointF
from PyQt6.QtGui import QPainterPath

from .geometry import validate

ART_KINDS = {"ink", "outline", "note"}
NS = "{http://www.w3.org/2000/svg}"
MAX_BYTES = 32 * 1024 * 1024
NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
TOKEN = re.compile(rf"([MLZ])|({NUMBER}),({NUMBER})")


def split_outline(record):
    """Keep a contour and its immediate holes together as one vector."""
    rings = record["rings"]
    if len(rings) < 2:
        return [record]
    paths = []
    for points in rings:
        path = QPainterPath(QPointF(*points[0]))
        for point in points[1:]:
            path.lineTo(QPointF(*point))
        path.closeSubpath()
        rect = path.boundingRect()
        paths.append((rect.width() * rect.height(), rect, path))

    order = sorted(range(len(rings)), key=lambda i: paths[i][0], reverse=True)
    extent = paths[0][1]
    for _, rect, _ in paths[1:]:
        extent = extent.united(rect)
    divisions = min(256, max(1, math.isqrt(len(rings))))
    cell_width = max(1, extent.width() / divisions)
    cell_height = max(1, extent.height() / divisions)

    def cell(x, y):
        return (int((x - extent.left()) / cell_width),
                int((y - extent.top()) / cell_height))

    bins = defaultdict(list)
    wide = []
    depths = {}
    pieces = {}
    for index in order:
        area, rect, _ = paths[index]
        point = QPointF(*rings[index][0])
        local = bins.get(cell(point.x(), point.y()), ())
        parent = min((i for i in (*local, *wide) if paths[i][0] > area
                      and paths[i][1].contains(rect) and paths[i][2].contains(point)),
                     key=lambda i: (paths[i][0], -i), default=None)
        x0, y0 = cell(rect.left(), rect.top())
        x1, y1 = cell(rect.right(), rect.bottom())
        if (x1 - x0 + 1) * (y1 - y0 + 1) > 64:
            wide.append(index)
        else:
            for x in range(x0, x1 + 1):
                for y in range(y0, y1 + 1):
                    bins[x, y].append(index)
        depths[index] = 0 if parent is None else depths[parent] + 1
        if depths[index] % 2 == 0:
            pieces[index] = [rings[index]]
        else:
            pieces[parent].append(rings[index])
    return [{**record, "rings": pieces[i]} for i in sorted(pieces)]


def individual(records):
    return [piece for record in records if record["kind"] in ART_KINDS
            for piece in (split_outline(record) if record["kind"] == "outline" else [record])]


def bounds(records):
    points = [point for record in records for ring in record["rings"] for point in ring]
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs), max(ys)


def parse_path(data):
    rings = []
    command = None
    closed = False
    pos = 0
    for match in TOKEN.finditer(data):
        if data[pos:match.start()].strip() or (command == "Z" and not match[1]):
            raise ValueError("Only Studio's straight-line SVG paths can be edited.")
        pos = match.end()
        if match[1]:
            command = match[1]
            if command == "M":
                rings.append([])
            elif not rings or not rings[-1]:
                raise ValueError("Invalid SVG path.")
            closed = closed or command == "Z"
        elif command in ("M", "L"):
            rings[-1].append([float(match[2]), float(match[3])])
            command = "L"
        else:
            raise ValueError("Invalid SVG path.")
    if not rings or data[pos:].strip():
        raise ValueError("Invalid SVG path.")
    return rings, closed


def read_svg(data, *, as_page=False):
    if len(data) > MAX_BYTES or b"<!doctype" in data.lower() or b"<!entity" in data.lower():
        raise ValueError("The SVG is too large or contains an unsupported declaration.")
    try:
        root = fromstring(data.decode("utf-8-sig"))
        if root.tag != NS + "svg":
            raise ValueError("Choose an SVG exported by CircuitBench Studio.")
        records = []
        for element in root:
            attrs = element.attrib
            if "transform" in attrs or len(element):
                raise ValueError("Choose an unmodified SVG exported by CircuitBench Studio.")
            if element.tag == NS + "path":
                rings, closed = parse_path(attrs.get("d", ""))
                if attrs.get("fill") == "none" and not closed:
                    records.append({"kind": "ink", "rings": rings,
                                    "width": float(attrs["stroke-width"])})
                elif attrs.get("fill-rule") == "evenodd" and closed:
                    records.append({"kind": "outline", "rings": rings})
                else:
                    raise ValueError("Unsupported SVG path style.")
            elif element.tag == NS + "text":
                records.append({"kind": "note", "label": element.text or "",
                                "rings": [[[float(attrs["x"]), float(attrs["y"]) - 16]]]})
            else:
                raise ValueError("This SVG contains elements Studio cannot edit.")
        validate(records)
    except (KeyError, ParseError, UnicodeError) as error:
        raise ValueError("Could not read the Studio SVG artwork.") from error
    if not records:
        raise ValueError("The SVG contains no vector objects.")
    if not as_page:
        return records
    try:
        left, top, width, height = map(float, root.attrib["viewBox"].split())
        if not all(map(math.isfinite, (left, top, width, height))) or min(width, height) <= 0:
            raise ValueError
    except (KeyError, ValueError) as error:
        raise ValueError("The SVG has an invalid page size.") from error
    scale = min(1, 2200 / max(width, height))
    size = (max(1, math.ceil(width * scale)), max(1, math.ceil(height * scale)))
    if (left, top, scale) != (0, 0, 1):
        for record in records:
            record["rings"] = [[[(x - left) * scale, (y - top) * scale] for x, y in ring]
                               for ring in record["rings"]]
            if record["kind"] == "ink":
                record["width"] *= scale
        validate(records)
    return size, records


def read_vectors(path):
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("The artwork file is too large.")
    if path.suffix.lower() != ".zip":
        return read_svg(path.read_bytes())
    try:
        with ZipFile(path) as archive:
            entries = [entry for entry in archive.infolist() if not entry.is_dir()]
            if (not entries or len(entries) > 10_000
                    or sum(entry.file_size for entry in entries) > MAX_BYTES
                    or any(not entry.filename.lower().endswith(".svg") for entry in entries)):
                raise ValueError("Choose an individual vector ZIP exported by Studio.")
            return [record for entry in entries for record in read_svg(archive.read(entry))]
    except (BadZipFile, RuntimeError, NotImplementedError) as error:
        raise ValueError("Could not read the Studio vector ZIP.") from error


def fit_records(records, size):
    x1, y1, x2, y2 = bounds(records)
    width, height = size
    if 0 <= x1 <= x2 <= width and 0 <= y1 <= y2 <= height:
        return records
    scale = min(1, width / max(1, x2 - x1), height / max(1, y2 - y1))
    for record in records:
        record["rings"] = [[[(x - x1) * scale, (y - y1) * scale] for x, y in ring]
                           for ring in record["rings"]]
        if record["kind"] == "ink":
            record["width"] *= scale
    return records
