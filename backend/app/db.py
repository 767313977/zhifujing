"""SQLite 连接与会话管理。"""

import logging
import os
from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine, event, func
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

logger = logging.getLogger(__name__)

settings = get_settings()


def sqlite_readonly_url(path) -> str:
    """S6.2：只读 SQLite URL（`mode=ro` + SQLAlchemy `uri=true`）。"""
    from pathlib import Path

    return f"sqlite:///file:{Path(path).as_posix()}?mode=ro&uri=true"


def _engine_kwargs() -> dict:
    """请求线程与采集线程共用；写锁等待与连接池参数见下方注释。"""
    return {
        # `timeout=15`：SQLite 的**写锁等待**上限（Python `sqlite3` 的默认只有 5 秒）。
        # 尾部那几趟采集会在一个事务里连写几千行，这期间别的**写**请求（登录建会话、
        # 存笔记、加自选）拿不到写锁 —— 5 秒会直接抛 `database is locked` 变成 500，
        # 15 秒足够骑过那几波写。⚠️ **读请求不受影响**：WAL 下读不会被写阻塞，
        # 所以这里影响的只是少数写路径。不给更大是因为「等太久」比「快点报错」更难排查：
        # 上限要留着（2026-10-10 加）。
        "connect_args": {"check_same_thread": False, "timeout": 15},
        # 连接池要和线程池匹配：FastAPI 的同步执行器默认 40 个工作线程，
        # 而默认池只有 5 + 10 溢出 = 15 条连接，高峰时剩下 25 个请求在池上排队，
        # 等满 30 秒（默认 pool_timeout）直接抛 TimeoutError → 500。
        # 这里把池放大到 20 + 20 = 40，并把排队上限压到 10 秒：
        # 排不到连接说明确实过载，宁可快点报错，也不要让请求卡 30 秒（2026-11-01 修）。
        "pool_size": 20,
        "max_overflow": 20,
        "pool_timeout": 10,
        "future": True,
    }


#: S6.2：拆分关闭时仍是单库单 engine；打开后 `engine` 指向**只读 Research DB**。
if settings.db_split_enabled:
    engine = create_engine(sqlite_readonly_url(settings.db_path), **_engine_kwargs())
else:
    engine = create_engine(f"sqlite:///{settings.db_path}", **_engine_kwargs())


@event.listens_for(engine, "connect")
def _enable_sqlite_pragmas(dbapi_conn, _record) -> None:
    """开启 WAL：采集在写的同时接口仍可读，避免 database is locked。"""
    cursor = dbapi_conn.cursor()
    if settings.db_split_enabled:
        # 只读连接：SQLite 层面再加一道 query_only（应用/ORM/原生 SQL 都绕不过）
        cursor.execute("PRAGMA query_only=ON")
    else:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        # WAL 文件默认不回收（journal_size_limit=-1）：赶上一轮几万行的大批量写入，
        # 它只会一直涨（线上实测 124MB ≈ 主库 15%）。设 64MB 上限 —— checkpoint 之后
        # SQLite 会把 WAL 截回到这个尺寸以内，既留足高峰余量、又不会无限膨胀。
        # ⚠️ 这个 PRAGMA 只影响 checkpoint 时的截断，不改写入行为；老库在下次连接时生效。
        cursor.execute("PRAGMA journal_size_limit=67108864")
    cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

#: 兼容别名：Research 会话（拆分关闭时与 SessionLocal 相同）
ResearchSessionLocal = SessionLocal

# --- S6.2 用户库连接（拆分关闭时复用同一 engine，行为不变） ---
user_engine = engine
UserSessionLocal = SessionLocal
if settings.db_split_enabled:
    user_engine = create_engine(f"sqlite:///{settings.user_db_path}", **_engine_kwargs())

    @event.listens_for(user_engine, "connect")
    def _enable_user_pragmas(dbapi_conn, _record) -> None:
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_size_limit=67108864")
        cursor.close()

    UserSessionLocal = sessionmaker(bind=user_engine, autoflush=False, expire_on_commit=False)


