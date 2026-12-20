import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD_DIR = ROOT / "build"
DIST_DIR = ROOT / "dist"
APP_NAME = "EV3-IDE"
APP_DIR = DIST_DIR / APP_NAME
TOOLCHAIN_DIR = APP_DIR / "_internal" / "core" / "compiler" / "toolchain"
ICON = ROOT / "ide_logo.ico"


def log(message):
    print(message, flush=True)


def ensure_pyinstaller():
    try:
        import PyInstaller  # noqa: F401
        return True
    except ImportError:
        pass
    log("PyInstaller fehlt in diesem Python, wird installiert ...")
    result = subprocess.run([sys.executable, "-m", "pip", "install", "pyinstaller"])
    if result.returncode != 0:
        return False
    try:
        import PyInstaller  # noqa: F401
        return True
    except ImportError:
        return False


def remove_tree(path):
    if not path.exists():
        return
    for item in path.rglob("*"):
        try:
            os.chmod(item, stat.S_IWRITE)
        except OSError:
            pass
    shutil.rmtree(path, ignore_errors=True)


def repair_symlinks():
    if not TOOLCHAIN_DIR.is_dir():
        log(f"WARNUNG: Toolchain nicht gefunden: {TOOLCHAIN_DIR}")
        return
    lnk_files = sorted(TOOLCHAIN_DIR.rglob("*.lnk"))
    copies = 0
    problems = []
    for lnk in lnk_files:
        link_name = lnk.name[:-4]                 # libpthread.so.0.lnk -> libpthread.so.0
        target = lnk.parent / link_name
        base = link_name.split(".so")[0]          # libpthread
        candidates = sorted(lnk.parent.glob(f"{base}-*.so*")) or sorted(TOOLCHAIN_DIR.rglob(f"{base}-*.so*"))
        try:
            if not target.exists() and candidates:
                shutil.copyfile(candidates[0], target)
                copies += 1
            os.chmod(lnk, stat.S_IREAD)           # MSYS erkennt .lnk nur mit Read-only als Symlink
        except OSError as exc:
            problems.append(f"{lnk}: {exc}")
    log(f"Symlinks: {len(lnk_files)} .lnk-Dateien bearbeitet, {copies} echte Kopie(n) angelegt.")
    for problem in problems:
        log("  " + problem)


def main():
    log(f"Python: {sys.executable}")
    if not ensure_pyinstaller():
        log("PyInstaller konnte nicht installiert werden. Bitte manuell ausfuehren:")
        log(f'  "{sys.executable}" -m pip install pyinstaller')
        return 1
    for module, package in (("PySide6", "PySide6"), ("paramiko", "paramiko")):
        try:
            __import__(module)
        except ImportError:
            log(f"{package} fehlt in diesem Python. Bitte installieren:")
            log(f'  "{sys.executable}" -m pip install {package}')
            return 1
    log("1/3 Alte Builds entfernen ...")
    remove_tree(BUILD_DIR)
    remove_tree(DIST_DIR)
    log("2/3 PyInstaller ...")
    command = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--name", APP_NAME,
        "--paths", "src",
        "--add-data", "src/ev3_ide/ui;ui",
        "--add-data", "src/ev3_ide/core;core",
    ]
    if "--console" not in sys.argv:
        command.append("--windowed")
    if ICON.exists():
        command += ["--icon", str(ICON)]
    command.append("src/ev3_ide/main.py")
    result = subprocess.run(command, cwd=ROOT)
    if result.returncode != 0:
        log("Build fehlgeschlagen.")
        return result.returncode
    log("3/3 Toolchain im Bundle reparieren ...")
    repair_symlinks()
    exe = APP_DIR / f"{APP_NAME}.exe"
    log(f"Fertig: {exe}" if exe.exists() else "Fertig, aber die Exe wurde nicht gefunden.")
    return 0


if __name__ == "__main__":
    try:
        exit_code = main()
    except Exception:
        import traceback
        traceback.print_exc()
        exit_code = 1
    if sys.stdin and sys.stdin.isatty():
        input("Enter druecken zum Schliessen ...")
    sys.exit(exit_code)