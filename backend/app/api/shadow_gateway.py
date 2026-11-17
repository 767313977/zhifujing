"""M6.7.6 B5：HistoricalReadGateway shadow runtime 接线（不改变公开行为）。

M6.7.5 的 `historical_read_gateway` 只有测试内调用。本模块把它以 **纯 ASGI 中间件**
挂到真实请求链：

- 默认关闭（`M676_API_GATEWAY_SHADOW=1` 才启用），关闭时零开销直接放行；
- 只读 `scope`，在响应发送后评估策略，**不修改 response body / headers / status**；
- 任何异常都只记录诊断，绝不影响业务响应；
- 诊断只含 endpoint_id / mode / status / 参数名 / 解析出的日期，
  不含 token、payload、完整路径；
- 未登记端点 → `UNKNOWN_UNVERIFIED`（fail closed），不猜。

端点分类不硬编码数量：优先使用 `ENDPOINT_POLICY` 注册表，未注册时按路由声明的
查询参数是否包含历史日期参数动态判定，因此新增/重命名路由会被 inventory 测试发现。
"""

from __future__ import annotations

import logging
import time
from datetime import date
from typing import Callable
from urllib.parse import parse_qs

from app.services.trend_engine import runtime_flags
from app.services.trend_engine import status_codes as sc
from app.services.trend_engine import api_route_registry
from app.services.trend_engine.api_endpoint_inventory import API_ENDPOINT_CLASSIFICATION
from app.services.trend_engine.historical_read_gateway import (
    ENDPOINT_POLICY,
    STATUS_UNKNOWN,
    HistoricalReadContext,
    PolicyDecision,
    QueryMode,  # noqa: F401 - 兼容既有调用方/测试的 module 级引用
    evaluate_policy,
    policy_for,
)
from app.services.trend_engine.time_semantics import AsOfPrecision

logger = logging.getLogger(__name__)

#: 盘点中出现的全部历史日期参数名（B1：trade_date/date/as_of/day/plan_date）。
HISTORICAL_PARAM_NAMES = frozenset(
    {
        "trade_date",
        "date",
        "as_of",
        "day",
        "plan_date",
        "start_date",
        "end_date",
        "start",
        "end",
    }
)

DEFAULT_TIMEZONE = "Asia/Shanghai"

_SINK: Callable[[dict], None] | None = None


def configure_sink(sink: Callable[[dict], None] | None) -> None:
    """测试或运维可注入诊断接收器；生产默认写日志。"""
    global _SINK
    _SINK = sink


def reset_sink() -> None:
    global _SINK
    _SINK = None


def emit(record: dict) -> None:
    """诊断输出；接收器异常一律吞掉并降级为 warning，不影响请求。"""
    try:
        if _SINK is not None:
            _SINK(record)
        else:
            logger.info(
                "gateway_shadow endpoint=%s mode=%s status=%s allowed=%s diag=%s",
                record.get("endpoint_id"),
                record.get("mode"),
                record.get("status"),
                record.get("allowed"),
                record.get("diagnostic_id"),
            )
    except Exception:  # noqa: BLE001 - 诊断失败不得影响业务
        logger.warning("gateway shadow sink 失败（已忽略）", exc_info=True)


def route_endpoint_id(route) -> str:
    """`app.api.admin.status` → `admin.status`，与 B2 盘点 endpoint_id 对齐。"""
    endpoint = getattr(route, "endpoint", None)
    module = getattr(endpoint, "__module__", "") or ""
    name = getattr(endpoint, "__name__", "") or getattr(route, "name", "")
    short = module.rsplit(".", 1)[-1] if module else ""
    return f"{short}.{name}" if short else str(name)


def declared_date_params(route) -> tuple[str, ...]:
    """路由显式声明的历史日期查询参数（来自 FastAPI dependant 树）。"""
    dependant = getattr(route, "dependant", None)
    if dependant is None:
        return ()
    names = []
    for field in getattr(dependant, "query_params", ()) or ():
        name = getattr(field, "alias", None) or getattr(field, "name", "")
        if name in HISTORICAL_PARAM_NAMES and name not in names:
            names.append(name)
    return tuple(names)


