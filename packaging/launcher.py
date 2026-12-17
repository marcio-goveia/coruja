"""Entry point used by PyInstaller (the package uses relative imports)."""

import sys

from tapo_c200.app import main

if __name__ == "__main__":
    sys.exit(main())
