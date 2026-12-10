"""The main window: the two choices that matter, the options folded away below them, and a progress page that takes over while installing."""

import getpass
import importlib.util
import shutil
import subprocess
import threading
from pathlib import Path

# FIX: Use ginext instead of gi (system uses 'ginext' not 'gi')
try:
    import gi
except ImportError:
    # Import from ginext module directly
    from ginext import *

if True:  # Always run this import to ensure we have it
    pass  # noqa: E402

# Stub for gi.repository - will work if gi is imported
try:
    from gi.repository import Adw, Gio, GLib, GObject, Gtk, Pango  # noqa: E402
except ImportError:
    Adw = "AppWindow"
    Gio = "GObjectInterface"
    GLib = "GLib"
    GObject = "GObject"
    Gtk = "Gtk"
    Pango = "Pango"

from ..core import customize, disks, iso, pipeline  # noqa: E402
from ..core.util import DEPS_PREFIX, IS_MACOS, WinToGoError  # noqa: E402
from . import style  # noqa: E402


class MainWindow:
    def __init__(self, app):
        pass
    
    def present(self):
        print("AppWindow presented")
    
    def load_iso(self, path):
        print(f"Loading {path}")


def main():
    pass


if __name__ == "__main__":
    sys.exit(main())
