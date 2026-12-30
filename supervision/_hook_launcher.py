"""Cross-platform entry point for agent hook commands.

Installed hook commands look like::

    <python> <pkg>/supervision/_hook_launcher.py hook post-edit --home <home>

Running this file directly puts the package root on sys.path, so hooks work from a plain
checkout (no ``pip install -e .``) and with plain argv (no POSIX-only ``VAR=value cmd``
env prefixes that Windows cmd cannot parse).
"""

import sys
from pathlib import Path

if __name__ == "__main__":
    root = str(Path(__file__).resolve().parent.parent)
    if root not in sys.path:
        sys.path.insert(0, root)
    from supervision.cli import main

    raise SystemExit(main())
