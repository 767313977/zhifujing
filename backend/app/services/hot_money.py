"""龙虎榜席位的「游资识别」（2026-12-08）。

口径（与常见行情软件的展示一致）：
- **机构专用** → `institution`
- **沪股通专用 / 深股通专用** → `northbound`
- 其余营业部 → `hot_money`（俗称「游资」；其中不少其实是散户 / 量化，
  所以这里只做名称归类，不代表资金性质已被证实）

知名营业部再按下面的**人工维护表**补一个市场常用绰号（如「作手新一」）。
匹配用「营业部名称里必须同时出现的几个关键词」，而不是写死全名 ——
券商改名（国泰君安 → 国泰海通）、营业部迁址都不会让规则失效。

⚠️ 绰号是市场上口口相传的叫法，会随时间变化，也可能存在同名不同席的情况；
这里只作为**阅读辅助**，不要当成事实断言。新增长期活跃的席位时直接往
`NICKNAME_RULES` 里加一行即可（越靠前的规则优先）。
"""

from __future__ import annotations

import re

KIND_HOT_MONEY = "hot_money"
KIND_INSTITUTION = "institution"
KIND_NORTHBOUND = "northbound"

#: (必须同时出现的关键词, 绰号)。顺序 = 优先级：先命中先返回。
NICKNAME_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    # 一线游资
    (("华鑫证券", "上海分公司"), "炒股养家"),
    (("南京太平南路",), "作手新一"),
    (("银河证券", "绍兴"), "赵老哥"),
    # 国泰君安（现国泰海通）上海江苏路：全称里是「上海长宁区江苏路」，
    # 所以不能只写「上海江苏路」，两个都留着（历史数据 / 不同写法）
    (("长宁区江苏路",), "章盟主"),
    (("上海江苏路",), "章盟主"),
    (("上海溧阳路",), "上海溧阳路"),
    (("朱雀大街",), "方新侠"),
    (("大连金马路",), "陈小群"),
    (("欢乐海岸",), "欢乐海岸"),
    (("西安西大街",), "西安西大街"),
    (("宛平南路",), "上海宛平南路"),
    # 地域帮派
    (("佛山绿景路",), "佛山系"),
    (("解放南路",), "宁波解放南路"),
    (("杭州延安路",), "杭州延安路"),
    (("成都北一环路",), "成都系"),
    (("桑田路",), "宁波桑田路"),
    (("厦门厦禾路",), "厦门厦禾路"),
    (("湖里大道",), "湖里大道"),
    (("益田路",), "深圳益田路"),
    (("上塘路",), "杭州上塘路"),
    # 散户集中营（不是游资，但市场上都这么叫）
    (("拉萨",), "拉萨天团"),
)


def _normalize(name: str) -> str:
    """去掉空白：接口返回的名字里偶尔带空格 / 全角空格。"""
    return re.sub(r"\s+", "", name or "")


def classify_seat(seat_name: str | None) -> tuple[str, str | None]:
    """返回 `(kind, nickname)`。`nickname` 只在命中人工维护表时才有。"""
    name = _normalize(seat_name or "")
    if not name:
        return KIND_HOT_MONEY, None
    if name.startswith("机构专用"):
        return KIND_INSTITUTION, None
    if name in ("沪股通专用", "深股通专用"):
        return KIND_NORTHBOUND, None
    for keywords, nickname in NICKNAME_RULES:
        if all(keyword in name for keyword in keywords):
            return KIND_HOT_MONEY, nickname
    return KIND_HOT_MONEY, None
