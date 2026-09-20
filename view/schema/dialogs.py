"""
Modal dialogs of the Raumschema-Editor (C-03.2).

TypeUsageDialog realizes RS-1: placing a Type in a Space means picking an
*existing* Type from the Type-Register (C-01.2) or defining a new one —
Types live independently of Spaces (M-9/DM-5), so "add" is no longer
implicitly "create". Types already used in this Space cannot be picked
again (DM-8), which is how that rule is prevented at input time (§8).

LinkDialog realizes RS-5: after both endpoints have been clicked the editor
asks for Verlinkungsart and both cardinalities (W-4), because those are
exactly what distinguishes several Links between one TypeUsage pair (LR-2).

Both are pure View (ADR-001/§3.3): they emit intent and return plain data.
Neither touches SchemaEditorModel nor creates a QUndoCommand — deleting a
Type from inside TypeUsageDialog is a *request* the controller fulfils,
after which the controller refreshes the dialog's list.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QVBoxLayout, QHBoxLayout, QFormLayout,
    QLabel, QLineEdit, QRadioButton, QListWidget, QListWidgetItem,
    QPushButton, QComboBox, QGroupBox, QMessageBox,
)
from PyQt6.QtCore import Qt, pyqtSignal

from model.schema.elements import LINK_TYPE_SUGGESTIONS
from view.schema.cardinality_display import CARDINALITY_LABELS


@dataclass
class TypeChoice:
    """One row of the Type-Register as the dialog needs to show it. The
    controller fills these in; the dialog never asks the model itself."""
    type_id:     str
    name:        str
    field_count: int
    usage_count: int          # TypeUsages across *all* Spaces
    used_here:   bool         # already placed in the Space being edited


class TypeUsageDialog(QDialog):
    """RS-1 — choose an existing Type or define a new one."""

    delete_type_requested = pyqtSignal(str)   # type_id

    def __init__(self, choices: List[TypeChoice], space_name: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Place Type in Space")
        self.setMinimumWidth(420)
        self._space_name = space_name
        self._build_ui()
        self.set_choices(choices)

    # ── UI construction ───────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)

        root.addWidget(QLabel(
            f"Place a Type in Space <b>{self._space_name}</b>. Types live in the "
            "Type-Register independently of Spaces — removing a TypeUsage "
            "later leaves the Type itself untouched."))

        # ── Existing Type
        self._rb_existing = QRadioButton("Use an existing Type")
        self._rb_existing.setChecked(True)
        self._rb_existing.toggled.connect(self._sync_enabled)
        root.addWidget(self._rb_existing)

        self._grp_existing = QGroupBox()
        gl = QVBoxLayout(self._grp_existing)
        self._list = QListWidget()
        self._list.setMinimumHeight(170)
        self._list.currentItemChanged.connect(lambda *_: self._sync_enabled())
        self._list.itemDoubleClicked.connect(self._on_list_double_clicked)
        gl.addWidget(self._list)

        row = QHBoxLayout()
        self._btn_delete = QPushButton("Delete Type…")
        self._btn_delete.setToolTip(
            "Remove the Type from the Type-Register. Only possible while no "
            "Space instantiates it (M-9).")
        self._btn_delete.clicked.connect(self._on_delete_clicked)
        row.addWidget(self._btn_delete)
        row.addStretch()
        gl.addLayout(row)
        root.addWidget(self._grp_existing)

        # ── New Type
        self._rb_new = QRadioButton("Define a new Type")
        self._rb_new.toggled.connect(self._sync_enabled)
        root.addWidget(self._rb_new)

        self._grp_new = QGroupBox()
        nl = QFormLayout(self._grp_new)
        self._new_name = QLineEdit("NewType")
        self._new_name.textChanged.connect(lambda *_: self._sync_enabled())
        nl.addRow("Name:", self._new_name)
        root.addWidget(self._grp_new)

        self._hint = QLabel()
        self._hint.setWordWrap(True)
        self._hint.setStyleSheet("color: #B7791F;")
        root.addWidget(self._hint)

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        root.addWidget(self._buttons)

    # ── Public API ────────────────────────────────────────────────────

    def set_choices(self, choices: List[TypeChoice]) -> None:
        """(Re)fill the Type list — also called by the controller after it
        has carried out a delete request."""
        self._choices = list(choices)
        previous = self.selected_type_id()

        self._list.clear()
        for c in self._choices:
            if c.used_here:
                suffix = "already in this Space"
            elif c.usage_count == 0:
                suffix = "unused"
            elif c.usage_count == 1:
                suffix = "1 Space"
            else:
                suffix = f"{c.usage_count} Spaces"
            item = QListWidgetItem(f"{c.name}   — {c.field_count} fields, {suffix}")
            item.setData(Qt.ItemDataRole.UserRole, c.type_id)
            if c.used_here:
                # DM-8 prevented at input time rather than only caught by DUP-001.
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self._list.addItem(item)
            if c.type_id == previous and not c.used_here:
                self._list.setCurrentItem(item)

        if self._list.currentItem() is None:
            for i in range(self._list.count()):
                if self._list.item(i).flags() & Qt.ItemFlag.ItemIsEnabled:
                    self._list.setCurrentRow(i)
                    break

        selectable = any(not c.used_here for c in self._choices)
        if not selectable:
            self._rb_new.setChecked(True)
        self._rb_existing.setEnabled(selectable)
        self._sync_enabled()

    def selected_type_id(self) -> Optional[str]:
        item = self._list.currentItem()
        if item is None or not (item.flags() & Qt.ItemFlag.ItemIsEnabled):
            return None
        return item.data(Qt.ItemDataRole.UserRole)

    def result_choice(self) -> Optional[Tuple[str, str]]:
        """('existing', type_id) or ('new', name); None when nothing valid
        is selected."""
        if self._rb_new.isChecked():
            name = self._new_name.text().strip()
            return ("new", name) if name else None
        type_id = self.selected_type_id()
        return ("existing", type_id) if type_id else None

    # ── Internal ──────────────────────────────────────────────────────

    def _on_list_double_clicked(self, item: QListWidgetItem) -> None:
        if item.flags() & Qt.ItemFlag.ItemIsEnabled:
            self.accept()

    def _on_delete_clicked(self) -> None:
        type_id = self.selected_type_id()
        choice  = next((c for c in self._choices if c.type_id == type_id), None)
        if choice is None:
            return
        if choice.usage_count > 0:
            QMessageBox.information(
                self, "Type in use",
                f"'{choice.name}' is still placed in {choice.usage_count} Space(s). "
                "Remove those TypeUsages first — a Type is only deleted "
                "explicitly, never as a side effect (M-9).")
            return
        confirm = QMessageBox.question(
            self, "Delete Type",
            f"Delete Type '{choice.name}' from the Type-Register?\n"
            "This can be undone with Ctrl+Z.")
        if confirm == QMessageBox.StandardButton.Yes:
            self.delete_type_requested.emit(choice.type_id)

    def _sync_enabled(self) -> None:
        existing = self._rb_existing.isChecked()
        self._grp_existing.setEnabled(existing)
        self._grp_new.setEnabled(not existing)

        choice   = next((c for c in self._choices
                         if c.type_id == self.selected_type_id()), None)
        self._btn_delete.setEnabled(
            existing and choice is not None and choice.usage_count == 0)

        message = ""
        if existing and any(c.used_here for c in self._choices):
            message = ("Greyed-out Types already have a TypeUsage in this Space "
                       "— only one per Space is allowed (DM-8).")
        if not self._rb_existing.isEnabled():
            message = ("Every Type of the register is already placed in this "
                       "Space (DM-8) — define a new one.")
        self._hint.setText(message)

        ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setEnabled(self.result_choice() is not None)


class LinkDialog(QDialog):
    """RS-5 / RS-6 — Verlinkungsart and both cardinalities (W-4) of a Link.

    Used both for creating a Link (after its two endpoints were clicked)
    and, with `title`/`ok_label` adjusted, nowhere else — editing happens
    in the properties panel.
    """

    def __init__(self, source_name: str, target_name: str,
                 name: str, link_type: str,
                 source_label: str, target_label: str,
                 existing_signatures: Optional[set] = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("New Link")
        self.setMinimumWidth(380)
        # {(link_type, name, src_label, tgt_label)} already present between
        # this TypeUsage pair — LR-2 wants Links to differ in at least one
        # of these, so an exact repeat is refused here at input time (§8).
        self._existing = set(existing_signatures or ())
        self._build_ui(source_name, target_name, name, link_type,
                       source_label, target_label)
        self._sync_enabled()

    def _build_ui(self, source_name: str, target_name: str, name: str,
                  link_type: str, source_label: str, target_label: str) -> None:
        root = QVBoxLayout(self)

        arrow = "↺ self link" if source_name == target_name else "→"
        root.addWidget(QLabel(f"<b>{source_name}</b> {arrow} <b>{target_name}</b>"))

        form = QFormLayout()

        self._name = QLineEdit(name)
        self._name.textChanged.connect(lambda *_: self._sync_enabled())
        form.addRow("Name:", self._name)

        self._link_type = QComboBox()
        self._link_type.setEditable(True)          # OP-A: suggestions, not a closed set
        self._link_type.addItems(LINK_TYPE_SUGGESTIONS)
        self._link_type.setCurrentText(link_type)
        self._link_type.currentTextChanged.connect(lambda *_: self._sync_enabled())
        form.addRow("Link type:", self._link_type)

        self._src_card = QComboBox()
        self._src_card.addItems(CARDINALITY_LABELS)
        self._src_card.setCurrentText(source_label)
        self._src_card.currentTextChanged.connect(lambda *_: self._sync_enabled())
        form.addRow("Source cardinality:", self._src_card)

        self._tgt_card = QComboBox()
        self._tgt_card.addItems(CARDINALITY_LABELS)
        self._tgt_card.setCurrentText(target_label)
        self._tgt_card.currentTextChanged.connect(lambda *_: self._sync_enabled())
        form.addRow("Target cardinality:", self._tgt_card)

        root.addLayout(form)

        self._hint = QLabel()
        self._hint.setWordWrap(True)
        self._hint.setStyleSheet("color: #B7791F;")
        root.addWidget(self._hint)

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        root.addWidget(self._buttons)

    # ── Public API ────────────────────────────────────────────────────

    def values(self) -> Tuple[str, str, str, str]:
        """(name, link_type, source_cardinality_label, target_cardinality_label)"""
        return (self._name.text().strip(),
                self._link_type.currentText().strip(),
                self._src_card.currentText(),
                self._tgt_card.currentText())

    # ── Internal ──────────────────────────────────────────────────────

    def _signature(self) -> tuple:
        name, link_type, src, tgt = self.values()
        return (link_type.lower(), name.strip().lower(), src, tgt)

    def _sync_enabled(self) -> None:
        name, link_type, _, _ = self.values()
        duplicate = self._signature() in self._existing

        if not link_type:
            self._hint.setText("A Verlinkungsart is required (LR-3).")
        elif duplicate:
            self._hint.setText(
                "An identical Link already connects these TypeUsages. Several "
                "Links per pair are allowed, but they must differ in link "
                "type, name or cardinality (LR-2).")
        else:
            self._hint.setText("")

        ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setEnabled(bool(name) and bool(link_type) and not duplicate)
