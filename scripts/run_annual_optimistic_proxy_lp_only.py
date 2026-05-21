"""Re-run only the annual optimistic-proxy LP/frontier stage."""

from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT / "scripts", ROOT / "src"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from run_annual_optimistic_proxy_pipeline import run_lp_and_frontier  # noqa: E402


if __name__ == "__main__":
    run_lp_and_frontier()
