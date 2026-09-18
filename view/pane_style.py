"""Shared toolbox button stylesheet for SchemaPane and KernstrukturPane."""

TOOLBOX_STYLE = """
    QToolButton {
        border: 1px solid #aaa;
        border-radius: 6px;
        padding: 6px 2px;
        background: #f5f5f5;
        font-size: 11px;
    }
    QToolButton:hover { background: #dde8ff; border-color: #6699cc; }
    QToolButton:checked {
        background: #4477cc;
        color: white;
        border-color: #2255aa;
    }
"""
