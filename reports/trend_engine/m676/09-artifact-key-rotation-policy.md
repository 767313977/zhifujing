# M6.7.6 B9：Artifact Key Rotation 策略

## 1. 规则

1. **新 artifact 只用 ACTIVE key**：`active_key()` 有且只有一个。
2. `rotate(new_key_id, secret)`：
   - 先把现有 ACTIVE 降为 RETIRED；
   - 再登记新 ACTIVE；
   - **不重签、不修改任何旧 artifact**。
3. 旧 artifact 验证：
   - 默认 `allow_retired=True`；
   - 需要“只认当前 key”的场景显式传 `allow_retired=False`。
4. `revoke(key_id)` 后：
   - 验证直接 `KeyRevoked`；
   - 签名直接拒绝。
5. key_id 缺失的旧文件：
   - 不猜测、不映射到 active key；
   - 只能按 SHA256 校验（能力上限已在 B9 设计文档写明）。
6. unknown key_id：fail closed（`UnknownKeyId`）。
7. key material 不得出现在异常消息、日志、`repr`、测试输出中。

## 2. 时间窗口

- `not_before` / `not_after` 为 UTC 带时区；
- naive datetime 直接 `KeyProviderError`；
- 窗口外验证：未生效 `KeyNotYetValid`，过期 `KeyExpired`；
- `rotate` 可指定窗口；生效前 `active_key()` 不会选中它。

## 3. 状态迁移

```
(新增) ──> ACTIVE ──rotate──> RETIRED ──revoke──> REVOKED
             │                    │
             └────revoke──────────┴──────> REVOKED
```

- RETIRED → ACTIVE **不允许**（没有“取消退役”接口）；
- REVOKED 不可恢复；
- 多个 ACTIVE 被视为状态机损坏（`KeyProviderError`）。

## 4. 测试矩阵

| 场景 | 结果 |
| --- | --- |
| sign/verify 往返 | 通过 |
| 篡改消息 | 校验失败 |
| unknown / 缺 key_id | 拒绝 |
| rotation 后旧签名仍可验证 | 通过 |
| rotation 后旧 key 不可签名 | 拒绝 |
| `allow_retired=False` | 拒绝 |
| revoked | 拒绝 |
| 窗口前 / 窗口后 | 拒绝 |
| 重复 key_id | 拒绝且原状态不变 |
| 无 active / 多 active | 拒绝 |
| secret 不出现在 repr/错误 | 通过 |

## 5. 生产边界（未执行）

- 未创建生产密钥；
- 未接入 secret store / KMS；
- 未自动 rotation；
- 未重签历史 artifact；
- 未改变默认验证行为。

上述任一项都需要用户明确批准（见 B14 授权清单）。
