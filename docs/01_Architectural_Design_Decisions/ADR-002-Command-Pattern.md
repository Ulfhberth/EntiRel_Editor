# ADR-002: Command-Pattern für Undo/Redo

> **Status:** Akzeptiert
> **Datum:** 2024 (aktualisiert 2026 — Schema-Editor-Fokussierung)
> **Betroffene Komponenten:** `controller/commands.py`, `controller/schema_editor_controller.py`
> **Kontext:** Schema Editor (Raumschema-Editor, C-03.2) – PyQt6-basierter Editor für das
> Schema-Register, das Type-Register und den Layout-Store
> **Verwandt:** [ADR-001: MVC-Architektur](./ADR-001-MVC-Architecture.md)

---

## 1. Kontext & Treiber

Der **Schema Editor** ermöglicht es Benutzern, interaktiv Typen, Felder und Verlinkungen
innerhalb eines Raumes zu erstellen, zu bearbeiten und zu speichern. Eine zentrale
Anforderung war:

| Anforderung | Beschreibung |
|------------|-------------|
| **Vollständiges Undo/Redo** | Jede Benutzeraktion – ob Hinzufügen, Entfernen, Verschieben, Umbenennen oder Reorganisieren – muss rückgängig und wiederherstellbar sein |
| **Atomare Aktionen** | Komplexe Operationen (z. B. Löschen eines Types mit allen zugehörigen Links) müssen als einzelner Undo-Schritt behandelt werden |
| **Merge von Folgeaktionen** | Kontinuierliche Aktionen (z. B. Drag-and-Drop-Verschiebungen desselben Elements) sollen zusammengefasst werden, um den Undo-Stack nicht zu überfluten |
| **Redundanzpflege bei Umbenennung** | Wird ein Type umbenannt, müssen alle `ElementRef`-Kopien seines Namens (in TypeUsages und Links) im selben Undo-Schritt mitgeführt werden (D12) |
| **Transparenz für View und Model** | Weder Model noch View sollen Undo/Redo-Logik enthalten – die Orchestrierung liegt beim Controller |

---

## 2. Entscheidung

Es wurde das **Command-Pattern** gewählt, umgesetzt über PyQt6s `QUndoCommand`-Klasse und
`QUndoStack`. Jede Benutzeraktion wird in ein dediziertes Command-Objekt verpackt, das:

1. **Selbst enthaltene `redo()`- und `undo()`-Methoden** besitzt
2. **Alle benötigten Zustandsdaten** im Konstruktor kapselt (via `deepcopy`-Snapshots)
3. **Einen beschreibenden Namen** für den Undo-History-Stack bereitstellt
4. **Optional `mergeWith()`** implementiert, um Folgeaktionen zusammenzufassen

Die Commands in `controller/commands.py` sind die `QUndoCommand`-Entsprechung des
`SchemaCommand`-Unions aus der Schnittstellenbeschreibung (C-03.2); zusammengehörige
Commands werden vom Controller mit `QUndoStack.beginMacro`/`endMacro` zu einem Undo-Schritt
gruppiert.

