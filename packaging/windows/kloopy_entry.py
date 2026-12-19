"""PyInstaller entry point for Kloopy.exe and kloopy-cli.exe (same code, see kloopy.spec)."""

import sys

from kloopy.app import main

if __name__ == "__main__":
    sys.exit(main())
