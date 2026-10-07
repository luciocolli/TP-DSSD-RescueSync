import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# read_env is stubbed so a local .env cannot supply the secret.
CODE = "import environ; environ.Env.read_env = lambda *a, **k: None; import config.settings"


def import_settings(**env):
    base = {k: v for k, v in os.environ.items() if k != "DJANGO_SECRET_KEY"}
    return subprocess.run(
        [sys.executable, "-c", CODE], cwd=ROOT, env={**base, **env}, capture_output=True, text=True
    )


def test_secret_key_is_required_without_debug():
    result = import_settings(DJANGO_DEBUG="false")
    assert result.returncode != 0
    assert "DJANGO_SECRET_KEY" in result.stderr


def test_secret_key_has_dev_default_with_debug():
    assert import_settings(DJANGO_DEBUG="true").returncode == 0


def test_secret_key_accepted_without_debug():
    assert import_settings(DJANGO_DEBUG="false", DJANGO_SECRET_KEY="x" * 50).returncode == 0
