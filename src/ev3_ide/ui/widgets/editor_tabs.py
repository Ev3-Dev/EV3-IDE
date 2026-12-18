from PySide6.QtWidgets import QWidget, QVBoxLayout, QTabWidget, QTextBrowser
from PySide6.QtCore import Qt, Signal, QSize, QEventLoop, QTimer, QEvent
from PySide6.QtGui import QIcon, QShortcut, QKeySequence, QFontDatabase
import posixpath

from ev3_ide.ui.widgets.code_editor import CodeEditor
from ev3_ide.core.resources import resource_path
from ev3_ide.ui.widgets.save_changes_dialog import SaveChangesDialog


class EditorTab(QWidget):
    mark_unsaved = Signal()

    def __init__(self, data):
        super().__init__()

        self.name = data["name"]
        self.path = data["path"]
        self.content = data["content"]
        self.size = data["size"]
        self.mode = data["mode"]
        self.last_time_modified = data["modified"]
        self.executable = data["executable"]
        self.editable = data["editable"]

        self.modified = False
        self.save_in_progress = False

        self.editor = CodeEditor(self.path)
        self.editor.setPlainText(self.content)
        self.editor.setReadOnly(not self.editable)
        self.editor.textChanged.connect(self.on_modification_changed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.editor)

    def on_modification_changed(self):
        if not self.modified:
            self.modified = True
            self.mark_unsaved.emit()


class DocumentationTab(QWidget):
    WHEEL_STEP = 90.0
    MAX_STEP = 90.0
    SMOOTHING = 0.15
    EPSILON = 0.5

    def __init__(self, title, html_path):
        super().__init__()
        self.name = title
        self.browser = QTextBrowser()
        self.browser.setObjectName("documentation_browser")
        self.browser.setOpenExternalLinks(True)
        QFontDatabase.addApplicationFont(resource_path("ui/fonts/IdeMonoV3.ttf"))
        with open(html_path, "r", encoding="utf-8") as file:
            html = file.read()
        with open(resource_path("ui/documentation/style.css"), "r", encoding="utf-8") as file:
            css = file.read()
        if "JetBrains Mono NL" not in QFontDatabase.families():
            print("Font nicht gefunden!")
            css = css.replace("JetBrains Mono NL", QFontDatabase.systemFont(QFontDatabase.FixedFont).family(),)
        self.browser.document().setDefaultStyleSheet(css)
        self.browser.setHtml(html)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.browser)

        self._viewport = self.browser.viewport()
        self._scrollbar = self.browser.verticalScrollBar()
        self._position = float(self._scrollbar.value())
        self._target = self._position
        self._setting_value = False
        self._animating = False

        self._scroll_timer = QTimer(self)
        self._scroll_timer.setTimerType(Qt.PreciseTimer)
        self._scroll_timer.setInterval(16)  # approximately 60 Hz
        self._scroll_timer.timeout.connect(self._scroll_tick)

        self._scrollbar.valueChanged.connect(self._on_value_changed)
        self._scrollbar.sliderPressed.connect(self._on_slider_pressed)
        self._scrollbar.rangeChanged.connect(self._on_range_changed)

        # Wheel events are normally delivered to the viewport, not to this
        # parent widget.  Filter both the browser and its viewport/scrollbar.
        self._viewport.installEventFilter(self)
        self.browser.installEventFilter(self)
        self._scrollbar.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Wheel:
            if watched == self.browser or watched == self._viewport or watched == self._scrollbar:
                if self._handle_wheel(event):
                    event.accept()
                    return True
        return super().eventFilter(watched, event)

    def _handle_wheel(self, event):
        angle_y = event.angleDelta().y()
        pixel_y = event.pixelDelta().y()
        if angle_y == 0 and pixel_y == 0:
            return False

        # Trackpads often provide pixelDelta; mouse wheels provide angleDelta.
        if pixel_y:
            distance = -float(pixel_y)
        else:
            distance = -(angle_y / 120.0) * self.WHEEL_STEP

        if not self._animating:
            self._position = float(self._scrollbar.value())
            self._target = self._position

        self._target = self._clamp(self._target + distance)
        if abs(self._target - self._position) < 0.01:
            return True

        self._animating = True
        if not self._scroll_timer.isActive():
            self._scroll_timer.start()
        return True

    def _clamp(self, value):
        return max(
            float(self._scrollbar.minimum()),
            min(float(self._scrollbar.maximum()), value),
        )

    def _scroll_tick(self):
        remaining = self._target - self._position
        if abs(remaining) <= self.EPSILON:
            self._position = self._target
            self._set_scroll_value()
            self._stop_scroll()
            return

        step = remaining * self.SMOOTHING
        if step > self.MAX_STEP:
            step = self.MAX_STEP
        elif step < -self.MAX_STEP:
            step = -self.MAX_STEP

        self._position += step
        self._set_scroll_value()

    def _set_scroll_value(self):
        value = int(round(self._position))
        value = max(
            self._scrollbar.minimum(),
            min(self._scrollbar.maximum(), value),
        )
        if value == self._scrollbar.value():
            return

        # Prevent valueChanged from being mistaken for a manual scrollbar move.
        self._setting_value = True
        try:
            self._scrollbar.setValue(value)
        finally:
            self._setting_value = False

    def _stop_scroll(self, sync=True):
        self._scroll_timer.stop()
        self._animating = False
        if sync:
            self._position = float(self._scrollbar.value())
            self._target = self._position

    def _on_value_changed(self, value):
        if self._setting_value:
            return
        # A real scrollbar/keyboard change cancels an running animation.
        if self._animating:
            self._stop_scroll(sync=False)
        self._position = float(value)
        self._target = self._position

    def _on_slider_pressed(self):
        self._stop_scroll(sync=False)

    def _on_range_changed(self, _minimum, _maximum):
        self._stop_scroll(sync=False)
        self._position = self._clamp(float(self._scrollbar.value()))
        self._target = self._position



