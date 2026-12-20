from PySide6.QtGui import QPainter, QColor, QRadialGradient
from PySide6.QtWidgets import QStackedWidget, QWidget, QHBoxLayout, QVBoxLayout, QPushButton, QLabel, QStyleOption, QStyle
from PySide6.QtCore import Qt, Signal, QPointF


class WelcomePage(QWidget):
    open_files_requested = Signal()
    open_ev3_state_requested = Signal()
    open_documentation_requested = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("welcome_page")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        title_label = QLabel("EV3-IDE")
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_label.setObjectName("welcome_title")

        explanation_label = QLabel("Click on a file to open it in the editor.")
        explanation_label.setObjectName("welcome_explanation")
        explanation_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        ev3_files_button = QPushButton("Show EV3 Files")
        ev3_files_button.setObjectName("ev3_files_button")
        ev3_files_button.setFixedSize(140, 30)
        ev3_files_button.clicked.connect(self.open_files_requested)
        ev3_state_button = QPushButton("Show EV3 State")
        ev3_state_button.setObjectName("ev3_state_button")
        ev3_state_button.setFixedSize(140, 30)
        ev3_state_button.clicked.connect(self.open_ev3_state_requested)
        documentation_button = QPushButton("Show Documentation")
        documentation_button.setObjectName("documentation_button")
        documentation_button.setFixedSize(140, 30)
        documentation_button.clicked.connect(self.open_documentation_requested)

        buttons_layout = QHBoxLayout()
        buttons_layout.setSpacing(5)
        buttons_layout.addWidget(ev3_files_button)
        buttons_layout.addWidget(ev3_state_button)
        buttons_layout.addWidget(documentation_button)

        layout = QVBoxLayout(self)
        layout.setSpacing(0)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title_label)
        layout.addSpacing(3)
        layout.addWidget(explanation_label)
        layout.addSpacing(20)
        layout.addLayout(buttons_layout)


class EditorArea(QStackedWidget):
    def __init__(self, editor_tabs):
        super().__init__()
        self.editor_tabs = editor_tabs
        self.welcome_page = WelcomePage()

        self.addWidget(self.welcome_page)   # Index 0
        self.addWidget(self.editor_tabs)    # Index 1

        self.editor_tabs.tab_count_changed.connect(self._update_page)
        self._update_page(self.editor_tabs.count())

    def _update_page(self, count):
        self.setCurrentWidget(self.editor_tabs if count > 0 else self.welcome_page)