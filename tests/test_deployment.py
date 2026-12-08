import os
import subprocess
import time
from uuid import uuid4

import httpx
import pytest
from conftest import write
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

CREATE_FAILURE = """
CREATE FUNCTION wall_test_reject_event() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'injected test failure';
END;
$$
"""

ATTACH_FAILURE = """
CREATE TRIGGER wall_test_reject_event BEFORE INSERT ON board_events
FOR EACH ROW EXECUTE FUNCTION wall_test_reject_event()
"""

DETACH_FAILURE = "DROP TRIGGER wall_test_reject_event ON board_events"
DROP_FAILURE = "DROP FUNCTION wall_test_reject_event()"


def compose(*args, **kwargs):
    return subprocess.run(["docker", "compose", *args], check=True, **kwargs)


def wait_ready(server):
    with httpx.Client(base_url=server, trust_env=False) as probe:
        for _ in range(35):
            try:
                if probe.get("/health/ready").status_code == 200:
                    return
            except httpx.TransportError:
                pass
            time.sleep(1)
    pytest.fail("The restarted application did not become ready.")


def assert_event_write_rolls_back(client, observer, execute):
    before = client.get("/api/board").json()
    key = uuid4().hex
    content = "事务故障重试 " + key
    payload = {"content": content, "x": 461, "y": 830}
    execute([CREATE_FAILURE, ATTACH_FAILURE])
    try:
        failed = write(client, "POST", "/api/comments", payload, key)
        assert failed.status_code == 503, failed.text
        assert client.get("/api/board").json() == before
    finally:
        execute([DETACH_FAILURE, DROP_FAILURE])
    retry = write(client, "POST", "/api/comments", payload, key)
    assert retry.status_code == 201 and retry.json()["revision"] == before["revision"] + 1
    card_id = retry.json()["card"]["id"]
    path = f"/api/comments/{card_id}"
    assert write(observer, "PUT", path + "/like", {"liked": True}).status_code == 200
    before = observer.get("/api/board").json()
    key = uuid4().hex
    execute([CREATE_FAILURE, ATTACH_FAILURE])
    try:
        failed = write(client, "DELETE", path, None, key)
        assert failed.status_code == 503, failed.text
        assert observer.get("/api/board").json() == before
    finally:
        execute([DETACH_FAILURE, DROP_FAILURE])
    retry = write(client, "DELETE", path, None, key)
    assert retry.status_code == 200 and retry.json()["revision"] == before["revision"] + 1


def test_postgres_rollback_on_event_insert_failure(account):
    configured = os.environ.get("WALL_TEST_DATABASE_URL")
    if not configured:
        pytest.skip("Set WALL_TEST_DATABASE_URL to a dedicated local database ending in _test.")
    url = make_url(configured)
    assert url.host in {"127.0.0.1", "localhost"} and url.database.endswith("_test")
    engine = create_engine(url)

    def execute(commands):
        with engine.begin() as connection:
            for command in commands:
                connection.execute(text(command))

    try:
        with account("alice") as alice, account("bob") as bob:
            assert_event_write_rolls_back(alice, bob, execute)
    finally:
        engine.dispose()


def test_database_outage_restart_and_backup_restore(server, account, tmp_path):
    if os.environ.get("WALL_TEST_DEPLOYMENT") != "compose":
        pytest.skip("Set WALL_TEST_DEPLOYMENT=compose for a dedicated stack with Docker Compose.")
    with account("alice") as alice, account("bob") as bob:

        def execute(commands):
            compose(
                "exec",
                "-T",
                "db",
                "psql",
                "-U",
                "wall",
                "-d",
                "wall",
                "-v",
                "ON_ERROR_STOP=1",
                "-1",
                "-c",
                ";\n".join(commands),
            )

        assert_event_write_rolls_back(alice, bob, execute)
        board = alice.get("/api/board").json()
        created = write(
            alice, "POST", "/api/comments", {"content": "谢谢支持，新流程很顺畅。", "x": 160, "y": 190}
        )
        assert created.status_code == 201
        card_id = created.json()["card"]["id"]
        assert (
            write(
                alice,
                "PATCH",
                f"/api/comments/{card_id}/position",
                {"x": 300, "y": 510, "expectedPositionVersion": 1},
            ).status_code
            == 200
        )
        assert write(bob, "PUT", f"/api/comments/{card_id}/like", {"liked": True}).status_code == 200
        assert (
            write(
                bob,
                "PUT",
                "/api/board/layout",
                {"mode": "grouped", "expectedLayoutVersion": board["layoutVersion"]},
            ).status_code
            == 200
        )
        before = bob.get("/api/board").json()

        compose("stop", "db")
        try:
            assert bob.get("/health/live").status_code == 200
            assert bob.get("/health/ready").status_code == 503
            failed = write(bob, "POST", "/api/comments", {"content": "临时故障写入", "x": 1, "y": 1})
            assert failed.status_code == 503
        finally:
            compose("start", "db")
        wait_ready(server)
        assert bob.get("/api/board").json() == before
        compose("restart", "app")
        wait_ready(server)
        assert bob.get("/api/board").json() == before

        backup = tmp_path / "wall.dump"
        with backup.open("wb") as output:
            compose("exec", "-T", "db", "pg_dump", "-U", "wall", "-Fc", "-d", "wall", stdout=output)
        target = "wall_restore_" + uuid4().hex[:8]
        compose("exec", "-T", "db", "createdb", "-U", "wall", target)
        with backup.open("rb") as source:
            compose(
                "exec", "-T", "db", "pg_restore", "--exit-on-error", "-U", "wall", "-d", target, stdin=source
            )
        try:
            compose(
                "up", "-d", "--no-deps", "--force-recreate", "app", env={**os.environ, "WALL_DB_NAME": target}
            )
            wait_ready(server)
            assert bob.get("/api/board").json() == before
        finally:
            compose("up", "-d", "--no-deps", "--force-recreate", "app")
            wait_ready(server)
            snapshot = alice.get("/api/board").json()
            assert (
                write(
                    alice,
                    "PUT",
                    "/api/board/layout",
                    {"mode": "free", "expectedLayoutVersion": snapshot["layoutVersion"]},
                ).status_code
                == 200
            )
