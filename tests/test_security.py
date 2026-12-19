from app.security import hash_password, verify_password, create_access_token, decode_access_token

import pytest

from datetime import datetime, timedelta, timezone
import jwt
from app.config import settings

_HASH = hash_password("mysecretpassword")

def test_hash_password() -> None:
    plain = "mysecretpassword"
    hashed1 = hash_password(plain)
    hashed2 = hash_password(plain)
    assert hashed1 != hashed2  # 每次生成的哈希都不同

@pytest.mark.parametrize("plain, hashed, expected", [
    ("mysecretpassword", _HASH, True),
    ("mysecretpassword", hash_password("differentpassword"), False),
    ("mysecretpassword", "mysecretpassword", False),
    (_HASH, _HASH, False),  # 拿 hash 串当明文去 verify
    ])
def test_verify_password(plain, hashed, expected) -> None:
    assert verify_password(plain, hashed) is expected

def test_create_access_token() -> None:
    token = create_access_token(7)
    payload = jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])

    assert payload["sub"] == "7"
    assert "exp" in payload

@pytest.mark.parametrize("token, expected", [
    ("invalid.token.string", None),
    (create_access_token(5), 5),
])
def test_decode_access_token(token, expected) -> None:
    user_id = decode_access_token(token)
    assert user_id == expected

def test_decode_access_token_expired() -> None:
    # 创建一个过期的 token
    expire = datetime.now(timezone.utc) - timedelta(minutes=1)  # 已过期
    payload = {"sub": "10", "exp": expire}
    expired_token = jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")
    
    user_id = decode_access_token(expired_token)
    assert user_id is None

def test_decode_access_token_wrong_key() -> None:
    payload = {
        "sub": "10",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    wrong_key_token = jwt.encode(payload, "wrong-key", algorithm="HS256")

    assert decode_access_token(wrong_key_token) is None

def test_decode_access_token_missing_sub() -> None:
    payload = {
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    missing_sub_token = jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")

    assert decode_access_token(missing_sub_token) is None

def test_decode_access_token_sub_not_number() -> None:
    payload = {"sub": "abc", "exp": datetime.now(timezone.utc) + timedelta(minutes=5)}
    token = jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")

    assert decode_access_token(token) is None

def test_decode_access_token_alg_none() -> None:
    payload = {"sub": "1", "exp": datetime.now(timezone.utc) + timedelta(minutes=5)}
    none_token = jwt.encode(payload, None, algorithm="none")

    assert decode_access_token(none_token) is None
