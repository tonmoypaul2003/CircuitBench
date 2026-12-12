"""Shared desktop tabs for independent schematics and Verilog documents."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import NamedTemporaryFile
from subprocess import TimeoutExpired
from time import monotonic, time_ns
from uuid import uuid4
import weakref

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QAction, QKeySequence
from PyQt6.QtWidgets import (
    QFileDialog, QHBoxLayout, QInputDialog, QLabel, QMainWindow, QMenu,
    QMessageBox, QPlainTextEdit, QPushButton, QTabWidget, QToolButton, QVBoxLayout, QWidget,
)

from circuitbench import hdl
from circuitbench.model import Project

from .preferences import apply_new_project_defaults, folder, pref, preferences, recovery_dir


def confirm(parent, label, save):
    choice = QMessageBox.question(parent,"Unsaved document",f"Save changes to {label}?",
                                  QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                                  | QMessageBox.StandardButton.Cancel,
                                  QMessageBox.StandardButton.Save)
    return choice == QMessageBox.StandardButton.Discard or (
        choice == QMessageBox.StandardButton.Save and save())


class CodeDocument(QWidget):
    def __init__(self, workspace, *, path=None, owner=None, part=None):
        super().__init__()
        self.workspace = workspace
        self.path = path
        self.owner = owner
        self.part = part
        self.project = owner.project if owner is not None else None
        self.embedded_version = part.digital if part is not None else None
        self._future = None
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self.poll_run)
        if owner is not None:
            from .digital_canvas import hdl_sources
            sources = hdl_sources(part.digital)
        else:
            sources = {(path.name if path else "Untitled.v"):
                       path.read_text(encoding="utf-8-sig") if path else ""}
        self.saved = dict(sources)
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.label = QLabel()
        bar.addWidget(self.label,1)
        for title,shortcut,callback in (("Save","Ctrl+S",self.save),("Run","F5",self.run)):
            button = QPushButton(title)
            button.clicked.connect(lambda _, fn=callback:fn())
            bar.addWidget(button)
            action = QAction(title,self)
            action.setShortcut(QKeySequence(shortcut))
            action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            action.triggered.connect(lambda _,fn=callback: fn())
            self.addAction(action)
        for title,shortcut,callback in (("New Verilog source","Ctrl+N",workspace.new_code),
                                         ("Open document","Ctrl+O",workspace.choose_document)):
            action = QAction(title,self)
            action.setShortcut(QKeySequence(shortcut))
            action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            action.triggered.connect(lambda _, fn=callback:fn())
            self.addAction(action)
        self.sources = QTabWidget()
        layout.addWidget(self.sources,1)
        self.fields = {}
        for filename,text in sources.items():
            field = QPlainTextEdit(text)
            field.textChanged.connect(self.update_title)
            self.fields[filename] = field
            self.sources.addTab(field,filename)
        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.diagnostics = QPlainTextEdit(readOnly=True)
        self.diagnostics.setMaximumHeight(180)
        self.diagnostics.hide()
        layout.addWidget(self.diagnostics)
        self.update_title()

    @property
    def title(self):
        if self.owner is not None:
            sheet = self.owner.path.name if self.owner.path else "Untitled schematic"
            return f"{self.part.ref} HDL · {sheet}"
        return self.path.name if self.path else "Untitled.v"

    def content(self):
        return {name:field.toPlainText() for name,field in self.fields.items()}

    def dirty(self):
        return self.content()!=self.saved

    def update_title(self):
        self.label.setText(self.title)
        self.workspace.update_tab(self)

    def confirm_close(self):
        return not self.dirty() or confirm(self,self.title,self.save)

    def save(self):
        if not self.dirty() and (self.owner is not None or self.path is not None):
            return True
        content = self.content()
        try:
            if self.owner is not None:
                if self.owner.project is not self.project or not any(
                        candidate is self.part for candidate in self.project.parts):
                    raise ValueError("The owning IC no longer exists in this revision. Reopen it from the schematic.")
                if self.part.digital!=self.embedded_version:
                    raise ValueError("The owning IC changed. Reopen its source to edit the current version.")
                from .digital_canvas import apply_hdl_sources
                apply_hdl_sources(self.owner,self.part,content)
                self.embedded_version = self.part.digital
                self.message.setText("Applied to owning schematic. Save that schematic to store this IC on disk.")
            else:
                path = self.path
                if path is None:
                    selected,_ = QFileDialog.getSaveFileName(self,"Save Verilog source","Untitled.v",
                                                             "Verilog source (*.v *.sv *.vh *.svh)")
                    if not selected:
                        return False
                    path = Path(selected)
                    if not path.suffix:
                        path = path.with_suffix(".v")
                    if self.workspace.find_path(path) not in (None,self):
                        raise ValueError("This file is already open in another tab.")
                with NamedTemporaryFile(dir=path.parent,delete=False) as handle:
                    handle.write(next(iter(content.values())).encode("utf-8"))
                staged = Path(handle.name)
                try:
                    staged.replace(path)
                finally:
                    staged.unlink(missing_ok=True)
                self.path = path
                text = next(iter(content.values()))
                field = next(iter(self.fields.values()))
                self.fields = {path.name:field}
                self.sources.setTabText(0,path.name)
                content = {path.name:text}
                self.message.setText(f"Saved {path}")
        except (OSError,ValueError) as error:
            QMessageBox.warning(self,"Save source",str(error))
            return False
        self.saved = content
        self.update_title()
        return True

    def run(self):
        if self.owner is not None:
            if self.owner.project is not self.project or not any(
                    candidate is self.part for candidate in self.project.parts):
                QMessageBox.warning(self,"Run owning circuit","The owning IC is no longer present in the schematic.")
                return
            if self.save():
                self.workspace.tabs.setCurrentWidget(self.owner)
                self.owner.run()
            return
        if self._future is not None:
            return
        if not self.save():
            return
        try:
            modules = hdl.modules(self.path)
            if not modules:
                raise ValueError("No Verilog module found in this source.")
            top = modules[0]
            if len(modules)>1:
                top,ok = QInputDialog.getItem(self,"Run Verilog","Top module",list(modules),editable=False)
                if not ok:
                    return
        except (OSError,ValueError) as error:
            QMessageBox.warning(self,"Run Verilog",str(error))
            return
        self.diagnostics.show()
        self.diagnostics.setPlainText(f"Running {top} with Icarus Verilog…")
        worker = ThreadPoolExecutor(max_workers=1)
        self._future = worker.submit(hdl.run,[self.path],top)
        worker.shutdown(wait=False)
        self._timer.start()

    def poll_run(self):
        if self._future is None or not self._future.done():
            return
        self._timer.stop()
        future,self._future = self._future,None
        try:
            result = future.result()
        except (OSError,ValueError,TimeoutExpired) as error:
            self.diagnostics.setPlainText(str(error))
        else:
            self.diagnostics.setPlainText(
                f"Exit status {result.returncode}\n{result.compile_log}{result.run_log}")


class Workspace(QMainWindow):
    def __init__(self):
        super().__init__()
        self.resize(1260,840)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.update_window)
        self.setCentralWidget(self.tabs)
        self.global_menu = self.menuBar()
        self.file_menu = QMenu("&File",self.global_menu)
        self.file_menu.addAction("New schematic",lambda: self.new_schematic())
        self.file_menu.addAction("New Verilog source",self.new_code)
        self.file_menu.addAction("Open document…",self.choose_document)
        self.file_menu.addSeparator()
        self.file_menu.addAction("Save active document",self.save_active)
        self.file_menu.addAction("Run active document",self.run_active)
        self._base_file_actions = set(self.file_menu.actions())
        chooser = QToolButton()
        chooser.setText("+")
        chooser.setAccessibleName("New or open document")
        chooser.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(chooser)
        menu.addAction("New schematic",lambda: self.new_schematic())
        menu.addAction("New Verilog source",self.new_code)
        menu.addAction("Open document…",self.choose_document)
        chooser.setMenu(menu)
        self.tabs.setCornerWidget(chooser)
        action = QAction("Close document",self)
        action.setShortcut(QKeySequence("Ctrl+W"))
        action.triggered.connect(lambda: self.close_tab(self.tabs.currentIndex()))
        self.addAction(action)
        self.settings = preferences()
        self._recovery_started = monotonic()
        self.recovery_timer = QTimer(self, interval=30_000)
        self.recovery_timer.timeout.connect(self.write_recovery)
        self.recovery_timer.start()
        if pref("reopen_documents", False, self.settings):
            for path in self.settings.value("previous_documents", [], type=list):
                try:
                    if Path(path).is_file():
                        self.open_document(path)
                except (OSError, ValueError, TypeError, KeyError):
                    continue
        if not self.tabs.count():
            self.new_schematic()

    def write_recovery(self):
        minutes = pref("recovery_minutes", 0, self.settings)
        if not minutes:
            return
        now = monotonic()
        for page in self.documents():
            if not hasattr(page, "project") or now - getattr(page, "_recovery_time", self._recovery_started) < minutes * 60:
                continue
            snapshot = page.project.dump()
            if snapshot == page.saved or snapshot == getattr(page, "_recovery_snapshot", None):
                continue
            identifier = getattr(page, "_recovery_id", None) or uuid4().hex
            destination = recovery_dir() / f"{identifier}-{time_ns()}.cwb"
            pending = destination.with_suffix(".pending")
            try:
                destination.parent.mkdir(parents=True, exist_ok=True)
                pending.write_text(snapshot, encoding="utf-8")
                pending.replace(destination)
                snapshots = sorted(destination.parent.glob(f"{identifier}-*.cwb"), reverse=True)
                for old in snapshots[pref("recovery_count", 1, self.settings):]:
                    old.unlink(missing_ok=True)
            except OSError as error:
                page.statusBar().showMessage(f"Recovery snapshot could not be saved: {error}", 5000)
                continue
            page._recovery_id = identifier
            page._recovery_snapshot = snapshot
            page._recovery_time = now

    def documents(self):
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    def find_path(self,path):
        target = path.resolve()
        return next((page for page in self.documents() if page.path is not None and
                     page.path.resolve()==target),None)

    def add_document(self,page):
        self.tabs.addTab(page,"")
        self.update_tab(page)
        self.tabs.setCurrentWidget(page)
        return page

    def new_schematic(self, project=None, path=None):
        from .app import Editor
        editor = Editor()
        editor.workspace = weakref.proxy(self)
        editor.menuBar().hide()
        def title_changed(_):
            self.update_tab(editor)
            for page in self.documents():
                if isinstance(page,CodeDocument) and page.owner is editor:
                    page.update_title()
        editor.windowTitleChanged.connect(title_changed)
        if project is not None:
            editor.replace(project,path)
        else:
            apply_new_project_defaults(editor.project, self.settings)
            editor.saved = editor.project.dump()
            editor.refresh()
        return self.add_document(editor)

    def new_code(self):
        return self.add_document(CodeDocument(self))

    def edit_hdl(self,owner,part):
        for page in self.documents():
            if isinstance(page,CodeDocument) and page.owner is owner and page.part is part:
                self.tabs.setCurrentWidget(page)
                return page
        return self.add_document(CodeDocument(self,owner=owner,part=part))

    def open_document(self,path):
        from .app import load_project
        path = Path(path).resolve()
        existing = self.find_path(path)
        if existing is not None:
            self.tabs.setCurrentWidget(existing)
            return existing
        if path.suffix.lower() in (".v",".sv",".vh",".svh"):
            return self.add_document(CodeDocument(self,path=path))
        return self.new_schematic(load_project(path),path)

    def choose_document(self):
        files,_ = QFileDialog.getOpenFileNames(self,"Open CircuitBench documents",
            folder("project_folder", self.settings), filter="Schematics and Verilog (*.cwb *.cbs *.v *.sv *.vh *.svh);;All files (*)")
        for file in files:
            try:
                self.open_document(file)
            except (OSError,ValueError,TypeError,KeyError) as error:
                QMessageBox.warning(self,"Open document",str(error))

    def update_tab(self,page):
        index = self.tabs.indexOf(page)
        if index<0:
            return
        if isinstance(page,CodeDocument):
            label = page.title + (" *" if page.dirty() else "")
        else:
            label = page.windowTitle().removesuffix(" — CircuitBench")
        self.tabs.setTabText(index,label or "Untitled")
        self.tabs.setTabToolTip(index,str(page.path or label))
        if page is self.tabs.currentWidget():
            self.update_window()

    def save_active(self):
        page = self.tabs.currentWidget()
        if page is not None:
            page.save()

    def run_active(self):
        page = self.tabs.currentWidget()
        if page is not None:
            page.run()

    def update_window(self,*_):
        index = self.tabs.currentIndex()
        active = self.tabs.currentWidget()
        sheet = active.owner if isinstance(active,CodeDocument) else active
        for action in self.global_menu.actions():
            self.global_menu.removeAction(action)
        self.global_menu.addMenu(self.file_menu)
        for action in self.file_menu.actions():
            if action not in self._base_file_actions:
                self.file_menu.removeAction(action)
        if sheet is not None:
            for action in sheet.menuBar().actions():
                if action.text()=="&File":
                    if action.menu() is not None:
                        for item in action.menu().actions():
                            if item.menu() is not None or item.text()=="Save as…":
                                self.file_menu.addAction(item)
                    continue
                self.global_menu.addAction(action)
        self.setWindowTitle(f"{self.tabs.tabText(index)} — CircuitBench" if index>=0 else "CircuitBench")

    def approve(self,pages):
        # Validate all close decisions before removing any tab. Embedded saves may
        # dirty the parent, so handle source decisions first.
        for page in pages:
            if isinstance(page,CodeDocument):
                if page._future is not None:
                    QMessageBox.warning(self,"Verilog running","Wait for the active Verilog run to finish.")
                    return False
                if not page.confirm_close():
                    return False
        for page in pages:
            if isinstance(page,CodeDocument):
                continue
            if page.process is not None or getattr(page,"digital_running",False):
                page.error("Finish or cancel the active simulation before closing.")
                return False
            if not page.confirm_discard():
                return False
        return True

    def remove_pages(self,pages):
        for page in pages:
            if not isinstance(page,CodeDocument):
                page._workspace_close_approved = True
                try:
                    if not page.close():
                        return False
                finally:
                    page._workspace_close_approved = False
            index = self.tabs.indexOf(page)
            if index>=0:
                self.tabs.removeTab(index)
            page.deleteLater()
        return True

    def close_tab(self,index):
        page = self.tabs.widget(index) if index>=0 else None
        if page is None:
            return False
        owned = [item for item in self.documents() if isinstance(item,CodeDocument) and item.owner is page]
        pages = [*owned,page]
        if not self.approve(pages) or not self.remove_pages(pages):
            return False
        if not self.tabs.count():
            self.new_schematic()
        return True

    def closeEvent(self,event):
        documents = self.documents()
        codes = [page for page in documents if isinstance(page,CodeDocument)]
        schematics = [page for page in documents if not isinstance(page,CodeDocument)]
        pages = codes+schematics
        if not self.approve(pages):
            event.ignore()
            return
        paths = [str(page.path) for page in documents if page.path and
                 (not isinstance(page, CodeDocument) or page.owner is None)]
        if not self.remove_pages(pages):
            event.ignore()
            return
        self.settings.setValue("previous_documents", paths)
        event.accept()
