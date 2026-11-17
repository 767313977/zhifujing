# M6.7.6 B9：Artifact KeyProvider 设计

- 实现：`backend/app/services/trend_engine/artifact_key_provider.py`
- 测试：`tests/test_m676_artifact_key_provider.py`（11 passed）
- 边界：仅本地合成密钥；**未创建生产密钥、未读 secret store、未接生产**

## 1. 接口

```python
class InMemoryKeyProvider:
    add_key(KeyRecord) -> None
    rotate(key_id, secret, *, not_before=None, not_after=None) -> KeyRecord
    revoke(key_id) -> KeyRecord
    active_key(*, at=None) -> KeyRecord
    key_status(key_id) -> KeyStatus
    resolve(key_id, *, at=None, allow_retired=True) -> KeyRecord
    sign(key_id, message, *, at=None) -> str
    verify(key_id, message, signature, *, at=None, allow_retired=True) -> bool
```

`KeyRecord(key_id, secret, status, not_before, not_after, algorithm="HMAC-SHA256")`：

- `secret` 使用 `field(repr=False)`，`repr` / `str` 不输出密钥；
- 错误消息只含 `key_id` 与状态，不含任何密钥材料。

## 2. KeyStatus

| 状态 | 可签新内容 | 可验证旧内容 |
| --- | --- | --- |
| `ACTIVE` | 是 | 是 |
| `RETIRED` | 否 | 是（`allow_retired=True`） |
| `REVOKED` | 否 | 否 |

## 3. 失败关闭映射

| 场景 | 异常 |
| --- | --- |
| key_id 缺失 | `UnknownKeyId`（旧文件只能按 SHA256 处理） |
| key_id 不存在 | `UnknownKeyId` |
| key 已撤销 | `KeyRevoked` |
| RETIRED 且策略禁止 | `KeyRevoked` |
| 未到 not_before | `KeyNotYetValid` |
| 超过 not_after | `KeyExpired` |
| 重复 key_id | `DuplicateKeyId` |
| 无 active key | `NoActiveKey` |
| 多个 active key | `KeyProviderError`（状态机损坏） |

## 4. 与 artifact_manifest 的关系

M6.7.5 的 `write_artifact(signing_key=..., key_id=...)` 保持**默认行为不变**：

- 不传 `signing_key` 仍是 SHA256；
- 传 key 时仍由调用方决定；
- 本轮新增的 provider 是**可选上游**：调用方先 `active_key()`，再用
  `provider.sign(...)` / `provider.verify(...)` 处理 HMAC；
- 未修改 `verify_artifact` 的默认签名校验顺序。

## 5. 明确能力上限

SHA256 无密钥摘要**不是**抗伪造签名；HMAC 的安全性取决于密钥保管。
本地合成密钥测试通过**不等于**生产密钥治理完成。
