"""Tests for password expansion and connection-string sanitization (issue #108)"""

import pytest

from helpers.credentials import expand_password, sanitize_message


class TestExpandPassword:
    """expand_password: ${VAR} references resolved against os.environ"""

    def test_literal_passthrough(self):
        """Values without ${VAR} references stay unchanged"""
        assert expand_password("plain-secret") == "plain-secret"

    def test_non_str_passthrough(self):
        """Non-string values are returned as is"""
        assert expand_password(None) is None
        assert expand_password(12345) == 12345

    def test_env_reference_expanded(self, monkeypatch):
        """A whole-value ${VAR} reference resolves against the environment"""
        monkeypatch.setenv("SECRET_DB_PASS", "s3cret")
        assert expand_password("${SECRET_DB_PASS}") == "s3cret"

    def test_embedded_reference_expanded(self, monkeypatch):
        """Embedded ${VAR} references expand inside a larger string"""
        monkeypatch.setenv("SECRET_DB_PASS", "s3cret")
        assert expand_password("pre-${SECRET_DB_PASS}-post") == "pre-s3cret-post"

    def test_missing_variable_raises(self, monkeypatch):
        """A referenced environment variable that is not set raises ValueError"""
        monkeypatch.delenv("NO_SUCH_VAR", raising=False)
        with pytest.raises(ValueError, match="NO_SUCH_VAR"):
            expand_password("${NO_SUCH_VAR}")


class TestSanitizeMessage:
    """sanitize_message masks every rendering of the secret with '***'"""

    def test_raw_secret_masked(self):
        """The raw secret occurrence is masked"""
        assert sanitize_message("failed for password=s3cret at host", ("s3cret",)) == (
            "failed for password=*** at host"
        )

    def test_url_encoded_secret_masked(self):
        """The URL-encoded secret rendering is masked"""
        assert sanitize_message("mysql://user:s%40cret@host/db", ("s@cret",)) == (
            "mysql://user:***@host/db"
        )

    def test_sql_quote_doubled_masked(self):
        """The SQL string literal rendering with doubled quotes is masked"""
        assert sanitize_message("value 's''cret' rejected", ("s'cret",)) == ("value '***' rejected")

    def test_libpq_backslash_masked(self):
        """The libpq rendering with backslash-escaped quotes is masked"""
        assert sanitize_message(r"password='s\'cret' invalid", ("s'cret",)) == (
            "password='***' invalid"
        )

    def test_unknown_text_untouched(self):
        """Messages without the secret pass through unchanged"""
        assert sanitize_message("nothing to see here", ("s3cret",)) == "nothing to see here"

    def test_empty_and_non_str_secrets_skipped(self):
        """Empty and non-string secrets are ignored instead of masking everything"""
        message = "host=H password=s3cret"
        assert sanitize_message(message, ("", None, "s3cret")) == "host=H password=***"
