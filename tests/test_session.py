import httpx


def test_session_and_snapshot(server, passwords):
    with httpx.Client(base_url=server, headers={"Origin": server}, trust_env=False) as visitor:
        assert visitor.get("/health/live").status_code == 200
        assert visitor.get("/health/ready").status_code == 200
        assert visitor.get("/wall").headers["location"] == "/login"
        assert visitor.get("/api/board").status_code == 401
        assert visitor.get("/api/session").status_code == 401
        assert (
            visitor.post(
                "/api/session",
                headers={"Origin": "https://other.test"},
                json={"username": "alice", "password": passwords["alice"]},
            ).status_code
            == 403
        )
        assert (
            visitor.post("/api/session", json={"username": "alice", "password": "wrong"}).status_code == 401
        )
        assert (
            visitor.post(
                "/api/session", content=b"x" * 8200, headers={"Content-Type": "application/json"}
            ).status_code
            == 400
        )
    for username in passwords:
        with httpx.Client(base_url=server, headers={"Origin": server}, trust_env=False) as client:
            response = client.post(
                "/api/session", json={"username": username, "password": passwords[username]}
            )
            assert response.status_code == 200, response.text
            assert "HttpOnly" in response.headers["set-cookie"]
            assert "SameSite=lax" in response.headers["set-cookie"]
            assert client.get("/wall").status_code == 200
            board = client.get("/api/board")
            assert board.headers["cache-control"] == "no-store"
            assert board.json()["boardId"] == 1
            assert client.delete("/api/session").status_code == 403
            assert (
                client.delete(
                    "/api/session",
                    headers={
                        "X-CSRF-Token": response.json()["csrfToken"],
                    },
                ).status_code
                == 204
            )
            assert client.get("/api/board").status_code == 401
