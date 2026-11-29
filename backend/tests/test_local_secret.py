"""run.bat must never leave the login secret empty: sign-up would save the account and then fail to sign it in."""
import re

import pytest

from scripts import local_secret

KEY = re.compile(r"^SECRET_KEY=[0-9a-f]{64}\r?$", re.M)


@pytest.mark.parametrize("before", ["A=1\nSECRET_KEY=\nB=2\n", "SECRET_KEY=change-me\r\nB=2\r\n", "A=1", ""])
def test_a_missing_key_is_filled(tmp_path, before):
    env = tmp_path / ".env"
    env.write_bytes(before.encode())
    assert local_secret.ensure(env)
    after = env.read_bytes().decode()
    assert len(KEY.findall(after)) == 1
    assert all(line in after for line in before.split() if not line.startswith("SECRET_KEY"))


def test_a_real_key_is_left_alone(tmp_path):
    env = tmp_path / ".env"
    env.write_text("SECRET_KEY=my-own-long-secret\n", encoding="utf-8")
    assert not local_secret.ensure(env)
    assert env.read_text(encoding="utf-8") == "SECRET_KEY=my-own-long-secret\n"


def test_the_example_file_has_the_placeholder_run_bat_fills():
    example = (local_secret.Path(__file__).resolve().parents[2] / ".env.example").read_text(encoding="utf-8")
    assert "\nSECRET_KEY=change-me" in example
