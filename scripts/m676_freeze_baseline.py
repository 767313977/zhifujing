"""M6.7.6 B0/B15：基线与保护对象哈希冻结。

只读：四个原始研究库 + M6.4 staging（16 文件）。
用法：

    python scripts/m676_freeze_baseline.py --tag before
    python scripts/m676_freeze_baseline.py --tag after
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT_DIR = ROOT / "reports/trend_engine/m676"
M675_BASELINE = ROOT / "reports/trend_engine/m675/00-protected-hashes-before.json"
M64_STAGING = ROOT / "backend/data/m64_staging/batch_20261115T152701Z"

M674_CODE_COMMIT = "ae9f7a8eb7ed4231192a1c3b8235b31a71e93b18"
M674_REPORT_COMMIT = "10b5f9d65272eb2502028063a58c763d57f0e944"
M675_FINAL_COMMIT = "087d7090d46305ea7e73dfe0663fee8cda0ed9ce"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def git(*args: str) -> str:
    result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    return result.stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", choices=("before", "after"), default="before")
    args = parser.parse_args()

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    baseline = json.loads(M675_BASELINE.read_text(encoding="utf-8"))

    payload = {
        "tag": args.tag,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "git": {
            "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
            "head": git("rev-parse", "HEAD"),
            "m674_code_commit": M674_CODE_COMMIT,
            "m674_report_commit": M674_REPORT_COMMIT,
            "m675_final_commit": M675_FINAL_COMMIT,
            "status_short": git("status", "--short").splitlines(),
        },
        "protected_dbs": {},
        "m64_staging": {},
    }
    for name, meta in baseline["protected_dbs"].items():
        expected = meta.get("sha256_now") or meta.get("sha256")
        current = sha256_file(ROOT / meta["path"])
        payload["protected_dbs"][name] = {
            "path": meta["path"],
            "sha256_expected": expected,
            "sha256_now": current,
            "unchanged": current == expected,
        }
    for name, meta in baseline["m64_staging"].items():
        expected = meta.get("sha256")
        current = sha256_file(M64_STAGING / name)
        payload["m64_staging"][name] = {
            "sha256_expected": expected,
            "sha256": current,
            "unchanged": current == expected,
        }

    payload["summary"] = {
        "dbs_unchanged": all(item["unchanged"] for item in payload["protected_dbs"].values()),
        "m64_unchanged": sum(1 for item in payload["m64_staging"].values() if item["unchanged"]),
        "m64_total": len(payload["m64_staging"]),
    }
    name = (
        "00-protected-hashes-before.json"
        if args.tag == "before"
        else "15-protected-hashes-after.json"
    )
    (REPORT_DIR / name).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {"tag": args.tag, "head": payload["git"]["head"], **payload["summary"], "file": name},
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
