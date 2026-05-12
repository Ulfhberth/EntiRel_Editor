# Benutzeranleitung: pyqtSignal in PyQt6

---

## 1. Voraussetzungen

Jede Klasse, die Signale **deklariert oder empfängt**, muss von `QObject` erben.  
`QWidget`, `QGraphicsView`, etc. erben bereits von `QObject`.

```python
from PyQt6.QtCore import QObject, pyqtSignal

class MeineKlasse(QObject):
    pass
```

---

## 2. Signal deklarieren

Signale werden als **Klassenattribute** deklariert, nie im `__init__`:

```python
class Sender(QObject):
    # Ohne Argument
    etwas_passiert    = pyqtSignal()

    # Mit einem Argument
    zahl_geaendert    = pyqtSignal(int)

    # Mit mehreren Argumenten
    position_geandert = pyqtSignal(float, float)

    # Mit String
    name_geaendert    = pyqtSignal(str)

    # Mit beliebigem Python-Objekt
    daten_bereit      = pyqtSignal(object)
```

---

## 3. Signal emittieren

```python
class Sender(QObject):
    zahl_geaendert = pyqtSignal(int)

    def berechne(self):
        ergebnis = 42
        self.zahl_geaendert.emit(ergebnis)   # Signal feuern
```

`emit()` muss mit exakt den Argumenten aufgerufen werden, die bei der Deklaration angegeben wurden.

---

## 4. Signal verbinden

```python
class Empfaenger(QObject):
    def on_zahl_geaendert(self, zahl: int):
        print(f"Neue Zahl: {zahl}")


sender     = Sender()
empfaenger = Empfaenger()

# Verbinden
sender.zahl_geaendert.connect(empfaenger.on_zahl_geaendert)
```

Erlaubte Targets für `connect()`:

```python
sender.signal.connect(empfaenger.methode)   # Methode eines Objekts
sender.signal.connect(freie_funktion)        # freie Funktion
sender.signal.connect(lambda x: print(x))   # Lambda
```

---

## 5. Vollständiges Beispiel: zwei Klassen kommunizieren

```python
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QApplication
import sys


class Temperatur(QObject):
    """Sender: meldet Temperaturänderungen"""
    temperatur_geaendert = pyqtSignal(float)

    def __init__(self):
        super().__init__()
        self._wert = 0.0

    def setze_temperatur(self, wert: float):
        self._wert = wert
        self.temperatur_geaendert.emit(wert)   # Signal feuern


class Anzeige(QObject):
    """Empfänger: reagiert auf Temperaturänderungen"""

    def zeige_temperatur(self, wert: float):
        print(f"Aktuelle Temperatur: {wert}°C")


app        = QApplication(sys.argv)
sensor     = Temperatur()
bildschirm = Anzeige()

# Verbinden — Sensor kennt Anzeige NICHT, nur der äußere Code verdrahtet
sensor.temperatur_geaendert.connect(bildschirm.zeige_temperatur)

sensor.setze_temperatur(21.5)   # → "Aktuelle Temperatur: 21.5°C"
sensor.setze_temperatur(22.0)   # → "Aktuelle Temperatur: 22.0°C"
```

---

## 6. Ein Signal mit mehreren Empfängern verbinden

```python
sender.signal.connect(empfaenger_1.methode)
sender.signal.connect(empfaenger_2.methode)
sender.signal.connect(lambda x: print(x))

sender.signal.emit(99)
# → alle drei werden nacheinander aufgerufen
```

---

## 7. Verbindung trennen

```python
# Genau diese Verbindung trennen
sender.signal.disconnect(empfaenger.methode)

# Alle Verbindungen trennen
sender.signal.disconnect()
```

> **Hinweis:** Lambdas können nicht getrennt werden, da kein Verweis auf das Lambda-Objekt existiert.  
> Wenn `disconnect()` nötig ist, immer eine benannte Methode verwenden.

---

## 8. Signalkette (Signal verbindet sich mit Signal)

Signale können direkt mit anderen Signalen verbunden werden:

```python
class A(QObject):
    signal_a = pyqtSignal(int)

class B(QObject):
    signal_b = pyqtSignal(int)

    def handler(self, wert: int):
        print(f"B empfangen: {wert}")

a = A()
b = B()

a.signal_a.connect(b.signal_b)   # Signal → Signal
b.signal_b.connect(b.handler)    # Signal → Slot

a.signal_a.emit(5)   # → "B empfangen: 5"
```

---

## 9. Häufige Fehler

| Fehler | Ursache | Lösung |
|---|---|---|
| `AttributeError: signal` | `pyqtSignal` im `__init__` deklariert | Als Klassenattribut deklarieren |
| `TypeError` bei `emit()` | Falsche Argumentanzahl oder -typ | Typen in der Deklaration prüfen |
| Slot wird nie aufgerufen | `connect()` vergessen oder Objekt gelöscht | Verbindung prüfen; Objekt an langlebiges Objekt hängen |
| Objekt vorzeitig gelöscht | Nur als lokale Variable gespeichert | An `app` oder ein langlebiges Objekt hängen |

---

## 10. Architektur-Empfehlung

```
View (Sender)          Controller (verdrahtet)      Model / andere View
──────────────         ──────────────────────        ───────────────────
Signal deklarieren  →  connect() aufrufen        →   Slot definieren
emit() aufrufen     →  (automatisch)             →   Slot wird ausgeführt
```

Der **Sender kennt den Empfänger nicht**. Nur der Controller kennt beide und stellt  
die Verbindung her. Dadurch bleiben Klassen austauschbar und testbar.
