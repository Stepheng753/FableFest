"""Every test runs against a throwaway config and data directory: no real credentials, no real projects.
These are set before the app is imported because it reads its paths at import time."""
import json
import os
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="fablefest-test-"))
(_tmp / "config" / "credentials").mkdir(parents=True)
for name, body in {
    "access.json": {"password": "test-password"},
    "llm.json": {"api_key": "YOUR_KEY_PLACEHOLDER"},
    "session.json": {"secret": "ab" * 32},
}.items():
    (_tmp / "config" / "credentials" / name).write_text(json.dumps(body))

os.environ["FABLEFEST_CONFIG"] = str(_tmp / "config")
os.environ["FABLEFEST_DATA"] = str(_tmp / "data")
os.environ["FABLEFEST_STARTUP_CHECKS"] = "off"  # startup checks have their own tests
