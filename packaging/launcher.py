"""Entry point for PyInstaller, which needs a script rather than a package entry point."""

import sys

from tapo_c200.app import main

if __name__ == "__main__":
    sys.exit(main())
