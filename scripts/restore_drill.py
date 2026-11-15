from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
import tarfile
import tempfile
from pathlib import Path

BACKUP_DIR = Path("/var/backups/sportsprd")


def newest_archive() -> Path | None:
    archives = sorted(BACKUP_DIR.glob("sportsprd-*.tar.gz"), key=lambda p: p.stat().st_mtime, reverse=True)
    return archives[0] if archives else None


def main() -> int:
    archive = newest_archive()
    if not archive:
        print(json.dumps({"status": "fail", "detail": "no backup archive found"}))
        return 1

    failures: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(archive) as tar:
            tar.extractall(tmp, filter="data")
        root = Path(tmp) / "sportsprd"
        db_path = root / "sports.sqlite"
        if not db_path.exists():
            print(json.dumps({"status": "fail", "detail": "archive has no database"}))
            return 1

        conn = sqlite3.connect(db_path)
        try:
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                failures.append(f"integrity: {integrity}")
            active = conn.execute(
                "SELECT version, artifact_path, sha256 FROM model_versions WHERE status = 'active'"
            ).fetchall()
        finally:
            conn.close()

        for version, artifact_path, expected in active:
            name = Path(artifact_path).name
            candidate = root / "models" / name
            if not candidate.exists():
                failures.append(f"{version}: artifact {name} missing from archive")
                continue
            digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
            if digest != expected:
                failures.append(f"{version}: artifact hash mismatch")

    report = {
        "status": "ok" if not failures else "fail",
        "archive": archive.name,
        "active_models_checked": len(active),
        "failures": failures,
    }
    print(json.dumps(report))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
