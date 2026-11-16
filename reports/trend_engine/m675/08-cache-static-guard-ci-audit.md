# M6.7.5 B8：15 个 N/A 缓存约束 CI 审计

复验清单：`08-cache-na-15-sites-revalidation.csv`
测试：`tests/test_m675_cache_na_ci_guards.py`（7 项）

## 1. 约束是否真实接入 CI

`.github/workflows/ci.yml` 的 backend job 执行：

```
python -m pytest -q tests
ruff check backend scripts tests
```

因此 `test_m675_cache_na_ci_guards.py` 与 m674 的 N/A 测试都会在 CI 运行。
本轮额外断言 CI 文本包含上述命令，防止 workflow 被改掉后静默失效。

## 2. 逐项方法

每个 N/A：

1. 文件存在、真实符号存在（防重命名/移动）；
2. import graph 不含研究栈；
3. 作用域（函数或模块）不含 `Bars/price_domain/volume_missing/known_at/...`；
4. 同文件包装函数一跳检查；
5. 作用域内不允许 `getattr` 动态调用；
6. 负向注入测试：临时源码引入 `Bars/price_domain` 后检测逻辑必须命中；
7. CI 执行证明。

## 3. 发现

- 15 个 N/A 全部通过；
- 无 `getattr` 动态调用；
- 无包装函数引入研究依赖；
- 负向注入测试证明约束不是空跑；
- 路径/符号漂移会导致测试失败，而不是静默漏检。

## 4. 未做

- 没有把 N/A 改造成缓存（无必要）；
- 没有增加运行时断言（静态约束 + 行为测试已足够；运行时断言会影响性能）。
