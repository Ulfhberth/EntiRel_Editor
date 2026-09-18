# ADR-001: Verwendung des MVC-Architekturmusters

> **Status:** Akzeptiert  
> **Datum:** 2024 (aktualisiert 2026 — Schema-Editor-Fokussierung)  
> **Betroffene Komponenten:** `model/`, `view/`, `controller/`  
> **Kontext:** Schema Editor (Raumschema-Editor, C-03.2) – PyQt6-basierter Editor für das
> Schema-Register (C-01.1), das Type-Register (C-01.2) und den Layout-Store (C-02)

---

## 1. Kontext & Treiber

Die Anwendung **Schema Editor** ermöglicht es Benutzern, interaktiv das Schema eines Raumes
(Typen, Felder und Verlinkungen) zu erstellen, zu bearbeiten und im Registerformat zu
speichern. Die Anforderungen an die Architektur waren:

| Anforderung | Beschreibung |
|------------|-------------|
| **Undo/Redo für alle Benutzeraktionen** | Jede Änderung muss rückgängig und wiederherstellbar sein |
| **Trennung von Schema und Layout** | Registerinhalt (C-01) und Darstellungsinformationen (C-02) dürfen nicht vermischt werden (D3) |
| **Validierung vor Persistenz** | Jede Änderung wird vor dem Speichern durch C-04 geprüft; Speichern mit Fehlern der Klasse F wird abgelehnt (R-03.5) |
| **Persistenz** | Schema-Register, Type-Register und Layout-Store müssen als eigenständige Dateien gemeinsam speicher- und ladbar sein |
| **Testbarkeit** | Model-Logik sollte ohne GUI testbar sein |
| **Wartbarkeit** | Klare Trennung von Darstellung, Datenhaltung und Anwendungslogik |

Historische Anmerkung: Die Anwendung enthielt bis 2026 zusätzlich einen DFD-Editor und eine
domänenübergreifende `ConsistencyManager`-Komponente. Beide wurden entfernt, als das Projekt
ausschließlich auf den Raumschema-Editor (C-03.2) fokussiert wurde; die MVC-Entscheidung
selbst ist davon unberührt.

---

## 2. Entscheidung

Es wurde das **Model-View-Controller (MVC)**-Muster gewählt, mit folgenden spezifischen
Anpassungen:

- **Model:** `SchemaEditorModel` — hält TypeRegister (C-01.2), SchemaRegister (C-01.1) und
  LayoutStore (C-02) zusammen und emittiert Qt-Signale bei jeder Änderung
- **View:** PyQt6 `QGraphicsView`/`QGraphicsScene`-basierte `SchemaCanvas` + `SchemaPropertiesPanel`
- **Controller:** `SchemaEditorController` als einzige Bridge zwischen Model und View
- **Erweiterung:** `SaveLoadManager` als zusätzlicher Koordinator für Lebenszyklus und
  I/O — liest/schreibt die drei Registerdateien und ruft C-04 vor jedem Speichern/Laden auf

```
┌─────────────────────────────────────────────────────────────────┐
│                        main.py (Entry Point)                    │
│                                                                  │
│  ┌───────────────────┐   ┌──────────────────────┐  ┌──────────┐ │
│  │ SchemaEditorModel  │◄─►│ SchemaEditorController│◄►│  Schema  │ │
│  │ (TypeRegister +    │   └──────────────────────┘  │  Editor  │ │
│  │  SchemaRegister +  │                              │  Window  │ │
│  │  LayoutStore)      │                              │ (Canvas  │ │
│  └─────────┬──────────┘                              │  + Props)│ │
│            │                                          └──────────┘ │
│            ▼                                                    │
│  ┌──────────────────┐                                           │
│  │ SaveLoadManager  │  (Persistenz + C-04-Validierung)          │
│  └──────────────────┘                                           │
└─────────────────────────────────────────────────────────────────┘
```

---

## 3. Begründung

### 3.1 Trennung der Verantwortlichkeiten (Separation of Concerns)

Jede Schicht hat eine klar definierte Aufgabe:

