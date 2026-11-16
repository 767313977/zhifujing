"""M6.7.4 B3：研究产物血缘 manifest（内部契约，不改公开 API）。

每份研究产物（backtest JSON / research CSV / IC / walk-forward / bootstrap /
选股快照 / 趋势引擎报告 / CLI summary）都必须能回答：

- 谁生成的（代码 SHA、分支、算法版本、参数哈希）；
- 用的是什么数据（revision、库指纹、数据集/供应商、价格域、PIT 策略）；
- 在什么时点（as_of / known_at）、什么池子（universe revision）；
- 是否通过准入（eligibility、quality_status、formal_report_allowed）。

缺字段时显式写 `UNKNOWN` 并记录原因，不得编造。正式产物缺身份字段 → 拒绝生成。
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import tempfile
import threading
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path

UNKNOWN = "UNKNOWN"
NOT_AVAILABLE = "N/A"
DATA_REVISION_UNKNOWN = "DATA_REVISION_UNKNOWN"

SCHEMA_VERSION = "m675-manifest-1"
SIGNATURE_SHA256 = "SHA256"
SIGNATURE_HMAC = "HMAC-SHA256"
SUPPORTED_SCHEMAS = {SCHEMA_VERSION, "m674-manifest-1"}

#: 同一路径的并发写串行化，避免 artifact/sidecar 交叉覆盖。
_WRITE_LOCKS: dict[str, threading.Lock] = {}
_WRITE_LOCKS_GUARD = threading.Lock()


def _write_lock(path: Path) -> threading.Lock:
    key = str(path.resolve())
    with _WRITE_LOCKS_GUARD:
        lock = _WRITE_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _WRITE_LOCKS[key] = lock
        return lock


FORMAL_REPORT_ALLOWED = True

#: 任何产物都必须携带的字段（缺失 → 直接判非法）。
REQUIRED_FIELDS = (
    "artifact_id",
    "artifact_type",
    "created_at",
    "code_sha",
    "branch",
    "research_mode",
    "price_domain",
    "data_revision",
    "db_identity",
    "dataset_ids",
    "provider_ids",
    "as_of_date",
    "known_at",
    "algorithm_version",
    "params_hash",
    "eligibility_result",
    "quality_status",
    "formal_report_allowed",
)

#: 正式产物额外要求（缺一即拒绝写入正式目录）。
FORMAL_REQUIRED_FIELDS = (
    "price_series_metadata",
    "universe_revision",
    "coverage_window",
    "pit_policy_version",
)

#: 允许显式 UNKNOWN 但必须记录原因的字段。
UNKNOWN_ALLOWED_WITH_REASON = (
    "data_revision",
    "db_identity",
    "price_domain",
    "as_of_date",
    "known_at",
    "universe_revision",
    "coverage_window",
)

#: 正式产物中不允许 UNKNOWN 的字段（必须可核验）。
FORMAL_FORBIDDEN_UNKNOWN = ("data_revision", "db_identity", "price_domain", "params_hash")

_ABS_PATH = re.compile(r"^(?:[A-Za-z]:[\\/]|/|\\\\)")


class ManifestError(ValueError):
    """manifest 缺失、非法或不允许正式落盘。"""


@dataclass(frozen=True)
class ArtifactManifest:
    artifact_id: str
    artifact_type: str
    created_at: str
    code_sha: str = UNKNOWN
    branch: str = UNKNOWN
    research_mode: str = "NON_PIT_EXPLORATORY"
    price_domain: str = UNKNOWN
    price_series_metadata: dict = field(default_factory=dict)
    data_revision: str = DATA_REVISION_UNKNOWN
    db_identity: str = DATA_REVISION_UNKNOWN
    dataset_ids: tuple[str, ...] = ()
    provider_ids: tuple[str, ...] = ()
    as_of_date: str | None = None
    known_at: str | None = None
    universe_revision: str | None = None
    coverage_window: dict | None = None
    algorithm_version: str = UNKNOWN
    params_hash: str = UNKNOWN
    pit_policy_version: str = UNKNOWN
    eligibility_result: dict = field(default_factory=dict)
    quality_status: str = UNKNOWN
    formal_report_allowed: bool = False
    unknown_reasons: dict = field(default_factory=dict)
    artifact_hash: str = ""
    #: M6.7.5：schema 版本 / 签名算法 / key id（不保存任何密钥）。
    schema_version: str = SCHEMA_VERSION
    signature_algorithm: str = SIGNATURE_SHA256
    key_id: str = ""

    def as_dict(self) -> dict:
        payload = asdict(self)
        payload["dataset_ids"] = list(self.dataset_ids)
        payload["provider_ids"] = list(self.provider_ids)
        return payload

    def with_hash(self) -> "ArtifactManifest":
        return replace(self, artifact_hash=manifest_hash(self))


def _canonical(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _signature_body(payload: dict) -> dict:
    return {key: value for key, value in payload.items() if key not in {"artifact_hash", "manifest_signature", "artifact_path"}}


def manifest_hash(manifest: ArtifactManifest | dict) -> str:
    payload = manifest.as_dict() if isinstance(manifest, ArtifactManifest) else dict(manifest)
    payload.pop("artifact_hash", None)
    return hashlib.sha256(_canonical(_signature_body(payload)).encode("utf-8")).hexdigest().upper()


def params_hash(params: dict | None) -> str:
    """参数哈希：空参数也要有确定值，不能返回空串。"""
    text = _canonical(params or {})
    return hashlib.sha256(text.encode("utf-8")).hexdigest().upper()


def payload_hash(payload) -> str:
    """产物内容哈希（用于 manifest ↔ 文件稳定关联）。"""
    if isinstance(payload, (bytes, bytearray)):
        body = bytes(payload)
    else:
        body = _canonical(payload).encode("utf-8")
    return hashlib.sha256(body).hexdigest().upper()


def _contains_abs_path(value) -> bool:
    if isinstance(value, str):
        return bool(_ABS_PATH.match(value))
    if isinstance(value, dict):
        return any(_contains_abs_path(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(_contains_abs_path(item) for item in value)
    return False


def build_manifest(
    *,
    artifact_id: str,
    artifact_type: str,
    research_mode: str,
    formal_report_allowed: bool,
    quality_status: str,
    eligibility_result: dict | None = None,
    code_sha: str | None = None,
    branch: str | None = None,
    price_domain: str | None = None,
    price_series_metadata: dict | None = None,
    data_revision: str | None = None,
    db_identity: str | None = None,
    dataset_ids: tuple[str, ...] | list[str] = (),
    provider_ids: tuple[str, ...] | list[str] = (),
    as_of_date: str | None = None,
    known_at: str | None = None,
    universe_revision: str | None = None,
    coverage_window: dict | None = None,
    algorithm_version: str | None = None,
    params: dict | None = None,
    pit_policy_version: str | None = None,
    unknown_reasons: dict | None = None,
    created_at: str | None = None,
    schema_version: str = SCHEMA_VERSION,
    signature_algorithm: str = SIGNATURE_SHA256,
    key_id: str = "",
) -> ArtifactManifest:
    """构造 manifest；所有缺失值一律显式 UNKNOWN，不猜当前值。"""
    reasons = dict(unknown_reasons or {})
    if not artifact_id:
        raise ManifestError("artifact_id 不能为空")
    if not artifact_type:
        raise ManifestError("artifact_type 不能为空")

    manifest = ArtifactManifest(
        artifact_id=str(artifact_id),
        artifact_type=str(artifact_type),
        created_at=created_at or datetime.now(timezone.utc).isoformat(),
        code_sha=(code_sha or UNKNOWN),
        branch=(branch or UNKNOWN),
        research_mode=str(research_mode),
        price_domain=(price_domain or UNKNOWN),
        price_series_metadata=dict(price_series_metadata or {}),
        data_revision=(data_revision or DATA_REVISION_UNKNOWN),
        db_identity=(db_identity or DATA_REVISION_UNKNOWN),
        dataset_ids=tuple(dataset_ids),
        provider_ids=tuple(provider_ids),
        as_of_date=as_of_date,
        known_at=known_at,
        universe_revision=universe_revision,
        coverage_window=coverage_window,
        algorithm_version=(algorithm_version or UNKNOWN),
        params_hash=params_hash(params),
        pit_policy_version=(pit_policy_version or UNKNOWN),
        eligibility_result=dict(eligibility_result or {}),
        quality_status=str(quality_status),
        formal_report_allowed=bool(formal_report_allowed),
        unknown_reasons=reasons,
        schema_version=schema_version,
        signature_algorithm=signature_algorithm,
        key_id=key_id,
    )
    if _contains_abs_path(manifest.db_identity) or _contains_abs_path(manifest.as_dict()):
        raise ManifestError("manifest 不得包含个人绝对路径或库文件路径")
    return manifest.with_hash()


def validate_manifest(manifest: ArtifactManifest | dict) -> dict:
    """结构化校验；不抛异常，便于批量审计。正式门禁用 `require_formal_manifest`。"""
    payload = manifest.as_dict() if isinstance(manifest, ArtifactManifest) else dict(manifest)
    flags: list[str] = []
    reasons = payload.get("unknown_reasons") or {}
    schema = payload.get("schema_version")
    if schema and schema not in SUPPORTED_SCHEMAS:
        flags.append("SCHEMA_VERSION_UNSUPPORTED")
    algorithm = payload.get("signature_algorithm") or SIGNATURE_SHA256
    if algorithm not in {SIGNATURE_SHA256, SIGNATURE_HMAC}:
        flags.append("SIGNATURE_ALGORITHM_UNSUPPORTED")
    for name in REQUIRED_FIELDS:
        value = payload.get(name)
        if name in UNKNOWN_ALLOWED_WITH_REASON and reasons.get(name):
            # 显式 UNKNOWN/N/A + 记录原因 = 合规
            continue
        if value is None or value == "" or (isinstance(value, (list, tuple)) and not value and name in {"eligibility_result"}):
            flags.append(f"MISSING_{name.upper()}")
    if payload.get("formal_report_allowed"):
        for name in FORMAL_REQUIRED_FIELDS:
            value = payload.get(name)
            if value in (None, "", {}, []):
                flags.append(f"MISSING_{name.upper()}")
        for name in FORMAL_FORBIDDEN_UNKNOWN:
            if payload.get(name) in (UNKNOWN, DATA_REVISION_UNKNOWN, NOT_AVAILABLE, None):
                flags.append(f"FORMAL_{name.upper()}_UNKNOWN")
        eligibility = payload.get("eligibility_result") or {}
        if not eligibility.get("formal_report_allowed"):
            flags.append("FORMAL_WITHOUT_ELIGIBLE_RESULT")
        if payload.get("quality_status") != "PASS":
            flags.append("FORMAL_QUALITY_NOT_PASS")
    for name in UNKNOWN_ALLOWED_WITH_REASON:
        if payload.get(name) in (UNKNOWN, DATA_REVISION_UNKNOWN, NOT_AVAILABLE, None) and not reasons.get(name):
            flags.append(f"UNKNOWN_WITHOUT_REASON_{name.upper()}")
    signature = payload.get("manifest_signature")
    if signature:
        if algorithm == SIGNATURE_SHA256 and signature != manifest_hash(payload):
            flags.append("MANIFEST_SIGNATURE_MISMATCH")
        # HMAC 需要密钥，由 verify_artifact 完成
    elif payload.get("artifact_hash") and payload["artifact_hash"] != manifest_hash(payload):
        flags.append("ARTIFACT_HASH_MISMATCH")
    return {
        "valid": not flags,
        "flags": flags,
        "formal_report_allowed": bool(payload.get("formal_report_allowed")),
        "artifact_hash": payload.get("artifact_hash", ""),
    }


def require_formal_manifest(manifest: ArtifactManifest | dict) -> dict:
    """正式产物门禁：不完整 / 未准入 → 拒绝生成。"""
    payload = manifest.as_dict() if isinstance(manifest, ArtifactManifest) else dict(manifest)
    if not payload.get("formal_report_allowed"):
        raise ManifestError("formal_report_allowed=False，不得写入正式报告目录")
    verdict = validate_manifest(payload)
    if not verdict["valid"]:
        raise ManifestError(f"正式产物 manifest 不完整：{verdict['flags']}")
    return verdict


def _assert_safe_target(target: Path) -> None:
    if ".." in target.parts:
        raise ManifestError("产物路径不得包含 ..")
    for part in (target, *target.parents):
        if part.exists() and part.is_symlink():
            raise ManifestError(f"拒绝写入 symlink 路径：{part}")


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    except Exception:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
        raise


def _sign(body: dict, signing_key: bytes | None) -> str:
    if signing_key:
        return hmac.new(signing_key, _canonical(_signature_body(body)).encode("utf-8"), hashlib.sha256).hexdigest().upper()
    return hashlib.sha256(_canonical(_signature_body(body)).encode("utf-8")).hexdigest().upper()


def write_artifact(
    path: Path | str,
    payload,
    manifest: ArtifactManifest,
    *,
    formal: bool = False,
    signing_key: bytes | None = None,
    key_id: str = "",
) -> dict:
    """写产物 + 同名 `.manifest.json` 侧车文件（原子替换）。

    - `formal=True` 时先过门禁；未准入/不完整直接抛错，**不静默跳过**；
    - 传入 `signing_key` 时使用 HMAC-SHA256（密钥不落盘），否则为 SHA-256
      （只能发现损坏/简单篡改，不能抵御有写权限的伪造）；
    - symlink / `..` 路径拒绝；产物与侧车一致哈希。
    """
    target = Path(path)
    _assert_safe_target(target)
    with _write_lock(target):
        return _write_artifact_locked(
            target, payload, manifest, formal=formal, signing_key=signing_key, key_id=key_id
        )


def _write_artifact_locked(
    target: Path,
    payload,
    manifest: ArtifactManifest,
    *,
    formal: bool,
    signing_key: bytes | None,
    key_id: str,
) -> dict:
    """单路径串行化后的实际写入。"""
    if formal:
        require_formal_manifest(manifest)
    algorithm = SIGNATURE_HMAC if signing_key else SIGNATURE_SHA256
    documented = replace(manifest, signature_algorithm=algorithm, key_id=key_id)
    documented = replace(documented, artifact_hash=manifest_hash(documented))
    verdict = validate_manifest(documented)
    if not verdict["valid"]:
        raise ManifestError(f"manifest 非法：{verdict['flags']}")

    payload_text = (
        payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, indent=2, default=str)
    )
    artifact_digest = hashlib.sha256(payload_text.encode("utf-8")).hexdigest().upper()
    manifest_payload = documented.as_dict()
    manifest_payload["artifact_hash"] = artifact_digest
    manifest_payload["manifest_signature"] = _sign(documented.as_dict(), signing_key)
    manifest_payload["artifact_path"] = target.name

    sidecar = target.with_name(target.name + ".manifest.json")
    sidecar_text = json.dumps(manifest_payload, ensure_ascii=False, indent=2)
    _atomic_write(target, payload_text)
    try:
        _atomic_write(sidecar, sidecar_text)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return {"artifact": str(target), "manifest": str(sidecar), "artifact_hash": artifact_digest}


def verify_artifact(
    path: Path | str,
    sidecar: Path | str | None = None,
    *,
    signing_key: bytes | None = None,
    expected_key_id: str | None = None,
) -> dict:
    """独立校验产物与侧车；返回 flags，不抛异常。"""
    target = Path(path)
    sidecar_path = Path(sidecar) if sidecar else target.with_name(target.name + ".manifest.json")
    flags: list[str] = []
    if target.is_symlink() or sidecar_path.is_symlink():
        flags.append("SYMLINK_PATH")
    if not target.exists():
        flags.append("ARTIFACT_MISSING")
    if not sidecar_path.exists():
        flags.append("SIDECAR_MISSING")
    if flags:
        return {"valid": False, "flags": flags}
    try:
        payload = json.loads(sidecar_path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {"valid": False, "flags": ["SIDECAR_UNREADABLE"]}

    schema = payload.get("schema_version")
    if schema and schema not in SUPPORTED_SCHEMAS:
        flags.append("SCHEMA_VERSION_UNSUPPORTED")
    algorithm = payload.get("signature_algorithm") or SIGNATURE_SHA256
    signature = payload.get("manifest_signature")
    if not signature:
        flags.append("SIGNATURE_MISSING")
    if expected_key_id is not None and payload.get("key_id", "") != expected_key_id:
        flags.append("KEY_ID_MISMATCH")
    if payload.get("artifact_path") != target.name:
        flags.append("ARTIFACT_PATH_MISMATCH")
    body = target.read_text(encoding="utf-8")
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest().upper()
    if digest != payload.get("artifact_hash"):
        flags.append("ARTIFACT_CONTENT_MISMATCH")
    if signature:
        if algorithm == SIGNATURE_HMAC:
            if signing_key is None:
                flags.append("SIGNATURE_KEY_REQUIRED")
            elif signature != _sign(payload, signing_key):
                flags.append("SIGNATURE_INVALID")
        elif algorithm == SIGNATURE_SHA256:
            if signature != manifest_hash(payload):
                flags.append("SIGNATURE_INVALID")
        else:
            flags.append("SIGNATURE_ALGORITHM_UNSUPPORTED")
    return {"valid": not flags, "flags": flags}
