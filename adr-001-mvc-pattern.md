# ADR-001: Model-View-Controller als Architekturmuster

| Feld       | Inhalt                                      |
|------------|---------------------------------------------|
| Status     | Akzeptiert                                  |
| Datum      | 2026-05-12                                  |
| Autor      | Ulhfberth                                   |

---

## Kontext

Der EntiRel-Editor ist ein interaktiver ERD-Editor (Entity-Relationship-Diagram), der es Nutzern ermöglicht, Entitäten, Attribute und Beziehungen grafisch zu erstellen, zu bearbeiten und zu exportieren. Die App besteht aus mehreren inhaltlich getrennten Verantwortlichkeiten:

- **Datenhaltung:** Welche Entitäten und Beziehungen existieren?
- **Darstellung:** Wie werden sie gezeichnet und welche Interaktionen gibt es?
- **Steuerung:** Wie werden Nutzeraktionen in Datenänderungen übersetzt?

Ohne eine klare Trennung dieser Verantwortlichkeiten würde Code, der Daten verwaltet, direkt mit Code vermischt, der Pixel zeichnet — was Änderungen, Tests und Erweiterungen massiv erschwert.

---

## Entscheidung

Die App wird nach dem **Model-View-Controller (MVC)**-Pattern strukturiert. Die drei Schichten sind in separaten Python-Modulen implementiert und kommunizieren ausschließlich über **PyQt6-Signale**.

---

## Umsetzung im Code

### Model (`model/`)

```
model/elements.py   — reine Python-Dataclasses: Entity, Attribute, Relationship
model/erd_model.py  — ERDModel(QObject): verwaltet den Zustand, emittiert Signale
```

Das Model hat **keine Kenntnis von Qt-Widgets** oder der Oberfläche. `elements.py` importiert nicht einmal PyQt6. `ERDModel` emittiert ausschließlich Signale, wenn sich Daten ändern:

```python
# model/erd_model.py
entity_added   = pyqtSignal(str)   # entity_id
entity_removed = pyqtSignal(str)
entity_changed = pyqtSignal(str)
```

Das Model ist damit die **einzige Quelle der Wahrheit** für den Diagrammzustand.

---

### View (`view/`)

```
view/main_window.py      — Hauptfenster, Toolbar, Menü
view/canvas.py           — ERDCanvas: zeichnet Items, verarbeitet Mausevents
view/entity_item.py      — EntityGraphicsItem: visuelle Darstellung einer Entity
view/relationship_item.py — visuelle Darstellung einer Beziehung
```

Die View **kennt kein Model**. Sie weiß nicht, was eine `Entity` ist — sie zeichnet nur, was ihr mitgeteilt wird. Nutzeraktionen werden als Signale nach außen gegeben, ohne zu wissen, was damit passiert:

```python
# view/canvas.py
add_entity_requested       = pyqtSignal(float, float)
add_relationship_requested = pyqtSignal(str, str)
entity_position_changed    = pyqtSignal(str, float, float)
```

---

### Controller (`controller/`)

```
controller/erd_controller.py — ERDController: verdrahtet Model und View
controller/commands.py       — QUndoCommand-Subklassen für jede Nutzeraktion
```

Der Controller ist die einzige Schicht, die **beide** anderen kennt. Er stellt alle Signal-Verbindungen her:

```python
# controller/erd_controller.py
def _wire_model(self):
    m.entity_added.connect(self._on_entity_added)     # Model → View aktualisieren
    m.entity_removed.connect(self._on_entity_removed)

def _wire_view(self):
    c.add_entity_requested.connect(self._req_add_entity)  # View → Model schreiben
    c.entity_position_changed.connect(self._req_move_entity)
```

Nutzeraktionen werden nicht direkt ausgeführt, sondern als **Command-Objekte** auf einen `QUndoStack` gelegt — das ermöglicht Undo/Redo für jede Aktion.

---

### Datenfluss

```
Nutzer klickt Canvas
        │
        ▼
ERDCanvas.mousePressEvent()
  └─ emit: add_entity_requested(x, y)
        │
        ▼
ERDController._req_add_entity(x, y)
  └─ undo_stack.push(AddEntityCommand(...))
        │
        ▼
AddEntityCommand.redo()
  └─ model.add_entity(entity)
        │
        ▼
ERDModel.entity_added.emit(entity_id)
        │
        ▼
ERDController._on_entity_added(entity_id)
  └─ canvas.add_entity_item(entity)
```

Keine Schicht überspringt eine andere. Die View schreibt nie direkt ins Model.

---

## Begründung

### Vorteile im konkreten Kontext dieser App

**1. Undo/Redo ohne View-Kopplung**
Da alle Datenänderungen ausschließlich über das Model laufen, kann der Controller jeden Schritt als Command-Objekt kapseln (`commands.py`). Die View muss davon nichts wissen — sie reagiert einfach auf `entity_added`/`entity_removed`-Signale, egal ob die Ursache eine Nutzeraktion oder ein Undo-Schritt war.

**2. Austauschbarkeit der View**
Das Model und der Controller könnten unverändert mit einer anderen View (z.B. einer Web-Ansicht oder einer Textausgabe) kombiniert werden, weil die View keine Datenlogik enthält.

**3. Testbarkeit des Models**
`ERDModel` und `elements.py` haben keine Widget-Abhängigkeiten. Sie können in Unit-Tests ohne eine laufende Qt-Applikation instantiiert werden.

**4. Klare Fehlersuche**
Ein Darstellungsfehler liegt in `view/`. Ein Datenfehler liegt in `model/`. Ein Logikfehler liegt in `controller/`. Die Schichtzuordnung macht die Ursache von Fehlern vorhersehbar eingrenzbar.

**5. Parallelentwicklung**
View und Model können unabhängig voneinander weiterentwickelt werden, solange die Signal-Schnittstellen stabil bleiben.

---

## Verworfene Alternativen

### Alles in einer Klasse
Der naheliegendste Startpunkt — eine Klasse, die Daten hält und direkt zeichnet. Führt schnell zu tausend Zeilen unwartbaren Code, bei dem jede Änderung unvorhersehbare Seiteneffekte hat. Nicht geeignet für eine App mit Undo, Datei-I/O und mehreren Interaktionsmodi.

### Model-View (ohne Controller, Qt-Konvention)
Qt selbst verwendet oft nur zwei Schichten (z.B. `QAbstractItemModel` + `QListView`). Für einfache Listen-Darstellungen ausreichend. Für einen grafischen Editor mit komplexer Interaktionslogik, Undo-Stack und Datei-I/O ist ein expliziter Controller jedoch sinnvoll, um die Steuerlogik nicht in die View zu pressen.

### MVVM (Model-View-ViewModel)
Wäre möglich, ist aber für Python/PyQt6 unüblich und würde zusätzliche Abstraktion (ViewModel-Klassen) einführen, die keinen konkreten Mehrwert gegenüber dem hier verwendeten Ansatz bieten.

---

## Konsequenzen

- **Neue Features** werden immer in der richtigen Schicht implementiert: Darstellung in `view/`, Datenstruktur in `model/`, Logik in `controller/`.
- **Neue Nutzeraktionen** erfordern einen neuen `QUndoCommand` in `commands.py` — das ist der einzige Weg, Undo/Redo korrekt zu unterstützen.
- **Signalschnittstellen** zwischen den Schichten sind implizite API-Grenzen: Änderungen daran betreffen immer mindestens zwei Dateien und müssen bewusst vorgenommen werden.
