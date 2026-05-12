# ADR-002: Persistenz und I/O — Speichern, Laden und Exportieren von Diagrammen

| Feld       | Inhalt                                      |
|------------|---------------------------------------------|
| Status     | Akzeptiert                                  |
| Datum      | 2026-05-12                                  |
| Autor      | Ulhfberth                                   |

---

## Kontext

Der EntiRel-Editor ist eine zustandsbehaftete Applikation: Entitäten, Attribute,
Beziehungen und ihre Positionen auf der Zeichenfläche existieren nur im Arbeitsspeicher.
Ohne Persistenz geht das gesamte Diagramm beim Beenden der App verloren. Es müssen
daher Antworten auf folgende Fragen gefunden werden:

- In welchem **Format** werden Diagramme gespeichert?
- Wo liegt die **Verantwortung** für Serialisierung und Deserialisierung?
- Welche **Exportformate** werden unterstützt?
- Wie wird mit **Fehlern** beim Lesen und Schreiben umgegangen?

---

## Entscheidung

### 1. Dateiformat: JSON (`.erd`)

Diagramme werden als **menschenlesbare JSON-Dateien** gespeichert. Die Dateiendung
ist `.erd`, der Inhalt ist reines JSON mit fester Struktur:

```json
{
  "entities": [
    {
      "id": "a1b2c3...",
      "name": "Kunde",
      "x": 120.0,
      "y": 80.0,
      "attributes": [
        {
          "id": "d4e5f6...",
          "name": "kunden_id",
          "data_type": "INTEGER",
          "is_primary_key": true,
          "is_foreign_key": false,
          "is_nullable": false
        }
      ]
    }
  ],
  "relationships": [
    {
      "id": "g7h8i9...",
      "name": "Kunde_hat_Bestellung",
      "source_id": "a1b2c3...",
      "target_id": "j0k1l2...",
      "source_cardinality": "1",
      "target_cardinality": "N",
      "routing": "straight"
    }
  ]
}
```

### 2. Verantwortung liegt im Controller

Serialisierung und Deserialisierung sind Aufgabe des `ERDController`
(`controller/erd_controller.py`). Das Model stellt nur seine Daten bereit —
es kennt kein Dateiformat. Die View stellt nur Dialoge bereit — sie kennt
keine Dateistrukturen.

| Schicht     | Verantwortung                                           |
|-------------|---------------------------------------------------------|
| Model       | Daten halten und via Signale kommunizieren              |
| View        | Dateidialoge anzeigen, Pfad zurückgeben                 |
| Controller  | Lesen, Schreiben, Serialisieren, Deserialisieren        |

### 3. Exportformat: PNG

Zusätzlich zum nativen Format kann das Diagramm als **PNG-Rastergrafik**
exportiert werden — in doppelter Auflösung (2×) für Verwendung in Dokumenten.

---

## Umsetzung im Code

### Speichern (`_write_file`)

Der Controller liest alle Entitäten und Beziehungen aus dem Model und baut
manuell ein Python-Dict, das dann mit `json.dump()` geschrieben wird:

```python
# controller/erd_controller.py
data = {
    "entities": [
        {"id": e.id, "name": e.name, "x": e.x, "y": e.y,
         "attributes": [...]}
        for e in self._model.get_all_entities()
    ],
    "relationships": [
        {"id": r.id, "name": r.name, "source_id": r.source_id, ...}
        for r in self._model.get_all_relationships()
    ],
}
with open(path, "w", encoding="utf-8") as fh:
    json.dump(data, fh, indent=2, ensure_ascii=False)
```

Nach erfolgreichem Schreiben wird `undo_stack.setClean()` aufgerufen —
der Stack weiß damit, dass der aktuelle Zustand mit der Datei übereinstimmt
und beim nächsten Schließen kein "Ungespeichert"-Dialog erscheint.

### Laden (`_do_open`)

Beim Öffnen wird zunächst das Model vollständig geleert und der Undo-Stack
zurückgesetzt, bevor die neuen Daten eingelesen werden:

```python
self._model.clear()
self._undo.clear()

for ed in data.get("entities", []):
    e = Entity(id=ed["id"], name=ed["name"], ...)
    self._model.add_entity(e)
```

Das Einfügen über `model.add_entity()` löst für jede Entity das Signal
`entity_added` aus — die View aktualisiert sich dadurch automatisch, ohne
dass der Controller sie direkt ansprechen muss.

Fehlende optionale Felder werden mit `dict.get()` und sicheren Standardwerten
gelesen, um Vorwärtskompatibilität mit älteren Dateiversionen zu gewährleisten:

