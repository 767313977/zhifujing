# M6.7.5 B11：Artifact 侧车签名威胁模型

实现：`artifact_manifest.py`（schema m675-manifest-1）
测试：`tests/test_m675_artifact_signature_security.py`（16 项）
攻击矩阵：`11-artifact-signature-attack-matrix.csv`

## 1. 设计现状（复核 M6.7.4）

- 侧车字段：artifact_hash（内容 SHA256）、manifest_signature、artifact_path、
  schema_version、signature_algorithm、key_id；
- 默认签名 = **无密钥 SHA-256**（canonical JSON）；
- 本轮新增：可选 **HMAC-SHA256**（密钥由调用方传入，不落盘）、schema 版本、
  key_id、原子写、路径级写锁、symlink/`..` 拒绝、`verify_artifact`。

## 2. 威胁与缓解

| 威胁 | 是否可检测 | 缓解 |
| --- | --- | --- |
| 内容/字段被改 | 是 | 内容哈希 + 签名 |
| 侧车替换/旧套新 | 是 | artifact_path + hash |
| 删除/损坏签名 | 是 | SIGNATURE_MISSING/INVALID |
| schema 降级 | 是 | SUPPORTED_SCHEMAS |
| 未知 key id | 是 | expected_key_id |
| symlink / traversal | 是 | 路径检查 |
| 并发写 | 是（最终校验）/串行化 | 写锁 + 原子替换 |
| 写入中断 | 是 | 失败删除 |
| **有写权限者重算 SHA256** | **否（无密钥模式）** | 使用 HMAC + 外部密钥 |
| **旧有效文件重放** | **否（内部）** | 需 artifact_id 注册表/时间戳外部账本 |

## 3. 密钥管理（未实施）

- 本轮不生成、不保存任何生产密钥；
- HMAC 密钥只作为参数传入，测试使用临时字符串；
- 生产启用需要：密钥来源（KMS/环境变量）、key rotation、key loss 流程；
- 这些属于部署配置，需用户批准。

## 4. 结论

- 无密钥模式只能做完整性校验，**不是**抗伪造认证；
- HMAC 模式可抗伪造，但需要外部密钥管理；
- 重放攻击需外部单调账本，当前内部无法发现；
- 已有报告的读取保持兼容（m674 schema 仍被接受）。