class EditorTabs(QTabWidget):
    save_requested = Signal(str, str)

    def __init__(self):
        super().__init__()
        self.setObjectName("editor_tabs")
        self.setDocumentMode(True)
        self.setTabsClosable(True)
        self.setMovable(True)
        self.setIconSize(QSize(18, 18))
        self.tabCloseRequested.connect(self.close_tab)
        self.pending_close_path = None
        # Shortcuts
        self.close_tab_shortcut = QShortcut(QKeySequence("Ctrl+W"), self)
        self.close_tab_shortcut.activated.connect(self.close_current_tab)
        self.next_tab_shortcut = QShortcut(QKeySequence("Alt+Right"), self)
        self.next_tab_shortcut.activated.connect(self.next_tab)
        self.previous_tab_shortcut = QShortcut(QKeySequence("Alt+Left"), self)
        self.previous_tab_shortcut.activated.connect(self.previous_tab)

    def open_tab(self, data):
        # Datei bereits geöffnet?
        index, tab = self.find_tab(data["path"])
        if tab is not None:
            self.setCurrentIndex(index)
            return
        tab = EditorTab(data)
        tab.mark_unsaved.connect(lambda: self.mark_tab_modified(tab))
        index = self.addTab(tab, tab.name)
        self.setTabToolTip(index, tab.path)
        if not tab.editable:
            self.setTabIcon(index, QIcon(resource_path("ui/icons/lock.svg")))
        self.setCurrentIndex(index)

    def open_doc_tab(self, title, html_path):
        for index in range(self.count()):
            tab = self.widget(index)
            if isinstance(tab, DocumentationTab) and tab.name == title:
                self.setCurrentIndex(index)
                return
        tab = DocumentationTab(title, html_path)
        index = self.addTab(tab, title)
        self.setTabToolTip(index, title)
        self.setTabIcon(index, QIcon(resource_path("ui/icons/documentation.svg")))
        self.setCurrentIndex(index)

    def handle_file_content(self, data):
        self.open_tab(data)

    def focus_tab(self, path):
        index, tab = self.find_tab(path)
        if tab is not None:
            self.setCurrentIndex(index)

    def current_tab(self):
        tab = self.currentWidget()
        if isinstance(tab, EditorTab):
            return tab
        return None

    def current_content(self):
        tab = self.current_tab()
        if tab:
            return tab.editor.toPlainText()
        return None

    def current_path(self):
        tab = self.current_tab()
        if tab:
            return tab.path
        return None

    def get_opened_paths(self):
        paths = []
        for index in range(self.count()):
            tab = self.widget(index)
            if isinstance(tab, EditorTab):
                paths.append(tab.path)
        return paths

    def close_current_tab(self):
        index = self.currentIndex()
        if index >= 0:
            self.close_tab(index)

    def next_tab(self):
        if self.count() == 0:
            return
        index = self.currentIndex()
        next_index = (index + 1) % self.count()
        self.setCurrentIndex(next_index)

    def previous_tab(self):
        if self.count() == 0:
            return
        index = self.currentIndex()
        previous_index = (index - 1) % self.count()
        self.setCurrentIndex(previous_index)

    def find_tab(self, path):
        for index in range(self.count()):
            tab = self.widget(index)
            if isinstance(tab, EditorTab) and tab.path == path:
                return index, tab
        return None, None

    def reset_pending_states(self):
        for index in range(self.count()):
            tab = self.widget(index)
            if isinstance(tab, EditorTab):
                tab.save_in_progress = False

    def mark_tab_modified(self, tab):
        if not isinstance(tab, EditorTab):
            return
        if not tab.editable:
            return
        index = self.indexOf(tab)
        self.setTabText(index, f"{tab.name} *")

    def handle_file_written(self, path):
        index, tab = self.find_tab(path)
        if tab is None:
            return
        # Auf dem Tab das * entfernen
        tab.save_in_progress = False
        tab.modified = False
        self.setTabText(index, tab.name)
        # Schließen, wenn über die MessageBox "Save" gedrückt wurde
        if path != self.pending_close_path:
            return
        self.pending_close_path = None
        self._close_tab(index)

    def update_open_tabs(self, old_path, new_path):
        old_path = posixpath.normpath(old_path)
        new_path = posixpath.normpath(new_path)
        for index in range(self.count()):
            tab = self.widget(index)
            if not isinstance(tab, EditorTab):
                continue
            old_file_path = posixpath.normpath(tab.path)
            # Prüfen, ob die Datei selbst oder ihr übergeordnetes Verzeichnis umbenannt wurde
            if old_file_path == old_path:
                updated_path = new_path
            elif old_file_path.startswith(old_path + "/"):
                relative_path = posixpath.relpath(old_file_path, old_path)
                updated_path = posixpath.join(new_path, relative_path)
            else:
                continue
            # Internen Dateipfad aktualisieren
            tab.path = updated_path
            # Dateinamen und Tooltip aktualisieren
            tab.name = posixpath.basename(updated_path)
            self.setTabToolTip(index, updated_path)
            # Den Editor über den neuen Pfad informieren
            tab.editor.set_path(updated_path)
            # Tab-Titel aktualisieren, ohne den Unsaved-Status zu verlieren
            title = f"{tab.name} *" if tab.modified else tab.name
            self.setTabText(index, title)

    def can_close_all_tabs(self):
        for index in range(self.count()):
            tab = self.widget(index)
            if not isinstance(tab, EditorTab):
                continue
            if not tab.modified:
                continue
            if tab.save_in_progress:
                if not self._wait_until_saved(tab):
                    return False
                continue
            self.setCurrentIndex(index)
            dialog = SaveChangesDialog(tab.name, self)
            dialog.exec()
            result = dialog.get_result()
            if result == "cancel":
                return False
            elif result == "discard":
                continue
            elif result == "save":
                tab.save_in_progress = True
                self.save_requested.emit(tab.path, tab.editor.toPlainText())
                if not self._wait_until_saved(tab):
                    return False
        return True

    def _wait_until_saved(self, tab: EditorTab) -> bool:
        loop = QEventLoop(self)
        timed_out = False
        def on_timeout():
            nonlocal timed_out
            timed_out = True
            loop.quit()
        check_timer = QTimer(self)
        check_timer.setInterval(30)
        check_timer.timeout.connect(lambda: loop.quit() if not tab.save_in_progress else None)
        check_timer.start()
        timeout_timer = QTimer(self)
        timeout_timer.setSingleShot(True)
        timeout_timer.setInterval(8000)
        timeout_timer.timeout.connect(on_timeout)
        timeout_timer.start()
        loop.exec()
        check_timer.stop()
        timeout_timer.stop()
        return (not timed_out) and (not tab.modified)

    def close_tab(self, index):
        if self.pending_close_path is not None:
            return
        tab = self.widget(index)
        if not isinstance(tab, EditorTab):
            self._close_tab(index)
            return
        if tab.save_in_progress:
            return
        if not tab.modified:
            self._close_tab(index)
            return
        dialog = SaveChangesDialog(tab.name, self)
        dialog.exec()
        result = dialog.get_result()
        if result == "cancel":
            return
        if result == "discard":
            self._close_tab(index)
            return
        if result == "save":
            tab.save_in_progress = True
            self.pending_close_path = tab.path
            self.save_requested.emit(tab.path, tab.editor.toPlainText())
            return

    def _close_tab(self, index):
        self.removeTab(index)