```
┌─────────────────────────────────────────────────────────────────────┐
│                        Benutzeraktion                               │
│                              │                                      │
│                              ▼                                      │
│               ┌──────────────────────────┐                          │
│               │ SchemaEditorController   │                          │
│               │                          │                          │
│               │  ┌────────────────────┐  │                          │
│               │  │  Command-Factory   │  │                          │
│               │  │  (Erstellt Command)│  │                          │
│               │  └────────┬───────────┘  │                          │
│               │           │ push()       │                          │
│               ▼          ▼               │                          │
│               │  ┌────────────────────┐  │                          │
│               │  │   QUndoStack       │  │                          │
│               │  │  (History-Stack)   │  │                          │
│               │  └────────┬───────────┘  │                          │
│               └───────────┼──────────────┘                          │
│                           │ redo()/undo()                           │
│                           ▼                                         │
│                    ┌──────────────┐                                 │
│                    │SchemaEditor- │                                 │
│                    │   Model      │                                 │
│                    └──────────────┘                                 │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 3. Begründung

### 3.1 Warum Command-Pattern statt Alternativen?

| Alternative | Problem |
|------------|---------|
| **Snapshot-basiert (vollständiger State-Save)** | Speicheraufwand bei jedem Schritt; bei großen Registern ineffizient; kein granulares Undo |
| **Memento-Pattern ohne Command** | Memento kapselt Zustand, aber nicht die Aktion; Undo/Redo-Symmetrie muss extern sichergestellt werden |
| **Inverse-Methoden im Model** | Model müsste Undo-Logik kennen; verletzt Single-Responsibility; Model würde Undo-spezifische APIs benötigen |
| **QUndoCommand (Command-Pattern)** | Jede Aktion ist selbstbeschreibend, reversibel und atomar; Qt-integriert; kein zusätzlicher Boilerplate |

### 3.2 Struktur der Command-Klassen

Jedes Command in `controller/commands.py` folgt einem konsistenten Muster:

```python
class CreateTypeCommand(QUndoCommand):
    """Erzeugt einen Type und kann ihn rückgängig machen."""

    def __init__(self, model: SchemaEditorModel, type_def: TypeDefinition):
        # 1. Beschreibender Name für den Undo-Stack
        super().__init__(f"Create Type '{type_def.name}'")
        # 2. Referenz auf das Ziel-Model
        self._model = model
        # 3. Snapshot des Zustands für Undo
        self._type  = deepcopy(type_def)

    def redo(self):
        # Vorwärts-Aktion: Type hinzufügen
        self._model.add_type(deepcopy(self._type))

    def undo(self):
        # Rückwärts-Aktion: Type entfernen
        self._model.remove_type(self._type.id)
```

**Drei Schlüsselprinzipien:**

| Prinzip | Umsetzung |
|---------|-----------|
| **Selbstbeschreibung** | `setText()` / Super-Constructor überträgt den Aktionstext an den Undo-Stack |
| **Zustandskapselung** | `deepcopy()` im Konstruktor speichert alle benötigten Daten – kein State-Drift |
| **Symmetrische Reversibilität** | `redo()` und `undo()` sind exakt invers zueinander |

### 3.3 Kategorien der Commands

Die Codebasis in `controller/commands.py` strukturiert Commands nach dem Registerbereich,
den sie betreffen — deckungsgleich mit dem `SchemaCommand`-Union der
Schnittstellenbeschreibung:

| Command-Klasse | Aktion | Undo | Registerbereich |
|---------------|--------|------|------------------|
| `CreateTypeCommand` | Type anlegen | Type entfernen | C-01.2 |
| `DeleteTypeCommand` | Type entfernen | Type wiederherstellen | C-01.2 |
| `EditTypeCommand` | Type umbenennen/beschreiben (+ ElementRef-Kaskade) | Alten Stand wiederherstellen | C-01.2 |
| `AddFieldCommand` | Feld hinzufügen | Feld entfernen | C-01.2 |
| `DeleteFieldCommand` | Feld entfernen | Feld an ursprünglicher Position wiederherstellen | C-01.2 |
| `EditFieldCommand` | Feldinhalte ändern | Alten Stand wiederherstellen | C-01.2 |
| `ReorderFieldCommand` | Feld-Reihenfolge ändern (lokale Erweiterung, keine Schema-Semantik) | Reihenfolge zurücksetzen | — |
| `AddTypeUsageCommand` | Type im aktuellen Raum platzieren (+ Layout-Position) | Platzierung entfernen | C-01.1 + C-02 |
| `RemoveTypeUsageCommand` | Type aus dem Raum entfernen | Platzierung wiederherstellen | C-01.1 + C-02 |
| `CreateLinkCommand` | Link anlegen | Link entfernen | C-01.1 |
| `DeleteLinkCommand` | Link entfernen | Link wiederherstellen | C-01.1 |
| `EditLinkCommand` | Link-Inhalte/Kardinalität ändern | Alten Stand wiederherstellen | C-01.1 |
| `SetLinkRoutingCommand` | Kantenführung ändern | Alte Kantenführung wiederherstellen | C-02 |
| `MoveElementCommand` | Element verschieben (mit `mergeWith`) | Position zurücksetzen | C-02 |

### 3.4 `mergeWith()` – Zusammenfassung von Folgeaktionen

Für `MoveElementCommand` wird `mergeWith()` implementiert, um den Undo-Stack zu optimieren:

```python
class MoveElementCommand(QUndoCommand):
    _CMD_ID = 1001  # Eindeutige ID für mergeWith

    def id(self) -> int:
        return self._CMD_ID

    def mergeWith(self, other: QUndoCommand) -> bool:
        """Folge-Verschiebungen desselben Elements zusammenfassen."""
        if (isinstance(other, MoveElementCommand)
                and other._element_id == self._element_id):
            self._new_pos = other._new_pos  # Letzte Position speichern
            return True
        return False
