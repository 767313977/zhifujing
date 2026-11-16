"""M6.7.5 B11：Artifact manifest 侧车签名攻击测试。"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from app.services.trend_engine import artifact_manifest as am

KEY = b"m675-test-key-not-a-production-secret"


def _manifest(**overrides) -> am.ArtifactManifest:
    params = {
        "artifact_id": "m675-artifact-1",
        "artifact_type": "backtest_json",
        "research_mode": "NON_PIT_EXPLORATORY",
        "formal_report_allowed": False,
        "quality_status": "NON_PIT_EXPLORATORY",
        "eligibility_result": {"formal_report_allowed": False},
        "unknown_reasons": {
            "data_revision": "revision 未安装",
            "db_identity": "revision 不可用",
            "price_domain": "无因子",
            "as_of_date": "探索",
            "known_at": "探索",
            "universe_revision": "无",
            "coverage_window": "无",
        },
        "created_at": "2026-11-16T00:00:00+00:00",
    }
    params.update(overrides)
    return am.build_manifest(**params)


def _write(tmp_path: Path, payload=None, *, key=KEY, key_id="k1") -> tuple[Path, Path]:
    target = tmp_path / "report.json"
    result = am.write_artifact(target, payload or {"value": 1}, _manifest(), signing_key=key, key_id=key_id)
    return target, Path(result["manifest"])


def test_valid_sha_and_hmac_artifact(tmp_path: Path) -> None:
    target, sidecar = _write(tmp_path, key=None)
    assert am.verify_artifact(target, sidecar)["valid"] is True

    target2, sidecar2 = _write(tmp_path / "hmac", key=KEY)
    assert am.verify_artifact(target2, sidecar2, signing_key=KEY)["valid"] is True
    assert "SIGNATURE_KEY_REQUIRED" in am.verify_artifact(target2, sidecar2)["flags"]
    assert "SIGNATURE_INVALID" in am.verify_artifact(target2, sidecar2, signing_key=b"wrong")["flags"]


def test_key_is_never_stored(tmp_path: Path) -> None:
    target, sidecar = _write(tmp_path)
    text = sidecar.read_text(encoding="utf-8")
    assert "m675-test-key" not in text
    assert "signing_key" not in text
    assert json.loads(text)["signature_algorithm"] == am.SIGNATURE_HMAC


def test_attack_1_artifact_content_modified(tmp_path: Path) -> None:
    target, sidecar = _write(tmp_path)
    target.write_text('{"value": 2}', encoding="utf-8")
    flags = am.verify_artifact(target, sidecar, signing_key=KEY)["flags"]
    assert "ARTIFACT_CONTENT_MISMATCH" in flags


def test_attack_2_manifest_field_modified(tmp_path: Path) -> None:
    target, sidecar = _write(tmp_path, key=None)
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    data["quality_status"] = "PASS"
    sidecar.write_text(json.dumps(data), encoding="utf-8")
    flags = am.verify_artifact(target, sidecar)["flags"]
    assert "SIGNATURE_INVALID" in flags


def test_attack_3_swap_sidecar_from_other_artifact(tmp_path: Path) -> None:
    target_a, sidecar_a = _write(tmp_path / "a", key=None)
    target_b, _sidecar_b = _write(tmp_path / "b", payload={"value": 9}, key=None)
    flags = am.verify_artifact(target_b, sidecar_a)["flags"]
    assert {"ARTIFACT_PATH_MISMATCH", "ARTIFACT_CONTENT_MISMATCH", "SIGNATURE_INVALID"} & set(flags)


def test_attack_4_old_manifest_on_new_artifact(tmp_path: Path) -> None:
    old_target, old_sidecar = _write(tmp_path / "old", payload={"v": 1}, key=None)
    new_target = tmp_path / "new.json"
    new_target.write_text('{"v": 2}', encoding="utf-8")
    # 旧 manifest 的 artifact_path 是旧文件名 → 路径不匹配
    flags = am.verify_artifact(new_target, old_sidecar)["flags"]
    assert "ARTIFACT_PATH_MISMATCH" in flags
    assert old_target.exists()


def test_attack_5_signature_removed(tmp_path: Path) -> None:
    target, sidecar = _write(tmp_path, key=None)
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    data.pop("manifest_signature")
    sidecar.write_text(json.dumps(data), encoding="utf-8")
    assert "SIGNATURE_MISSING" in am.verify_artifact(target, sidecar)["flags"]


def test_attack_6_signature_corrupted(tmp_path: Path) -> None:
    target, sidecar = _write(tmp_path)
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    data["manifest_signature"] = "0" * 64
    sidecar.write_text(json.dumps(data), encoding="utf-8")
    assert "SIGNATURE_INVALID" in am.verify_artifact(target, sidecar, signing_key=KEY)["flags"]


def test_attack_7_schema_version_downgrade(tmp_path: Path) -> None:
    target, sidecar = _write(tmp_path, key=None)
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    data["schema_version"] = "m600-ancient"
    sidecar.write_text(json.dumps(data), encoding="utf-8")
    flags = am.verify_artifact(target, sidecar)["flags"]
    assert "SCHEMA_VERSION_UNSUPPORTED" in flags


def test_attack_8_unknown_key_id(tmp_path: Path) -> None:
    target, sidecar = _write(tmp_path)
    flags = am.verify_artifact(target, sidecar, signing_key=KEY, expected_key_id="other-key")["flags"]
    assert "KEY_ID_MISMATCH" in flags


def test_attack_9_symlink_path(tmp_path: Path) -> None:
    real = tmp_path / "real.json"
    real.write_text("{}", encoding="utf-8")
    link = tmp_path / "link.json"
    try:
        os.symlink(real, link)
    except (OSError, NotImplementedError):
        pytest.skip("当前系统不允许创建 symlink")
    flags = am.verify_artifact(link, tmp_path / "missing.manifest.json")["flags"]
    assert "SYMLINK_PATH" in flags

    with pytest.raises(am.ManifestError):
        am.write_artifact(link, {"x": 1}, _manifest())


def test_attack_10_concurrent_mismatch_is_detected(tmp_path: Path) -> None:
    target, sidecar = _write(tmp_path, key=None)
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    data["artifact_hash"] = "0" * 64
    sidecar.write_text(json.dumps(data), encoding="utf-8")
    assert "ARTIFACT_CONTENT_MISMATCH" in am.verify_artifact(target, sidecar)["flags"]


def test_attack_11_interrupted_sidecar_write_leaves_no_artifact(tmp_path: Path, monkeypatch) -> None:
    target = tmp_path / "interrupted.json"
    calls = {"count": 0}
    original = am._atomic_write

    def flaky(path, text):
        calls["count"] += 1
        if calls["count"] == 2:
            raise OSError("simulated interruption")
        return original(path, text)

    monkeypatch.setattr(am, "_atomic_write", flaky)
    with pytest.raises(OSError):
        am.write_artifact(target, {"x": 1}, _manifest())
    assert not target.exists()


def test_attack_12_old_valid_pair_replay_is_structurally_valid(tmp_path: Path) -> None:
    """旧的有效产物+侧车复制回来仍能通过内部哈希校验（无外部单调账本）。

    这是已知限制：需要 artifact_id 注册表/时间戳外部校验才能发现重放。
    """
    target, sidecar = _write(tmp_path, key=None)
    copied = tmp_path / "replayed"
    copied.mkdir()
    new_target = copied / target.name
    new_sidecar = copied / sidecar.name
    new_target.write_bytes(target.read_bytes())
    new_sidecar.write_bytes(sidecar.read_bytes())
    assert am.verify_artifact(new_target, new_sidecar)["valid"] is True


def test_path_traversal_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(am.ManifestError):
        am.write_artifact(tmp_path / ".." / "escape.json", {"x": 1}, _manifest())