def _user_table_names() -> set[str]:
    """10 张用户表的表名（拆分时 Research DB 不应包含它们）。"""
    from app import models
    from app.db_roles import USER_MODEL_NAMES

    return {getattr(models, name).__tablename__ for name in USER_MODEL_NAMES}


def _research_tables(models_module):
    """Research DB 应建的表（拆分时排除用户表）。"""
    if not settings.db_split_enabled:
        return None
    skip = _user_table_names()
    return [
        table for table in models_module.Base.metadata.sorted_tables if table.name not in skip
    ]


def init_db(*, allow_migrate: bool | None = None) -> None:
    """**显式初始化**入口（脚本 / 测试）；应用启动走 `ensure_schema()`。

    规则（P1.0-02）：
    - **空库**（一张表都没有）：直接建表 —— 没有历史数据可破坏，属于「初始化」；
    - **非空且兼容**：no-op；
    - **非空且不兼容**：只有 `allow_migrate=True` 或 `FUPAN_SCHEMA_MODE=migrate` 才补列，
      否则抛 `RuntimeError`，要求先跑 `scripts/migrate_db.py --apply`。

    为什么要这层闸：`collect_kline` / `backfill_*` 等 CLI 以前直接调 `init_db()`，
    运维对生产库跑一次采集脚本就会**隐式迁移**，这正是「未经授权不迁移」要挡的情形。
    """
    from app import models  # noqa: F401  触发模型注册
    from app.models import Base

    report = schema_report()
    if report["ok"]:
        return
    fresh = report.get("table_count", 0) == 0
    mode = "migrate" if allow_migrate else schema_mode()
    if not fresh and mode != "migrate":
        message = (
            "数据库 Schema 与应用不兼容，且当前不是 migrate 模式，拒绝自动改库。"
            f"缺表 {len(report['missing_tables'])}、缺列 {len(report['missing_columns'])}、"
            f"缺索引 {len(report['missing_indexes'])}。"
            "请先执行 `python scripts/migrate_db.py --db <库文件> --apply`，"
            f"或在明确授权下用 {SCHEMA_MODE_ENV}=migrate 运行。"
        )
        logger.error(message)
        raise RuntimeError(message)
    Base.metadata.create_all(engine, tables=_research_tables(models))
    skip = _user_table_names() if settings.db_split_enabled else frozenset()
    columns = _add_missing_columns(Base, skip_tables=skip)
    indexes = _add_missing_indexes(Base, skip_tables=skip)
    if settings.db_split_enabled:
        user_report = user_schema_report()
        if not user_report["ok"]:
            raise RuntimeError(
                "User DB 未初始化（缺表 "
                + "、".join(user_report["missing"][:8])
                + "）。请显式执行 `python scripts/s6_init_user_db.py`，"
                "应用启动不会自动创建用户库。"
            )
    logger.info(
        "初始化/迁移完成：新建表 %d（fresh=%s）、补列 %d、补索引 %d",
        len(report["missing_tables"]) if fresh else 0,
        fresh,
        len(columns),
        len(indexes),
    )


#: 启动时 Schema 处理方式的显式开关（P0.9-08）：
#: - `verify`（默认）：只检查，不改库；模型要求的表/列/索引缺失 → 启动失败并提示迁移命令
#: - `migrate`：启动时执行 `migrate_schema()`（开发机 `python -m app.main` 显式打开）
#:
#: 读的是**环境变量**而不是 `Settings` 缓存：`python -m app.main` 在 `__main__` 里
#: 设置该变量时，`get_settings()` 早已缓存过一轮，读环境变量才能生效。
SCHEMA_MODE_ENV = "FUPAN_SCHEMA_MODE"
SCHEMA_MODES = ("verify", "migrate")


