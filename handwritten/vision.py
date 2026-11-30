"""Raster tracing and optional CPU inference for CircuitBench Studio."""
import ast
import hashlib

from PyQt6.QtGui import QImage

from .model_paths import MODELS

MODEL = MODELS / "best.onnx"


def pixels(image):
    import numpy as np

    rgb = image.convertToFormat(QImage.Format.Format_RGB888)
    pointer = rgb.constBits()
    pointer.setsize(rgb.sizeInBytes())
    rows = np.frombuffer(pointer, np.uint8).reshape(rgb.height(), rgb.bytesPerLine())
    return rows[:, :rgb.width() * 3].reshape(rgb.height(), rgb.width(), 3).copy()


def trace(image, threshold, detail, invert):
    from PyQt6.QtGui import QPainterPath

    gray = image.convertToFormat(QImage.Format.Format_Grayscale8)
    pointer = gray.constBits()
    pointer.setsize(gray.sizeInBytes())
    data = bytes(pointer)
    path = QPainterPath()
    active = {}
    for y in range(gray.height()):
        offset = y * gray.bytesPerLine()
        row = data[offset:offset + gray.width()]
        runs = set()
        start = None
        for x, pixel in enumerate(row):
            if (pixel <= threshold) != invert:
                if start is None:
                    start = x
            elif start is not None:
                runs.add((start, x))
                start = None
        if start is not None:
            runs.add((start, gray.width()))
        for run in active.keys() - runs:
            top = active.pop(run)
            path.addRect(run[0], top, run[1] - run[0], y - top)
        for run in runs - active.keys():
            active[run] = y
    for (left, right), top in active.items():
        path.addRect(left, top, right - left, gray.height() - top)

    polygons = path.simplified().toSubpathPolygons()
    rings = [[[p.x(), p.y()] for p in polygon][:-1]
             for polygon in polygons if polygon.boundingRect().width()
             * polygon.boundingRect().height() >= detail]
    return [{"kind": "outline", "rings": rings}] if rings else []


def decode(output, confidence):
    import cv2
    import numpy as np

    if output.ndim != 3 or output.shape[0] != 1:
        raise ValueError(f"Unsupported detection output shape {output.shape}.")
    rows = output[0]
    if rows.shape[1] == 6:
        return rows[np.all(np.isfinite(rows), axis=1) & (rows[:, 4] >= confidence)]
    if rows.shape[0] < 5 or rows.shape[1] <= rows.shape[0]:
        raise ValueError(f"Unsupported detection output shape {output.shape}.")
    scores = rows[4:].max(axis=0)
    classes = rows[4:].argmax(axis=0)
    keep = np.isfinite(scores) & (scores >= confidence) & np.all(np.isfinite(rows[:4]), axis=0)
    centers = rows[:4, keep].T
    scores, classes = scores[keep], classes[keep]
    boxes = np.column_stack((centers[:, :2] - centers[:, 2:] / 2, centers[:, 2:]))
    valid = np.all(boxes[:, 2:] > 0, axis=1)
    boxes, scores, classes = boxes[valid], scores[valid], classes[valid]
    detections = []
    for class_id in np.unique(classes):
        indices = np.flatnonzero(classes == class_id)
        selected = cv2.dnn.NMSBoxes(boxes[indices].tolist(), scores[indices].tolist(), confidence, 0.45)
        for index in np.asarray(selected, dtype=int).flat:
            i = indices[index]
            x, y, w, h = boxes[i]
            detections.append([x, y, x + w, y + h, scores[i], class_id])
    return sorted(detections, key=lambda row: row[4], reverse=True)[:300]


def load_detector():
    if not MODEL.is_file():
        raise FileNotFoundError(f"Place the exported model at {MODEL}")
    import onnxruntime as ort

    model_bytes = MODEL.read_bytes()
    session = ort.InferenceSession(model_bytes, providers=["CPUExecutionProvider"])
    inputs = session.get_inputs()
    metadata = session.get_modelmeta().custom_metadata_map
    if len(inputs) != 1 or metadata.get("task", "detect") != "detect":
        raise ValueError("Choose a YOLO26 detection ONNX model with one image input.")
    model_input = inputs[0]
    shape = model_input.shape
    if len(shape) != 4 or shape[:2] != [1, 3] or model_input.type != "tensor(float)":
        raise ValueError("Export the model as fixed-size FP32 RGB with batch=1.")
    height, width = shape[2:]
    if any(not isinstance(size, int) or size <= 0 for size in (height, width)):
        raise ValueError("Export with dynamic=False.")
    names = ast.literal_eval(metadata.get("names", "{}"))
    if isinstance(names, (tuple, list)):
        names = dict(enumerate(names))
    if not isinstance(names, dict):
        raise ValueError("Invalid class names in ONNX metadata.")
    return session, model_input.name, shape, names, hashlib.sha256(model_bytes).hexdigest()


def detect_run(image, confidence, detector=None):
    import cv2
    import numpy as np

    session, input_name, shape, names, fingerprint = detector or load_detector()
    height, width = shape[2:]
    source = pixels(image)
    source_h, source_w = source.shape[:2]
    scale = min(width / source_w, height / source_h)
    resized_w, resized_h = max(1, round(source_w * scale)), max(1, round(source_h * scale))
    left, top = (width - resized_w) // 2, (height - resized_h) // 2
    canvas = np.full((height, width, 3), 114, np.uint8)
    canvas[top:top + resized_h, left:left + resized_w] = cv2.resize(source, (resized_w, resized_h))
    tensor = np.ascontiguousarray(canvas.transpose(2, 0, 1)[None], dtype=np.float32) / 255
    outputs = session.run(None, {input_name: tensor})
    if len(outputs) != 1:
        raise ValueError("Expected one detection tensor.")
    annotations = []
    for x1, y1, x2, y2, score, class_id in decode(outputs[0], confidence):
        x1, x2 = np.clip((np.array([x1, x2]) - left) * source_w / resized_w, 0, source_w)
        y1, y2 = np.clip((np.array([y1, y2]) - top) * source_h / resized_h, 0, source_h)
        if x2 > x1 and y2 > y1:
            annotations.append({
                "kind": "component", "rings": [[[float(x1), float(y1)], [float(x2), float(y2)]]],
                "label": str(names.get(int(class_id), f"Class {int(class_id)}")),
                "class_id": int(class_id), "confidence": float(score),
            })
    return {
        "model": MODEL.name,
        "model_sha256": fingerprint,
        "input_shape": shape,
        "output_shape": list(outputs[0].shape),
        "confidence_threshold": confidence,
        "classes": {str(key): str(value) for key, value in names.items()},
        "letterbox": {"resized": [resized_w, resized_h], "offset": [left, top]},
        "predictions": annotations,
    }


def detect(image, confidence):
    return detect_run(image, confidence)["predictions"]