| Schicht | Verantwortlichkeit | Darf wissen über | Darf NICHT wissen über |
|---------|-------------------|------------------|----------------------|
| **Model** | Datenhaltung, Registerinhalt, Signal-Emission | Eigene Dataclasses (`model/register`) | View, Controller, Qt-GUI |
| **View** | Darstellung, Benutzerinteraktion, Signal-Emission | Qt-GUI-Komponenten | Model, Controller, Dateisystem |
| **Controller** | Bridge, Command-Orchestrierung, Undo/Redo | Model + View (beides) | — |

**Beweis aus der Codebasis:**

```python
# model/schema/schema_editor_model.py – kennt KEINE View-Komponenten
class SchemaEditorModel(QObject):
    type_added = pyqtSignal(str)  # Signal, aber keine GUI-Referenz
    def add_type(self, type_def: TypeDefinition) -> None:
        self._types.types.append(type_def)
        self.type_added.emit(type_def.id)

# view/schema/canvas.py – kennt KEIN Model
class SchemaCanvas(QGraphicsView):
    add_type_requested = pyqtSignal(float, float)  # Signal, aber kein Model
    def _handle_left_press(self, raw_pos, snapped_pos):
        if self._tool_mode == SchemaToolMode.ADD_TYPE:
            self.add_type_requested.emit(snapped_pos.x(), snapped_pos.y())
            return True

# controller/schema_editor_controller.py – kennt BEIDES
class SchemaEditorController(QObject):
    def _wire_view(self):
        c.add_type_requested.connect(self._req_add_type)
    def _wire_model(self):
        m.type_added.connect(self._on_type_added)
```

### 3.2 Signal-basierte Entkopplung statt direkter Aufrufe

Die Kommunikation zwischen den Schichten erfolgt ausschließlich über **PyQt-Signals und
Slots**, nicht über direkte Methodenaufrufe. Dies bietet:

- **Losere Kopplung:** Model weiß nicht, wer seine Signale empfängt
- **Mehrere Empfänger:** Controller kann Model-Signale abhören, ohne dass Model ihn kennt
- **Testbarkeit:** Signale können in Tests mockt oder gespyt werden
- **Asynchrone Natur:** Qt-Event-Loop verarbeitet Signale nativ

```
Model ──signal──► Controller ──method──► View
View  ──signal──► Controller ──command──► Model
```

### 3.3 Command-Pattern für Undo/Redo

Alle Benutzeraktionen werden als `QUndoCommand`-Objekte verpackt und auf einem `QUndoStack`
verwaltet:

```python
# controller/commands.py
class CreateTypeCommand(QUndoCommand):
    def __init__(self, model: SchemaEditorModel, type_def: TypeDefinition):
        super().__init__(f"Create Type '{type_def.name}'")
        self._model = model
        self._type  = deepcopy(type_def)  # Snapshot für Undo

    def redo(self):
        self._model.add_type(deepcopy(self._type))

    def undo(self):
        self._model.remove_type(self._type.id)
```

**Vorteile:**
- Jede Aktion ist atomar und reversibel
- `QUndoStack.push()` führt `redo()` sofort aus – kein doppelter Code
- Zusammengehörige Commands werden per `beginMacro`/`endMacro` zu einem Undo-Schritt
  gruppiert (z. B. "Add Type" = `CreateTypeCommand` + `AddTypeUsageCommand`)
- Undo/Redo ist transparent für Model und View

### 3.4 Trennung von Register und Layout innerhalb des Models

Das Model hält drei fachlich getrennte Artefakte, die nie vermischt werden (D3, R-01.9):

```python
# model/schema/schema_editor_model.py
class SchemaEditorModel(QObject):
    def __init__(self, parent=None):
        self._types:  TypeRegister   = TypeRegister()    # C-01.2 — Typen/Felder
        self._schema: SchemaRegister = SchemaRegister()  # C-01.1 — Räume/Verlinkungen
        self._layout: LayoutStore    = LayoutStore()     # C-02  — Positionen/Routing
```

`TypeDefinition`/`Field`/`Link` selbst tragen keine x/y-Koordinaten; Positionen werden
ausschließlich über `SchemaEditorModel.get_position()`/`set_position()` aus dem separaten
`LayoutStore` gelesen und geschrieben. Der Verlust der Layout-Datei führt daher zu keinem
fachlichen Datenverlust (R-02.1) — ein direktes Echo der D3-Entscheidung im ADR
"Schema-Editor".

