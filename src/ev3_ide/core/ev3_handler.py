import threading
import paramiko
import stat
import posixpath
import queue
import time
import subprocess
import tempfile
import os
import shlex
from PySide6.QtCore import QObject, Signal

from ev3_ide.core.ev3_paths import PROTECTED_PATHS, PROTECTED_FILES
from ev3_ide.core.resources import resource_path


class ProcessWorker(QObject):
    start_output = Signal()
    output_received = Signal(str)
    process_finished = Signal(int)
    notification = Signal(dict)
    disconnected = Signal()

    PID_FILE = "/tmp/ev3_ide_current.pid"

    def __init__(self, ssh):
        super().__init__()
        self.ssh = ssh
        self.transport = ssh.get_transport()
        self.queue = queue.Queue()
        self.stop_event = threading.Event()
        self.channel = None
        self._stop_requested = False
        self._disconnect_emitted = False

    def is_connected(self):
        return self.transport is not None and self.transport.is_active()

    def _check_disconnect(self, exc=None):
        is_lost = (not self.is_connected()) or isinstance(exc, (paramiko.SSHException, EOFError, TimeoutError, OSError))
        if is_lost and not self._disconnect_emitted:
            self._disconnect_emitted = True
            self.disconnected.emit()
        return is_lost

    def start_process(self, remote_path):
        self.queue.put(("start", remote_path))

    def stop_process(self):
        self.queue.put(("stop", None))

    def stop(self):
        self.stop_event.set()

    def run(self):
        while not self.stop_event.is_set():
            try:
                if not self.is_connected():
                    self._check_disconnect()
                    break
                task, data = self.queue.get(timeout=0.05)
                if task == "start":
                    self._start_process(data)
                elif task == "stop":
                    self._stop_process()
            except queue.Empty:
                pass
            self._check_output()
        if self.is_connected():
            self._stop_process()
        if self.channel:
            try:
                self.channel.close()
            except Exception:
                pass
            self.channel = None

    def _start_process(self, remote_path):
        if self.channel and not self.channel.exit_status_ready():
            self.notification.emit({"type": "error", "title": "Cannot run", "message": "Another program is already running"})
            return
        if not self.is_connected():
            self._check_disconnect()
            return
        try:
            if not self.transport or not self.transport.is_active():
                self.notification.emit({"type": "error", "title": "Cannot run", "message": "Lost connection to EV3"})
                return
            while not self.queue.empty():
                try:
                    self.queue.get_nowait()
                except queue.Empty:
                    break
            self.channel = self.transport.open_session()
            if remote_path.lower().endswith(".py"):
                # command = f"python3 {shlex.quote(remote_path)}"
                target_cmd = f"brickrun -r -- python3 -u {shlex.quote(remote_path)}"
            else:
                # command = f"exec {shlex.quote(remote_path)}"
                target_cmd = f"brickrun -r -- {shlex.quote(remote_path)}"
            command = (
                f"sh -c '"
                f"rm -f {self.PID_FILE}; "
                f"echo $$ > {self.PID_FILE}; "
                f"trap \"rm -f {self.PID_FILE}\" EXIT INT TERM; "
                f"{target_cmd}"
                f"'"
            )
            self.start_output.emit()
            self.channel.exec_command(command)
            self._stop_requested = False
        except Exception as e:
            if not self._check_disconnect(e):
                self.notification.emit({"type": "error", "title": "Cannot run", "message": f"Couldn't start program: {e}"})
            self.channel = None

    def _check_output(self):
        if not self.channel:
            return
        try:
            while self.channel.recv_ready():
                data = self.channel.recv(4096)
                if not data:
                    break
                self.output_received.emit(data.decode("utf-8", errors="replace"))
            while self.channel.recv_stderr_ready():
                data = self.channel.recv_stderr(4096)
                if not data:
                    break
                self.output_received.emit(data.decode("utf-8", errors="replace"))
            if self.channel.exit_status_ready():
                exit_code = self.channel.recv_exit_status()
                while self.channel.recv_ready():
                    data = self.channel.recv(4096)
                    if data:
                        self.output_received.emit(data.decode("utf-8", errors="replace"))
                while self.channel.recv_stderr_ready():
                    data = self.channel.recv_stderr(4096)
                    if data:
                        self.output_received.emit(data.decode("utf-8", errors="replace"))
                self.channel.close()
                self.channel = None
                if not self.is_connected():
                    self._check_disconnect()
                self.process_finished.emit(exit_code)
        except Exception as e:
            if not self._check_disconnect(e):
                self.notification.emit({"type": "error", "title": "Execution error", "message": f"An error occurred during execution: {e}"})
            if self.channel:
                try:
                    self.channel.close()
                except Exception:
                    pass
                self.channel = None
            self.process_finished.emit(-1)

    def _stop_process(self):
        if self._stop_requested:
            return
        if not self.channel or self.channel.exit_status_ready():
            return
        self._stop_requested = True
        if not self.is_connected():
            self._check_disconnect()
            self.channel = None
            self.process_finished.emit(-1)
            return
        try:
            kill_channel = self.transport.open_session()
            cleanup_cmd = (
                f"if [ -f {self.PID_FILE} ]; then "
                f"  SH_PID=$(cat {self.PID_FILE}); "
                f"  BRICK_PID=$(pgrep -P $SH_PID); "
                f"  if [ -n \"$BRICK_PID\" ]; then "
                f"    pkill -15 -P $BRICK_PID 2>/dev/null; kill -15 $BRICK_PID 2>/dev/null; "
                f"    sleep 0.4; "
                f"    pkill -9 -P $BRICK_PID 2>/dev/null; kill -9 $BRICK_PID 2>/dev/null; "
                f"  fi; "
                f"  kill -9 $SH_PID 2>/dev/null; "
                f"  rm -f {self.PID_FILE}; "
                f"fi; "
                # f"for m in /sys/class/tacho-motor/motor*/command; do echo reset > \"$m\" 2>/dev/null; done"
            )
            kill_channel.exec_command(cleanup_cmd)
            kill_channel.recv_exit_status()
            kill_channel.close()
        except Exception as e:
            if not self._check_disconnect(e):
                self.notification.emit({"type": "error", "title": "Stop error", "message": f"Couldn't stop program: {e}"})


