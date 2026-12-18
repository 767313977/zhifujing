"""前后端接口参数一致性检查（给 CI 用，也可本机直接跑）。

**为什么要有它**：2026-10-11 出过一次这样的 bug —— 前端 `LONG_SYNC_DAYS = 500`，
而后端把 `POST /api/stock/{code}/sync` 的 `days` 上限收到了 250。结果是前端每次
「补长历史」都吃 422、月 K 的均线永远出不来，而**两边各自的检查都发现不了**：
前端 `tsc` 通过、后端 `import app.main` 通过、也没有任何单元测试覆盖这种「契约」。

这个脚本把两边对上：从 FastAPI 的 OpenAPI 里取接口参数的 minimum / maximum，
再从前端源码里扫出**实际调用时写死的常量**，越界就退出码 1。

只覆盖「前端写死、后端有边界」的参数。**新增这类常量时，把它登记到下面的 CHECKS**；
正则匹配不到会报失败（前端改了写法就该来改这里，不要让它静默跳过）。
"""

import re
import sys
from pathlib import Path

# Windows 控制台默认是 GBK：脚本里的中文说明一 print 就 UnicodeEncodeError
# （2026-11-04 复查）。先切 UTF-8，再往下 import app。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.main import app  # noqa: E402  —— 必须放在 sys.path 之后

# (说明, 前端文件, 匹配常量的正则, OpenAPI 路径, 方法, 参数名)
CHECKS = [
    (
        "补长历史一次要几根日线",
        "frontend/src/lib/klinePeriod.ts",
        r"LONG_SYNC_DAYS\s*=\s*(\d+)",
        "/api/stock/{code}/sync",
        "post",
        "days",
    ),
    (
        "个股同步接口的默认值",
        "frontend/src/api/client.ts",
        r"syncStock:\s*\(code: string,\s*days\s*=\s*(\d+)\)",
        "/api/stock/{code}/sync",
        "post",
        "days",
    ),
    (
        "DDE 接口的默认值",
        "frontend/src/api/client.ts",
        r"stockDde:\s*\(code: string,\s*days\s*=\s*(\d+)(?:,\s*live\s*=\s*(true|false))?\)",
        "/api/stock/{code}/dde",
        "get",
        "days",
    ),
    # 日 / 周 / 月 K 各取多少根日线（`klinePeriod.ts` 的 `VIEW_DAYS` 对象字面量）。
    # 三个值都会作为 `days` 发给同一个接口，所以逐项登记、都受 `[5, 500]` 约束 ——
    # 之前只登记了 `LONG_SYNC_DAYS`，这三个值改了没人拦。
    (
        "日 K 取多少根日线",
        "frontend/src/lib/klinePeriod.ts",
        r"VIEW_DAYS[^\n]*\{\s*day:\s*(\d+)",
        "/api/stock/{code}/daily",
        "get",
        "days",
    ),
    (
        "周 K 取多少根日线",
        "frontend/src/lib/klinePeriod.ts",
        r"VIEW_DAYS[^\n]*day:\s*\d+,\s*week:\s*(\d+)",
        "/api/stock/{code}/daily",
        "get",
        "days",
    ),
    (
        "月 K 取多少根日线",
        "frontend/src/lib/klinePeriod.ts",
        r"VIEW_DAYS[^\n]*week:\s*\d+,\s*month:\s*(\d+)",
        "/api/stock/{code}/daily",
        "get",
        "days",
    ),
    # 恐贪指数曲线取多少天。后端下限 20、上限 500（分母是「一年分位」的合成值，
    # 取几天看不出形态，故下限不放 1）
    (
        "恐贪指数取多少天",
        "frontend/src/api/client.ts",
        r"fearGreed:\s*\(days\s*=\s*(\d+)\)",
        "/api/market/fear-greed",
        "get",
        "days",
    ),
    # 市场宽度温度计曲线取多少天（年线上方占比是慢变量，默认 250 ≈ 一年）
    (
        "市场宽度取多少天",
        "frontend/src/api/client.ts",
        r"breadth:\s*\(days\s*=\s*(\d+)\)",
        "/api/market/breadth",
        "get",
        "days",
    ),
    # 短线接力温度曲线取多少天
    (
        "接力温度取多少天",
        "frontend/src/api/client.ts",
        r"relayTemp:\s*\(days\s*=\s*(\d+)\)",
        "/api/market/relay-temp",
        "get",
        "days",
    ),
    # 期指年化基差曲线取多少天（贴水的季节性是慢变量，默认 250 ≈ 一年）
    (
        "期指基差取多少天",
        "frontend/src/api/client.ts",
        r"futuresBasis:\s*\(days\s*=\s*(\d+)\)",
        "/api/market/futures-basis",
        "get",
        "days",
    ),
    # ERP 股债性价比曲线取多少天（与后端分位窗口等长，默认 250）
    (
        "ERP 取多少天",
        "frontend/src/api/client.ts",
        r"erp:\s*\(days\s*=\s*(\d+)\)",
        "/api/market/erp",
        "get",
        "days",
    ),
    # NH-NL 新高新低扩散曲线取多少天（顶底背离要一段完整趋势，默认 250）
    (
        "NH-NL 取多少天",
        "frontend/src/api/client.ts",
        r"nhNl:\s*\(days\s*=\s*(\d+)\)",
        "/api/market/nh-nl",
        "get",
        "days",
    ),
    # 量能潮 OBV 曲线取多少天（与后端成交额分位窗口等长，默认 250）
    (
        "量能潮取多少天",
        "frontend/src/api/client.ts",
        r"obv:\s*\(days\s*=\s*(\d+)\)",
        "/api/market/obv",
        "get",
        "days",
    ),
    # ETF 净申赎曲线取多少天（份额快照要去交易日历里筛，默认 250 ≈ 一年）
    (
        "ETF 净申赎取多少天",
        "frontend/src/api/client.ts",
        r"etfNetFlow:\s*\(days\s*=\s*(\d+)\)",
        "/api/market/etf-net-subscription",
        "get",
        "days",
    ),
    # 两融杠杆温度曲线取多少天（余额是慢变量，默认 250 ≈ 一年）
    (
        "两融杠杆温度取多少天",
        "frontend/src/api/client.ts",
        r"marginTemp:\s*\(days\s*=\s*(\d+)\)",
        "/api/market/margin-temp",
        "get",
        "days",
    ),
    # 北向活跃度曲线取多少天（默认 250 ≈ 一年，与 hsgt_daily 的深度相称）
    (
        "北向活跃度取多少天",
        "frontend/src/api/client.ts",
        r"northboundActivity:\s*\(days\s*=\s*(\d+)\)",
        "/api/market/northbound-activity",
        "get",
        "days",
    ),
    # 中国波指（QVIX）曲线取多少天（默认 250，与分位窗口等长）
    (
        "中国波指取多少天",
        "frontend/src/api/client.ts",
        r"volatility:\s*\(days\s*=\s*(\d+)\)",
        "/api/market/volatility",
        "get",
        "days",
    ),
]