```python
is_primary_key = a.get("is_primary_key", False)
routing        = rd.get("routing", "straight")
```

### PNG-Export (`_do_export_png`)

Der Export rendert direkt die Qt-Scene in ein `QImage` mit doppelter Auflösung:

```python
src = scene.itemsBoundingRect().adjusted(-20, -20, 20, 20)
img = QImage(int(src.width() * 2), int(src.height() * 2),
             QImage.Format.Format_ARGB32_Premultiplied)
scene.render(painter, source=src)
img.save(path)
```

Der Viewport-Zustand (Zoom, Scroll-Position) hat keinen Einfluss auf den Export —
es wird immer der gesamte Diagramminhalt mit gleichmäßigem Rand exportiert.

---

## Begründung

### Warum JSON?

| Kriterium         | JSON | SQLite | Binärformat | XML |
|-------------------|------|--------|-------------|-----|
| Menschenlesbar    | ✓    | ✗      | ✗           | ✓   |
| Versionierbar (git diff) | ✓ | ✗ | ✗          | ✓   |
| Kein Schema nötig | ✓    | ✗      | ✗           | ✗   |
| Python-Standard   | ✓    | ✓      | ✗           | ✓   |
| Kompaktheit       | ○    | ✓      | ✓           | ✗   |

JSON ist in Python ohne externe Abhängigkeiten nutzbar (`import json`),
erzeugt git-diffbare Dateien, und ist einfach manuell editierbar — ein
Vorteil für Debugging und Migration.

### Warum Serialisierung im Controller, nicht im Model?

Das Model repräsentiert den **Laufzeitzustand** der App. Es weiß nichts von
Dateisystemen, Formaten oder Versionierung. Würde das Model selbst
serialisieren, würde Formatlogik in die Datenhaltungsschicht einziehen —
eine Verletzung des Single-Responsibility-Prinzips. Der Controller ist die
einzige Schicht, die alle Informationen hat: das Model, den Pfad, den
Undo-Stack-Zustand und den View-Zustand (Fenstertitel).

### Warum kein `to_dict()`/`from_dict()` auf den Dataclasses?

Eine Alternative wäre gewesen, Serialisierungsmethoden direkt auf `Entity`,
`Attribute` und `Relationship` zu definieren. Das hätte die Dataclasses jedoch
mit Formatwissen belastet. Da `elements.py` absichtlich **frei von jeglicher
Abhängigkeit** gehalten wird (kein PyQt6, kein json-Import), bleibt es als
reines Datenmodell universell einsetzbar — z.B. in Tests ohne Qt-Kontext.

### Warum Vorwärtskompatibilität mit `dict.get()`?

Neue Felder, die in einer späteren App-Version hinzugefügt werden, würden
ältere gespeicherte Dateien unlesbar machen, wenn sie als Pflichtfelder
behandelt werden. Mit `get("feld", default)` können ältere Dateien problemlos
geladen werden — fehlende Felder erhalten ihren Standardwert.

---

## Verworfene Alternativen

### SQLite-Datenbank
Hätte persistente IDs, Transaktionen und Abfragesprache geboten — aber massiv
mehr Komplexität für ein lokales Single-User-Tool. Kein Vorteil gegenüber JSON
für diesen Anwendungsfall.

### Pickle (Python-Binärformat)
Schnell implementiert, aber nicht menschenlesbar, nicht versionierbar, nicht
vorwärtskompatibel und ein Sicherheitsrisiko bei fremden Dateien.

### XML
Menschenlesbar wie JSON, aber ausführlicher, schwieriger zu parsen und in Python
weniger idiomatisch als `json`.

### Automatische Serialisierung via `dataclasses.asdict()`
`dataclasses.asdict()` hätte die Dict-Konstruktion vereinfacht. Es flacht dabei
jedoch alle verschachtelten Objekte rekursiv ab und würde Enums und UUIDs
unkontrolliert konvertieren — manuell ist das Verhalten präziser steuerbar.

---

## Konsequenzen

- **Neue Felder** in `Entity`, `Attribute` oder `Relationship` müssen manuell
  in `_write_file` und `_do_open` eingetragen werden. Es gibt keine automatische
  Synchronisation zwischen Datenmodell und Dateiformat.
- **Formatversionen** werden derzeit nicht explizit im JSON vermerkt. Sobald
  breaking changes am Format nötig sind, sollte ein `"version"`-Feld eingeführt
  werden.
- **PNG-Export** ist ein Einweg-Format — es kann nicht zurückgelesen werden.
  Es dient ausschließlich der Weitergabe und Dokumentation.