### 3.5 Properties-Panel als dedizierte View-Komponente

Das Properties-Panel (`SchemaPropertiesPanel`) ist eine separate View-Komponente, die:

- Den Zustand des ausgewählten Elements (Type oder Link) anzeigt
- Editierfelder bereitstellt
- Feinkörnige Signale emittiert (`type_name_changed`, `field_added`, `link_cardinality_changed`, …)
- Das jeweils aktuelle `ValidationReport` von C-04 anzeigt
- **Keine** direkte Model-Interaktion hat – alles läuft über den Controller

---

## 4. Alternativen & Abwägung

| Alternative | Vor- und Nachteile | Warum verworfen |
|------------|-------------------|----------------|
| **MVVM (Model-View-ViewModel)** | Bindeung via `QProperty`/`QDataWidgetMapper` | Übermäßiger Boilerplate für PyQt6; Controller-Schicht ist hier ausreichend |
| **Passive Model (ohne Qt-Signale)** | Model wäre reines Python, testbarer | Signal-basierte Updates sind in Qt-Apps idiomatisch und vermeiden Polling |
| **Presenter-basiert (MVP)** | View ist passiv, Presenter orchestriert | Qt-GUI-Komponenten sind bereits aktiv (Events, Signals); MVC passt besser |
| **Model direkt in Commands eingebettet** | Weniger Klassen | Model würde Undo-Logik enthalten; verletzt Separation of Concerns |
| **Observer-Pattern statt Qt-Signals** | Standard-Python, kein Qt-Dependency | Qt-Signals sind typsicher, threadsicher und nahtlos in den Event-Loop integriert |

---

## 5. Konsequenzen

### Positive Konsequenzen

| Konsequenz | Beschreibung |
|-----------|-------------|
| **Testbarkeit** | Model kann ohne GUI isoliert getestet werden |
| **Wartbarkeit** | Änderungen an der Darstellung beeinflussen nicht die Datenhaltung |
| **Undo/Redo** | Durch Command-Pattern universell und konsistent implementiert |
| **Register/Layout-Trennung** | D3 ist strukturell erzwungen, nicht nur Konvention |

### Negative Konsequenzen & Mitigation

| Konsequenz | Mitigation |
|-----------|-----------|
| **Deepcopy-Overhead bei Commands** | Akzeptabel für die erwarteten Diagramm-Größen; optimierbar bei Bedarf |
| **Controller kennt beide Schichten** | Controller ist bewusst die einzige Kopplungsstelle; dies ist MVC-konform |

---

## 6. Verifikation

Die Architektur-Entscheidung kann an folgenden Stellen in der Codebasis verifiziert werden:

| Behauptung | Verifikation |
|-----------|-------------|
| Model kennt keine View | `model/schema/schema_editor_model.py` importiert nur `model.schema.elements`, `model.register.*` und `PyQt6.QtCore` |
| View kennt kein Model | `view/schema/canvas.py` importiert nur `model.schema.elements` (für Typ-Hinweise) und View-Komponenten |
| Controller ist die einzige Kopplungsstelle | `controller/schema_editor_controller.py` importiert sowohl Model als auch View |
| Signale statt direkter Aufrufe | Durchsuche nach `.connect()` – alle Schicht-Kommunikation erfolgt über Signals |
| Commands für Undo/Redo | `controller/commands.py` enthält alle `QUndoCommand`-Implementierungen |
| Register und Layout sind getrennt | `TypeDefinition`/`Link` in `model/register/*.py` tragen keine x/y-Felder; Positionen leben ausschließlich in `model/register/layout_store.py` |

---

## 7. Zusammenfassung

Die Wahl des MVC-Musters mit signalbasierter Kommunikation, Command-Pattern für Undo/Redo
und struktureller Trennung von Register (C-01) und Layout (C-02) bietet die beste Balance
aus **Trennung der Verantwortlichkeiten**, **Testbarkeit**, **Erweiterbarkeit** und
**Idiomatik im Qt-Ökosystem**. Die Architektur ist bewährbar, dokumentiert und an den
genannten Stellen in der Codebasis konsistent umgesetzt.
