from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from conftest import write


def test_card_permissions_and_retry(account):
    with account("alice") as alice, account("bob") as bob:
        data = {"content": "  第一行\n第二行 🌱  ", "x": 180, "y": 220}
        key = uuid4().hex
        assert write(alice, "POST", "/api/comments", {**data, "content": " "}).status_code == 400
        assert write(alice, "POST", "/api/comments", {**data, "content": "🌱" * 501}).status_code == 400
        assert write(alice, "POST", "/api/comments", {**data, "x": 4096}).status_code == 400
        assert write(alice, "POST", "/api/comments", {**data, "authorId": 123}).status_code == 400
        assert write(alice, "POST", "/api/comments", {**data, "content": "a\0b"}).status_code == 400
        result = write(alice, "POST", "/api/comments", data, key)
        assert result.status_code == 201, result.text
        assert (
            write(alice, "POST", "/api/comments", {**data, "content": data["content"].strip()}, key).json()
            == result.json()
        )
        assert write(alice, "POST", "/api/comments", {**data, "x": 190}, key).status_code == 409
        card = result.json()["card"]
        root = f"/api/comments/{card['id']}"
        assert card["content"] == data["content"].strip()
        assert (card["x"], card["y"]) == (180, 220)
        edit = {"content": "只允许作者编辑", "expectedContentVersion": 1}
        move = {"x": 210, "y": 230, "expectedPositionVersion": 1}
        assert write(bob, "PATCH", root + "/content", edit).status_code == 403
        assert write(bob, "PATCH", root + "/position", move).status_code == 403
        assert write(alice, "PUT", root + "/like", {"liked": True}).status_code == 403
        like = write(bob, "PUT", root + "/like", {"liked": True}).json()
        assert like["likedByMe"] and like["likeCount"] == 1
        assert write(bob, "PUT", root + "/like", {"liked": True}).json() == like
        alice_card = next(c for c in alice.get("/api/board").json()["cards"] if c["id"] == card["id"])
        bob_card = next(c for c in bob.get("/api/board").json()["cards"] if c["id"] == card["id"])
        assert alice_card["likeCount"] == 1 and not alice_card["likedByMe"] and bob_card["likedByMe"]
        assert write(bob, "PUT", root + "/like", {"liked": False}).json()["likeCount"] == 0


def test_concurrent_fields_versions_and_likes(account):
    with account("alice") as alice, account("bob") as bob, ThreadPoolExecutor(2) as pool:
        create = write(alice, "POST", "/api/comments", {"x": 500, "y": 260, "content": "开始"})
        assert create.status_code == 201, create.text
        card_id = create.json()["card"]["id"]
        root = f"/api/comments/{card_id}"

        def race(methods):
            futures = [
                pool.submit(write, client, method, root + suffix, data)
                for client, method, suffix, data in methods
            ]
            return [future.result() for future in futures]

        edits = race(
            [
                (alice, "PATCH", "/content", {"content": content, "expectedContentVersion": 1})
                for content in ("先提交", "同时提交")
            ]
        )
        assert sorted(result.status_code for result in edits) == [200, 409]
        moves = race(
            [
                (alice, "PATCH", "/position", {"x": x, "y": 110, "expectedPositionVersion": 1})
                for x in (20, 30)
            ]
        )
        assert sorted(result.status_code for result in moves) == [200, 409]
        independent = race(
            [
                (alice, "PATCH", "/content", {"content": "正文和位置独立", "expectedContentVersion": 2}),
                (alice, "PATCH", "/position", {"x": 80, "y": 120, "expectedPositionVersion": 2}),
            ]
        )
        assert [result.status_code for result in independent] == [200, 200]
        likes = race([(bob, "PUT", "/like", {"liked": True})] * 2)
        assert [result.json()["likeCount"] for result in likes] == [1, 1]
        assert likes[0].json()["revision"] == likes[1].json()["revision"]
        snapshot = bob.get("/api/board").json()
        card = next(c for c in snapshot["cards"] if c["id"] == card_id)
        assert (card["contentVersion"], card["positionVersion"]) == (3, 3)
        assert (card["content"], card["x"], card["y"], card["likeCount"]) == ("正文和位置独立", 80, 120, 1)
        assert (
            sum(snapshot["stats"][x] for x in ("positive", "negative", "neutral"))
            == snapshot["stats"]["total"]
        )


def test_delete_permissions_stats_and_concurrent_retry(account):
    with account("alice") as alice, account("bob") as bob, ThreadPoolExecutor(2) as pool:
        posted = write(alice, "POST", "/api/comments", {"x": 42, "y": 280, "content": "待删除便签"})
        assert posted.status_code == 201
        card = posted.json()["card"]
        path = f"/api/comments/{card['id']}"
        assert write(bob, "PUT", path + "/like", {"liked": True}).status_code == 200
        before = bob.get("/api/board").json()
        assert write(bob, "DELETE", path, None).status_code == 403
        assert bob.get("/api/board").json() == before

        key = uuid4().hex
        requests = [pool.submit(write, alice, "DELETE", path, None, key) for _ in range(2)]
        first, retry = [request.result() for request in requests]
        assert first.status_code == retry.status_code == 200
        counts = dict(before["stats"])
        counts["total"] -= 1
        counts[card["sentiment"]] -= 1
        assert (
            first.json()
            == retry.json()
            == {
                "cardId": card["id"],
                "revision": before["revision"] + 1,
                "stats": counts,
            }
        )
        assert write(alice, "DELETE", path, None).status_code == 404
        assert (
            write(
                alice, "PATCH", path + "/content", {"content": "迟到的编辑", "expectedContentVersion": 1}
            ).status_code
            == 404
        )
        assert write(bob, "PUT", path + "/like", {"liked": True}).status_code == 404
        after = bob.get("/api/board").json()
        assert after["stats"] == counts and after["revision"] == first.json()["revision"]
        assert all(entry["id"] != card["id"] for entry in after["cards"])
