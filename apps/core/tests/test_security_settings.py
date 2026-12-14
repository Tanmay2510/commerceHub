"""config.settings.prod is never active in the tests, so each test starts a fresh Python that loads it."""

import json
import os
import subprocess
import sys

import pytest
from django.conf import settings

PRINT_SETTINGS = """
import json
from django.conf import settings
names = json.loads(input())
print(json.dumps({name: getattr(settings, name, None) for name in names}))
"""


def load_production(*names: str, **variables: str | None) -> subprocess.CompletedProcess:
    """None removes a variable, so the test does not depend on what is in .env."""
    environment = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "config.settings.prod",
        "DJANGO_ALLOWED_HOSTS": "shop.example.com",
        **variables,
    }
    environment = {name: value for name, value in environment.items() if value is not None}
    return subprocess.run(
        [sys.executable, "-c", PRINT_SETTINGS],
        input=json.dumps(names),
        env=environment,
        cwd=settings.BASE_DIR,
        capture_output=True,
        text=True,
    )


def production(*names: str, **variables: str | None) -> list:
    result = load_production(*names, **variables)
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout)
    return [values[name] for name in names]


def test_debug_cannot_be_turned_on_in_production() -> None:
    assert production("DEBUG", DEBUG="true", DJANGO_DEBUG="true") == [False]


def test_https_and_secure_cookies_are_the_default() -> None:
    names = ("SECURE_SSL_REDIRECT", "SESSION_COOKIE_SECURE", "CSRF_COOKIE_SECURE", "SECURE_HSTS_SECONDS")

    assert production(*names, SECURE_SSL_REDIRECT=None, SECURE_HSTS_SECONDS=None) == [True, True, True, 3600]


def test_the_proxy_header_is_only_trusted_when_asked() -> None:
    assert production("SECURE_PROXY_SSL_HEADER", TRUST_PROXY_SSL_HEADER=None) == [None]
    assert production("SECURE_PROXY_SSL_HEADER", TRUST_PROXY_SSL_HEADER="true") == [["HTTP_X_FORWARDED_PROTO", "https"]]


def test_lists_are_read_from_the_environment() -> None:
    assert production(
        "ALLOWED_HOSTS",
        "CSRF_TRUSTED_ORIGINS",
        DJANGO_ALLOWED_HOSTS="a.example.com, b.example.com",
        CSRF_TRUSTED_ORIGINS="https://a.example.com",
    ) == [["a.example.com", "b.example.com"], ["https://a.example.com"]]


def test_the_database_connection_can_require_encryption() -> None:
    [databases] = production("DATABASES", POSTGRES_SSLMODE="require")

    assert databases["default"]["OPTIONS"] == {"sslmode": "require", "connect_timeout": 5}


def test_the_storage_keys_are_passed_on() -> None:
    """Under our own names, because AWS_ACCESS_KEY_ID does not reach the app on Vercel."""
    [storages] = production("STORAGES", S3_ACCESS_KEY_ID="test-id", S3_SECRET_ACCESS_KEY="test-secret")

    options = storages["default"]["OPTIONS"]
    assert (options["access_key"], options["secret_key"]) == ("test-id", "test-secret")


@pytest.mark.parametrize("hosts", ["", "*"])
def test_production_does_not_start_without_real_host_names(hosts: str) -> None:
    result = load_production("DEBUG", DJANGO_ALLOWED_HOSTS=hosts)

    assert result.returncode != 0
    assert "DJANGO_ALLOWED_HOSTS" in result.stderr
