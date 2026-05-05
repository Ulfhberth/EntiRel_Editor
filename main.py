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
    app.setApplicationName("ERD Editor")
    app.setFont(QFont("Arial", 10))

    # ── MVC wiring ────────────────────────────────────────────────────
    model = ERDModel()
    view  = MainWindow()
    # Attach controller to `app` so Python never garbage-collects it while
    # the event loop is running. A plain local variable can be collected by
    # PyQt6's GC even though it's still in scope, because lambda-based signal
    # connections don't count as strong Python references.
    app.controller = ERDController(model, view)

    # ── Load demo diagram (bypasses undo stack; just for initial state) ─
    #_load_demo(model)

    view.show()

    # Zoom-to-fit after the first paint cycle
    QTimer.singleShot(100, view.canvas.zoom_to_fit)

    sys.exit(app.exec())

if __name__ == "__main__":
    main()

# def _load_demo(model: ERDModel) -> None:
#    """Populate a small e-commerce schema for demonstration."""

    # ── Entities ──────────────────────────────────────────────────────
#    user = Entity(name="User", x=80, y=120)
#    user.attributes = [
#        Attribute(name="id",         data_type="INTEGER", is_primary_key=True,  is_nullable=False),
#        Attribute(name="username",   data_type="VARCHAR", is_nullable=False),
#        Attribute(name="email",      data_type="VARCHAR", is_nullable=False),
#        Attribute(name="created_at", data_type="TIMESTAMP"),
#    ]

#    order = Entity(name="Order", x=380, y=120)
#    order.attributes = [
#        Attribute(name="id",         data_type="INTEGER", is_primary_key=True,  is_nullable=False),
#        Attribute(name="user_id",    data_type="INTEGER", is_foreign_key=True,  is_nullable=False),
#        Attribute(name="total",      data_type="DECIMAL"),
#        Attribute(name="status",     data_type="VARCHAR"),
#        Attribute(name="created_at", data_type="TIMESTAMP"),
#    ]

#    product = Entity(name="Product", x=380, y=390)
#    product.attributes = [
#        Attribute(name="id",    data_type="INTEGER", is_primary_key=True, is_nullable=False),
#        Attribute(name="name",  data_type="VARCHAR", is_nullable=False),
#        Attribute(name="price", data_type="DECIMAL"),
#        Attribute(name="stock", data_type="INTEGER"),
#    ]

#    order_item = Entity(name="OrderItem", x=680, y=255)
#    order_item.attributes = [
#        Attribute(name="id",         data_type="INTEGER", is_primary_key=True, is_nullable=False),
#        Attribute(name="order_id",   data_type="INTEGER", is_foreign_key=True, is_nullable=False),
#        Attribute(name="product_id", data_type="INTEGER", is_foreign_key=True, is_nullable=False),
#        Attribute(name="quantity",   data_type="INTEGER"),
#        Attribute(name="unit_price", data_type="DECIMAL"),
#    ]

#    for entity in (user, order, product, order_item):
#        model.add_entity(entity)

    # ── Relationships ─────────────────────────────────────────────────
#    rels = [
#        Relationship(name="places",      source_id=user.id,    target_id=order.id,
#                     source_cardinality="1", target_cardinality="N"),
#        Relationship(name="contains",    source_id=order.id,   target_id=order_item.id,
#                     source_cardinality="1", target_cardinality="N"),
#        Relationship(name="included_in", source_id=product.id, target_id=order_item.id,
#                     source_cardinality="1", target_cardinality="N"),
#    ]
#    for rel in rels:
#        model.add_relationship(rel)


