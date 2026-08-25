"""core.security：bcrypt 哈希 + JWT 签发/校验。"""
import jwt
import pytest

from app.core.security import (create_access_token, create_refresh_token,
                               decode_token, hash_password, verify_password)


class TestPassword:
    def test_hash_and_verify_correct(self):
        h = hash_password("Passw0rd1")
        assert h.startswith("$2")
        assert verify_password("Passw0rd1", h)

    def test_verify_wrong_password(self):
        assert not verify_password("wrong", hash_password("Passw0rd1"))

    def test_hash_is_salted(self):
        assert hash_password("Passw0rd1") != hash_password("Passw0rd1")

    def test_verify_invalid_hash_format(self):
        # 非法哈希串不应抛异常，返回 False
        assert not verify_password("x", "not-a-bcrypt-hash")


class TestJwt:
    def test_access_token_payload(self):
        token = create_access_token(42, 3)
        payload = decode_token(token)
        assert payload["sub"] == "42"
        assert payload["typ"] == "access"
        assert payload["ver"] == 3

    def test_refresh_token_typ(self):
        token = create_refresh_token(7, 0)
        assert decode_token(token)["typ"] == "refresh"

    def test_tampered_token_rejected(self):
        token = create_access_token(1, 0)
        tampered = token[:-4] + "AAAA" if not token.endswith("AAAA") else token[:-4]
        with pytest.raises(jwt.PyJWTError):
            decode_token(tampered)

    def test_expired_token_rejected(self, monkeypatch):
        from app.core import config

        monkeypatch.setattr(config.settings, "access_token_minutes", -1)
        token = create_access_token(1, 0)
        with pytest.raises(jwt.ExpiredSignatureError):
            decode_token(token)