class Compiler:
    @staticmethod
    def _log(command, result):
        log_dir = os.path.join(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()), "EV3-IDE")
        os.makedirs(log_dir, exist_ok=True)
        with open(os.path.join(log_dir, "compile.log"), "a", encoding="utf-8", errors="replace") as f:
            f.write("=" * 70 + "\n")
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "\n")
            f.write("command: " + subprocess.list2cmdline(command) + "\n")
            f.write(f"returncode: {result.returncode}\n")
            f.write("--- stdout ---\n" + result.stdout + "\n")
            f.write("--- stderr ---\n" + result.stderr + "\n")

    def compile(self, source_path, output_path):
        compiler_exe = os.path.normpath(resource_path("core/compiler/toolchain/bin/arm-unknown-linux-gnueabi-g++.exe"))
        env = os.environ.copy()
        env["PATH"] = os.path.dirname(compiler_exe) + os.pathsep + env.get("PATH", "")
        include_dir = resource_path("core/compiler/sdk/include")
        lib_dir = resource_path("core/compiler/sdk/lib")
        lvgl_dir = resource_path("core/compiler/sdk/include/lvgl")
        lvgl_src = resource_path("core/compiler/sdk/include/lvgl/src")
        command = [
            compiler_exe,
            "-std=c++17",
            "-mcpu=arm926ej-s",
            "-mtune=arm926ej-s",
            "-mfloat-abi=soft",
            "-O2",
            "-s",
            "-ffunction-sections",
            "-fdata-sections",
            "-pthread",
            "-static-libstdc++",
            "-static-libgcc",
            f"-I{include_dir}",
            f"-I{lvgl_dir}",
            f"-I{lvgl_src}",
            f"-L{lib_dir}",
            source_path,
            "-o",
            output_path,
            "-Wl,--gc-sections",
            "-Wl,--start-group",
            "-lev3dev",
            "-lev3_gui",
            "-llvgl",
            "-lgcc",
            "-lgcc_eh",
            "-Wl,--end-group",
        ]
        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        try:
            result = subprocess.run(command, env=env, cwd=os.path.dirname(source_path), stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", **kwargs)
            if result.returncode != 0:
                self._log(command, result)
            return {"success": result.returncode == 0, "stdout": result.stdout, "stderr": result.stderr, "returncode": result.returncode}
        except Exception as e:
            return {"success": False, "stdout": "", "stderr": str(e), "returncode": -1}


class SFTPWorker(QObject):
    directory_updated = Signal(list)
    file_loaded = Signal(dict)
    file_written = Signal(str)
    file_write_failed = Signal(str)
    battery_updated = Signal(dict)
    file_created = Signal(str)
    directory_created = Signal(str)
    file_deleted = Signal(str)
    directory_deleted = Signal(str)
    renamed = Signal(str, str)

    output_received = Signal(str)
    process_finished = Signal(int)
    notification = Signal(dict)

    finish_compilation = Signal(bool)
    compiler_output = Signal(dict)

    disconnected = Signal()

    def __init__(self, sftp):
        super().__init__()
        self.sftp = sftp
        self.queue = queue.Queue()
        self.compiler = Compiler()
        self.stop_event = threading.Event()
        self.current_path = "/home/robot"
        self.is_compiling = False
        self._disconnect_emitted = False

    def enqueue(self, function, *args):
        self.queue.put((function, args))

    def is_connected(self):
        if self.sftp is None:
            return False
        channel = self.sftp.get_channel()
        if channel is None or channel.closed:
            return False
        transport = channel.get_transport()
        return transport is not None and transport.is_active()

    def _check_disconnect(self, exc=None) -> bool:
        is_lost = (not self.is_connected()) or isinstance(exc, (paramiko.SSHException, EOFError, TimeoutError, OSError))
        if is_lost and not self._disconnect_emitted:
            self._disconnect_emitted = True
            self.disconnected.emit()
        return is_lost

    def run(self):
        self.get_battery()
        last_battery_check = time.monotonic()
        while not self.stop_event.is_set():
            now = time.monotonic()
            if now - last_battery_check >= 10:
                self.get_battery()
                last_battery_check = now
            try:
                function, args = self.queue.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                function(*args)
            except Exception as e:
                self.notification.emit({"type": "error", "title": "Cannot run task", "message": str(e)})
            finally:
                self.queue.task_done()

    def stop(self):
        self.stop_event.set()
        if self.sftp is not None:
            self.sftp.close()
            self.sftp = None

    # -------- SFTP-Aktionen --------

    def _is_protected(self, path):
        path = path.strip()
        if path in PROTECTED_FILES:
            return True
        for protected_path in PROTECTED_PATHS:
            if path == protected_path or path.startswith(protected_path + "/"):
                return True
        return False

    def validate_name(self, name):
        if not name:
            return False, "The name cannot be empty."
        if not name.strip():
            return False, "The name cannot consist only of whitespace."
        if name in (".", ".."):
            return False, "This name is not allowed."
        if "/" in name:
            return False, "The name cannot contain '/'."
        if "\0" in name:
            return False, "The name cannot contain a null character."
        return True, ""

    def list_dir(self, path):
        if not self.is_connected():
            self._check_disconnect()
            return
        try:
            self.current_path = path
            entries = self.sftp.listdir_attr(path)
            result = []
            for entry in entries:
                entry_path = posixpath.join(path, entry.filename)
                result.append({
                    "name": entry.filename,
                    "path": entry_path,
                    "type": "directory" if stat.S_ISDIR(entry.st_mode) else "file",
                    "size": entry.st_size,
                    "mode": entry.st_mode,
                    "modified": entry.st_mtime,
                    "executable": bool(entry.st_mode & stat.S_IXUSR),
                    "editable": bool(entry.st_mode & stat.S_IWUSR) and not self._is_protected(entry_path),
                })
            self.directory_updated.emit(result)
        except Exception as e:
            if not self._check_disconnect(e):
                self.notification.emit({"type": "error", "title": "Cannot list directory", "message": str(e)})

    def get_file(self, data):
        path = data["path"]
        if not self.is_connected():
            self._check_disconnect()
            return
        try:
            with self.sftp.open(path, "rb") as file:
                header = file.read(4096)
                if header.startswith(b"\x1f\x8b"):
                    self.notification.emit({"type": "error", "title": "Cannot open file", "message": f"File '{posixpath.basename(path)}' cannot be opened in the text editor."})
                    return
                if b"\x00" in header:
                    self.notification.emit({"type": "error", "title": "Cannot open file", "message": f"File '{posixpath.basename(path)}' is binary and cannot be opened in the text editor."})
                    return
                data_read = header + file.read()
            content = data_read.decode("utf-8")
            self.file_loaded.emit({**data, "content": content})
        except UnicodeDecodeError:
            self.notification.emit({"type": "error", "title": "Cannot open file", "message": f"File '{posixpath.basename(path)}' is not a UTF-8 encoded file."})
        except Exception as e:
            if not self._check_disconnect(e):
                self.notification.emit({"type": "error", "title": "Cannot open file", "message": f"An unknown error occurred while trying to open file '{posixpath.basename(path)}'."})

    def write_file(self, path, content):
        if not self.is_connected():
            self._check_disconnect()
            self.file_write_failed.emit(path)
            return
        try:
            with self.sftp.open(path, "w") as file:
                file.write(content)
            self.file_written.emit(path)
        except Exception as e:
            self.file_write_failed.emit(path)
            if not self._check_disconnect(e):
                self.notification.emit({"type": "error", "title": "Cannot overwrite file", "message": f"Couldn't overwrite file '{posixpath.basename(path)}': {e}"})

    def go_back(self):
        self.list_dir(posixpath.dirname(self.current_path))

    def go_home(self):
        self.list_dir("/home/robot")

    def refresh(self):
        self.list_dir(self.current_path)

    def get_battery(self):
        if not self.is_connected():
            self._check_disconnect()
            return
        try:
            with self.sftp.open("/sys/class/power_supply/lego-ev3-battery/uevent", "rb") as file:
                data = file.read().decode("utf-8")
                values = {}
                for line in data.splitlines():
                    if "=" in line:
                        key, value = line.split("=", 1)
                        values[key] = value
                self.battery_updated.emit(values)
        except Exception as e:
            if not self._check_disconnect(e):
                self.notification.emit({"type": "error", "title": "Cannot check battery", "message": f"An unknown error occurred while trying to check the battery percentage state."})

    def create_file(self, name):
        ret, message = self.validate_name(name)
        if not ret:
            self.notification.emit({"type": "error", "title": "Cannot create file", "message": f"Cannot create file '{name}':\n{message}"})
            return
        path = posixpath.join(self.current_path, name)
        if not self.is_connected():
            self._check_disconnect()
            return
        if self._is_protected(path):
            self.notification.emit({"type": "error", "title": "Cannot create file", "message": f"File '{posixpath.basename(path)}' is protected."})
            return
        try:
            with self.sftp.open(path, "w"):
                pass
            self.file_created.emit(path)
            self.list_dir(self.current_path)
        except Exception as e:
            if not self._check_disconnect(e):
                self.notification.emit({"type": "error", "title": "Cannot create file", "message": f"Cannot create file '{posixpath.basename(path)}': {e}"})

    def create_directory(self, name):
        ret, message = self.validate_name(name)
        if not ret:
            self.notification.emit({"type": "error", "title": "Cannot create directory", "message": f"Cannot create directory '{name}':\n{message}"})
            return
        path = posixpath.join(self.current_path, name)
        if not self.is_connected():
            self._check_disconnect()
            return
        if self._is_protected(path):
            self.notification.emit({"type": "error", "title": "Cannot create directory", "message": f"Directory '{posixpath.basename(path)}' is protected."})
            return
        try:
            self.sftp.mkdir(path)
            self.directory_created.emit(path)
            self.list_dir(self.current_path)
        except Exception as e:
            if not self._check_disconnect(e):
                self.notification.emit({"type": "error", "title": "Cannot create directory", "message": f"Cannot create directory '{posixpath.basename(path)}': {e}"})

    def delete_file(self, path):
        if not self.is_connected():
            self._check_disconnect()
            return
        if self._is_protected(path):
            self.notification.emit({"type": "error", "title": "Cannot delete file", "message": f"File '{posixpath.basename(path)}' is protected."})
            return
        try:
            self.sftp.remove(path)
            self.file_deleted.emit(path)
            self.list_dir(self.current_path)
        except Exception as e:
            if not self._check_disconnect(e):
                self.notification.emit({"type": "error", "title": "Cannot delete file", "message": f"Cannot delete file '{posixpath.basename(path)}': {e}"})

    def _remove_directory_recursive(self, path):
        for entry in self.sftp.listdir_attr(path):
            entry_path = posixpath.join(path, entry.filename)
            if self._is_protected(entry_path):
                continue
            if stat.S_ISDIR(entry.st_mode):
                self._remove_directory_recursive(entry_path)
            else:
                self.sftp.remove(entry_path)
        self.sftp.rmdir(path)

    def delete_directory(self, path):
        if not self.is_connected():
            self._check_disconnect()
            return
        if self._is_protected(path):
            self.notification.emit({"type": "error", "title": "Cannot delete directory", "message": f"Directory '{posixpath.basename(path)}' is protected."})
            return
        if path == "/":
            self.notification.emit({"type": "error", "title": "Cannot delete directory", "message": "The root directory cannot be deleted."})
            return
        try:
            self._remove_directory_recursive(path)
            self.directory_deleted.emit(path)
            self.list_dir(self.current_path)
        except Exception as e:
            if not self._check_disconnect(e):
                self.notification.emit({"type": "error", "title": "Cannot delete directory", "message": f"Cannot delete directory '{posixpath.basename(path)}'.\nDetails: {e}"})

    def rename(self, old_path, new_path, old_name, new_name):
        if not self.is_connected():
            self._check_disconnect()
            return
        old_path = posixpath.normpath(old_path)
        new_path = posixpath.normpath(new_path)
        if not old_name or not new_name or new_name in [".", "..", "/"]:
            self.notification.emit({"type": "error", "title": "Cannot rename", "message": "The new name is invalid."})
            return
        if old_path == new_path:
            self.notification.emit({"type": "error", "title": "Cannot rename", "message": f"The new name must be different from the current name."})
            return
        if self._is_protected(old_path):
            self.notification.emit({"type": "error", "title": "Cannot rename", "message": f"'{old_name}' is protected."})
            return
        ret, message = self.validate_name(new_name)
        if not ret:
            self.notification.emit({"type": "error", "title": "Cannot rename", "message": f"Cannot rename '{old_name}':\n{message}"})
            return
        # Nur innerhalb desselben Verzeichnisses umbenennen
        if posixpath.dirname(old_path) != posixpath.dirname(new_path):
            self.notification.emit({"type": "error", "title": "Cannot rename", "message": "Renaming to another directory is not allowed."})
            return
        if self._is_protected(new_path):
            self.notification.emit({"type": "error", "title": "Cannot rename", "message": f"'{new_name}' is a protected path."})
            return
        try:
            # Verhindern, dass versehentlich ein vorhandenes Ziel überschrieben wird
            try:
                self.sftp.stat(new_path)
            except FileNotFoundError:
                pass
            else:
                self.notification.emit({"type": "error", "title": "Cannot rename", "message": f"'{new_name}' already exists."})
                return
            self.sftp.rename(old_path, new_path)
            self.renamed.emit(old_path, new_path)
            self.list_dir(posixpath.dirname(old_path))
        except Exception as e:
            if not self._check_disconnect(e):
                self.notification.emit({"type": "error", "title": "Cannot rename", "message": f"Cannot rename '{old_name}' to '{new_name}': {e}"})

    def compile_file(self, remote_source_path):
        success = False
        try:
            if not self.is_connected():
                self._check_disconnect()
                return
            if self.is_compiling:
                return
            self.is_compiling = True
            with tempfile.TemporaryDirectory() as temp_dir:
                filename = posixpath.basename(remote_source_path)
                local_source_path = os.path.join(temp_dir, filename)
                local_output_path = os.path.join(temp_dir, os.path.splitext(filename)[0] + ".out")
                self.sftp.get(remote_source_path, local_source_path)
                result = self.compiler.compile(local_source_path, local_output_path)
                if result["stderr"]:
                    result["stderr"] = result["stderr"].replace(local_source_path, filename)
                if result["stdout"]:
                    result["stdout"] = result["stdout"].replace(local_source_path, filename)
                self.compiler_output.emit(result)
                if not result["success"]:
                    return
                remote_output_path = remote_source_path + ".out"
                self.sftp.put(local_output_path, remote_output_path)
                self.sftp.chmod(remote_output_path, 0o755)
                self.list_dir(posixpath.dirname(remote_output_path))
                success = True
        except Exception as e:
            if not self._check_disconnect(e):
                self.notification.emit({"type": "error", "title": "Compilation failed", "message": str(e)})
        finally:
            self.is_compiling = False
            self.finish_compilation.emit(success)


class EV3Handler(QObject):
    ev3_connected = Signal()
    ev3_disconnected = Signal()

    directory_updated = Signal(list)
    file_loaded = Signal(dict)
    file_written = Signal(str)
    file_write_failed = Signal(str)
    battery_updated = Signal(dict)
    file_deleted = Signal(str)
    directory_deleted = Signal(str)
    renamed = Signal(str, str)

    start_output = Signal()
    output_received = Signal(str)
    process_finished = Signal(int)
    notification = Signal(dict)

    finish_compilation = Signal(bool)
    compiler_output = Signal(dict)

    def __init__(self):
        super().__init__()

        self._ssh = None
        self._sftp = None
        self._shell = None
        self.session_thread = None
        self._worker = None
        self._worker_thread = None
        self._process_worker = None
        self._process_thread = None
        self._terminal_worker = None
        self._terminal_thread = None
        self._stop_event = threading.Event()

        self.ev3_username = "robot"
        self.ev3_address = "ev3dev.local"
        self.ev3_password = "maker"


    def check_available_and_connect(self):
        ssh = paramiko.SSHClient()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            ssh.connect(hostname=self.ev3_address, username=self.ev3_username, password=self.ev3_password, timeout=2.0, banner_timeout=5.0)
            return True, ssh
        except Exception:
            return False, None


    def start_session(self):
        self._stop_event.clear()
        self.session_thread = threading.Thread(target=self._start_session, daemon=True)
        self.session_thread.start()


    def _start_session(self):
        while True:
            if self._stop_event.wait(0.5):
                return
            result, ssh = self.check_available_and_connect()
            if result:
                self._ssh = ssh
                # print("Connected")
                self.ev3_connected.emit()
                break
        self._sftp = self._ssh.open_sftp()
        self._shell = self._ssh.invoke_shell()

        self._worker = SFTPWorker(self._sftp)
        self._worker.directory_updated.connect(self.directory_updated)
        self._worker.file_loaded.connect(self.file_loaded)
        self._worker.file_written.connect(self.file_written)
        self._worker.file_write_failed.connect(self.file_write_failed)
        self._worker.battery_updated.connect(self.battery_updated)
        self._worker.output_received.connect(self.output_received)
        self._worker.process_finished.connect(self.process_finished)
        self._worker.notification.connect(self.notification)
        self._worker.file_deleted.connect(self.file_deleted)
        self._worker.directory_deleted.connect(self.directory_deleted)
        self._worker.renamed.connect(self.renamed)
        self._worker.finish_compilation.connect(self.finish_compilation)
        self._worker.compiler_output.connect(self.compiler_output)
        self._worker.disconnected.connect(self.ev3_disconnected)

        self._worker_thread = threading.Thread(target=self._worker.run, daemon=True)

        self._worker_thread.start()

        self.list_dir("/home/robot")

        self._process_worker = ProcessWorker(self._ssh)

        self._process_worker.start_output.connect(self.start_output)
        self._process_worker.output_received.connect(self.output_received)
        self._process_worker.process_finished.connect(self.process_finished)
        self._process_worker.notification.connect(self.notification)
        self._process_worker.disconnected.connect(self.ev3_disconnected)

        self._process_thread = threading.Thread(target=self._process_worker.run, daemon=True)
        self._process_thread.start()

    # -------- Öffentliche API --------
    def list_dir(self, path):
        if self._worker is None:
            return
        self._worker.enqueue(self._worker.list_dir, path)

    def get_file(self, data):
        if self._worker is None:
            return
        self._worker.enqueue(self._worker.get_file, data)

    def save_file(self, path, content):
        if self._worker is None:
            return
        if path in PROTECTED_FILES:
            self.notification.emit({"type": "error", "title": "Cannot save file", "message": f"File '{posixpath.basename(path)}' is protected.\nYou cannot edit this file."})
            return
        for protected_path in PROTECTED_PATHS:
            if path == protected_path or path.startswith(protected_path + "/"):
                self.notification.emit({"type": "error", "title": "Cannot save file", "message": f"File '{posixpath.basename(path)}' is protected.\nYou cannot edit this file."})
                return
        # print(f"Saving file: {path} with content: {content}")
        self._worker.enqueue(self._worker.write_file, path, content)

    def write_file(self, path, content):
        pass

    def create_file(self, name):
        if self._worker is None:
            return
        self._worker.enqueue(self._worker.create_file, name)

    def create_directory(self, name):
        if self._worker is None:
            return
        self._worker.enqueue(self._worker.create_directory, name)

    def delete_file(self, path):
        if self._worker is None:
            return
        self._worker.enqueue(self._worker.delete_file, path)

    def delete_directory(self, path):
        if self._worker is None:
            return
        self._worker.enqueue(self._worker.delete_directory, path)

    def rename(self, old_path, new_path, old_name, new_name):
        if self._worker is None:
            return
        self._worker.enqueue(self._worker.rename, old_path, new_path, old_name, new_name)

    def compile_file(self, path):
        if self._worker is None:
            return
        self._worker.enqueue(self._worker.compile_file, path)

    def run_program(self, remote_path):
        if not self._process_worker:
            return
        self._process_worker.start_process(remote_path)

    def stop_program(self):
        if self._process_worker:
            self._process_worker.stop_process()

    def go_back(self):
        if self._worker is None:
            return
        self._worker.enqueue(self._worker.go_back)

    def go_home(self):
        if self._worker is None:
            return
        self._worker.enqueue(self._worker.go_home)

    def refresh(self):
        if self._worker is None:
            return
        self._worker.enqueue(self._worker.refresh)

    def stop(self):
        self._stop_event.set()
        if self._worker is not None:
            self._worker.stop()
        if self._process_worker is not None:
            self._process_worker.stop()
        for thread in [self.session_thread, self._worker_thread, self._process_thread]:
            if thread is not None and thread.is_alive() and thread is not threading.current_thread():
                thread.join(timeout=1.0)
        if self._ssh is not None:
            try:
                self._ssh.close()
            except Exception:
                pass
            self._ssh = None
        self._sftp = None
        self._shell = None
        self._worker = None
        self._process_worker = None
        self._terminal_worker = None