def _bounds(schema: dict, path: str, method: str, param: str) -> tuple[int | None, int | None]:
    operation = schema["paths"][path][method]
    for item in operation.get("parameters", []):
        if item.get("name") == param:
            spec = item["schema"]
            return spec.get("minimum"), spec.get("maximum")
    raise SystemExit(f"接口 {method.upper()} {path} 上没有参数 {param}（OpenAPI 结构变了？）")


DDE_CHECK_LABEL = "DDE 接口的默认值"


def _optional_default(schema: dict, path: str, method: str, param: str):
    """取可选查询参数的 schema 默认值；老基线 OpenAPI 没有该参数时返回 None。"""
    operation = schema["paths"][path][method]
    for item in operation.get("parameters", []):
        if item.get("name") == param:
            return item.get("schema", {}).get("default")
    return None


def validate_dde_signature(
    text: str,
    low: int | None,
    high: int | None,
    live_default: bool | None = None,
) -> tuple[bool, str, int | None]:
    """校验 stockDde 签名：days 为整数字面量且在区间内；可选 live 仅接受布尔字面量。

    旧签名 `(code: string, days = N)` 继续通过。新增可选 `live = true|false` 时：
    - 后端 OpenAPI 暴露 live 参数：字面量必须等于后端默认值（缺省等价于默认请求）；
    - 基线后端未暴露 live 参数：仅允许缺省或 `live = true`（此时请求 URL 与旧契约
      完全一致，不追加任何 query）；`live = false` 会追加旧后端不支持的参数，判失败。
    不接受表达式、额外尾参或非整数字面量。
    """
    pattern = next(item[2] for item in CHECKS if item[0] == DDE_CHECK_LABEL)
    found = re.search(pattern, text)
    if not found:
        return False, "no_match", None
    value = int(found.group(1))
    if low is not None and value < low:
        return False, f"below_min:{value}<{low}", value
    if high is not None and value > high:
        return False, f"above_max:{value}>{high}", value
    live_raw = found.group(2)
    if live_raw is not None:
        if live_default is None:
            if live_raw != "true":
                return False, "live_unsupported_on_backend:false", value
        elif live_raw != str(bool(live_default)).lower():
            return False, f"live_default_mismatch:{live_raw}!={live_default}", value
    return True, f"ok:{value}", value


def main() -> int:
    schema = app.openapi()
    failed = 0
    for label, rel, pattern, path, method, param in CHECKS:
        text = (ROOT / rel).read_text(encoding="utf-8")
        if label == DDE_CHECK_LABEL:
            low, high = _bounds(schema, path, method, param)
            live_default = _optional_default(schema, path, method, "live")
            ok, detail, value = validate_dde_signature(text, low, high, live_default)
            if ok:
                live_note = ""
                if "live = " in text:
                    live_note = (
                        f"；live 默认={live_default}"
                        if live_default is not None
                        else "；基线后端无 live 参数，默认 live=true 请求契约不变"
                    )
                print(f"[通过] {label}：{value} 落在 [{low}, {high}]{live_note}")
            else:
                print(f"[失败] {label}：{rel} 签名校验失败（{detail}）")
                failed += 1
            continue
        found = re.search(pattern, text)
        if not found:
            print(f"[失败] {label}：{rel} 里没匹配到常量（正则得跟着前端改）")
            failed += 1
            continue
        value = int(found.group(1))
        low, high = _bounds(schema, path, method, param)
        if low is not None and value < low:
            print(f"[失败] {label}：前端 {value} < 后端最小值 {low}（{method.upper()} {path}）")
            failed += 1
        elif high is not None and value > high:
            print(
                f"[失败] {label}：前端 {value} > 后端最大值 {high}"
                f"（{method.upper()} {path}）—— 会 422"
            )
            failed += 1
        else:
            print(f"[通过] {label}：{value} 落在 [{low}, {high}]")
    if failed:
        print(f"\n{failed} 项不一致或匹配失败。")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
