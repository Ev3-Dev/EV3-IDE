import ctypes
from ctypes import wintypes

from PySide6.QtWidgets import QMainWindow, QVBoxLayout, QWidget, QSplitter, QPushButton, QFrame
from PySide6.QtCore import Qt, Signal, QPoint, QEvent, QTimer
from PySide6.QtGui import QIcon

from ev3_ide.core.resources import resource_path
from ev3_ide.ui.widgets.toolbar import IDETitleBar
from ev3_ide.ui.widgets.left_sidebar import LeftSidebar
from ev3_ide.ui.widgets.editor_tabs import EditorTabs
from ev3_ide.ui.widgets.editor_area import EditorArea
from ev3_ide.ui.widgets.bottom_tabs import BottomTabs

from ev3_ide.core.ev3_handler import EV3Handler
from ev3_ide.ui.widgets.notification import NotificationManager


WM_NCHITTEST = 0x0084
WM_NCCALCSIZE = 0x0083
WM_NCLBUTTONDOWN = 0x00A1

HTCLIENT = 1
HTCAPTION = 2

HTLEFT = 10
HTRIGHT = 11
HTTOP = 12
HTTOPLEFT = 13
HTTOPRIGHT = 14
HTBOTTOM = 15
HTBOTTOMLEFT = 16
HTBOTTOMRIGHT = 17

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020


class MSG(ctypes.Structure):
    _fields_ = [("hwnd", ctypes.c_void_p), ("message", wintypes.UINT), ("wParam", wintypes.WPARAM), ("lParam", wintypes.LPARAM), ("time", wintypes.DWORD), ("pt_x", ctypes.c_long), ("pt_y", ctypes.c_long),]

class RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG), ("right", wintypes.LONG), ("bottom", wintypes.LONG),]

class NCCALCSIZE_PARAMS(ctypes.Structure):
    _fields_ = [("rgrc", RECT * 3), ("lppos", ctypes.c_void_p),]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", wintypes.DWORD),]


user32 = ctypes.windll.user32

MonitorFromWindow = user32.MonitorFromWindow
MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD,]
MonitorFromWindow.restype = wintypes.HMONITOR

GetMonitorInfoW = user32.GetMonitorInfoW
GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO),]
GetMonitorInfoW.restype = wintypes.BOOL

MONITOR_DEFAULTTONEAREST = 2

SetWindowPos = user32.SetWindowPos
SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT,]
SetWindowPos.restype = wintypes.BOOL


