from datetime import datetime, timedelta, timezone

from app import db
from app.services import game, journal, queue


def _clean(conn):
    with db.tx(conn):
        conn.execute("DELETE FROM jobs")
        conn.execute("DELETE FROM run_steps")
        conn.execute("DELETE FROM run_journal")
        conn.execute("DELETE FROM clocks")
        conn.execute("DELETE FROM claims")
        conn.execute("DELETE FROM board_facts")
        conn.execute("DELETE FROM vetting_queue")


def test_queue_claim_and_complete(conn):
    _clean(conn)
    job_id = queue.enqueue(conn, "noop", {"x": 1})
    claimed = queue.claim(conn, "w1")
    assert [j["id"] for j in claimed] == [job_id]
    assert queue.claim(conn, "w2") == []
    queue.complete(conn, job_id)
    row = conn.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()
    assert row["status"] == "done"


def test_queue_retries_then_dead(conn):
    _clean(conn)
    job_id = queue.enqueue(conn, "noop")
    queue.claim(conn, "w1")
    assert queue.fail(conn, job_id, "boom") == "retry"
    # force the retry to be due now
    with db.tx(conn):
        conn.execute("UPDATE jobs SET run_after = ? WHERE id = ?", (db.utcnow(), job_id))
    queue.claim(conn, "w1")
    assert queue.fail(conn, job_id, "boom") == "retry"
    with db.tx(conn):
        conn.execute("UPDATE jobs SET run_after = ? WHERE id = ?", (db.utcnow(), job_id))
    queue.claim(conn, "w1")
    assert queue.fail(conn, job_id, "boom") == "dead"


def test_reap_requeues_expired_lease(conn):
    _clean(conn)
    job_id = queue.enqueue(conn, "noop")
    queue.claim(conn, "w1")
    with db.tx(conn):
        conn.execute("UPDATE jobs SET lease_until = ? WHERE id = ?", ("2000-01-01T00:00:00Z", job_id))
    result = queue.reap(conn)
    assert result["requeued"] == 1
    assert queue.claim(conn, "w2")[0]["id"] == job_id


def test_reap_marks_dead_at_max_attempts(conn):
    _clean(conn)
    job_id = queue.enqueue(conn, "noop")
    queue.claim(conn, "w1")
    with db.tx(conn):
        conn.execute(
            "UPDATE jobs SET lease_until = ?, attempts = 3 WHERE id = ?", ("2000-01-01T00:00:00Z", job_id)
        )
    result = queue.reap(conn)
    assert result["dead"] == 1
    assert conn.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()["status"] == "dead"


def test_drain_unknown_kind_fails_the_job(conn):
    _clean(conn)
    queue.enqueue(conn, "bogus")
    result = queue.drain(conn, {})
    assert result["processed"] == 1
    assert result["failed"] == 1
    status = conn.execute("SELECT status FROM jobs").fetchone()["status"]
    assert status in ("pending", "dead")


def test_open_clock_reopens_breached_clock(conn):
    _clean(conn)
    past = datetime.now(timezone.utc) - timedelta(minutes=5)
    game.open_clock(conn, "ingest", "hockey", past)
    game.breach_clocks(conn)
    future = datetime.now(timezone.utc) + timedelta(minutes=5)
    game.open_clock(conn, "ingest", "hockey", future)
    clocks = game.open_clocks(conn)
    assert clocks[0]["status"] == "pending"


def test_queue_drain_runs_handler(conn):
    _clean(conn)
    seen = []
    queue.enqueue(conn, "collect", {"n": 2})
    result = queue.drain(conn, {"collect": lambda c, p: seen.append(p["n"])})
    assert result["processed"] == 1
    assert seen == [2]


def test_journal_records_run_and_steps(conn):
    _clean(conn)
    with journal.run(conn, "test-run", {"k": "v"}) as run:
        with run.step("first"):
            run.checkpoint("cp", {"a": 1})
    row = conn.execute("SELECT * FROM run_journal WHERE id = ?", (run.run_id,)).fetchone()
    assert row["status"] == "completed"
    steps = conn.execute("SELECT * FROM run_steps WHERE run_id = ?", (run.run_id,)).fetchall()
    assert [s["step"] for s in steps] == ["first"]
    assert steps[0]["status"] == "ok"


def test_journal_mark_failed_sets_status(conn):
    _clean(conn)
    with journal.run(conn, "partial") as run:
        run.mark_failed("2 jobs failed")
    row = conn.execute("SELECT status, meta_json FROM run_journal WHERE id = ?", (run.run_id,)).fetchone()
    assert row["status"] == "failed"
    assert "2 jobs failed" in row["meta_json"]


def test_journal_marks_failure(conn):
    _clean(conn)
    try:
        with journal.run(conn, "bad") as run:
            with run.step("explode"):
                raise RuntimeError("nope")
    except RuntimeError:
        pass
    row = conn.execute("SELECT status FROM run_journal WHERE id = ?", (run.run_id,)).fetchone()
    assert row["status"] == "failed"


def test_clocks_breach_and_resolve(conn):
    _clean(conn)
    past = datetime.now(timezone.utc) - timedelta(minutes=5)
    game.open_clock(conn, "settle", "e1:moneyline", past)
    assert game.breach_clocks(conn) == 1
    open_now = game.open_clocks(conn)
    assert open_now[0]["status"] == "breached"
    game.resolve_clock(conn, "settle", "e1:moneyline")
    assert game.open_clocks(conn) == []


def test_facts_and_claim_resource(conn):
    _clean(conn)
    game.set_fact(conn, "open_predictions", 3)
    assert game.facts(conn)["open_predictions"]["value"] == 3
    assert game.claim_resource(conn, "event:1", "w1", ttl_seconds=60)
    assert not game.claim_resource(conn, "event:1", "w2", ttl_seconds=60)
    game.release_resource(conn, "event:1", "w1")
    assert game.claim_resource(conn, "event:1", "w2", ttl_seconds=60)


def test_vetting_queue_dedupes(conn):
    _clean(conn)
    game.enqueue_vetting(conn, "p1", "low_confidence")
    game.enqueue_vetting(conn, "p1", "low_confidence")
    count = conn.execute("SELECT COUNT(*) AS n FROM vetting_queue").fetchone()["n"]
    assert count == 1
