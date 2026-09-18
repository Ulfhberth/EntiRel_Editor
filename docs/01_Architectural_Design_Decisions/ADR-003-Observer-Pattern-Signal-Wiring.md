# ADR-003: Observer-Pattern für Signal-Wiring zwischen Modulen

> **Status:** Akzeptiert  
> **Datum:** 2024 (aktualisiert 2026 — Schema-Editor-Fokussierung)  
> **Betroffene Komponenten:** `model/`, `view/`, `controller/`, `main.py`  
> **Kontext:** Schema Editor (Raumschema-Editor, C-03.2) – PyQt6-basierter Editor für das
> Schema-Register, das Type-Register und den Layout-Store  
> **Verwandt:** [ADR-001: MVC-Architektur](./ADR-001-MVC-Architecture.md), [ADR-002: Command-Pattern](./ADR-002-Command-Pattern.md)

---

## 1. Kontext & Treiber

Der **Schema Editor** besteht aus mehreren unabhängigen Modulen (Model, View, Controller),
die miteinander kommunizieren müssen, ohne direkte Abhängigkeiten zu erzeugen. Die
Anforderungen an die Inter-Modul-Kommunikation waren:

| Anforderung | Beschreibung |
|------------|-------------|
| **Entkoppelte Kommunikation** | Module sollen nicht direkt voneinander wissen; Änderungen an einem Modul sollen andere nicht beeinflussen |
| **Many-to-Many-Kommunikation** | Ein Ereignis in einem Modul kann mehrere Empfänger in anderen Modulen auslösen |
| **Dynamische subscriptions** | Beobachter sollen zur Laufzeit hinzugefügt oder entfernt werden können |
| **Typsichere Ereignisübertragung** | Signale sollen typisierte Parameter übertragen, um Fehler frühzeitig zu erkennen |
| **Thread-Safety** | Kommunikation soll sicher über Qt-Event-Loop ablaufen |
| **Rückgängigbare Aktionen** | Signale sollen mit dem Undo/Redo-System (ADR-002) kompatibel sein |

---

## 2. Entscheidung

Es wurde das **Observer-Pattern** gewählt, umgesetzt über **PyQt6's Signal/Slot-Mechanismus**
(`pyqtSignal`/`pyqtSlot`). Die Kommunikation zwischen allen Modulen erfolgt ausschließlich
über diesen Mechanismus, nicht über direkte Methodenaufrufe oder Callback-Referenzen.

```
┌─────────────────────────────────────────────────────────────────────┐
│                     Observer-Pattern im Schema Editor                │
│                                                                     │
│  ┌─────────────┐     Signal      ┌─────────────┐                   │
│  │    Model    │ ──────────────► │ Controller  │                   │
│  │  (Subject)  │                 │  (Observer) │                   │
│  └─────────────┘                 └──────┬──────┘                   │
│                                         │ Slot                     │
│                                         ▼                          │
│  ┌─────────────┐     Signal      ┌─────────────┐                   │
│  │     View    │ ──────────────► │ Controller  │                   │
│  │  (Subject)  │                 │  (Observer) │                   │
│  └─────────────┘                 └─────────────┘                   │
│                                                                     │
│  Controller ist der zentrale Observer, der Signale von Model und    │
│  View empfängt und als Coordinator Aktionen orchestriert.           │
└─────────────────────────────────────────────────────────────────────┘
```

### 2.1 Signal-Richtungen

```
┌─────────────────────────────────────────────────────────────────────┐
│  Signal-Fluss                                                       │
│                                                                     │
│  Model ──► Controller ──► View  (Datenänderungen visualisieren)     │
│  View  ──► Controller ──► Model  (Benutzeraktionen ausführen)       │
│                                                                     │
│  Alle Signale sind typisiert und werden über .connect() verdrahtet  │
└─────────────────────────────────────────────────────────────────────┘
```

### 2.2 Implementierungsdetails

#### Model-Signale (Subject)

Das Model emittiert Signale bei jeder Zustandsänderung:

```python
# model/schema/schema_editor_model.py
class SchemaEditorModel(QObject):
    # Signale für Type-Änderungen
    type_added   = pyqtSignal(str)   # type_id
    type_removed = pyqtSignal(str)   # type_id
    type_changed = pyqtSignal(str)   # type_id

    # Signale für Link-Änderungen
    link_added   = pyqtSignal(str)   # link_id
    link_removed = pyqtSignal(str)   # link_id
    link_changed = pyqtSignal(str)   # link_id

    def add_type(self, type_def: TypeDefinition) -> None:
        self._types.types.append(type_def)
        self.type_added.emit(type_def.id)  # Signal emittieren
```

#### View-Signale (Subject)

Die View emittiert Signale bei Benutzerinteraktionen:

```python
# view/schema/canvas.py
class SchemaCanvas(QGraphicsView):
    # Benutzeraktions-Signale
    add_type_requested      = pyqtSignal(float, float)         # x, y
    add_link_requested      = pyqtSignal(str, str)              # source_usage_id, target_usage_id
    position_changed        = pyqtSignal(str, float, float)     # usage_id, x, y
    type_selected            = pyqtSignal(str)                   # usage_id

    def _handle_left_press(self, raw_pos, snapped_pos):
        if self._tool_mode == SchemaToolMode.ADD_TYPE:
            self.add_type_requested.emit(snapped_pos.x(), snapped_pos.y())
```

#### Controller als Observer

Der Controller verbindet (wires) alle Signale:

```python
# controller/schema_editor_controller.py
class SchemaEditorController(QObject):
    def __init__(self, model: SchemaEditorModel, view: SchemaEditorWindow, ...):
        self._wire_model()   # Model-Signale verbinden
        self._wire_view()    # View-Signale verbinden

    def _wire_model(self):
        """Verbinde Model-Signale mit Controller-Slots."""
        self._model.type_added.connect(self._on_type_added)
        self._model.type_removed.connect(self._on_type_removed)
        self._model.type_changed.connect(self._on_type_changed)

    def _wire_view(self):
        """Verbinde View-Signale mit Controller-Slots."""
        c = self._view.canvas
        c.add_type_requested.connect(self._req_add_type)
        c.type_selected.connect(self._on_canvas_type_selected)
```

---

## 3. Begründung

### 3.1 Warum Observer-Pattern statt direkter Aufrufe?

| Alternative | Problem |
|------------|---------|
| **Direkte Methodenaufrufe** | Erzeugt harte Kopplung; Sender muss Empfänger kennen; Änderungen an einem Modul beeinflussen andere |
| **Callback-Referenzen** | Ähnlich wie direkte Aufrufe; keine Typsicherheit; schwer zu debuggen |
| **Event-Bus/Messaging** | Übermäßige Komplexität für diese Anwendung; kein zentraler Bus nötig |
| **Observer via pyqtSignal/Slot** | Typsicher, thread-safe, Qt-integriert, lose Kopplung, dynamische subscriptions |

### 3.2 Vorteile des Observer-Patterns in dieser Architektur

| Vorteil | Beschreibung |
|---------|-------------|
| **Lose Kopplung** | Model und View kennen nicht ihre Beobachter; sie emittieren nur Signale |
| **Dynamische subscriptions** | Beobachter können zur Laufzeit hinzugefügt/entfernt werden via `.connect()`/`.disconnect()` |
| **Many-to-Many** | Ein Signal kann mehrere Observer haben; ein Observer kann mehrere Signale empfangen |
| **Typsicherheit** | `pyqtSignal(str, float)` definiert exakt die Parameter; Fehler werden zur Compile-Zeit erkannt |
| **Qt-Integration** | Signale/Slots sind nativ in Qt integriert; Event-Loop, Thread-Safety, Auto-Connection |
| **Debugging** | Signal-Fluss ist nachvollziehbar; `.connect()`-Aufrufe sind explizit und dokumentiert |

### 3.3 Signal-Kategorien

Die Codebasis verwendet zwei Kategorien von Signalen:

#### 1. Model-Zustandsänderungen (Model → Controller)

```python
# SchemaEditorModel
type_added = pyqtSignal(str)
type_removed = pyqtSignal(str)
type_changed = pyqtSignal(str)
link_added = pyqtSignal(str)
link_removed = pyqtSignal(str)
link_changed = pyqtSignal(str)
position_changed = pyqtSignal(str)
```

#### 2. Benutzerinteraktionen (View → Controller)

```python
# Canvas-Signale
add_type_requested = pyqtSignal(float, float)
position_changed = pyqtSignal(str, float, float)
type_selected = pyqtSignal(str)

# Properties-Panel-Signale
type_name_changed = pyqtSignal(str, str)   # type_id, new_name
field_added = pyqtSignal(str)              # type_id
```

### 3.4 Wiring-Zentralisierung im Controller

Das Signal-Wiring ist in dedizierten Methoden im Controller zentralisiert:

```python
# controller/schema_editor_controller.py
class SchemaEditorController(QObject):
    def _wire_model(self):
        """Alle Model-Signale an Controller-Slots binden."""
        self._model.type_added.connect(self._on_type_added)
        self._model.type_removed.connect(self._on_type_removed)
        # ... weitere Signale

    def _wire_view(self):
        """Alle View-Signale an Controller-Slots binden."""
        c.add_type_requested.connect(self._req_add_type)
        c.type_selected.connect(self._on_canvas_type_selected)
        # ... weitere Signale
```

**Vorteile:**
- Alle Verbindungen an einer Stelle dokumentiert
- Leicht zu erweitern bei neuen Signalen
- Einfach zu debuggen und zu warten

