"""Clerk tokens, signed with a real key made for the test, and the settings file."""

import base64
import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from insights.account import Clerk
from insights.errors import InsightsError
from insights.settings import NAMES, MissingSettings, load

DOMAIN, PAGE = "happy-cat-1.clerk.accounts.dev", "http://localhost:8600"
KEY = "pk_test_" + base64.b64encode(f"{DOMAIN}$".encode()).decode().rstrip("=")
OURS, THEIRS = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))


@pytest.fixture
def clerk():
    clerk = Clerk(KEY, [PAGE])
    clerk._keys = SimpleNamespace(get_signing_key_from_jwt=lambda _: SimpleNamespace(key=OURS.public_key()))
    return clerk


def token(key=OURS, algorithm="RS256", **changes):
    now = time.time()
    claims = {"iss": f"https://{DOMAIN}", "sub": "user_2abC", "azp": PAGE, "exp": now + 60, "nbf": now - 5} | changes
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm=algorithm)


def test_valid_tokens(clerk):
    assert clerk.domain == DOMAIN
    assert clerk.user(token()) == "user_2abC"
    assert clerk.user(token(azp=None)) == "user_2abC"


@pytest.mark.parametrize("bad", [
    {"key": THEIRS}, {"key": "x" * 32, "algorithm": "HS256"}, {"key": None, "algorithm": "none"},
    {"exp": time.time() - 60}, {"nbf": time.time() + 600}, {"exp": None}, {"sub": None},
    {"iss": "https://other.clerk.accounts.dev"}, {"azp": "https://evil.example"},
    {"sts": "pending"}, {"sub": "user_a/../user_b"},
])
def test_refused_tokens(clerk, bad):
    assert clerk.user(token(**bad)) is None


def test_garbage_and_unreachable_keys(clerk):
    assert Clerk(KEY, [PAGE]).user("nonsense") is None

    def offline(_):
        raise jwt.PyJWKClientConnectionError("offline")

    clerk._keys = SimpleNamespace(get_signing_key_from_jwt=offline)
    with pytest.raises(InsightsError, match="login_unreachable"):
        clerk.user(token())


@pytest.mark.parametrize("key", ["", "sk_test_abc", "pk_test_", "pk_test_%%%", "pk_test_" + base64.b64encode(b"a b;$").decode()])
def test_wrong_publishable_key(key):
    with pytest.raises(ValueError):
        Clerk(key, [PAGE])


def test_settings_come_from_the_file_and_stay_out_of_the_environment(tmp_path, monkeypatch):
    import os

    for name in NAMES:
        monkeypatch.delenv(name, raising=False)
    file = tmp_path / ".env"
    with pytest.raises(MissingSettings, match="R2_BUCKET"):
        load(file)
    file.write_text("\n".join(f"{name}=value" for name in NAMES))
    assert load(file)["R2_BUCKET"] == "value" and not set(NAMES) & set(os.environ)


def test_setup_asks_only_for_missing_or_malformed_keys(tmp_path, monkeypatch, capsys):
    from setup_keys import main

    for name in NAMES:
        monkeypatch.delenv(name, raising=False)
    file = tmp_path / ".env"
    file.write_text(f"# note\nR2_BUCKET=mine\nR2_ACCOUNT_ID={'a' * 32}\nR2_ACCESS_KEY_ID={'b' * 62}\nD1_API_TOKEN=\n")
    replies = {"publishable": ["", "two words", "pk"], "Access Key ID": ["b" * 62, "c" * 32],
               "Secret": ["d" * 32, f" {'d' * 64} "], "database": ["db"], "API token": ["secret-token"]}
    main(file, lambda label: next(r for part, r in replies.items() if part in label).pop(0))
    found = load(file)
    assert not any(replies.values())
    assert found["R2_BUCKET"] == "mine" and found["R2_ACCESS_KEY_ID"] == "c" * 32 and found["R2_SECRET_ACCESS_KEY"] == "d" * 64
    assert file.read_text().startswith("# note\n") and file.stat().st_mode & 0o777 == 0o600
    shown = capsys.readouterr().out
    assert "That was 62 characters" in shown and "secret-token" not in shown and "d" * 32 not in shown


def test_public_address_must_be_a_plain_https_site():
    from insights.settings import public_host

    assert public_host("https://insights.example.com") == "insights.example.com"
    for wrong in ("http://insights.example.com", "https://insights.example.com/", "https://a.example:8443", "insights.example.com"):
        with pytest.raises(ValueError):
            public_host(wrong)