```

**Effekt:**
- Ohne `mergeWith`: 50 Drag-Schritte → 50 Undo-Einträge
- Mit `mergeWith`: 50 Drag-Schritte → 1 Undo-Eintrag ("Move Element")

### 3.5 Zusammengesetzte Aktionen via `beginMacro`/`endMacro`

Statt eine einzelne Command-Klasse mehrere Unteroperationen intern kapseln zu lassen,
komponiert der Controller mehrere granulare Commands zu einem Undo-Schritt. Das hält jede
Command-Klasse auf genau eine `SchemaCommand`-Operation fokussiert:

```python
# controller/schema_editor_controller.py
def _req_delete(self) -> None:
    ...
    self._undo.beginMacro("Delete Selection")
    for lid in to_delete_links:
        self._undo.push(DeleteLinkCommand(self._model, lid))
    for uid in usage_ids:
        usage = self._model.get_type_usage(uid)
        self._undo.push(RemoveTypeUsageCommand(self._model, uid))
        if usage:
            self._undo.push(DeleteTypeCommand(self._model, usage.type.id))
    self._undo.endMacro()
```

`EditTypeCommand` nutzt denselben Kapselungsgedanken innerhalb einer einzelnen Klasse: Beim
Umbenennen eines Types werden alle betroffenen `TypeUsage`- und `Link`-`ElementRef`s im
Konstruktor als Snapshot erfasst, in `redo()` aktualisiert und in `undo()` symmetrisch
zurückgesetzt — ein Undo-Schritt für eine fachlich atomare Änderung.

### 3.6 Controller als Command-Orchestrator

Der Controller erstellt Commands und schiebt sie auf den `QUndoStack`:

```python
# controller/schema_editor_controller.py
class SchemaEditorController(QObject):
    def _req_add_type(self, x: float, y: float) -> None:
        space    = self.ensure_default_space()
        type_def = TypeDefinition(name="NewType", description="")
        usage    = TypeUsage(space=ElementRef(space.id, space.name),
                             type=ElementRef(type_def.id, type_def.name))
        self._undo.beginMacro(f"Add Type '{type_def.name}'")
        self._undo.push(CreateTypeCommand(self._model, type_def))
        self._undo.push(AddTypeUsageCommand(self._model, usage, Point(x, y)))
        self._undo.endMacro()