---

## 4. Alternativen & Abwägung

| Alternative | Vor- und Nachteile | Warum verworfen |
|------------|-------------------|----------------|
| **Direkte Methodenaufrufe** | Einfach, performant | Harte Kopplung; Sender muss Empfänger kennen; verletzt MVC |
| **Callback-Funktionen** | Flexibel | Keine Typsicherheit; schwer zu debuggen; memory-leak-Gefahr |
| **Event-Bus/Messaging** | Sehr flexibel; pub/sub | Übermäßige Komplexität; kein zentraler Bus nötig für diese Größe |
| **Property-Binding (MVVM)** | Automatische Synchronisation | Qt6 hat kein natives Property-Binding; manueller Aufwand höher |
| **Observer via pyqtSignal/Slot** | Typsicher, Qt-integriert, lose Kopplung | **Gewählt** – beste Balance für PyQt6-Anwendung |

---

## 5. Konsequenzen

### Positive Konsequenzen

| Konsequenz | Beschreibung |
|-----------|-------------|
| **Entkoppelte Module** | Model und View sind unabhängig; Änderungen beeinflussen sich nicht gegenseitig |
| **Erweiterbarkeit** | Neue Observer können einfach hinzugefügt werden, ohne bestehende zu ändern |
| **Testbarkeit** | Signale können in Tests mockt werden; Controller kann isoliert getestet werden |
| **Wartbarkeit** | Signal-Fluss ist explizit dokumentiert; `.connect()`-Aufrufe sind nachvollziehbar |
| **Thread-Safety** | Qt's Signal/Slot-Mechanismus ist threadsicher; keine Race Conditions |
| **Konsistenz mit MVC** | Observer-Pattern unterstützt MVC, indem es die Kommunikation zwischen Schichten ermöglicht |

### Negative Konsequenzen & Mitigation

| Konsequenz | Mitigation |
|-----------|-----------|
| **Signal-Overhead** | Geringer Performance-Overhead bei jedem Signal; akzeptabel für GUI-Anwendungen |
| **Verteilte Signal-Definitionen** | Signale sind in verschiedenen Klassen definiert; klare Namenskonventionen helfen |
| **Debugging-Komplexität** | Signal-Fluss kann schwer nachzuvollziehen sein; `.connect()`-Aufrufe sind dokumentiert |
| **Memory-Leaks bei falscher Verwendung** | Qt's Parent-Child-Hierarchie verhindert meist Leaks; `.disconnect()` bei Bedarf |

---

## 6. Verifikation

Die Architektur-Entscheidung kann an folgenden Stellen in der Codebasis verifiziert werden:

| Behauptung | Verifikation |
|-----------|-------------|
| Alle Inter-Modul-Kommunikation erfolgt über Signale | Durchsuche nach `.connect()` – alle Module verwenden pyqtSignal |
| Model emittiert Signale bei Zustandsänderungen | `model/schema/schema_editor_model.py` definiert und emittiert Signale |
| View emittiert Signale bei Benutzerinteraktionen | `view/schema/canvas.py`, `view/schema/properties_panel.py` definieren und emittieren Signale |
| Controller ist zentraler Observer | `controller/schema_editor_controller.py` verbindet alle Signale |
| Wiring ist zentralisiert | `_wire_model()` und `_wire_view()` Methoden bündeln alle `.connect()`-Aufrufe |
| Signale sind typisiert | Alle `pyqtSignal()`-Definitionen haben explizite Typen |

---

## 7. Zusammenfassung

Die Wahl des **Observer-Patterns** über PyQt6's Signal/Slot-Mechanismus bietet die beste
Balance aus **loser Kopplung**, **Typsicherheit**, **Qt-Integration** und **Wartbarkeit**.
Die Implementierung ist konsistent über alle Module hinweg: Model und View emittieren
Signale bei Zustandsänderungen bzw. Benutzerinteraktionen, und der Controller als zentraler
Observer orchestriert die Aktionen. Das Signal-Wiring ist in dedizierten Methoden
zentralisiert, was die Erweiterbarkeit und Wartbarkeit unterstützt.

---

## 8. Referenzen

- [Observer Pattern – Gang of Four](https://refactoring.guru/design-patterns/observer)
- [Qt Documentation: Signals and Slots](https://doc.qt.io/qt-6/signalsandslots.html)
- [Qt Documentation: pyqtSignal](https://riverbankcomputing.com/docs/pyqt6/latest/PyQt6/QtCore/qsignal.html)
- [ADR-001: MVC-Architektur](./ADR-001-MVC-Architecture.md) – übergeordnete Architektur
- [ADR-002: Command-Pattern](./ADR-002-Command-Pattern.md) – Undo/Redo-Integration
