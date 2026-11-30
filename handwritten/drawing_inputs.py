"""Shared drawing and annotation inputs for reconstruction."""

from PyQt6.QtCore import QBuffer, QIODevice


def png(image):
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise ValueError("The image could not be encoded.")
    return bytes(buffer.data())


def drawing_payload(records, size, transform=(1, 0, 0), **metadata):
    return {
        "format": "circuitbench-drawing", "version": 1,
        "coordinates": "page pixels, origin top left",
        "size": size, "transform": transform, "records": records, **metadata,
    }


def annotation_payload(records, size):
    annotations = []
    for record in records:
        if record["kind"] != "component" or record.get("review") in ("rejected", "superseded"):
            continue
        first, last = record["rings"][0]
        annotations.append({
            "class_name": record["label"], "bbox_xyxy": [*first, *last],
            "confidence": record.get("score", 0), "review": record.get("review", "accepted"),
            **{key:record[key] for key in ("ocr","text_override") if key in record},
        })
    return {"size": size, "annotations": annotations}
