"""Bridge the handwriting editor to its paired local browser canvas."""
import base64
import copy
import json
import re
from pathlib import Path
from queue import Empty
from secrets import token_urlsafe
from tempfile import TemporaryDirectory

from PyQt6.QtCore import QPointF
from PyQt6.QtGui import QImage
from PyQt6.QtNetwork import QAbstractSocket, QNetworkInterface
from PyQt6.QtWidgets import QApplication, QMessageBox

from .drawing_inputs import png
from .geometry import validate
from .image_conversion import IMAGE_SUFFIXES, read_image
from .lan_canvas import CanvasShare, DESKTOP_SHARE_PORT
from .pairing import PairingDialog
from .vision import MODEL


class CanvasSharing:
    def share_busy(self):
        return (self.worker is not None or self.construction_job is not None
                or self.review_window is not None)

    def toggle_canvas_share(self):
        if self.share is not None:
            self.stop_sharing()
            return
        token=self.settings.value("canvas_share_token","",type=str)
        if not re.fullmatch(r"[A-Za-z0-9_-]{22}",token):
            token=token_urlsafe(16)
            self.settings.setValue("canvas_share_token",token)
            self.settings.sync()
        try:
            self.share=CanvasShare(port=DESKTOP_SHARE_PORT,token=token)
        except OSError as error:
            self.error(f"Could not start canvas sharing on port {DESKTOP_SHARE_PORT}. {error}")
            return
        self.publish_canvas()
        self.share_timer.start()
        self.share_action.setText("Stop sharing")
        self.pair_action.setEnabled(True)
        self.show_pairing()

    def show_pairing(self):
        if self.share is None:
            return
        addresses=sorted({entry.toString() for entry in QNetworkInterface.allAddresses()
                          if entry.protocol()==QAbstractSocket.NetworkLayerProtocol.IPv4Protocol
                          and not entry.isLoopback() and not entry.toString().startswith("169.254.")})
        preferred=self.settings.value("canvas_share_address","",type=str)
        if preferred in addresses:
            addresses.remove(preferred)
            addresses.insert(0,preferred)
        links=[(ip,f"http://{ip}:{self.share.port}#{self.share.token}") for ip in addresses]
        if links:
            QApplication.clipboard().setText(links[0][1])
        try:
            dialog=PairingDialog(links,self)
            dialog.exec()
            if links:
                self.settings.setValue("canvas_share_address",dialog.address.currentText())
        except ImportError:
            QMessageBox.information(self,"Canvas pairing link",
                "Install CircuitBench’s requirements to show the QR code.\n\n"
                +"\n".join(link for _,link in links))

    def stop_sharing(self):
        if self.share is not None:
            self.share_timer.stop()
            self.share.close()
            self.share=None
            self.share_photo=(None,None)
            self.share_action.setText("Share canvas")
            self.pair_action.setEnabled(False)

    def publish_canvas(self):
        if self.share_photo[0]!=self.page_id:
            photo=None if self.source.isNull() else "data:image/png;base64,"+base64.b64encode(png(self.source)).decode("ascii")
            self.share_photo=(self.page_id,photo)
        self.share.publish(copy.deepcopy({
            "page":self.page_id,"size":self.size_px,
            "records":[{key:record[key] for key in ("id","kind","rings","width","color","highlight","label","review","text_override","ocr")
                        if key in record} for record in self.records
                       if record.get("review") not in ("rejected","superseded")],
            "annotations":self.annotations.isChecked(),
            "photo_key":self.page_id if self.reference.isChecked() and self.share_photo[1] else None,
            "opacity":.32,
            "paper":"Plain",
            "message":self.web_status,
            "busy":self.share_busy(),
        }),self.share_photo[1] if self.reference.isChecked() else None)

    def report_web(self,message):
        self.web_status=message
        if self.share is not None:
            self.publish_canvas()

    def receive_web_edits(self):
        if (self.share is None or self.board.points or self.board.pan_point is not None
                or self.board.scene().mouseGrabberItem() is not None):
            return
        for _ in range(8):
            try:
                operation=self.share.operations.get_nowait()
            except Empty:
                try:
                    operation=self.share.uploads.get_nowait()
                except Empty:
                    break
            if operation.get("page")!=self.page_id:
                self.report_web("The desktop changed pages. Try again on the current page.")
                continue
            self.share_timer.stop()
            try:
                if self.share_busy():
                    raise ValueError("Finish detection or schematic review on the desktop first.")
                self.apply_web_edit(operation)
            except (KeyError,TypeError,ValueError,AttributeError,IndexError,OverflowError,OSError) as error:
                self.report_web(str(error)[:180] or "Invalid canvas edit.")
            finally:
                if self.share is not None:
                    self.share_timer.start()
            if self.share is None:
                return

    def open_web_files(self,files):
        if not isinstance(files,list) or not 1<=len(files)<=2:
            raise ValueError("Choose a drawing, image or handwriting project.")
        if not self.can_replace():
            raise ValueError("Opening the page was cancelled on the desktop.")
        uploaded={}
        for file in files:
            name=file["name"]
            if not isinstance(name,str) or len(name)>250:
                raise ValueError("Invalid file name.")
            ext=Path(name).suffix.lower()
            key="annotations" if name.lower().endswith(".annotations.json") else "drawing"
            if key in uploaded or ext not in (*IMAGE_SUFFIXES,".json",".svg",".cbstudio"):
                raise ValueError("Choose one drawing or image and its optional annotation JSON.")
            data=base64.b64decode(file["data"],validate=True)
            if not data:
                raise ValueError("The uploaded file is empty.")
            uploaded[key]=(ext,data)
        if "drawing" not in uploaded:
            raise ValueError("Select the drawing JSON alongside its annotations.")
        ext,data=uploaded["drawing"]
        with TemporaryDirectory(prefix="circuitbench-web-") as temporary:
            path=Path(temporary)/("canvas"+ext)
            path.write_bytes(data)
            companion=uploaded.get("annotations")
            if companion:
                if ext!=".json":
                    raise ValueError("A companion annotation file requires drawing JSON.")
                drawing=json.loads(data)
                annotation_path=Path(temporary)/"canvas.annotations.json"
                annotation_path.write_bytes(companion[1])
                self.annotation_records(annotation_path,size=drawing["size"])
                drawing["annotations_file"]=annotation_path.name
                path.write_text(json.dumps(drawing),encoding="utf-8")
            if ext in IMAGE_SUFFIXES:
                image=read_image(path)
                self.load((image.width(),image.height()),image,[],None)
                self.reference.setChecked(True)
            else:
                previous_page=self.page_id
                self.open_path(path,via_web=True)
                if self.page_id==previous_page:
                    raise ValueError("The drawing could not be opened.")
                self.file=None
                self.saved=None
        self.report_web("File opened on both canvases.")

    def web_selection(self,ids):
        if not isinstance(ids,list) or not 0<len(ids)<=1000 or not all(isinstance(i,str) for i in ids):
            raise ValueError("Invalid selection.")
        identifiers=set(ids)
        return [i for i,record in enumerate(self.records) if record["id"] in identifiers
                and record.get("review") not in ("rejected","superseded")]

    def move_web_selection(self,indices,dx,dy):
        if any(type(value) not in (int,float) or not -2200<=value<=2200 for value in (dx,dy)):
            raise ValueError("Invalid move.")
        records=[self.records[i] for i in indices]
        if not records or not (dx or dy):
            return
        xs,ys=zip(*(point for record in records for ring in record["rings"] for point in ring))
        width,height=self.size_px
        dx=max(-min(xs),min(width-max(xs),dx))
        dy=max(-min(ys),min(height-max(ys),dy))
        self.remember()
        self.translate_objects([(record,dx,dy) for record in records])
        self.refresh()

    def apply_web_edit(self,operation):
        action=operation["action"]
        if action in ("new","open","detect","construct","trace"):
            if self.worker is not None or self.construction_job is not None:
                raise ValueError("Wait for the current analysis to finish.")
            if action in ("new","open"):
                if action=="new":
                    if not self.can_replace():
                        raise ValueError("Starting a new page was cancelled on the desktop.")
                    self.load((1100,760),QImage(),[],None)
                    self.report_web("New shared page.")
                else:
                    self.open_web_files(operation["files"])
            elif action=="detect":
                if not MODEL.is_file():
                    raise ValueError("Add models/best.onnx on the desktop to enable detection.")
                if not any(record["kind"] in ("ink","outline") and not record.get("highlight") for record in self.records):
                    raise ValueError("Draw or trace ink before running detection.")
                self.run_detection("canvas")
            elif action=="trace":
                if not self.vectorize():
                    raise ValueError("Import an image containing visible ink to trace.")
                self.report_web("Image traced on both canvases.")
            else:
                if not any(record["kind"] in ("ink","outline") and not record.get("highlight")
                           for record in self.records) and (self.source.isNull() or self.trace_settings is not None):
                    raise ValueError("Draw or trace ink before constructing the circuit.")
                self.construct_circuit()
            return
        if action in ("move_selection","delete_selection","duplicate_selection"):
            indices=self.web_selection(operation["ids"])
            if action=="move_selection":
                self.move_web_selection(indices,operation["dx"],operation["dy"])
            elif action=="delete_selection":
                self.remove_indices(set(indices))
            else:
                self.insert_copies([self.records[i] for i in indices])
            return
        if action=="split":
            x,y=operation["point"]
            if any(type(v) not in (int,float) for v in (x,y)) or not (
                    0<=x<=self.size_px[0] and 0<=y<=self.size_px[1]):
                raise ValueError("Invalid split point.")
            self.split_stroke(QPointF(x,y))
            return

        if action=="add":
            source=operation["record"]
            kind=source["kind"]
            if kind not in ("ink","component","terminal","note"):
                raise ValueError("Unsupported web object.")
            rings=source["rings"]
            record={"kind":kind,"rings":rings}
            if kind=="ink":
                record["width"]=source["width"]
                if "color" in source:
                    record["color"]=source["color"]
                if "highlight" in source:
                    record["highlight"]=source["highlight"]
                if len(rings)!=1 or len(rings[0])>8000:
                    raise ValueError("Stroke too large.")
            else:
                record["label"]=self.web_label(source["label"])
                record["review"]="accepted"
            validate([record])
            w,h=self.size_px
            if any(not 0<=x<=w+.02 or not 0<=y<=h for ring in rings for x,y in ring):
                raise ValueError("Edit outside the page.")
            supplied=operation.get("id")
            if supplied is not None:
                if not isinstance(supplied,str) or len(supplied)!=32 or any(c not in "0123456789abcdef" for c in supplied):
                    raise ValueError("Invalid edit identifier.")
                if any(r["id"]==supplied for r in self.records):
                    return
                record["id"]=supplied
            self.add(record)
            return
        if action in ("undo","redo"):
            (self.undo if action=="undo" else self.redo)()
            return
        if action=="erase":
            points=operation["points"]
            width=operation["width"]
            if type(width) not in (int,float) or not 2<=width<=100 or not 2<=len(points)<=8000:
                raise ValueError("Invalid eraser path.")
            validate([{"kind":"ink","rings":[points],"width":1}])
            w,h=self.size_px
            if any(not 0<=x<=w+.02 or not 0<=y<=h for x,y in points):
                raise ValueError("Eraser path outside the page.")
            self.erase_web_path(points,width,operation.get("partial") is True)
            return
        if action not in ("delete","rename"):
            raise ValueError("Unknown edit.")
        index=next((i for i,r in enumerate(self.records) if r["id"]==operation.get("id")
                    and r.get("review") not in ("rejected","superseded")),None)
        if index is None:
            return
        if action=="delete":
            self.remove_indices({index})
        elif self.records[index]["kind"] in ("component","terminal"):
            label=self.web_label(operation["label"])
            self.remember()
            record=self.records[index]
            if record["label"].casefold()=="text":
                record["text_override"]=label
            else:
                record["label"]=label
            record["review"]="accepted"
            self.refresh()

    @staticmethod
    def web_label(value):
        if not isinstance(value,str) or not value.strip() or len(value)>160:
            raise ValueError("Invalid annotation label.")
        return value.strip()