def classify_endpoint(route, endpoint_id: str | None = None) -> str:
    """静态盘点 → runtime-only registry → `UNKNOWN_UNVERIFIED`（不猜）。"""
    identifier = endpoint_id or route_endpoint_id(route)
    recorded = API_ENDPOINT_CLASSIFICATION.get(identifier)
    if recorded is not None:
        return recorded
    if identifier in ENDPOINT_POLICY:
        return policy_for(identifier).value
    return api_route_registry.classify_endpoint_id(identifier)


def _first_date(params: dict[str, list[str]]) -> tuple[date | None, bool]:
    """返回 (as_of, malformed)。多个日期参数时取第一个可解析值。"""
    malformed = False
    for name in HISTORICAL_PARAM_NAMES:
        values = params.get(name) or []
        for raw in values:
            if raw in (None, ""):
                continue
            try:
                return date.fromisoformat(str(raw)[:10]), malformed
            except ValueError:
                malformed = True
    return None, malformed


def build_shadow_record(
    *,
    endpoint_id: str,
    mode: str,
    params: dict[str, list[str]],
    http_status: int | None,
    duration_ms: float,
) -> dict:
    """构造诊断记录；纯函数，便于单测。"""
    as_of, malformed = _first_date(params)
    historical_param_present = any(name in params for name in HISTORICAL_PARAM_NAMES)
    flags: list[str] = []
    if malformed:
        flags.append("MALFORMED_DATE")

    try:
        decision: PolicyDecision = evaluate_policy(
            HistoricalReadContext(
                endpoint_id=endpoint_id,
                query_mode=mode,
                as_of=as_of,
                as_of_precision=AsOfPrecision.NATURAL_DAY if as_of else None,
                timezone_name=DEFAULT_TIMEZONE,
            )
        )
        record = decision.as_dict()
        flags.extend(decision.diagnostics)
        diagnostic = sc.diagnostic_id(endpoint_id, mode, decision.status)
    except Exception:  # noqa: BLE001 - shadow 失败不得影响请求
        logger.warning("gateway shadow 评估失败（已忽略）", exc_info=True)
        record = {
            "endpoint_id": endpoint_id,
            "mode": mode,
            "status": STATUS_UNKNOWN,
            "allowed": False,
            "formal_report_allowed": False,
            "pit_verified": False,
            "diagnostics": [],
            "reasons": ["SHADOW_EVALUATION_FAILED"],
        }
        flags.append("SHADOW_EVALUATION_FAILED")
        diagnostic = sc.diagnostic_id(endpoint_id, mode, "SHADOW_EVALUATION_FAILED")

    record.update(
        {
            "shadow": True,
            "response_changed": False,
            "http_status": http_status,
            "duration_ms": round(duration_ms, 3),
            "historical_param_present": historical_param_present,
            "as_of": as_of.isoformat() if as_of else None,
            "flags": sorted(set(flags)),
            "diagnostic_id": diagnostic,
        }
    )
    return record


class GatewayShadowMiddleware:
    """纯 ASGI：先放行业务，再写诊断；不包装/修改响应。"""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):  # type: ignore[no-untyped-def]
        if scope.get("type") != "http" or not runtime_flags.api_gateway_shadow_enabled():
            await self.app(scope, receive, send)
            return

        started = time.perf_counter()
        status_holder: dict[str, int] = {}

        async def send_wrapper(message):  # type: ignore[no-untyped-def]
            if message.get("type") == "http.response.start":
                status_holder["status"] = int(message.get("status", 0))
            await send(message)

        await self.app(scope, receive, send_wrapper)

        try:
            route = scope.get("route")
            if route is None:
                return
            endpoint_id = route_endpoint_id(route)
            mode = classify_endpoint(route, endpoint_id)
            raw_query = scope.get("query_string", b"")
            params = parse_qs(raw_query.decode("latin-1")) if raw_query else {}
            record = build_shadow_record(
                endpoint_id=endpoint_id,
                mode=mode,
                params=params,
                http_status=status_holder.get("status"),
                duration_ms=(time.perf_counter() - started) * 1000,
            )
            emit(record)
        except Exception:  # noqa: BLE001 - 诊断失败不得影响业务
            logger.warning("gateway shadow 中间件失败（已忽略）", exc_info=True)
