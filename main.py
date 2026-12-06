import sys

from jul.ui import TrayApp

if __name__ == "__main__":
    TrayApp(hidden="--tray" in sys.argv[1:]).run()
