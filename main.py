"""
ERD Editor — entry point.

Usage:
    python main.py

Dependencies (pip install):
    PyQt6
"""
from __future__ import annotations

import sys

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore    import QTimer
from PyQt6.QtGui     import QFont

from model.erd_model          import ERDModel
from model.elements           import Entity, Attribute, Relationship
from view.main_window         import MainWindow
from controller.erd_controller import ERDController


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("Entity Relationship Editor")
    app.setFont(QFont("Arial", 11))

    # ── MVC Creation ────────────────────────────────────────────────────
    
    # Initialising of the MVC in order of the dependencies =  model -> views -> controller 
    model = ERDModel()
    view  = MainWindow()
    app.controller = ERDController(model, view)

    # show the app
    view.showMaximized()

    # Zoom-to-fit after the first paint cycle
    QTimer.singleShot(100, view.canvas.zoom_to_fit)

    # stop of Qt-event loop after close of application
    sys.exit(app.exec())

if __name__ == "__main__":
    main()