class MainWindow(QMainWindow):
    run_requested      = Signal()
    stop_requested     = Signal()
    upload_requested   = Signal()
    sync_requested     = Signal()
    file_open_requested = Signal(str)
    command_entered    = Signal(str)

    RESIZE_BORDER = 8

    def __init__(self, app, theme_manager):
        super().__init__()
        self.setObjectName("main_window")
        self.setWindowIcon(QIcon(resource_path("ui/icons/ide_logo.svg")))
        self.setMinimumSize(700, 450)

        self.ev3_connected = False
        self._pending_run_path = None

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root_content = QVBoxLayout()
        root_content.setContentsMargins(5, 2, 5, 5)

        # Toolbar
        self.title_bar = IDETitleBar(self)
        self.title_bar.minimize_button.clicked.connect(self.showMinimized)
        self.title_bar.maximize_button.clicked.connect(self.toggle_maximized)
        self.title_bar.close_button.clicked.connect(self.close)
        root.addWidget(self.title_bar)

        root.addLayout(root_content)

        # Haupt-Splitter
        main_splitter = QSplitter(Qt.Orientation.Horizontal)
        main_splitter.setHandleWidth(5)
        main_splitter.splitterMoved.connect(lambda pos, index: self.update_splitter_handle(main_splitter))
        root_content.addWidget(main_splitter, stretch=1)

        # Linke Sidebar
        self.left_sidebar = LeftSidebar()
        main_splitter.addWidget(self.left_sidebar)

        # Mitte: Editor + Konsole
        center_splitter = QSplitter(Qt.Orientation.Vertical)
        center_splitter.setHandleWidth(5)
        center_splitter.splitterMoved.connect(lambda pos, index: self.update_splitter_handle(center_splitter))
        self.editor_tabs = EditorTabs()
        self.editor_area = EditorArea(self.editor_tabs)
        self.editor_area.welcome_page.open_files_requested.connect(lambda: self.left_sidebar.dropdown.setCurrentIndex(0))
        self.editor_area.welcome_page.open_ev3_state_requested.connect(lambda: self.left_sidebar.dropdown.setCurrentIndex(1))
        self.editor_area.welcome_page.open_documentation_requested.connect(lambda: self.left_sidebar.dropdown.setCurrentIndex(2))
        self.bottom_tabs = BottomTabs()
        self.bottom_tabs.command_entered.connect(self.command_entered)
        center_splitter.addWidget(self.editor_area)
        center_splitter.addWidget(self.bottom_tabs)
        center_splitter.setSizes([600, 200])
        main_splitter.addWidget(center_splitter)

        main_splitter.setSizes([100, 1200])

        self.showMaximized()

        # Widget-Signals
        self.ev3_handler = EV3Handler()
        self.ev3_handler.start_session()

        self.notification_manager = NotificationManager(self)

        self.ev3_handler.ev3_connected.connect(self.handle_ev3_connected)
        self.ev3_handler.ev3_disconnected.connect(self.handle_ev3_disconnected)
        self.ev3_handler.directory_updated.connect(self.left_sidebar.update_directory)
        self.ev3_handler.file_loaded.connect(self.open_editor_tab)
        self.ev3_handler.file_written.connect(self.editor_tabs.handle_file_written)
        self.ev3_handler.battery_updated.connect(self.title_bar.set_battery_state)
        self.ev3_handler.notification.connect(self.handle_notification)
        self.ev3_handler.file_deleted.connect(self.handle_file_deleted)
        self.ev3_handler.directory_deleted.connect(self.handle_directory_deleted)
        self.ev3_handler.renamed.connect(self.handle_renamed)
        self.ev3_handler.finish_compilation.connect(self.handle_finish_compilation)
        self.ev3_handler.compiler_output.connect(self.bottom_tabs.console.process_compiler_output)

        self.ev3_handler.start_output.connect(self.handle_start_output)
        self.ev3_handler.output_received.connect(self.handle_output)
        self.ev3_handler.process_finished.connect(self.handle_process_finished)
        self.ev3_handler.file_write_failed.connect(self.handle_file_write_failed)

        self.editor_tabs.save_requested.connect(self.ev3_handler.save_file)
        self.editor_tabs.currentChanged.connect(self.update_toolbar)

        self.left_sidebar.item_clicked.connect(self.handle_left_clicked)
        self.left_sidebar.back_requested.connect(self.handle_files_widget_back)
        self.left_sidebar.home_requested.connect(self.handle_files_home)
        self.left_sidebar.refresh_requested.connect(self.handle_files_refresh)
        self.left_sidebar.create_file_requested.connect(self.ev3_handler.create_file)
        self.left_sidebar.create_directory_requested.connect(self.ev3_handler.create_directory)
        self.left_sidebar.delete_file_requested.connect(self.handle_delete_file)
        self.left_sidebar.delete_directory_requested.connect(self.handle_delete_directory)
        self.left_sidebar.rename_requested.connect(self.handle_rename)
        self.left_sidebar.run_requested.connect(self.run_program)
        self.left_sidebar.compile_requested.connect(self.compile_path)
        self.left_sidebar.documentation_open_requested.connect(self.open_documentation)

        # Shortcuts
        self.title_bar.run_requested.connect(self.run_current_file)
        self.title_bar.save_requested.connect(self.save_current_file)
        self.title_bar.compile_requested.connect(self.compile_current_file)
        self.title_bar.stop_requested.connect(self.ev3_handler.stop_program)

    # Shortcut-Funktionen
    def run_current_file(self):
        tab = self.editor_tabs.current_tab()
        if tab is None:
            return
        if not (tab.path.lower().endswith(".py") or tab.executable or tab.path.lower().endswith(".cpp")):
            return
        if tab.save_in_progress:
            return
        self.save_current_file()
        if tab.path.lower().endswith(".py") or tab.executable:
            self._pending_run_path = None
            self.ev3_handler.run_program(tab.path)
        else:
            self._pending_run_path = tab.path + ".out"
            self.title_bar.compile_button.setEnabled(False)
            self.left_sidebar.files_widget.right_click_menu.compile_button.setEnabled(False)
            self.ev3_handler.compile_file(tab.path)

    def run_program(self, path):
        self.ev3_handler.run_program(path)

    def save_current_file(self):
        tab = self.editor_tabs.current_tab()
        if tab is None:
            return
        if not tab.editable:
            return
        if tab.save_in_progress:
            return
        tab.save_in_progress = True
        self.ev3_handler.save_file(tab.path, tab.editor.toPlainText())

    def compile_path(self, path):
        self.bottom_tabs.console.clear()
        self.title_bar.compile_button.setEnabled(False)
        self.left_sidebar.files_widget.right_click_menu.compile_button.setEnabled(False)
        self.ev3_handler.compile_file(path)

    def compile_current_file(self):
        self.bottom_tabs.console.clear()
        tab = self.editor_tabs.current_tab()
        if tab is None:
            return
        if tab.save_in_progress:
            return
        self.save_current_file()
        self.title_bar.compile_button.setEnabled(False)
        self.left_sidebar.files_widget.right_click_menu.compile_button.setEnabled(False)
        self.ev3_handler.compile_file(tab.path)

    def handle_finish_compilation(self, success):
        if self._pending_run_path:
            target_path = self._pending_run_path
            self._pending_run_path = None
            if success:
                self.ev3_handler.run_program(target_path)
            else:
                self.update_toolbar_fallback()
                self.left_sidebar.files_widget.right_click_menu.compile_button.setEnabled(True)
        else:
            self.update_toolbar_fallback()
            self.left_sidebar.files_widget.right_click_menu.compile_button.setEnabled(True)

    # Code-Editor-Logik
    def handle_left_clicked(self, data):
        if data["type"] == "file":
            if data["path"] in self.editor_tabs.get_opened_paths():
                self.editor_tabs.focus_tab(data["path"])
                return
            self.ev3_handler.get_file(data)
        else:
            self.ev3_handler.list_dir(data["path"])

    def open_editor_tab(self, data):
        self.editor_tabs.handle_file_content(data)

    def handle_files_widget_back(self):
        self.ev3_handler.go_back()

    def handle_files_home(self):
        self.ev3_handler.go_home()

    def handle_files_refresh(self):
        self.ev3_handler.refresh()

    def handle_delete_file(self, path):
        self.ev3_handler.delete_file(path)

    def handle_delete_directory(self, path):
        self.ev3_handler.delete_directory(path)

    def handle_rename(self, old_path, new_path, old_name, new_name):
        self.ev3_handler.rename(old_path, new_path, old_name, new_name)

    def handle_file_deleted(self, path):
        opened_paths = self.editor_tabs.get_opened_paths()
        for p in opened_paths:
            if p == path:
                i, tab = self.editor_tabs.find_tab(path)
                self.editor_tabs._close_tab(i)
                return

    def handle_directory_deleted(self, path):
        pass

    def handle_renamed(self, old_path, new_path):
        self.editor_tabs.update_open_tabs(old_path, new_path)
        index, tab = self.editor_tabs.find_tab(new_path)
        self.title_bar.update_toolbar(tab)

    def handle_notification(self, data):
        self.notification_manager.show(notification_type=data["type"], title=data["title"], message=data["message"])

    def handle_start_output(self):
        self.bottom_tabs.console.clear()
        self.title_bar.switch_to_stop_button()
        self.left_sidebar.files_widget.right_click_menu.run_button.setEnabled(False)

    def handle_output(self, output):
        self.bottom_tabs.console.append_line(output, "output")

    def handle_process_finished(self, exit_code):
        self.bottom_tabs.console.append_line(f"\nProcess finished with exit code {exit_code}", "success" if exit_code == 0 else "error")
        self.title_bar.switch_to_run_button()
        self.update_toolbar_fallback()
        self.left_sidebar.files_widget.right_click_menu.run_button.setEnabled(True)
        self.left_sidebar.files_widget.right_click_menu.compile_button.setEnabled(True)

    def update_toolbar(self):
        tab = self.editor_tabs.current_tab()
        self.title_bar.update_toolbar(tab)

    def update_toolbar_fallback(self):
        if self.editor_tabs.get_opened_paths():
            tab = self.editor_tabs.current_tab()
            self.title_bar.update_toolbar(tab)
        else:
            self.title_bar.save_button.setEnabled(False)
            self.title_bar.run_button.setEnabled(False)
            self.title_bar.compile_button.setEnabled(False)

    def handle_ev3_connected(self):
        self.title_bar.set_connection_state("• Connected")
        self.left_sidebar.files_widget.ev3_connected()
        self.bottom_tabs.terminal.setReadOnly(False)

    def handle_ev3_disconnected(self):
        if not self.ev3_connected:
            return
        self.ev3_connected = False
        self.ev3_handler.stop()
        self.editor_tabs.reset_pending_states()
        self.title_bar.set_connection_state("• Disconnected")
        self.left_sidebar.files_widget.ev3_disconnected()
        self.bottom_tabs.terminal.setReadOnly(True)
        self.notification_manager.show("EV3 Disconnected", "Connection to the EV3 was lost.", "warning")

    def handle_file_write_failed(self, remote_path):
        index, tab = self.editor_tabs.find_tab(remote_path)
        if tab is not None:
            tab.save_in_progress = False
            print(tab.editor.toPlainText())

    def open_documentation(self, title, html_path):
        self.editor_tabs.open_doc_tab(title, html_path)

    def close_popups(self):
        self.left_sidebar.dropdown.popup.hide()
        self.left_sidebar.files_widget.new_menu.hide()
        self.left_sidebar.files_widget.right_click_menu.close_menu()
        self.left_sidebar.files_widget.cancel_inline_input()
        self.left_sidebar.files_widget.cancel_rename_edit()

    # MainWindow-Funktionen
    def update_splitter_handle(self, splitter):
        sizes = splitter.sizes()
        if 0 in sizes:
            splitter.setHandleWidth(0)
        else:
            splitter.setHandleWidth(5)

    def _refresh_button_state(self):
        button = self.title_bar.maximize_button
        button.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, False)
        button.update()

    def toggle_maximized(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self.update_maximize_icon()
        QTimer.singleShot(0, self._refresh_button_state)

    def update_maximize_icon(self):
        if self.isMaximized():
            self.title_bar.set_maximize_icon("window_restore")
        else:
            self.title_bar.set_maximize_icon("window_maximize")

    def _refresh_window_frame(self):
        hwnd = wintypes.HWND(int(self.winId()))
        SetWindowPos(hwnd, None, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.WindowStateChange:
            self.update_maximize_icon()
            QTimer.singleShot(0, self._refresh_window_frame)
        super().changeEvent(event)

    def nativeEvent(self, eventType, message):
        if eventType != "windows_generic_MSG":
            return super().nativeEvent(eventType, message)
        msg = MSG.from_address(message.__int__())

        if msg.message == WM_NCLBUTTONDOWN:
            if msg.wParam == HTCAPTION:
                self.close_popups()

        # Title-Bar
        if msg.message == WM_NCCALCSIZE and msg.wParam:
            params = NCCALCSIZE_PARAMS.from_address(msg.lParam)
            rect = params.rgrc[0]
            if self.isMaximized():
                monitor = MonitorFromWindow(wintypes.HWND(int(self.winId())), MONITOR_DEFAULTTONEAREST,)
                info = MONITORINFO()
                info.cbSize = ctypes.sizeof(MONITORINFO)
                if GetMonitorInfoW(monitor, ctypes.byref(info)):
                    work = info.rcWork
                    rect.left = work.left
                    rect.top = work.top
                    rect.right = work.right
                    rect.bottom = work.bottom
            return True, 0

        # Resizing
        if msg.message == WM_NCHITTEST:
            global_x = ctypes.c_short(msg.lParam & 0xFFFF).value
            global_y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value

            local = self.mapFromGlobal(QPoint(global_x, global_y))

            x = local.x()
            y = local.y()

            width = self.width()
            height = self.height()

            border = self.RESIZE_BORDER

            if not self.isMaximized():
                left = x < border
                right = x >= width - border
                top = y < border
                bottom = y >= height - border
                if top and left:
                    return True, HTTOPLEFT
                if top and right:
                    return True, HTTOPRIGHT
                if bottom and left:
                    return True, HTBOTTOMLEFT
                if bottom and right:
                    return True, HTBOTTOMRIGHT
                if left:
                    return True, HTLEFT
                if right:
                    return True, HTRIGHT
                if top:
                    return True, HTTOP
                if bottom:
                    return True, HTBOTTOM

            if 0 <= y < self.title_bar.height():
                widget = self.childAt(x, y)
                if isinstance(widget, QPushButton) or isinstance(widget, QFrame):
                    return True, HTCLIENT
                return True, HTCAPTION
            return True, HTCLIENT

        return super().nativeEvent(eventType, message)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "notification_manager"):
            self.notification_manager.reposition(False)

    def closeEvent(self, event):
        if self.editor_tabs.can_close_all_tabs():
            self.ev3_handler.stop()
            event.accept()
        else:
            event.ignore()