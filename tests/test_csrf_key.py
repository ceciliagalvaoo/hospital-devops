"""Unit tests of the CSRF signing key (Lab 9, #290): shared through CSRF_SECRET by the
instances of a blue-green deployment, generated per process otherwise."""

import hmac

import pytest

from app.csrf import SECRET_MIN_LENGTH, signing_key

SECRET = "synthetic-csrf-secret-of-forty-characters"


def test_instances_with_the_same_secret_sign_tokens_alike():
    blue = signing_key({"CSRF_SECRET": SECRET})
    green = signing_key({"CSRF_SECRET": SECRET})

    assert blue == green
    assert len(blue) == 32
    assert (
        hmac.new(blue, b"session", "sha256").digest()
        == hmac.new(green, b"session", "sha256").digest()
    )


def test_a_different_secret_gives_a_different_key():
    assert signing_key({"CSRF_SECRET": SECRET}) != signing_key({"CSRF_SECRET": SECRET + "x"})


@pytest.mark.parametrize("environ", [{}, {"CSRF_SECRET": ""}], ids=["unset", "empty"])
def test_without_a_secret_each_process_has_its_own_random_key(environ):
    first, second = signing_key(environ), signing_key(environ)

    assert first != second
    assert len(first) == 32


def test_a_short_secret_is_refused_at_start_up():
    with pytest.raises(ValueError, match=f"at least {SECRET_MIN_LENGTH} characters"):
        signing_key({"CSRF_SECRET": "x" * (SECRET_MIN_LENGTH - 1)})


def test_a_secret_of_the_minimum_length_is_accepted():
    assert len(signing_key({"CSRF_SECRET": "x" * SECRET_MIN_LENGTH})) == 32
