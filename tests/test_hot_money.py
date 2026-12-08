"""游资识别（2026-12-08）：按营业部名称归类 + 知名席位绰号。

口径见 `app/services/hot_money.py`：机构专用 / 沪深股通 / 其余营业部（游资）。
绰号用关键词匹配，券商改名（国泰君安 → 国泰海通）不影响。
"""

from app.services.hot_money import (
    KIND_HOT_MONEY,
    KIND_INSTITUTION,
    KIND_NORTHBOUND,
    classify_seat,
)


def test_institution_and_northbound_are_special():
    assert classify_seat("机构专用") == (KIND_INSTITUTION, None)
    assert classify_seat("机构专用（一）") == (KIND_INSTITUTION, None)
    assert classify_seat("沪股通专用") == (KIND_NORTHBOUND, None)
    assert classify_seat("深股通专用") == (KIND_NORTHBOUND, None)


def test_known_seats_get_nickname():
    assert classify_seat("华鑫证券有限责任公司上海分公司") == (KIND_HOT_MONEY, "炒股养家")
    assert classify_seat("国泰海通证券股份有限公司南京太平南路证券营业部") == (
        KIND_HOT_MONEY,
        "作手新一",
    )
    assert classify_seat("中国银河证券股份有限公司绍兴证券营业部") == (
        KIND_HOT_MONEY,
        "赵老哥",
    )
    # 国泰君安改名国泰海通后，全称仍是「上海长宁区江苏路」
    assert classify_seat("国泰海通证券股份有限公司上海长宁区江苏路证券营业部") == (
        KIND_HOT_MONEY,
        "章盟主",
    )
    assert classify_seat("开源证券股份有限公司西安西大街证券营业部") == (
        KIND_HOT_MONEY,
        "西安西大街",
    )
    assert classify_seat("东方财富证券股份有限公司拉萨团结路第二证券营业部") == (
        KIND_HOT_MONEY,
        "拉萨天团",
    )


def test_unknown_branch_is_plain_hot_money():
    assert classify_seat("某某证券股份有限公司某地证券营业部") == (KIND_HOT_MONEY, None)
    assert classify_seat("") == (KIND_HOT_MONEY, None)


def test_whitespace_is_ignored():
    assert classify_seat(" 机构专用 ") == (KIND_INSTITUTION, None)
