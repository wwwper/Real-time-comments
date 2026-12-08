from conftest import write


def test_grouped_state_coordinate_conflict_and_restore(account):
    with account("alice") as alice, account("bob") as bob:
        state = alice.get("/api/board").json()
        original = write(
            alice, "POST", "/api/comments", {"content": "新版流程真好，办事顺畅了很多。", "x": 91, "y": 120}
        )
        assert original.status_code == 201, original.text
        card = original.json()["card"]
        root = f"/api/comments/{card['id']}"
        positions = {"x": 400, "y": 640, "expectedPositionVersion": 1}
        moved = write(alice, "PATCH", root + "/position", positions)
        assert moved.status_code == 200
        try:
            changed = write(
                bob,
                "PUT",
                "/api/board/layout",
                {"mode": "grouped", "expectedLayoutVersion": state["layoutVersion"]},
            )
            assert changed.status_code == 200, changed.text
            duplicate = write(
                alice,
                "PUT",
                "/api/board/layout",
                {"mode": "grouped", "expectedLayoutVersion": state["layoutVersion"]},
            )
            assert duplicate.json() == changed.json()
            rejected = write(
                alice, "PATCH", root + "/position", {"x": 4, "y": 6, "expectedPositionVersion": 2}
            )
            assert rejected.status_code == 409 and rejected.json()["code"] == "grouped_layout"
            new_card = write(
                bob, "POST", "/api/comments", {"content": "分享会定于周三下午三点。", "x": 3550, "y": 2971}
            ).json()["card"]
            assert write(bob, "PUT", root + "/like", {"liked": True}).status_code == 200
            positive = bob.get("/api/board").json()
            edit = write(
                alice,
                "PATCH",
                root + "/content",
                {"content": "审批体验很差，重复填写太多了。", "expectedContentVersion": 1},
            )
            assert edit.json()["sentiment"] == "negative"
            assert edit.json()["stats"]["positive"] == positive["stats"]["positive"] - 1
            assert edit.json()["stats"]["negative"] == positive["stats"]["negative"] + 1
            assert edit.json()["stats"]["total"] == positive["stats"]["total"]
            snapshot = bob.get("/api/board").json()
            updated = next(item for item in snapshot["cards"] if item["id"] == card["id"])
            assert snapshot["layoutMode"] == "grouped" and updated["likedByMe"] is True
            assert (updated["x"], updated["y"]) == (400, 640)
        finally:
            snapshot = alice.get("/api/board").json()
            restored = write(
                alice,
                "PUT",
                "/api/board/layout",
                {"mode": "free", "expectedLayoutVersion": snapshot["layoutVersion"]},
            )
            assert restored.status_code == 200
        remaining = bob.get("/api/board").json()
        restored_card = next(item for item in remaining["cards"] if item["id"] == new_card["id"])
        assert remaining["layoutMode"] == "free"
        assert (restored_card["x"], restored_card["y"]) == (3550, 2971)
        assert (
            write(
                alice, "PATCH", root + "/position", {"x": 510, "y": 610, "expectedPositionVersion": 2}
            ).status_code
            == 200
        )
