"""PyInstaller entry script for Choicer Voicer Dub-Pack Studio."""

from __future__ import annotations

import multiprocessing

from dubpack.desktop import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
