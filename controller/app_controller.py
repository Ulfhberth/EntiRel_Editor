"""
AppController — top-level orchestrator. Owns the two permanent controllers
— KernstrukturController (tab 0) and TypeRegisterController (tab 1, the
Type-Register on its own, usable with no Space open at all) — and manages
the lifecycle of one
SchemaEditorController per open Space tab: opens (and focuses) a tab on
double-click of the Space's box in the Kernstruktur canvas, closes it when
the Space is deleted, and updates its label when the Space is renamed. A
newly created Space gets no tab until it is double-clicked. A tab's ✕
button hides it without touching the Space's data — closing and reopening
both go through the same open/close primitives.

Also centralizes what would otherwise be per-controller duplication:
the shared QUndoStack's state → toolbar wiring (one stack for the whole
app, not one per controller) and PNG export (renders whichever tab is
currently active).
"""
from __future__ import annotations

from typing import Dict

from PyQt6.QtGui     import QImage, QPainter, QUndoStack
from PyQt6.QtWidgets import QMessageBox

from model.schema.schema_editor_model import SchemaEditorModel
from view.app_window import AppWindow
from view.kernstruktur.pane import KernstrukturPane
from view.typeregister.pane import TypeRegisterPane
from view.schema_pane import SchemaPane
from controller.kernstruktur_controller import KernstrukturController
from controller.schema_editor_controller import SchemaEditorController
from controller.type_register_controller import TypeRegisterController


class AppController:

    def __init__(self, model: SchemaEditorModel, view: AppWindow, undo: QUndoStack):
        self._model = model
        self._view  = view
        self._undo  = undo

        self._space_controllers: Dict[str, SchemaEditorController] = {}
        self._space_panes:       Dict[str, SchemaPane]             = {}

        self._kernstruktur_pane = KernstrukturPane(status_callback=view.set_status)
        self._kernstruktur_ctrl = KernstrukturController(model, self._kernstruktur_pane, undo)
        view.add_kernstruktur_tab(self._kernstruktur_pane)
        self._kernstruktur_pane.canvas.space_double_clicked.connect(
            self._on_space_double_clicked)

        # Permanent tab 1 — added before any Space tab, so Space tabs keep
        # starting after the two fixed ones.
        self._type_register_pane = TypeRegisterPane(status_callback=view.set_status)
        self._type_register_ctrl = TypeRegisterController(
            model, self._type_register_pane, undo)
        view.add_type_register_tab(self._type_register_pane)

        model.space_removed.connect(self._on_space_removed)
        model.space_changed.connect(self._on_space_changed)
        model.model_cleared.connect(self._on_model_cleared)
        view.space_tab_close_requested.connect(self._on_tab_close_requested)

        self._wire_undo_state()
        view.act_export.triggered.connect(self._do_export_png)

    # ── Space tab lifecycle ─────────────────────────────────────────────

    def _open_space_tab(self, space_id: str) -> None:
        if space_id in self._space_controllers:
            self._view.focus_space_tab(space_id)
            return
        space = self._model.get_space(space_id)
        if not space:
            return
        pane       = SchemaPane(status_callback=self._view.set_status)
        controller = SchemaEditorController(self._model, pane, space_id, self._undo)
        self._space_panes[space_id]       = pane
        self._space_controllers[space_id] = controller
        self._view.add_space_tab(space_id, space.name, pane)

    def _close_space_tab(self, space_id: str) -> None:
        controller = self._space_controllers.pop(space_id, None)
        self._space_panes.pop(space_id, None)
        if controller:
            controller.teardown()
        if self._view.is_space_tab_open(space_id):
            self._view.remove_space_tab(space_id)

    def _on_space_removed(self, space_id: str) -> None:
        self._close_space_tab(space_id)

    def _on_space_changed(self, space_id: str) -> None:
        space = self._model.get_space(space_id)
        if space and space_id in self._space_controllers:
            self._view.rename_space_tab(space_id, space.name)

    def _on_space_double_clicked(self, space_id: str) -> None:
        self._open_space_tab(space_id)

    def _on_tab_close_requested(self, space_id: str) -> None:
        self._close_space_tab(space_id)

    def _on_model_cleared(self) -> None:
        """New / Open discard the whole working state without emitting a
        space_removed per Space (load_registers/clear() replace the
        SchemaRegister wholesale) — tear every open Space tab down here so
        the subsequent repopulation starts from a clean slate."""
        for space_id in list(self._space_controllers.keys()):
            self._close_space_tab(space_id)

    # ── Shared undo-stack state → toolbar (one wiring point, not one per
    #    controller, since it's a single shared QUndoStack) ────────────

    def _wire_undo_state(self) -> None:
        self._undo.canUndoChanged.connect(self._on_can_undo_changed)
        self._undo.canRedoChanged.connect(self._on_can_redo_changed)
        self._undo.undoTextChanged.connect(self._on_undo_text_changed)
        self._undo.redoTextChanged.connect(self._on_redo_text_changed)
        self._view.act_undo.triggered.connect(self._undo.undo)
        self._view.act_redo.triggered.connect(self._undo.redo)

    def _on_can_undo_changed(self, _: bool) -> None: self._sync_undo_state()
    def _on_can_redo_changed(self, _: bool) -> None: self._sync_undo_state()
    def _on_undo_text_changed(self, _: str) -> None: self._sync_undo_state()
    def _on_redo_text_changed(self, _: str) -> None: self._sync_undo_state()

    def _sync_undo_state(self) -> None:
        try:
            self._view.set_undo_redo_state(
                self._undo.canUndo(), self._undo.canRedo(),
                self._undo.undoText(), self._undo.redoText(),
            )
        except RuntimeError:
            pass   # Qt shutdown race: C++ side of QUndoStack may be gone already

    # ── PNG export (renders whichever tab is active) ────────────────────

    def _do_export_png(self) -> None:
        """GF-5 renders the *active* tab — which only works for a diagram.
        The Type-Register tab has no canvas, so there is nothing to export."""
        pane = self._view.active_pane
        if pane is None or getattr(pane, "canvas", None) is None:
            self._view.set_status(
                "PNG export applies to a diagram tab (Kernstruktur or a Space).")
            return
        path = self._view.get_export_path()
        if not path:
            return
        if not path.endswith(".png"):
            path += ".png"
        try:
            scene = pane.canvas.scene()
            src   = scene.itemsBoundingRect().adjusted(-20, -20, 20, 20)
            img   = QImage(int(src.width() * 2), int(src.height() * 2),
                           QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(0xFFFFFFFF)
            painter = QPainter(img)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            scene.render(painter, source=src)
            painter.end()
            img.save(path)
            self._view.set_status(f"Exported: {path}")
        except Exception as exc:
            QMessageBox.critical(self._view, "Export Error", str(exc))