def schema_mode() -> str:
    raw = (os.environ.get(SCHEMA_MODE_ENV) or settings.schema_mode or "verify").strip().lower()
    if raw not in SCHEMA_MODES:
        raise RuntimeError(
            f"{SCHEMA_MODE_ENV} 只能是 {'/'.join(SCHEMA_MODES)}，当前是 {raw!r}"
        )
    return raw


def migrate_schema(target_engine=None) -> dict:
    """建表 + 补列 + 补索引，返回本次补上的列/索引（幂等）。

    拆分形态（无显式 `target_engine`）下：Research 引擎只建研究表，
    用户表只建在 User 引擎 —— 不会把用户表混进研究库，也不会往只读库写。
    """
    from app import models  # noqa: F401  触发模型注册
    from app.models import Base
    from app.db_roles import user_table_objects

    if settings.db_split_enabled and target_engine is None:
        Base.metadata.create_all(engine, tables=_research_tables(models))
        skip = _user_table_names()
        columns = _add_missing_columns(Base, skip_tables=skip)
        indexes = _add_missing_indexes(Base, skip_tables=skip)
        Base.metadata.create_all(bind=user_engine, tables=user_table_objects())
        return {"columns": columns, "indexes": indexes}

    engine_ = target_engine or engine
    Base.metadata.create_all(engine_)
    columns = _add_missing_columns(Base, engine_)
    indexes = _add_missing_indexes(Base, engine_)
    return {"columns": columns, "indexes": indexes}


