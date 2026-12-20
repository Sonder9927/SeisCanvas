"""Allow ``python -m seiscanvas`` to behave like the console script."""

from __future__ import annotations

from seiscanvas.cli import main

if __name__ == "__main__":
    main()

