import os

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QAbstractItemView, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget
from ev3_ide.core.resources import resource_path


class DocumentationManager(QWidget):
    open_requested = Signal(str, str)  # title, html_path

    def __init__(self, parent=None, documents=None):
        super().__init__(parent)
        self.setObjectName("documentation_manager")

        self.list_widget = QListWidget()
        self.list_widget.viewport().setStyleSheet("background: transparent;")
        self.list_widget.setObjectName("documentation_list")
        self.list_widget.setFrameShape(QFrame.NoFrame)
        self.list_widget.setSelectionMode(QAbstractItemView.NoSelection)
        self.list_widget.setSpacing(4)
        self.list_widget.setContentsMargins(0, 0, 0, 0)
        self.list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.list_widget.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.list_widget)

        self.set_documents(documents if documents is not None else self.default_documents())

    @staticmethod
    def default_documents():
        return [
            {
                "title": "ev3dev.h",
                "description": "C++ API for ev3dev motors, sensors, LEDs and buttons.",
                "language": "C++",
                "badge": "C++",
                "path": resource_path("ui/documentation/ev3dev.html"),
                "icon": resource_path("ui/icons/cpp.svg"),
            },
            {
                "title": "lvgl.h",
                "description": "C++ interface for LVGL graphics and UI components.",
                "language": "C++",
                "badge": "C++",
                "path": resource_path("ui/documentation/lvgl.html"),
                "icon": resource_path("ui/icons/cpp.svg"),
            },
            {
                "title": "ev3_gui.h",
                "description": "Simplified C++ LVGL implementation with less boilerplate code.",
                "language": "C++",
                "badge": "C++",
                "path": resource_path("ui/documentation/ev3_gui.html"),
                "icon": resource_path("ui/icons/cpp.svg"),
            },
            {
                "title": "ev3dev2 (python)",
                "description": "Python API for ev3dev devices and sensors.",
                "language": "Python",
                "badge": "Py",
                "path": resource_path("ui/documentation/ev3dev2.html"),
                "icon": resource_path("ui/icons/python.svg"),
            },
        ]

    def set_documents(self, documents):
        self.list_widget.clear()
        for document in documents:
            self._add_document(document)

    def _add_document(self, document):
        title = document["title"]
        description = document.get("description", "")
        language = document.get("language", "")
        path = document.get("path", "")

        row = QFrame()
        row.setObjectName("documentation_item")
        row.setAttribute(Qt.WA_StyledBackground, True)
        row.setMinimumHeight(112)

        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(10, 8, 10, 8)
        row_layout.setSpacing(10)

        icon_label = self._create_language_icon(document, language)
        row_layout.addWidget(icon_label, 0, Qt.AlignTop)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(4)

        title_label = QLabel(title)
        title_label.setObjectName("documentation_title")
        title_label.setWordWrap(True)
        text_layout.addWidget(title_label)

        description_label = QLabel(description)
        description_label.setObjectName("documentation_description")
        description_label.setWordWrap(True)
        text_layout.addWidget(description_label)

        open_button = QPushButton("Open documentation")
        open_button.setObjectName("documentation_open_button")
        open_button.setFixedSize(140, 22)
        open_button.clicked.connect(lambda _checked=False, title=title, path=path: self.open_requested.emit(title, path))
        text_layout.addWidget(open_button, 0, Qt.AlignLeft)

        row_layout.addLayout(text_layout, 1)

        item = QListWidgetItem()
        item.setFlags(Qt.ItemIsEnabled)
        item.setSizeHint(QSize(240, 112))
        self.list_widget.addItem(item)
        self.list_widget.setItemWidget(item, row)

    @staticmethod
    def _create_language_icon(document, language):
        icon_path = document.get("icon", "")
        if icon_path and (os.path.isfile(icon_path) or icon_path.startswith(":/")):
            icon = QIcon(icon_path)
            if not icon.isNull():
                label = QLabel()
                label.setObjectName("documentation_language_icon")
                label.setProperty("language", language.lower())
                label.setFixedSize(36, 36)
                label.setAlignment(Qt.AlignCenter)
                label.setPixmap(icon.pixmap(32, 32))
                return label

        badge = QLabel(document.get("badge", language[:2] or "?"))
        badge.setObjectName("documentation_language_badge")
        badge.setProperty("language", language.lower())
        badge.setFixedSize(36, 36)
        badge.setAlignment(Qt.AlignCenter)
        return badge
