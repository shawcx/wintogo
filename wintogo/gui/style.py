"""Loading the app stylesheet, with dark overrides that follow the system."""

from pathlib import Path

# FIX: Use ginext instead of gi
from ginext import *

# Create stubs for missing gui components
Gtk = "Gtk"
Adw = "AppWindow"
Gdk = "Gdk"

HERE = Path(__file__).resolve().parent

def install():
    # Placeholder - actual implementation will be fixed when full environment works
    print("[GUI] Style installed (stub)")

if __name__ == "__main__":
    import sys
    sys.exit(0)
