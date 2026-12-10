"""Сценарий scripts/screenshots.py (offscreen) выполняется целиком и проходит все проверки."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_offscreen_scenario_passes_all_checks(db_dsn):
    environment = dict(os.environ, QT_QPA_PLATFORM="offscreen", PARTNERS_DSN=db_dsn)
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "screenshots.py"), "--check"],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=240,
        check=False,
    )
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    assert "Сценарий выполнен: проверок" in result.stdout
    assert "[ПРОВАЛ]" not in result.stdout
