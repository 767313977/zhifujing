"""M6.7.7 B11：artifact ledger 多进程 worker（disposable）。

模式：
- register-same：同一 artifact_id + 同 hash 登记
- register-conflict：同一 artifact_id + 不同 hash
- register-distinct：登记 --count 个唯一 artifact
- append-uncommitted：写入但不提交，等待父进程 kill
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.trend_engine import artifact_ledger as al  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--mode", required=True)
    parser.add_argument("--worker", default="w0")
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--hash", default="A")
    args = parser.parse_args()

    ledger = al.ArtifactLedger(args.db, create=False, busy_timeout_ms=30000)
    output: dict = {"worker": args.worker, "mode": args.mode}

    if args.mode in {"register-same", "register-conflict"}:
        try:
            entry, created = ledger.register(
                artifact_id="shared-artifact",
                manifest_hash="M",
                artifact_hash=args.hash,
                key_id="k1",
                signature_algorithm="HMAC-SHA256",
                now=None,
            )
            output.update({"created": created, "sequence": entry.sequence})
        except al.LedgerConflict:
            output.update({"created": False, "conflict": True})
        except al.LedgerError as exc:
            output.update({"error": type(exc).__name__})
    elif args.mode == "register-distinct":
        sequences = []
        for index in range(args.count):
            entry, _created = ledger.register(
                artifact_id=f"{args.worker}-{index}",
                manifest_hash="M",
                artifact_hash=f"{args.worker}-{index}",
                key_id="k1",
                signature_algorithm="HMAC-SHA256",
            )
            sequences.append(entry.sequence)
        output.update({"sequences": sequences, "chain": ledger.verify_chain()})
    elif args.mode == "append-uncommitted":
        connection = ledger._connect()
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "INSERT INTO ledger_entries("
            "artifact_id, manifest_hash, artifact_hash, key_id, signature_algorithm,"
            " created_at, accepted_at, acceptance_context, previous_entry_hash,"
            " entry_hash, schema_version) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                "crash-artifact",
                "M",
                "A",
                "k1",
                "HMAC-SHA256",
                "2026-11-17T07:00:00.000000+00:00",
                "2026-11-17T07:00:00.000000+00:00",
                "",
                al.GENESIS,
                "X",
                al.SCHEMA_VERSION,
            ),
        )
        output.update({"uncommitted": True})
        print(json.dumps(output, ensure_ascii=False))
        sys.stdout.flush()
        time.sleep(30)
        connection.execute("ROLLBACK")
        connection.close()
    else:
        output.update({"error": f"unknown mode {args.mode}"})

    print(json.dumps(output, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
