from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget
import os
from ev3_ide.core.resources import resource_path


class DocumentationManager(QWidget):
    open_requested = Signal(str, str)  # title, html_path

    def __init__(self, parent=None, documents=None):
        super().__init__(parent)
        self.setObjectName("documentation_manager")

        self.list_frame = QFrame()
        self.list_frame.setObjectName("documentation_list_frame")
        self.list_frame.setAttribute(Qt.WA_StyledBackground, True)
        self.list_frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self.scroll_area = QScrollArea()
        self.scroll_area.setObjectName("documentation_list")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll_area.viewport().setAutoFillBackground(False)

        self.content = QWidget()
        self.content.setObjectName("documentation_content")
        self.content.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(6, 6, 6, 6)
        self.content_layout.setSpacing(6)
        self.scroll_area.setWidget(self.content)

        frame_layout = QVBoxLayout(self.list_frame)
        frame_layout.setContentsMargins(0, 0, 0, 0)
        frame_layout.setSpacing(0)
        frame_layout.addWidget(self.scroll_area)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.list_frame)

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
        while self.content_layout.count():
            item = self.content_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for document in documents:
            self.content_layout.addWidget(self._create_row(document))
        self.content_layout.addStretch(1)

    def _create_row(self, document):
        title = document["title"]
        description = document.get("description", "")
        language = document.get("language", "")
        path = document.get("path", "")

        row = QFrame()
        row.setObjectName("documentation_item")
        row.setMinimumHeight(112)
        row.setAttribute(Qt.WA_StyledBackground, True)
        row.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(10, 8, 10, 8)
        row_layout.setSpacing(10)

        icon_label = self._create_language_icon(document, language)
        row_layout.addWidget(icon_label, 0, Qt.AlignVCenter)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(4)

        title_label = QLabel(title)
        title_label.setObjectName("documentation_title")
        title_label.setWordWrap(True)
        text_layout.addWidget(title_label)
        text_layout.addStretch(1)

        description_label = QLabel(description)
        description_label.setObjectName("documentation_description")
        description_label.setWordWrap(True)
        text_layout.addWidget(description_label)
        text_layout.addStretch(1)

        open_button = QPushButton("Open documentation")
        open_button.setObjectName("documentation_open_button")
        open_button.setFixedSize(140, 24)
        open_button.clicked.connect(lambda _checked=False, title=title, path=path: self.open_requested.emit(title, path))
        text_layout.addWidget(open_button, 0, Qt.AlignLeft)

        row_layout.addLayout(text_layout, 1)
        return row

    @staticmethod
    def _create_language_icon(document, language):
        icon_path = document.get("icon", "")
        if icon_path and (os.path.isfile(icon_path) or icon_path.startswith(":/")):
            icon = QIcon(icon_path)
            if not icon.isNull():
                label = QLabel()
                label.setObjectName("documentation_language_icon")
                label.setFixedSize(36, 36)
                label.setAlignment(Qt.AlignCenter)
                label.setPixmap(icon.pixmap(32, 32))
                return label
        badge = QLabel(document.get("badge", language[:2] or "?"))
        badge.setObjectName("documentation_language_badge")
        badge.setFixedSize(36, 36)
        badge.setAlignment(Qt.AlignCenter)
        return badge
