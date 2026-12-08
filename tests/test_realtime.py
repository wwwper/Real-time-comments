import json
import os

import pytest
from conftest import write
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect


def subscribe(server, client=None, origin=None):
    headers = {"Cookie": "wall_session=" + client.cookies["wall_session"]} if client else None
    return connect(
        server.replace("http", "ws", 1) + "/ws/board",
        origin=origin or server,
        additional_headers=headers,
        proxy=None,
        open_timeout=3,
    )


def receive(socket, kind, predicate=lambda message: True):
    for _ in range(30):
        message = json.loads(socket.recv(timeout=7))
        if message["type"] == kind and predicate(message):
            return message
    pytest.fail(f"Missing {kind}")


def test_handshake_order_likes_and_logout(server, account):
    with pytest.raises(InvalidStatus) as guest:
        subscribe(server)
    assert guest.value.response.status_code == 403
    with account("alice") as alice, account("bob") as bob:
        with pytest.raises(InvalidStatus) as wrong_origin:
            subscribe(server, bob, origin="https://other.test")
        assert wrong_origin.value.response.status_code == 403
        with subscribe(server, alice) as a, subscribe(server, bob) as b, subscribe(server, bob) as b_tab:
            assert json.loads(a.recv(timeout=3))["type"] == "board.subscribed"
            assert json.loads(b.recv(timeout=3))["type"] == "board.subscribed"
            assert json.loads(b_tab.recv(timeout=3))["type"] == "board.subscribed"
            members = receive(b_tab, "presence.changed")
            assert len({user["id"] for user in members["users"]}) == len(members["users"]) == 2
            new = write(alice, "POST", "/api/comments", {"x": 60, "y": 400, "content": "广播次序"}).json()
            assert receive(b, "card.created")["revision"] == new["revision"]
            like = write(bob, "PUT", f"/api/comments/{new['card']['id']}/like", {"liked": True}).json()
            assert "likedByMe" not in receive(a, "card.like.changed")["payload"]
            for socket in (b, b_tab):
                event = receive(socket, "card.like.changed")
                assert event["revision"] == like["revision"] == new["revision"] + 1
                assert event["payload"]["likedByMe"] is True
            assert bob.delete("/api/session").status_code == 204
            receive(b, "session.expired")
            receive(b_tab, "session.expired")
            assert len(receive(a, "presence.changed", lambda event: len(event["users"]) == 1)["users"]) == 1


def test_replacing_login_ends_previous_subscription(server, account, passwords):
    with account("alice") as client, subscribe(server, client) as socket:
        receive(socket, "board.subscribed")
        old = client.cookies["wall_session"]
        response = client.post("/api/session", json={"username": "bob", "password": passwords["bob"]})
        assert response.status_code == 200
        receive(socket, "session.expired")
        assert client.cookies["wall_session"] != old
        assert client.get("/api/session").json()["user"] == response.json()["user"]
        assert client.get("/api/board", headers={"Cookie": "wall_session=" + old}).status_code == 401


@pytest.mark.skipif(os.environ.get("WALL_EXPECT_DEGRADED") != "1", reason="Requires missing model artifacts.")
def test_fallback_is_persisted_and_broadcast(server, account):
    with (
        account("alice") as alice,
        account("bob") as bob,
        subscribe(server, alice) as a,
        subscribe(server, bob) as b,
    ):
        response = write(
            alice,
            "POST",
            "/api/comments",
            {"x": 180, "y": 220, "content": "审批体验并不好，重复填写太多了。"},
        )
        assert response.status_code == 201
        new = response.json()["card"]
        assert (new["sentiment"], new["sentimentSource"]) == ("negative", "rules")
        assert receive(a, "card.created")["payload"] == receive(b, "card.created")["payload"]
        stored = next(card for card in bob.get("/api/board").json()["cards"] if card["id"] == new["id"])
        assert (stored["sentiment"], stored["sentimentSource"]) == ("negative", "rules")
