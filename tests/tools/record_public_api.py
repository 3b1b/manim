"""Regenerate ``tests/fixtures/public_api.json`` after a deliberate API change.

Run with:

    uv run python tests/tools/record_public_api.py
"""

from __future__ import annotations

import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from public_api_snapshot import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
