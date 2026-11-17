# M6.7.7 B11：Artifact Ledger 威胁模型

## 1. 资产

| 资产 | 说明 |
| --- | --- |
| artifact 文件 | 研究产物（JSON/CSV 等） |
| manifest sidecar | 哈希、key_id、签名 |
| ledger DB | append-only 登记记录 |
| HMAC key | 合成测试 key / 未来生产 key |

## 2. 攻击者能力

| 能力 | 能否防 | 说明 |
| --- | --- | --- |
| 只改 artifact 文件 | 能 | `ARTIFACT_CONTENT_MISMATCH` |
| 改 sidecar 哈希 | 能（有 key） | HMAC 校验失败 |
| 替换 artifact + sidecar 为另一份有效产物 | 部分 | ledger artifact_id/hash 冲突 |
| 重放旧的有效产物 | 能（有 ledger） | `replay=True` / `HASH_MISMATCH` |
| 改 ledger 单条记录 | 能 | 链哈希 + trigger |
| 删尾部记录 | 能（本地） | head sequence/hash 不一致 |
| 整文件回滚到旧 ledger | **不能** | 旧文件自身一致，无外部 anchor |
| 重算整条链并替换文件 | **不能** | 本地无不可篡改存储 |
| 读取/泄漏密钥 | 依赖密钥保管 | secret 不进 repr/日志；生产需 KMS |
| 无 key_id 的旧文件伪造 | **不能防** | SHA256 无密钥，不抗写权限攻击者 |

## 3. 信任根

当前信任根 = **本地文件系统 + 进程内 KeyProvider**。

这意味着：

- 有本机写权限的攻击者可以整体替换 ledger 与 artifact；
- 链哈希只能发现“局部不一致”，不能证明“这是最新版本”；
- 没有外部 anchor 时，`TAIL_ROLLBACK` 只在 head meta 未被同步回滚时有效。

## 4. 生产前置条件（未执行）

1. key 存于 KMS/secret store，进程只拿短期凭据；
2. ledger head 定期写入独立可信存储（WORM / 审计库 / 远端只追加日志）；
3. restore 流程要求同时恢复 head anchor，并对比外部记录；
4. key rotation 有审计与撤销窗口；
5. 不在本地保留长期 secret；
6. 生产 ledger 与 artifact 存储分离权限。

## 5. 明确不宣称

- 本地链哈希通过 ≠ 生产防篡改；
- disposable 多进程通过 ≠ 生产账本可信；
- HMAC 合成 key 测试 ≠ 生产密钥治理完成。
