"""M6.7.6 B9：Artifact HMAC KeyProvider（本地合成密钥，不接生产）。

目标：把 M6.7.5 “调用方裸传 signing_key” 推进到可管理 key_id 的本地实现：

- 新 artifact 使用 **active** key；
- 旧 artifact 允许用 **RETIRED** key 验证；
- **REVOKED** key 拒绝；
- key rotation 不重签旧 artifact；
- key_id 缺失的旧文件只能按 SHA256 处理（能力上限已记录）；
- unknown key_id fail closed；
- 错误消息只含 key_id / 状态，不含密钥材料；
- `repr` 不泄露 secret。

生产密钥、secret store、rotation 自动化均不在本轮范围。
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from enum import Enum
from typing import Iterable

SIGNATURE_HMAC = "HMAC-SHA256"
SIGNATURE_SHA256 = "SHA256"


class KeyProviderError(RuntimeError):
    """密钥管理错误基类；消息中不得包含密钥材料。"""


class UnknownKeyId(KeyProviderError):
    pass


class KeyRevoked(KeyProviderError):
    pass


class KeyNotYetValid(KeyProviderError):
    pass


class KeyExpired(KeyProviderError):
    pass


class DuplicateKeyId(KeyProviderError):
    pass


class NoActiveKey(KeyProviderError):
    pass


class KeyStatus(str, Enum):
    ACTIVE = "ACTIVE"
    RETIRED = "RETIRED"
    REVOKED = "REVOKED"


def _utc(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if value.tzinfo is None or value.utcoffset() is None:
        raise KeyProviderError("时间必须带时区")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class KeyRecord:
    key_id: str
    secret: bytes = field(repr=False)
    status: KeyStatus = KeyStatus.ACTIVE
    not_before: datetime | None = None
    not_after: datetime | None = None
    algorithm: str = SIGNATURE_HMAC

    def usable_at(self, moment: datetime) -> bool:
        if self.not_before is not None and moment < self.not_before:
            return False
        if self.not_after is not None and moment > self.not_after:
            return False
        return True


class InMemoryKeyProvider:
    """本地 KeyProvider：明确的状态机 + 严格 fail closed。

    `allow_retired=True` 时旧 artifact 可用 RETIRED key 验证；REVOKED 永远拒绝。
    """

    def __init__(self, keys: Iterable[KeyRecord] | None = None) -> None:
        self._keys: dict[str, KeyRecord] = {}
        for record in keys or ():
            self.add_key(record)

    # ---------------------------------------------------------------- 管理

    def add_key(self, record: KeyRecord) -> None:
        if not record.key_id:
            raise KeyProviderError("key_id 不能为空")
        if not record.secret:
            raise KeyProviderError("secret 不能为空")
        if record.key_id in self._keys:
            raise DuplicateKeyId(f"key_id 已存在：{record.key_id}")
        self._keys[record.key_id] = record

    def rotate(
        self,
        key_id: str,
        secret: bytes,
        *,
        not_before: datetime | None = None,
        not_after: datetime | None = None,
    ) -> KeyRecord:
        """新增 active key，并把原 active 降为 RETIRED（不重签旧 artifact）。"""
        if key_id in self._keys:
            raise DuplicateKeyId(f"key_id 已存在：{key_id}")
        for existing in list(self._keys.values()):
            if existing.status is KeyStatus.ACTIVE:
                self._keys[existing.key_id] = replace(existing, status=KeyStatus.RETIRED)
        record = KeyRecord(
            key_id=key_id,
            secret=secret,
            status=KeyStatus.ACTIVE,
            not_before=not_before,
            not_after=not_after,
        )
        self.add_key(record)
        return record

    def revoke(self, key_id: str) -> KeyRecord:
        record = self._keys.get(key_id)
        if record is None:
            raise UnknownKeyId(f"未知 key_id：{key_id}")
        revoked = replace(record, status=KeyStatus.REVOKED)
        self._keys[key_id] = revoked
        return revoked

    # ---------------------------------------------------------------- 查询 / 验证

    def active_key(self, *, at: datetime | None = None) -> KeyRecord:
        moment = _utc(at)
        candidates = [
            record
            for record in self._keys.values()
            if record.status is KeyStatus.ACTIVE and record.usable_at(moment)
        ]
        if not candidates:
            raise NoActiveKey("没有可用的 active key")
        if len(candidates) > 1:
            raise KeyProviderError("存在多个 active key（状态机被破坏）")
        return candidates[0]

    def key_status(self, key_id: str) -> KeyStatus:
        record = self._keys.get(key_id)
        if record is None:
            raise UnknownKeyId(f"未知 key_id：{key_id}")
        return record.status

    def key_ids(self) -> list[str]:
        return sorted(self._keys)

    def resolve(
        self,
        key_id: str | None,
        *,
        at: datetime | None = None,
        allow_retired: bool = True,
    ) -> KeyRecord:
        """按 key_id 取验证密钥；未知 / 撤销 / 未生效 / 过期全部拒绝。"""
        if not key_id:
            raise UnknownKeyId("key_id 缺失：无法用 HMAC 验证（旧文件只能按 SHA256 处理）")
        record = self._keys.get(key_id)
        if record is None:
            raise UnknownKeyId(f"未知 key_id：{key_id}")
        if record.status is KeyStatus.REVOKED:
            raise KeyRevoked(f"key 已撤销：{key_id}")
        if record.status is KeyStatus.RETIRED and not allow_retired:
            raise KeyRevoked(f"key 已退役且策略禁止旧 key 验证：{key_id}")
        moment = _utc(at)
        if record.not_before is not None and moment < record.not_before:
            raise KeyNotYetValid(f"key 尚未生效：{key_id}")
        if record.not_after is not None and moment > record.not_after:
            raise KeyExpired(f"key 已过期：{key_id}")
        return record

    def sign(self, key_id: str, message: bytes, *, at: datetime | None = None) -> str:
        """用 active key 签名；retired/revoked 不允许签新内容。"""
        record = self._keys.get(key_id)
        if record is None:
            raise UnknownKeyId(f"未知 key_id：{key_id}")
        if record.status is not KeyStatus.ACTIVE:
            raise KeyProviderError(f"只有 ACTIVE key 可以签名：{key_id}")
        moment = _utc(at)
        if not record.usable_at(moment):
            raise KeyProviderError(f"key 不在有效窗口：{key_id}")
        return hmac.new(record.secret, message, "sha256").hexdigest().upper()

    def verify(
        self,
        key_id: str | None,
        message: bytes,
        signature: str,
        *,
        at: datetime | None = None,
        allow_retired: bool = True,
    ) -> bool:
        record = self.resolve(key_id, at=at, allow_retired=allow_retired)
        expected = hmac.new(record.secret, message, "sha256").hexdigest().upper()
        return hmac.compare_digest(expected, (signature or "").upper())
