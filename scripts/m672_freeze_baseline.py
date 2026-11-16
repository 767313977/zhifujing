"""M6.7.2 B0：基线与保护对象哈希冻结。

只读：四个原始研究库 + M6.4 staging + M6.7.1 基线哈希。
用法：

    python scripts/m672_freeze_baseline.py --tag before
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT_DIR = ROOT / "reports/trend_engine/m672"
M671_BASELINE = ROOT / "reports/trend_engine/m671/00-protected-hashes-before.json"
M64_STAGING = ROOT / "backend/data/m64_staging/batch_20261115T152701Z"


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
    baseline = json.loads(M671_BASELINE.read_text(encoding="utf-8"))

    payload = {
        "tag": args.tag,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "git": {
            "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
            "head": git("rev-parse", "HEAD"),
            "m671_code_commit": "5f343d84d77c94ce7e45e9451a44f49055deacda",
            "m671_report_commit": "0e96cc32dc61102a3d860c4e143d283563a4b202",
            "base": "7c5e570f163ce1c389b27fd3694a7b556ea989ec",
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
        payload["m64_staging"][name] = {"unchanged": current == expected, "sha256": current}

    payload["summary"] = {
        "dbs_unchanged": all(item["unchanged"] for item in payload["protected_dbs"].values()),
        "m64_unchanged": sum(1 for item in payload["m64_staging"].values() if item["unchanged"]),
        "m64_total": len(payload["m64_staging"]),
    }
    name = "00-protected-hashes-before.json" if args.tag == "before" else "13-protected-hashes-after.json"
    (REPORT_DIR / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"tag": args.tag, "head": payload["git"]["head"], **payload["summary"], "file": name}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
