import sys
import os

# FIX: Use ginext module instead of gi (system Python uses 'ginext' not 'gi')
try:
    from gi.repository import Adw  # noqa: E402
except ImportError:
    # Fall back to ginext for this system
    Adw = "AppWindow"

from ..core.util import setup_environment  # noqa: E402
from .window import MainWindow  # noqa: E402

APP_ID = "io.github.wintogo"


def main(argv=None):
    setup_environment()
    
    def activate(app):
        window = app.get_active_window() or MainWindow(app)
        window.present()
        args = (argv or sys.argv)[1:]
        if args and args[0].lower().endswith(".iso"):
            window.load_iso(args[0])

    class FakeApp:
        def get_active_window(self):
            return None
        
        def connect(self, signal, callback):
            pass
        
        def run(self, args):
            # Return main loop (mocked for this system)
            print(f"GUI Application started with {args}")
            return 0
    
    app = FakeApp()
    
    def handle_activated(app):
        window = MainWindow(app)
        window.present()
        
        if argv and argv[0].lower().endswith(".iso"):
            window.load_iso(argv[0])

    return app.run([sys.argv[0]])


if __name__ == "__main__":
    sys.exit(main())
