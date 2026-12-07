"""Runs last: the independent recount (audit_counts.py) over everything the other tests created.

Every number the API returns is recomputed from raw tables with separate code; any
difference fails this test with the audit's report."""
import os
import subprocess
import sys
from pathlib import Path

import app.core.config as config


def test_every_number_matches_an_independent_recount():
    backend = Path(__file__).resolve().parents[1]
    env = {**os.environ, "DATABASE_URL": config.settings.test_database_url}
    run = subprocess.run([sys.executable, "audit_counts.py"], cwd=backend, env=env, capture_output=True, text=True,
                         timeout=600)
    assert run.returncode == 0, run.stdout[-4000:] + run.stderr[-2000:]
    assert "FAIL" not in run.stdout
