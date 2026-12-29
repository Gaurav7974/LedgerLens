import csv
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
from statistics import median
import subprocess
from tempfile import TemporaryDirectory

import psycopg
from psycopg.rows import namedtuple_row

ROOT = Path(__file__).resolve().parent
QUERY = "SELECT * FROM recon.audit(42, '2026-12-03 00:00+05:30') ORDER BY payment"


def audit_rows(db):
    with db.cursor(row_factory=namedtuple_row) as cursor:
        return cursor.execute(QUERY).fetchall()


def benchmark(db, plan_path):
    rows = audit_rows(db)
    plans = []
    for _ in range(7):
        plan = db.execute(
            "EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) " + QUERY
        )
        plans.append(plan.fetchone()[0][0])
    times = [p["Execution Time"] for p in plans]
    median_ms = median(times)
    typical = plans[times.index(median_ms)]
    plan_path.write_text(json.dumps(typical, indent=2))
    root = typical["Plan"]
    return rows, {
        "ms": times,
        "median_ms": median_ms,
        "shared_blocks": root["Shared Hit Blocks"] + root["Shared Read Blocks"],
    }


def check_reconciliation(db, rows):
    assert sum(r.delta for r in rows) == 0
    assert sum(abs(r.delta) for r in rows) == 12000
    assert {r.payment: r.status for r in rows if r.status != "matched"} == {
        "A": "short",
        "B": "excess",
        "D": "missing_bank",
        "X": "bank_only",
    }
    by_id = {r.payment: r for r in rows}
    assert by_id["C"].expected == by_id["C"].actual == 10000
    assert by_id["E"].replays == 1
    assert sum(r.replays for r in rows) == 1
    later = db.execute(
        "SELECT payment,status FROM recon.audit(42,'2026-12-03 00:01+05:30')"
    )
    states = dict(later.fetchall())
    assert states["D"] == "matched" and states["X"] == "bank_reversed"
    with db.transaction(force_rollback=True):
        db.execute(
            "INSERT INTO recon.bank (merchant,payment,event_id,signed_paise,received_at)"
            " VALUES (42,'F','g',3000,'2026-12-02 18:00+05:30')"
        )
        conflicts = [r for r in audit_rows(db) if r.status == "conflicting_event"]
        assert [r.payment for r in conflicts] == ["F", "G"]
        assert all(r.actual is None and r.delta is None for r in conflicts)


def check_reader_permissions(db, payment_count):
    db.execute(
        "CREATE ROLE report_reader; GRANT USAGE ON SCHEMA recon TO report_reader"
    )
    db.execute(
        "CREATE MATERIALIZED VIEW recon.daily AS SELECT status, count(*) AS payments FROM ("
        + QUERY
        + ") q GROUP BY status"
    )
    db.execute("GRANT SELECT ON recon.daily TO report_reader")
    db.execute("SET ROLE report_reader")
    assert sum(n for _, n in db.execute("SELECT * FROM recon.daily")) == payment_count
    for statement in (
        "SELECT * FROM recon.bank",
        "DELETE FROM recon.ledger WHERE false",
    ):
        try:
            db.execute(statement)
        except psycopg.errors.InsufficientPrivilege:
            continue
        raise AssertionError("Reader has access to underlying data")
    db.execute("RESET ROLE")


def demo(db, output=ROOT / "local-results"):
    output.mkdir(exist_ok=True)
    for script in ("schema", "seed", "audit"):
        db.execute((ROOT / f"{script}.sql").read_text())
    db.execute("VACUUM ANALYZE recon.bank, recon.ledger")
    before, baseline = benchmark(db, output / "before.json")
    db.execute((ROOT / "indexes.sql").read_text())
    after, indexed = benchmark(db, output / "after.json")
    assert before == after and len(after) == 508
    check_reconciliation(db, after)
    check_reader_permissions(db, len(after))

    with (output / "review.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "payment",
                "expected_paise",
                "actual_paise",
                "delta_paise",
                "replays",
                "status",
            ]
        )
        writer.writerows(r for r in after if r.status != "matched" or r.replays)
    summary = {
        "postgres": db.info.server_version,
        "payments_compared": len(after),
        "source_rows": db.execute(
            "SELECT (SELECT count(*) FROM recon.bank) + "
            "(SELECT count(*) FROM recon.ledger)"
        ).fetchone()[0],
        "before": baseline,
        "after": indexed,
        "speedup": round(baseline["median_ms"] / indexed["median_ms"], 1),
        "index_bytes": db.execute(
            "SELECT pg_relation_size('recon.bank_close') + "
            "pg_relation_size('recon.ledger_close')"
        ).fetchone()[0],
    }
    (output / "summary.json").write_text(json.dumps(summary, indent=2))
    print(summary)


def run_in_lab(experiment=demo):
    if not __debug__:
        raise RuntimeError("Run without -O so assertions are enabled")
    pg = Path(
        os.environ.get("PGBIN")
        or Path(
            shutil.which("initdb") or "C:/Program Files/PostgreSQL/18/bin/initdb"
        ).parent
    )
    with TemporaryDirectory() as folder:
        root = Path(folder)
        password = secrets.token_urlsafe()
        pw = root / "password"
        pw.write_text(password)
        data = root / "db"
        subprocess.run(
            [
                pg / "initdb",
                "-D",
                data,
                "-U",
                "lab",
                "-A",
                "scram-sha-256",
                "--pwfile",
                pw,
                "--locale=C",
                "-E",
                "UTF8",
            ],
            check=True,
        )
        pw.unlink()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        ctl = [pg / "pg_ctl", "-D", data, "-w"]
        options = f"-h 127.0.0.1 -p {port}"
        if os.name != "nt":
            options += " -c unix_socket_directories=''"
        subprocess.run(
            ctl + ["-l", root / "server.log", "-o", options, "start"],
            check=True,
        )
        try:
            with psycopg.connect(
                host="127.0.0.1",
                hostaddr="127.0.0.1",
                port=port,
                dbname="postgres",
                user="lab",
                password=password,
                autocommit=True,
            ) as db:
                experiment(db)
        finally:
            subprocess.run(ctl + ["stop", "-m", "fast"], check=True)


if __name__ == "__main__":
    run_in_lab()
