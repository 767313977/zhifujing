# M6.7.5 B12：data_revision 最终预检审计

脚本：`reports/trend_engine/m674/08-data-revision-preflight.py`（本轮加固）
测试：`tests/test_m675_revision_preflight_security.py`（5 项安全 + 完整演练）

## 1. 预检能力

| 检查 | 结果 |
| --- | --- |
| 只读打开（`mode=ro`） | 是 |
| 是否创建文件 | 否（缺失文件返回 exists=false） |
| symlink | 拒绝（含父路径任一段） |
| 硬链接 | 拒绝（st_nlink > 1） |
| Windows 路径 | `Path` 处理，拒绝 `..` |
| SQLite URI 字符串 | 拒绝 |
| 复制伪装 | schema 指纹与四个原始库比对，命中即拒绝 |
| schema fingerprint | 输出表+列指纹 |
| 测试库标识 | 文件名/目录含 m674/m675/disposable/tmp，或显式 env |
| fail-open 参数 | 无 |
| 环境变量覆盖保护名单 | 不可能：受保护名称/路径/staging 检查在 env 之前 |

## 2. 拒绝矩阵

| 目标 | 行为 |
| --- | --- |
| 四个原始库（任意路径） | REJECTED |
| M6.4 staging | REJECTED |
| 未知数据库身份 | 未标记 disposable → REJECTED |
| 原始库 schema 副本 | REJECTED（指纹一致） |
| 合法 disposable | 允许预检 |

## 3. 未执行

- 未在任何现有研究库安装 data_revision；
- 未执行安装/回滚 SQL；
- 预检本身只读。
