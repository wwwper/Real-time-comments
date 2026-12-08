"""Run the 500 cards / 20 connections benchmark against a dedicated local *_bench database."""

import argparse
import json
import math
import os
import platform
from contextlib import ExitStack
from time import perf_counter
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool
from websockets.sync.client import connect

from app.config import settings
from app.db.schema import BOARD_ID, comments, users

SAMPLES = (
    "新版报销流程很顺畅，节省了不少时间，感谢支持。",
    "本周分享会安排在周三下午三点。",
    "审批已经拖了两周，体验很差，希望尽快修复。",
)
OBSERVER = """() => {
    window.wallApplied = {};
    const surface = document.querySelector('#surface');
    new MutationObserver(() => {
        const {revision, updatedAt} = surface.dataset;
        wallApplied[revision] ??= Date.now() - Date.parse(updatedAt);
    }).observe(surface, {attributes: true, attributeFilter: ['data-revision']});
}"""


def seed():
    url = make_url(settings.database_url)
    if url.host not in {"localhost", "127.0.0.1"} or not url.database.endswith("_bench"):
        raise SystemExit("Use a dedicated local PostgreSQL database ending with _bench.")
    engine = create_engine(url, poolclass=NullPool)
    try:
        with engine.begin() as db:
            if db.scalar(select(func.count()).select_from(comments)):
                raise SystemExit("Start this benchmark with an empty, migrated *_bench database.")
            author = db.scalar(select(users.c.id).where(users.c.username == "alice"))
            if author is None:
                raise SystemExit("Create the benchmark users Alice and Bob first.")
            payload = []
            for index in range(500):
                payload.append(
                    {
                        "author_id": author,
                        "board_id": BOARD_ID,
                        "content": SAMPLES[index % 3],
                        "x": 32 + (index % 14) * 270,
                        "y": 25 + (index // 14) % 20 * 180,
                        "sentiment": ("positive", "neutral", "negative")[index % 3],
                        "sentiment_source": "seed",
                        "sentiment_version": "benchmark-v1",
                    }
                )
            db.execute(comments.insert(), payload)
            return db.scalar(select(func.min(comments.c.id)))
    finally:
        engine.dispose()


def authenticate(client, username):
    password = os.environ[f"WALL_TEST_{username.upper()}_PASSWORD"]
    response = client.post("/api/session", json={"username": username, "password": password})
    response.raise_for_status()
    client.headers["X-CSRF-Token"] = response.json()["csrfToken"]
    return password


def send(client, method, url, data):
    started = perf_counter()
    response = client.request(method, url, json=data, headers={"Idempotency-Key": uuid4().hex})
    response.raise_for_status()
    return response.json(), (perf_counter() - started) * 1000


def edit(client, card_id, version, content):
    return send(
        client,
        "PATCH",
        f"/api/comments/{card_id}/content",
        {"content": content, "expectedContentVersion": version},
    )


def login_browser(page, origin, username, password):
    page.goto(origin + "/login")
    page.get_by_label("账号").fill(username)
    page.get_by_label("密码").fill(password)
    page.get_by_role("button", name="登录", exact=True).click()
    page.wait_for_url("**/wall")
    expect(page.locator("#sync-status")).to_contain_text("已同步")


def p95(values):
    return round(sorted(values)[math.ceil(len(values) * 0.95) - 1], 1)


def run(origin, browser_channel, writes):
    if urlsplit(origin).hostname not in {"127.0.0.1", "localhost"}:
        raise SystemExit("Use a local benchmark instance.")
    first_card = seed()
    spread, responses, reconnects, fallbacks = [], [], [], 0
    with ExitStack() as stack:
        clients = [
            stack.enter_context(httpx.Client(base_url=origin, headers={"Origin": origin}, trust_env=False))
            for _ in range(2)
        ]
        passwords = [
            authenticate(client, username) for client, username in zip(clients, ("alice", "bob"), strict=True)
        ]
        playwright = stack.enter_context(sync_playwright())
        browser = playwright.chromium.launch(channel=browser_channel)
        stack.callback(browser.close)
        author_context = browser.new_context()
        observer_context = browser.new_context()
        author_page, observer_page = author_context.new_page(), observer_context.new_page()
        login_browser(author_page, origin, "alice", passwords[0])
        login_browser(observer_page, origin, "bob", passwords[1])
        expect(observer_page.locator(".card")).to_have_count(500)
        sockets = []
        for index in range(18):
            cookie = clients[index % 2].cookies["wall_session"]
            socket = stack.enter_context(
                connect(
                    origin.replace("http", "ws", 1) + "/ws/board",
                    origin=origin,
                    additional_headers={"Cookie": "wall_session=" + cookie},
                    proxy=None,
                )
            )
            assert json.loads(socket.recv(timeout=5))["type"] == "board.subscribed"
            sockets.append(socket)

        version = 1
        for index in range(4):
            warm, _ = edit(clients[0], first_card, version, SAMPLES[0] + f" 预热 {index}")
            version = warm["contentVersion"]
            if warm["sentimentSource"] == "model":
                break
        else:
            raise SystemExit("Local model stayed unavailable during warm-up.")
        observer_page.evaluate(OBSERVER)
        for index in range(writes):
            if index % 2 == 0:
                response, elapsed = send(
                    clients[0],
                    "POST",
                    "/api/comments",
                    {"content": SAMPLES[index % 3] + f" {index}", "x": 700, "y": 720},
                )
                source = response["card"]["sentimentSource"]
            else:
                response, elapsed = edit(clients[0], first_card, version, SAMPLES[index % 3] + f" {index}")
                version, source = response["contentVersion"], response["sentimentSource"]
            revision = response["revision"]
            responses.append(elapsed)
            fallbacks += int(source != "model")
            observer_page.wait_for_function("key => window.wallApplied[key] !== undefined", arg=revision)
            spread.append(observer_page.evaluate("key => window.wallApplied[key]", revision))
            # Drain each load connection once it has received the same successful write.
            for socket in sockets:
                while json.loads(socket.recv(timeout=5)).get("revision", -1) != revision:
                    continue

        for index in range(12):
            observer_context.set_offline(True)
            expect(observer_page.locator("#sync-status")).to_have_text("正在重连")
            response, _ = edit(clients[0], first_card, version, SAMPLES[1] + f" 断线验证 {index}")
            version = response["contentVersion"]
            started = perf_counter()
            observer_context.set_offline(False)
            expect(observer_page.locator("#surface")).to_have_attribute(
                "data-revision", str(response["revision"])
            )
            expect(observer_page.locator("#sync-status")).to_contain_text("已同步")
            reconnects.append((perf_counter() - started) * 1000)

    summary = {
        "platform": platform.platform(),
        "available_logical_cpus": os.cpu_count(),
        "network": "loopback",
        "starting_cards": 500,
        "subscribed_connections": 20,
        "writes": writes,
        "write_failures": 0,
        "model_fallbacks": fallbacks,
        "reconnects": len(reconnects),
        "p95_ms": {
            "event_timestamp_to_dom": p95(spread),
            "publish_or_edit_http": p95(responses),
            "network_restore_to_synced_dom": p95(reconnects),
        },
    }
    print(json.dumps(summary, indent=2))
    assert p95(spread) <= 500 and p95(responses) <= 2500 and p95(reconnects) <= 3000


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", default="http://127.0.0.1:8860")
    parser.add_argument("--writes", type=int, default=100)
    parser.add_argument("--browser-channel")
    args = parser.parse_args()
    if args.writes < 100:
        parser.error("--writes must be at least 100")
    run(args.origin, args.browser_channel, args.writes)