def schema_report(target_engine=None, *, include_user_models: bool = True) -> dict:
    """**只读**对比「模型要求」与「库里实际有什么」（P0.9-08）。

    不建表、不补列、不补索引、不装触发器 —— 只用 `PRAGMA table_info` 一类的
    读查询。用于启动前的兼容性检查，也可在只读数据库上安全执行。

    `include_user_models=False` 用于拆分形态下的 Research DB：用户表在独立的
    User DB 里，不应该要求研究库包含它们。
    """
    from sqlalchemy import inspect

    from app import models  # noqa: F401
    from app.models import Base

    engine_ = target_engine or engine
    inspector = inspect(engine_)
    existing_tables = set(inspector.get_table_names())
    skip = set() if include_user_models else _user_table_names()

    missing_tables: list[str] = []
    missing_columns: list[str] = []
    missing_indexes: list[str] = []

    existing_indexes: set[str] = set()
    with engine_.connect() as connection:
        existing_indexes = {
            row[0]
            for row in connection.exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type='index'"
            )
        }
    for table in Base.metadata.sorted_tables:
        if table.name in skip:
            continue
        if table.name not in existing_tables:
            missing_tables.append(table.name)
            continue
        columns = {column["name"] for column in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name not in columns:
                missing_columns.append(f"{table.name}.{column.name}")
        for index in table.indexes:
            if index.name and index.name not in existing_indexes:
                missing_indexes.append(index.name)

    return {
        "ok": not (missing_tables or missing_columns or missing_indexes),
        "table_count": len(existing_tables),
        "missing_tables": missing_tables,
        "missing_columns": missing_columns,
        "missing_indexes": missing_indexes,
    }


def ensure_schema(mode: str | None = None, target_engine=None) -> dict:
    """应用启动时的 Schema 门禁（P0.9-08）。

    - `verify`（默认）：只读检查；缺表/缺列/缺索引 → `RuntimeError`（附迁移命令）
    - `migrate`：显式打开时执行迁移（开发机 / 显式授权的运维命令）

    返回实际执行的动作，供调用方打日志 / 测试断言。
    """
    chosen = (mode or schema_mode()).strip().lower()
    if chosen not in SCHEMA_MODES:
        raise RuntimeError(f"未知的 Schema 模式 {chosen!r}")

    if chosen == "migrate":
        changed = migrate_schema(target_engine)
        logger.info(
            "Schema 迁移已执行（%s= migrate）：补列 %d、补索引 %d",
            SCHEMA_MODE_ENV,
            len(changed["columns"]),
            len(changed["indexes"]),
        )
        return {"mode": "migrate", **changed}

    report = schema_report(target_engine, include_user_models=not settings.db_split_enabled)
    if settings.db_split_enabled:
        # User DB 只做**只读**检查：缺表 → fail closed，绝不在启动时自动建库
        user_report = user_schema_report()
        if not user_report["ok"]:
            message = (
                "User DB 未初始化或缺少用户表（"
                + "、".join(user_report["missing"][:8])
                + "）。请显式执行 `python scripts/s6_init_user_db.py`；"
                "应用启动不会自动创建用户库。"
            )
            logger.error(message)
            raise RuntimeError(message)
    if not report["ok"]:
        detail = []
        if report["missing_tables"]:
            detail.append("缺表 " + "、".join(report["missing_tables"][:8]))
        if report["missing_columns"]:
            detail.append("缺列 " + "、".join(report["missing_columns"][:8]))
        if report["missing_indexes"]:
            detail.append("缺索引 " + "、".join(report["missing_indexes"][:8]))
        message = (
            "数据库 Schema 与应用不兼容（"
            + "；".join(detail)
            + "）。普通启动不会自动改库，请先执行显式迁移："
            "`python scripts/migrate_db.py --db <库文件> --apply`"
            f"（开发机可用 {SCHEMA_MODE_ENV}=migrate 启动）"
        )
        logger.error(message)
        raise RuntimeError(message)
    logger.info("Schema 检查通过（%s=verify，未执行任何 DDL）", SCHEMA_MODE_ENV)
    return {"mode": "verify", **report}


def _add_missing_columns(base, target_engine=None, skip_tables=frozenset()) -> list[str]:
    """给**已存在**的表补上模型里新增的列。

    `create_all` 只建缺的表，**不会给已有的表加列**：模型里新加一个字段
    （比如 `market_sentiment.up5_count`），老库上不会出现，接口一读就 500。
    项目没引入 Alembic，也不想为一张个人自用的库上那一整套，所以这里做最小
    可用的迁移：**只 ADD COLUMN，且只加可空列**。

    为什么不自动处理删列/改类型：那两件事有数据丢失风险，值得人工看一眼
    （而且极少发生）。加列是纯增量、幂等的，才适合自动化。

    返回补上的列名列表，只用于开日志。
    """
    from sqlalchemy import inspect, text

    engine_ = target_engine or engine
    added: list[str] = []
    inspector = inspect(engine_)
    with engine_.begin() as connection:
        for table in base.metadata.sorted_tables:
            if table.name in skip_tables:
                continue
            if not inspector.has_table(table.name):
                continue  # create_all 刚建的（或这张表还没建），列肯定是全的
            existing = {column["name"] for column in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in existing:
                    continue
                default_sql = _column_default_sql(column)
                if not column.nullable and default_sql is None:
                    # SQLite 的 ADD COLUMN 不带 DEFAULT 时老行取 NULL，而模型声明的可能是
                    # 非空列（如 `Mapped[datetime]`）—— 造出与模型矛盾的 NULL 行，比跳过更糟。
                    # 走到这里的两种情形：① 列根本没默认值；② 默认值是 `default=_now` 这类
                    # **可调用**对象 —— SQLite 的 DEFAULT 只收**常量**，函数默认值写不进去。
                    # ⚠️ **抛异常阻止启动**（2026-10-22 从「记 error 日志后跳过」改）：
                    # 跳过的后果是服务照常起来、读该列的接口一调就 500，而且要等到有人
                    # 点开那个页面才发现；启动失败虽然难看，但一眼就知道「库缺列、先迁移」。
                    # 宁可服务起不来，也不要带着缺列的库跑一天。
                    message = (
                        f"表 {table.name} 新增了非空列 {column.name}，但没有可用的常量默认值"
                        "（SQLite 的 ADD COLUMN 只接受常量 DEFAULT，`default=_now` 这类函数"
                        "默认值不行），需要手工迁移后再启动"
                    )
                    logger.error(message)
                    raise RuntimeError(message)
                column_type = column.type.compile(engine_.dialect)
                # 有可用常量默认值时**显式带上 DEFAULT**：不带的话老行一律是 NULL
                #（对非空列不可接受，对可空列也会让「缺省值」语义丢失）。2026-10-10 修。
                clause = f" DEFAULT {default_sql}" if default_sql is not None else ""
                connection.execute(
                    text(
                        f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" '
                        f"{column_type}{clause}"
                    )
                )
                added.append(f"{table.name}.{column.name}")
    if added:
        logger.info("已为老库补上新增列：%s", "、".join(added))
    return added


def _column_default_sql(column) -> str | None:
    """能写进 `ADD COLUMN ... DEFAULT ?` 的**常量**默认值文本；拿不到常量就返回 None。

    SQLite 的 `ADD COLUMN` 只接受常量默认值（不接受函数 / 子查询），所以：
    - `server_default`（`text()` 或字符串）：直接用它的 SQL 文本
    - Python 侧 `default` 且是**标量常量**（int / float / str / bool）：渲染成字面量
    - 可调用对象（`default=_now`）：无法当常量 → None，由调用方决定跳过并告警

    只认这几种常见类型，其余（`default=func.now()` 之类）一律 None，交人工处理 ——
    自动迁移宁可不做，也不要写出一条 SQLite 执行不了的 DDL 让整个启动失败。
    """
    if column.server_default is not None:
        return str(column.server_default.arg)
    default = column.default
    if default is None:
        return None
    arg = getattr(default, "arg", None)
    if arg is None or callable(arg):
        return None
    if isinstance(arg, bool):  # 必须在 int 之前判：bool 是 int 的子类
        return "1" if arg else "0"
    if isinstance(arg, (int, float)):
        return repr(arg)
    if isinstance(arg, str):
        return "'" + arg.replace("'", "''") + "'"
    return None


def _add_missing_indexes(base, target_engine=None, skip_tables=frozenset()) -> list[str]:
    """给**已存在**的表补上模型里新增的索引。

    ⚠️ 为什么需要它：`create_all` 只给「还没有的表」建索引，已存在的表**连索引一起
    跳过** —— 模型里新加的复合索引（如 `stock_daily.code+trade_date`）在老库上不会
    自动出现，`EXPLAIN` 仍走全表扫描/临时 B 树，等于改了没用（2026-10-10 实测确认）。
    项目没上 Alembic，所以这里做和 `_add_missing_columns` 一样的最小迁移：**只建缺失的
    索引**（SQLite 索引名全局唯一，按名字判断），纯增量、幂等。

    返回补上的索引名列表，只用于开日志。删索引/改索引有意不自动做（同 `_add_missing_columns`
    的取舍：有风险的事留人工）。
    """
    from sqlalchemy import inspect
    from sqlalchemy.schema import CreateIndex

    engine_ = target_engine or engine
    added: list[str] = []
    inspector = inspect(engine_)
    with engine_.begin() as connection:
        existing = {
            row[0]
            for row in connection.exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type='index'"
            )
        }
        for table in base.metadata.sorted_tables:
            if table.name in skip_tables:
                continue
            if not inspector.has_table(table.name):
                continue  # create_all 刚建的（或这张表还没建），索引肯定已随之建好
            for index in table.indexes:
                if index.name in existing:
                    continue
                connection.execute(CreateIndex(index))
                existing.add(index.name)
                added.append(index.name)
    if added:
        logger.info("已为老库补上新增索引：%s", "、".join(added))
    return added


class ResearchDBReadOnlyError(RuntimeError):
    """S6.2：Research DB 处于只读形态（`FUPAN_DB_SPLIT_ENABLED=true`）时仍尝试写。

    这是**应用层 fail closed**：采集/CLI/子进程在灰度形态下不得写研究库，
    即便绕过也只会在 SQLite 层被 `mode=ro` + `PRAGMA query_only` 拦住。
    """


def research_writable() -> bool:
    """Research DB 当前是否允许写入（仅拆分关闭时允许）。"""
    return not settings.db_split_enabled


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    """**Research DB 写**操作使用：自动提交，异常回滚。

    ⚠️ S6.2 起该入口只用于采集/CLI/后台任务等**研究库写**路径；查询请用
    `research_session_scope()`，用户域写请用 `user_session_scope()`。
    拆分打开（灰度）时直接拒绝 —— 研究库已经只读，写路径必须在更早的
    配置/OS 层就被关闭，不能在这里静默失败。
    """
    if not research_writable():
        raise ResearchDBReadOnlyError(
            "RESEARCH_DB_READONLY: 研究库已按只读形态运行，拒绝写操作"
            "（采集/CLI 必须在灰度形态下关闭）"
        )
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def research_session_scope() -> Generator[Session, None, None]:
    """**Research DB 只读**查询使用：不提交、异常回滚、结束关闭。

    用于 API 里需要「查询期间另开一个连接」的场景（例如按需现取后重新读取）。
    拆分关闭时与 `session_scope()` 行为一致（提交是空事务）。
    """
    session = ResearchSessionLocal()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Generator[Session, None, None]:
    """**兼容入口**：拆分关闭时研究/用户同库。

    S6.2 起新增 `get_research_db` / `get_user_db`，路由必须显式选择其一；
    本函数保留只为极少数「确实无法归类」的内部调用，新增路由禁止使用
    （由 `tests/test_s7_route_ownership.py` 静态检查兜住）。
    """
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def get_research_db() -> Generator[Session, None, None]:
    """只读 Research DB 会话（拆分关闭时与 `get_db` 相同）。"""
    session = ResearchSessionLocal()
    try:
        yield session
    finally:
        session.close()


@contextmanager
def user_session_scope() -> Generator[Session, None, None]:
    """User DB 写操作：自动提交，异常回滚。"""
    session = UserSessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_user_db() -> Generator[Session, None, None]:
    """User DB 会话（可写）；拆分关闭时与 `get_db` 相同。"""
    session = UserSessionLocal()
    try:
        yield session
    finally:
        session.close()


def init_user_db() -> dict:
    """**显式**初始化 User DB（只建 10 张用户表）。

    规则：
    - 只有显式调用（部署步骤/测试）才建表，启动流程不得自动调用；
    - Research DB 永远不会经由本函数建表；
    - 返回用户表清单，供部署日志与证据使用。
    """
    from sqlalchemy import inspect

    from app import models  # noqa: F401  触发模型注册
    from app.db_roles import USER_MODEL_NAMES, user_table_objects

    tables = user_table_objects()
    models.Base.metadata.create_all(bind=user_engine, tables=tables)
    existing = set(inspect(user_engine).get_table_names())
    missing = [name for name in USER_MODEL_NAMES if getattr(models, name).__tablename__ not in existing]
    if missing:
        raise RuntimeError(f"User DB 初始化后仍缺表：{missing}")
    return {
        "engine": str(user_engine.url),
        "tables": [table.name for table in tables],
    }


def user_schema_report() -> dict:
    """User DB 只读检查（不建表）：返回表是否存在与行数。"""
    from sqlalchemy import inspect, text

    inspector = inspect(user_engine)
    existing = set(inspector.get_table_names())
    from app.db_roles import USER_MODEL_NAMES
    from app import models

    expected = [getattr(models, name).__tablename__ for name in USER_MODEL_NAMES]
    missing = [name for name in expected if name not in existing]
    counts: dict[str, int] = {}
    if not missing:
        with user_engine.connect() as connection:
            for name in expected:
                counts[name] = int(
                    connection.execute(text(f'SELECT COUNT(*) FROM "{name}"')).scalar() or 0
                )
    return {
        "ok": not missing,
        "missing": missing,
        "tables": expected,
        "row_counts": counts,
        "url": str(user_engine.url),
    }


def _merge_duplicate_keys(model, rows: list[dict], *, fill: bool) -> list[dict]:
    """同一批写入里主键重复时先合并（后出现的行覆盖前面的；`fill=True` 时 None 不覆盖非空）。

    数据源对同一主键返回多行并不罕见（2026-12-16 iFinD 对 300880 的同一交易日返回了
    两条 DDE 行，一条只有主力净流入、一条只有 5日DDE）。`upsert_fill` 的
    `session.get` 看不到同批待插入的行，`upsert_many*` 的 SQLite `ON CONFLICT DO UPDATE`
    也不允许同一条语句影响同一行两次 —— 两处都会直接抛 IntegrityError，一步失败就让
    整条尾部链路记 partial、20:00 推告警。把去重放在所有 upsert 的公共入口，任何采集
    模块都不会再被上游重复行打断；调用方的业务校验（如 `collect_dde._merge_duplicate_dates`）
    仍保留，形成双保险。
    """
    if len(rows) <= 1:
        return rows
    pks = [column.name for column in model.__table__.primary_key.columns]
    merged: dict[tuple, dict] = {}
    order: list[tuple] = []
    dropped = 0
    for row in rows:
        key = tuple(row[name] for name in pks)
        if key not in merged:
            merged[key] = dict(row)
            order.append(key)
            continue
        dropped += 1
        target = merged[key]
        for name, value in row.items():
            if fill and value is None and target.get(name) is not None:
                continue
            target[name] = value
    if dropped:
        logger.warning(
            "%s 同批出现 %d 行重复主键，已按主键合并后写入",
            model.__tablename__,
            dropped,
        )
    return [merged[key] for key in order]


def upsert(session: Session, model, rows: list[dict]) -> int:
    """按主键 upsert，保证重复采集幂等。

    放在这里而不是某个采集模块里：多个采集模块都要用，
    放在其中任何一个都会造成循环导入。

    只适合几十到几百行的小批量 —— 它逐行 `session.merge`，每行都要先 SELECT
    一次。上万行请用 `upsert_many`。
    """
    rows = _merge_duplicate_keys(model, rows, fill=False)
    for row in rows:
        session.merge(model(**row))
    return len(rows)


def upsert_fill(session: Session, model, rows: list[dict]) -> int:
    """按主键 upsert，但**新数据里的 None 不覆盖库里已有的值**。

    给「数据源会偶发漏字段」的采集用。`upsert` 走 `session.merge`，null 会
    直接写进去 —— 上游一次不完整的响应就能把之前采到的数据抹掉。缺数据可以
    等下次采集自然补齐，抹掉的数据只能重新回补，代价完全不同。

    非空的新值照常覆盖（订正仍然生效），只有「新的空 vs 库里的非空」才保留旧值。
    """
    rows = _merge_duplicate_keys(model, rows, fill=True)
    table = model.__table__
    pks = [column.name for column in table.primary_key.columns]
    for row in rows:
        key = row[pks[0]] if len(pks) == 1 else tuple(row[name] for name in pks)
        existing = session.get(model, key)
        if existing is None:
            session.add(model(**row))
            continue
        for name, value in row.items():
            if value is None and getattr(existing, name) is not None:
                continue
            setattr(existing, name, value)
    return len(rows)


# 单条 INSERT 里塞多少行。SQLite 的参数上限是 32766（3.32 起），
# 一行十几个列，500 行约 6000 个参数，留足余量
_UPSERT_CHUNK = 500


def upsert_many(session: Session, model, rows: list[dict]) -> int:
    """批量 upsert，走 SQLite 的 `ON CONFLICT DO UPDATE`。

    为什么需要它：`upsert` 逐行 merge，全市场日线一次几万行、首次建库上百万行，
    逐行 SELECT 会把采集拖到几十分钟。这里把几百行并成一条语句，
    同样是幂等的，但快两个数量级。

    要求 `rows` 的每个 dict 列必须一致 —— 多行 VALUES 不支持各行列不同。

    ⚠️ 与 `upsert_fill` 的差别（用之前要想清楚）：这一批里带了的列**一律照写**，
    `None` 也会把库里的非空值刷成 NULL。所以「来源这次没返回某列」时整批都是
    None，一次重采就能把已存好的值全抹掉 —— 调用方要么像 `collect_universe`
    那样整列全空时干脆不带这一列，要么改用 `upsert_fill`。**别把没校验过的
    上游数据直接喂进来。**

    行数多、又需要「不覆盖已有非空值」时用 `upsert_many_fill`（同样是批量语句）。
    """
    if not rows:
        return 0
    rows = _merge_duplicate_keys(model, rows, fill=False)

    table = model.__table__
    primary_keys = [column.name for column in table.primary_key.columns]
    # 只更新这一批里真的带了的列，免得把没传的列刷成 NULL
    value_columns = [
        column.name
        for column in table.columns
        if column.name not in primary_keys and column.name in rows[0]
    ]

    for start in range(0, len(rows), _UPSERT_CHUNK):
        chunk = rows[start : start + _UPSERT_CHUNK]
        statement = sqlite_insert(table).values(chunk)
        if not value_columns:
            # 整张表只有主键列（如 stock_concept）：没有可更新的列，冲突时忽略即可
            session.execute(
                statement.on_conflict_do_nothing(index_elements=primary_keys)
            )
            continue
        session.execute(
            statement.on_conflict_do_update(
                index_elements=primary_keys,
                set_={name: statement.excluded[name] for name in value_columns},
            )
        )
    return len(rows)


def upsert_many_fill(session: Session, model, rows: list[dict]) -> int:
    """`upsert_many` 的 **fill 版**：新数据里的 `None` **不覆盖**库里已有的非空值。

    为什么需要它（而不直接用 `upsert_fill`）：`upsert_fill` 逐行 `session.get`，
    只适合几十到几百行；全市场日线一次几万行、首次建库上百万行，用它会把采集拖到
    几十分钟（这也正是 `upsert_many` 存在的原因）。这里仍走一条批量 `ON CONFLICT`，
    只把 SET 换成 `COALESCE(excluded.列, 表.列)`：
    - 新的**非空**值照常覆盖（来源订正仍然生效）
    - 新的**空**值遇库里非空 → 保留旧值

    给「数据源会偶发漏字段、且一次几万行」的采集用（当前只有 `collect_kline`）。
    整列全空的情形 `collect_kline._fetch_day` 仍会先把那一列 pop 掉（那是另一层保护，
    防的是「一次重采把整列刷空」）；这里补的是「**个别行**漏字段」的那类静默覆盖。
    """
    if not rows:
        return 0
    rows = _merge_duplicate_keys(model, rows, fill=True)

    table = model.__table__
    primary_keys = [column.name for column in table.primary_key.columns]
    value_columns = [
        column.name
        for column in table.columns
        if column.name not in primary_keys and column.name in rows[0]
    ]

    for start in range(0, len(rows), _UPSERT_CHUNK):
        chunk = rows[start : start + _UPSERT_CHUNK]
        statement = sqlite_insert(table).values(chunk)
        if not value_columns:
            # 整张表只有主键列：没有可更新的列，冲突时忽略
            session.execute(
                statement.on_conflict_do_nothing(index_elements=primary_keys)
            )
            continue
        session.execute(
            statement.on_conflict_do_update(
                index_elements=primary_keys,
                set_={
                    name: func.coalesce(statement.excluded[name], table.c[name])
                    for name in value_columns
                },
            )
        )
    return len(rows)
