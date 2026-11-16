# M6.7.4 B5：42 条缓存最终复审与 N/A 防回归

## 1. 计数修正

现场复核（符号存在性 + AST 依赖）得到：

| 处置 | 数量 |
| --- | --- |
| WIRED_IDENTITY | 6（C-13/14/18/32/36/38） |
| PARTIAL_WIRED | 1（C-23 体检） |
| NOT_APPLICABLE | 15 |
| CONST_NOT_CACHE | 20 |

M6.7.3 报告文本的「16 N/A / 19 常量」与其 CSV 不符；以本轮
`05-cache-42-sites-final-audit.csv` 的 15/20/6/1 为准。

## 2. 符号漂移

8 个条目在 M6.7.3 CSV 中的 `function` 名与代码不一致，本轮已建立映射：

| 条目 | M6.7.3 名 | 实际符号 |
| --- | --- | --- |
| C-01 | module（key=签名） | `_cache` |
| C-02 | module（key=path+mtime） | `_cache_signature` |
| C-05 | `_starts` | `_START_CACHE` |
| C-07 | `_map` | `_MAP_CACHE` |
| C-14 | `trend_flags` | `_TREND_CACHE` |
| C-26 | `fund_types` | `_FUND_TYPES_CACHE` |
| C-28 | `split` | `split_codes` |
| C-38 | `oversold` | `_OVERSOLD_CACHE` |

其余 34 条的声明符号与当前代码一致（行号可能因改动漂移，测试只校验符号存在）。

## 3. N/A 防未来依赖

15 个 N/A 条目全部满足：

- 文件未导入研究栈（`research_backtest` / `pit_guard` / `data_revision` /
  `universe` / `pricing` / `price_series` / `artifact_manifest` /
  `adjustment_evidence`）；
- 对应函数作用域不出现 `Bars` / `price_domain` / `volume_missing` /
  `amount_missing` / `known_at` / `universe_revision`。

`tests/test_m674_cache_regression_guards.py` 固化上述两条；未来谁给 N/A 加行情依赖，
测试立即失败。

## 4. 体检缓存（C-23）

- 键：`code|trap|SYNTHETIC_RETURN_CHAIN|trap-1|pit-1`，含价格域/算法/PIT；
- 无 `data_revision`；TTL 600s；只缓存成功结果；
- 调用方只有 `api/stock.py`（个股页徽章、批量徽章），`services/` 其他模块不调用
  `trap.base_check`；
- 不参与选股、打分、回测或正式报告 → 结论保持 PARTIAL_WIRED / DISPLAY_ONLY。
- 若未来要接 revision：在 `_trap_key` 增加 `resolve_db_identity(session)`，
  取不到就走 no-cache；当前不实施（会改变展示路径行为，需批准）。

## 5. 缓存性质测试

`test_m674_cache_regression_guards.py` 还覆盖：

- 价格域 UNKNOWN 拒绝缓存；
- data_revision / algorithm / PIT policy / params / code SHA 任一变化 → 键变化；
- 未登记身份字段 → 拒绝；
- `synthetic_key_parts` 的显式四元组；
- N/A 文件/作用域的静态约束；
- 体检结果不得出现在研究服务层。
