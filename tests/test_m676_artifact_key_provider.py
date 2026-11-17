"""M6.7.6 B9：Artifact HMAC KeyProvider / rotation / revocation。"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.services.trend_engine import artifact_key_provider as kp

T0 = datetime.fromisoformat("2026-11-17T15:00:00+08:00")
SECRET_A = b"synthetic-secret-A-not-real"
SECRET_B = b"synthetic-secret-B-not-real"


def _provider() -> kp.InMemoryKeyProvider:
    return kp.InMemoryKeyProvider([kp.KeyRecord(key_id="k1", secret=SECRET_A)])


def test_sign_and_verify_roundtrip() -> None:
    provider = _provider()
    signature = provider.sign("k1", b"payload", at=T0)
    assert provider.verify("k1", b"payload", signature, at=T0) is True
    assert provider.verify("k1", b"payload-tampered", signature, at=T0) is False


def test_unknown_and_missing_key_id_fail_closed() -> None:
    provider = _provider()
    with pytest.raises(kp.UnknownKeyId):
        provider.resolve("nope")
    with pytest.raises(kp.UnknownKeyId):
        provider.resolve(None)
    with pytest.raises(kp.UnknownKeyId):
        provider.verify("nope", b"x", "00", at=T0)


def test_rotation_retires_old_key_but_keeps_verification() -> None:
    provider = _provider()
    old_signature = provider.sign("k1", b"old-artifact", at=T0)
    provider.rotate("k2", SECRET_B, not_before=T0)
    assert provider.active_key(at=T0).key_id == "k2"
    assert provider.key_status("k1") is kp.KeyStatus.RETIRED
    # 旧 artifact 仍可验证
    assert provider.verify("k1", b"old-artifact", old_signature, at=T0) is True
    # 但 RETIRED 不能再签新内容
    with pytest.raises(kp.KeyProviderError):
        provider.sign("k1", b"new", at=T0)
    # 策略禁止旧 key 时拒绝
    with pytest.raises(kp.KeyRevoked):
        provider.resolve("k1", at=T0, allow_retired=False)


def test_revoked_key_is_rejected() -> None:
    provider = _provider()
    signature = provider.sign("k1", b"payload", at=T0)
    provider.revoke("k1")
    with pytest.raises(kp.KeyRevoked):
        provider.resolve("k1", at=T0)
    with pytest.raises(kp.KeyRevoked):
        provider.verify("k1", b"payload", signature, at=T0)


def test_validity_window_enforced() -> None:
    provider = kp.InMemoryKeyProvider(
        [
            kp.KeyRecord(
                key_id="k1",
                secret=SECRET_A,
                not_before=T0,
                not_after=T0 + timedelta(hours=1),
            )
        ]
    )
    with pytest.raises(kp.KeyNotYetValid):
        provider.resolve("k1", at=T0 - timedelta(minutes=1))
    with pytest.raises(kp.KeyExpired):
        provider.resolve("k1", at=T0 + timedelta(hours=2))
    assert provider.resolve("k1", at=T0 + timedelta(minutes=30)).key_id == "k1"


def test_duplicate_key_id_and_empty_secret_rejected() -> None:
    provider = _provider()
    with pytest.raises(kp.DuplicateKeyId):
        provider.add_key(kp.KeyRecord(key_id="k1", secret=SECRET_B))
    with pytest.raises(kp.DuplicateKeyId):
        provider.rotate("k1", SECRET_B)
    with pytest.raises(kp.KeyProviderError):
        provider.add_key(kp.KeyRecord(key_id="k9", secret=b""))
    # 重复 rotate 失败不得破坏原 active 状态
    assert provider.active_key(at=T0).key_id == "k1"


def test_no_active_key_when_window_closed() -> None:
    provider = kp.InMemoryKeyProvider(
        [kp.KeyRecord(key_id="k1", secret=SECRET_A, not_after=T0 - timedelta(days=1))]
    )
    with pytest.raises(kp.NoActiveKey):
        provider.active_key(at=T0)


def test_multiple_active_keys_is_integrity_error() -> None:
    provider = kp.InMemoryKeyProvider(
        [
            kp.KeyRecord(key_id="k1", secret=SECRET_A),
            kp.KeyRecord(key_id="k2", secret=SECRET_B),
        ]
    )
    with pytest.raises(kp.KeyProviderError):
        provider.active_key(at=T0)


def test_secret_never_leaks_in_repr_or_errors() -> None:
    provider = _provider()
    record = provider.resolve("k1", at=T0)
    assert SECRET_A.decode() not in repr(record)
    assert SECRET_A.decode() not in str(record)
    try:
        provider.rotate("k1", SECRET_B)
    except kp.DuplicateKeyId as exc:
        message = str(exc)
    assert SECRET_A.decode() not in message
    assert SECRET_B.decode() not in message


def test_key_ids_sorted_and_status_lookup() -> None:
    provider = _provider()
    provider.rotate("k2", SECRET_B, not_before=T0)
    assert provider.key_ids() == ["k1", "k2"]
    assert provider.key_status("k2") is kp.KeyStatus.ACTIVE


def test_legacy_key_id_missing_is_documented_failure() -> None:
    """key_id 缺失的旧文件：只能按 SHA256 处理，HMAC 路径必须明确拒绝。"""
    provider = _provider()
    with pytest.raises(kp.UnknownKeyId):
        provider.resolve(None, at=T0)