```

**Wichtig:** `QUndoStack.push()` ruft `redo()` des Commands **sofort** auf – der Controller
muss die Aktion nicht separat ausführen.

---

## 4. Alternativen & Abwägung

| Alternative | Vor- und Nachteile | Warum verworfen |
|------------|-------------------|----------------|
| **Vollständiger State-Snapshot** | Einfach zu implementieren; Undo ist trivial | Speicheraufwand O(n) pro Schritt; bei großen Registern unpraktikabel; kein granulares Undo |
| **Memento-Pattern (reiner Zustand)** | Trennt Zustand von Aktion | Keine semantische Reversibilität; Undo muss extern die inverse Operation wählen |
| **Inverse-Methoden im Model** (`add()`/`remove()`) | Kein zusätzlicher Layer | Model würde Undo-Logik enthalten; verletzt Separation of Concerns |
| **Macro-Commands für Composite-Actions** | Gruppiert mehrere Commands | `QUndoStack.beginMacro`/`endMacro` erreicht dasselbe ohne zusätzliche Klasse |
| **Command-Pattern mit `QUndoCommand`** | Qt-integriert; selbstdokumentierend; `mergeWith`-Support | **Gewählt** – beste Balance aus Einfachheit, Effizienz und Qt-Idiomatik |

---

## 5. Konsequenzen

### Positive Konsequenzen

| Konsequenz | Beschreibung |
|-----------|-------------|
| **Vollständige Reversibilität** | Jede Aktion – inklusive der ElementRef-Kaskade bei Umbenennung – ist undo-fähig |
| **Atomare Undo-Schritte** | Zusammengesetzte Aktionen (z. B. Löschen mit Kaskadeneffekten) sind ein einzelner Undo-Eintrag |
| **Optimierter Undo-Stack** | `mergeWith()` verhindert, dass Drag-Operationen den Stack überfluten |
| **Model bleibt rein** | Model kennt nichts von Undo/Redo – es ist ein reiner Datenhalter |
| **View bleibt rein** | View kennt nichts von Undo/Redo – es emittiert nur Intent-Signale |
| **Qt-Integration** | `QUndoStack` bietet History, Limit, Cleaner und Signal-Support out of the box |
| **Testbarkeit** | Commands können isoliert getestet werden (`redo()` → `undo()` → Zustand unverändert) |

### Negative Konsequenzen & Mitigation

| Konsequenz | Mitigation |
|-----------|-----------|
| **`deepcopy`-Overhead** | Akzeptabel für erwartete Registergrößen; Dataclasses sind einfach zu kopieren |
| **Viele Command-Klassen** | Klare Namenskonvention (`<Action><Element>Command`); gruppiert nach Registerbereich in `commands.py` |
| **Command-Konstruktor muss alle Undo-Daten kennen** | Konsistentes Muster: Snapshot im Konstruktor, kein Lazy-Loading |
| **QUndoStack-Limit** | Optional per `setUndoLimit()` begrenzbar; ältere Commands werden dann automatisch bereinigt |

---

## 6. Verifikation

Die Architektur-Entscheidung kann an folgenden Stellen in der Codebasis verifiziert werden:

| Behauptung | Verifikation |
|-----------|-------------|
| Alle Benutzeraktionen laufen über Commands | `controller/schema_editor_controller.py` verwendet ausschließlich `self._undo.push(Command(...))` |
| Model hat keine Undo-Logik | `model/schema/schema_editor_model.py` importiert keine `QUndoCommand` oder `QUndoStack` |
| View hat keine Undo-Logik | `view/`-Dateien importieren keine Commands |
| Commands sind reversibel | Jedes Command in `controller/commands.py` implementiert `redo()` und `undo()` |
| `mergeWith()` existiert für Move-Commands | `MoveElementCommand` implementiert `mergeWith()` |
| Zusammengesetzte Aktionen sind undo-fähig | `_req_delete`/`_req_add_type`/`_req_add_link` in `schema_editor_controller.py` nutzen `beginMacro`/`endMacro` |
| Undo-Stack ist im Controller | `QUndoStack` wird in `SchemaEditorController` instanziiert |

---

## 7. Zusammenfassung

Die Wahl des **Command-Patterns** über `QUndoCommand` bietet die beste Balance aus
**vollständiger Reversibilität**, **atomaren Aktionen**, **optimiertem Undo-Stack** (via
`mergeWith`) und **Qt-Idiomatik**. Die Implementierung in `controller/commands.py` ist
konsistent, typsicher und vollständig reversibel – jede Benutzeraktion hat ein dediziertes
Command mit symmetrischen `redo()`/`undo()`-Methoden. Das Model bleibt frei von Undo-Logik,
und der Controller orchestriert alle Commands transparent für die View.

---

## 8. Referenzen

- [Command Pattern – Gang of Four](https://refactoring.guru/design-patterns/command)
- [Qt Documentation: QUndoCommand](https://doc.qt.io/qt-6/qundocommand.html)
- [Qt Documentation: QUndoStack](https://doc.qt.io/qt-6/qundostack.html)
- [ADR-001: MVC-Architektur](./ADR-001-MVC-Architecture.md) – übergeordnete Architektur
