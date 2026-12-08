import json
import os
from uuid import uuid4

import pytest
from playwright.sync_api import expect, sync_playwright


@pytest.fixture
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=os.environ.get("WALL_TEST_BROWSER") or None)
        yield browser
        browser.close()


def login(page, server, username, passwords):
    page.goto(server + "/login")
    page.get_by_label("账号").fill(username)
    page.get_by_label("密码").fill(passwords[username])
    page.get_by_role("button", name="登录", exact=True).click()
    page.wait_for_url("**/wall")
    expect(page.locator("#sync-status")).to_contain_text("已同步")


def post_at(page, x, y, content):
    page.locator("#surface").click(position={"x": x, "y": y})
    expect(page.get_by_role("dialog")).to_be_visible()
    page.get_by_label("评论正文").fill(content)
    page.get_by_role("button", name="发布便签").click()
    expect(page.get_by_role("dialog")).to_be_hidden()
    return page.locator(".card").filter(has_text=content)


def blank_point(page):
    return page.evaluate("""() => {
      const rect = document.querySelector('#surface').getBoundingClientRect();
      for (let y = 260; y < 620; y += 45) {
        for (let x = 310; x < 1050; x += 50) {
          if (document.elementFromPoint(rect.left + x, rect.top + y)?.id === 'surface') return [x, y];
        }
      }
      throw new Error('The test wall has no blank point in view');
    }""")


def test_delete_updates_independent_sessions_and_reconnect(browser, server, passwords, account):
    options = {"viewport": {"width": 1280, "height": 850}}
    owner = browser.new_context(**options)
    reader = browser.new_context(**options)
    a, b = owner.new_page(), reader.new_page()
    login(a, server, "alice", passwords)
    login(b, server, "bob", passwords)
    content = "谢谢支持，新流程很顺畅。 " + uuid4().hex
    first = post_at(a, *blank_point(a), content)
    remote = b.locator(".card").filter(has_text=content)
    expect(remote.locator(".card-like")).to_be_enabled()
    remote.locator(".card-like").press("Enter")
    expect(first.locator(".card-like")).to_contain_text("1")
    second = post_at(a, *blank_point(a), "断线期间删除 " + uuid4().hex)
    second_id = second.get_attribute("data-id")
    a.once("dialog", lambda confirmation: confirmation.accept())
    a.locator("#tool-layout").click()
    try:
        expect(b.locator("#surface")).to_have_attribute("data-layout", "grouped")
        remote.locator(".card-content").click()
        expect(b.get_by_role("button", name="删除", exact=True)).to_be_hidden()
        first.locator(".card-content").click()
        button = a.get_by_role("button", name="删除", exact=True)
        a.once("dialog", lambda confirmation: confirmation.dismiss())
        button.click()
        expect(first).to_have_count(1)
        before = int(b.locator("#card-count").inner_text().split()[0])
        a.once("dialog", lambda confirmation: confirmation.accept())
        button.click()
        expect(remote).to_have_count(0)
        expect(b.get_by_role("dialog")).to_be_hidden()
        expect(b.locator("#card-count")).to_have_text(f"{before - 1} 条评论")

        second_remote = b.locator(f'.card[data-id="{second_id}"]')
        expect(second_remote).to_have_count(1)
        reader.set_offline(True)
        expect(b.locator("#sync-status")).to_have_text("正在重连")
        second.locator(".card-content").click()
        a.get_by_role("button", name="编辑", exact=True).click()
        a.get_by_label("评论正文").fill("需要保留的草稿")
        with account("alice") as alice:
            result = alice.request(
                "DELETE", f"/api/comments/{second_id}", headers={"Idempotency-Key": uuid4().hex}
            )
            assert result.status_code == 200
        expect(a.get_by_role("alert").filter(has_text="这张便签已删除")).to_be_visible()
        expect(a.get_by_label("评论正文")).to_have_value("需要保留的草稿")
        expect(a.get_by_role("button", name="保存修改")).to_be_disabled()
        a.once("dialog", lambda confirmation: confirmation.accept())
        a.get_by_role("button", name="关闭便签").click()
        reader.set_offline(False)
        expect(b.locator("#sync-status")).to_contain_text("已同步")
        expect(second_remote).to_have_count(0)
        expect(b.locator("#card-count")).to_have_text(f"{before - 2} 条评论")
    finally:
        reader.set_offline(False)
        if a.locator("#surface").get_attribute("data-layout") == "grouped":
            a.locator("#card-dialog").evaluate("dialog => { if (dialog.open) dialog.close(); }")
            a.once("dialog", lambda confirmation: confirmation.accept())
            a.locator("#tool-layout").click()
            expect(a.locator("#surface")).to_have_attribute("data-layout", "free")
        owner.close()
        reader.close()


def test_free_canvas(browser, server, passwords):
    context = browser.new_context(viewport={"width": 1280, "height": 850})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    login(page, server, "alice", passwords)
    x, y = blank_point(page)
    page.locator("#surface").click(position={"x": x, "y": y})
    expect(page.get_by_role("button", name="发布便签")).to_be_disabled()
    page.get_by_label("评论正文").fill("🌱" * 501)
    expect(page.get_by_role("button", name="发布便签")).to_be_disabled()
    page.once("dialog", lambda confirm: confirm.accept())
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_be_hidden()
    content = f"浏览器便签 {uuid4().hex}"
    card = post_at(page, x, y, content)
    expect(card).to_have_attribute("data-x", str(x))
    expect(card).to_have_attribute("data-y", str(y))
    page.get_by_role("button", name="拖动", exact=False).first.click()
    text = card.locator(".card-content")
    text.focus()
    text.press("ArrowRight")
    text.press("Enter")
    expect(card).to_have_attribute("data-x", str(x + 16))
    text.click()
    page.get_by_role("button", name="编辑", exact=True).click()
    page.get_by_label("评论正文").fill(content + " 已修改")
    page.get_by_role("button", name="保存修改").click()
    expect(card.locator(".card-content")).to_have_text(content + " 已修改")
    page.reload()
    expect(card).to_have_attribute("data-x", str(x + 16))
    expect(card.locator(".card-content")).to_have_text(content + " 已修改")
    assert not errors, errors
    context.close()


def test_two_sessions_and_network_recovery(browser, server, passwords):
    a_ctx = browser.new_context(viewport={"width": 1280, "height": 850})
    b_ctx = browser.new_context(viewport={"width": 1280, "height": 850})
    a, b = a_ctx.new_page(), b_ctx.new_page()
    login(a, server, "alice", passwords)
    login(b, server, "bob", passwords)
    expect(a.locator("#member-count")).to_have_text("2")
    a_tab = a_ctx.new_page()
    a_tab.goto(server + "/wall")
    expect(a_tab.locator("#sync-status")).to_contain_text("已同步")
    expect(b.locator("#members li")).to_have_count(2)
    a_tab.close()
    expect(b.locator("#members li")).to_have_count(2)
    content = f"双会话便签 {uuid4().hex}"
    x, y = blank_point(b)
    local = post_at(b, x, y, content)
    remote = a.locator(".card").filter(has_text=content)
    expect(remote).to_be_visible()
    remote.locator(".card-content").click()
    expect(a.get_by_role("button", name="编辑", exact=True)).to_be_hidden()
    expect(a.locator("#read-like")).to_be_visible()
    a.get_by_role("button", name="关闭便签").click()
    remote.locator(".card-like").click()
    expect(local.locator(".card-like")).to_contain_text("1")
    a.locator("#tool-like").click()
    remote.locator(".card-content").click()
    expect(local.locator(".card-like")).to_contain_text("0")
    b.locator("#tool-move").click()
    box = local.locator(".card-content").bounding_box()
    b.mouse.move(box["x"] + 30, box["y"] + 9)
    b.mouse.down()
    b.mouse.move(box["x"] + 90, box["y"] + 39, steps=6)
    b.mouse.up()
    expect(remote).to_have_attribute("data-x", str(x + 60))
    expect(remote).to_have_attribute("data-y", str(y + 30))
    a.set_viewport_size({"width": 920, "height": 700})
    expect(remote).to_have_attribute("data-x", str(x + 60))
    expect(remote).to_have_attribute("data-y", str(y + 30))
    a_ctx.set_offline(True)
    expect(a.locator("#sync-status")).to_have_text("正在重连")
    expect(b.locator("#member-count")).to_have_text("1", timeout=8500)
    local.locator(".card-content").click()
    b.get_by_role("button", name="编辑", exact=True).click()
    b.get_by_label("评论正文").fill(content + " 断线更新")
    b.get_by_role("button", name="保存修改").click()
    expect(local.locator(".card-content")).to_have_text(content + " 断线更新")
    a_ctx.set_offline(False)
    expect(a.locator("#sync-status")).to_contain_text("已同步")
    expect(remote.locator(".card-content")).to_have_text(content + " 断线更新")
    expect(b.locator("#member-count")).to_have_text("2")
    a.locator("#account").click()
    a.get_by_role("button", name="退出登录").click()
    a.wait_for_url("**/login")
    expect(b.locator("#member-count")).to_have_text("1", timeout=2000)
    a_ctx.close()
    b_ctx.close()


def test_gap_duplicate_and_last_event_reconciliation(browser, server, passwords, account):
    context = browser.new_context()
    page = context.new_page()
    dropped = set()
    duplicates = set()

    def intercept(route):
        peer = route.connect_to_server()

        def deliver(raw):
            message = json.loads(raw)
            content = message.get("payload", {}).get("card", {}).get("content", "")
            if content.startswith(("gap-", "last-")):
                dropped.add(content)
                return
            route.send(raw)
            if content.startswith("duplicate-"):
                duplicates.add(content)
                route.send(raw)

        peer.on_message(deliver)

    page.route_web_socket("**/ws/board", intercept)
    login(page, server, "alice", passwords)
    identity = uuid4().hex
    with account("bob") as bob:
        for prefix in ("gap-", "duplicate-", "last-"):
            content = prefix + identity
            result = bob.post(
                "/api/comments",
                json={"content": content, "x": 910, "y": 530},
                headers={"Idempotency-Key": uuid4().hex},
            )
            assert result.status_code == 201, result.text
            if prefix != "gap-":
                expect(page.locator(".card").filter(has_text=content)).to_have_count(1, timeout=8300)
        expect(page.locator(".card").filter(has_text="gap-" + identity)).to_have_count(1)
        assert dropped == {"gap-" + identity, "last-" + identity}
        assert duplicates == {"duplicate-" + identity}
    context.close()


def test_shared_sentiment_and_layout(browser, server, passwords):
    a_ctx = browser.new_context(viewport={"width": 1280, "height": 850})
    b_ctx = browser.new_context(viewport={"width": 1280, "height": 850})
    a, b = a_ctx.new_page(), b_ctx.new_page()
    login(a, server, "alice", passwords)
    login(b, server, "bob", passwords)
    x, y = blank_point(a)
    content = "新版报销流程很顺畅，节省了不少时间，感谢支持。" + uuid4().hex[:6]
    a_card = post_at(a, x, y, content)
    b_card = b.locator(".card").filter(has_text=content)
    expect(b_card).to_have_attribute("data-sentiment", "positive")
    assert a_card.evaluate("node => getComputedStyle(node).backgroundColor") == "rgb(220, 252, 231)"
    b_card.locator(".card-like").click()
    expect(a_card.locator(".card-like")).to_contain_text("1")
    a.locator("#tool-move").click()
    box = a_card.locator(".card-content").bounding_box()
    a.mouse.move(box["x"] + 25, box["y"] + 10)
    a.mouse.down()
    a.mouse.move(box["x"] + 95, box["y"] + 28, steps=5)
    b.once("dialog", lambda confirmation: confirmation.accept())
    b.locator("#tool-layout").click()
    try:
        expect(a.locator("#surface")).to_have_attribute("data-layout", "grouped")
        a.mouse.up()
        expect(a_card).to_have_attribute("data-x", str(x))
        expect(a.locator(".group-title")).to_have_text(["正面", "中性", "负面"])
        c_ctx = browser.new_context()
        c = c_ctx.new_page()
        login(c, server, "alice", passwords)
        expect(c.locator("#surface")).to_have_attribute("data-layout", "grouped")
        c_ctx.close()

        content2 = "审批已经拖了两周，体验很差，希望尽快修复。" + uuid4().hex[:6]
        a_card.locator(".card-content").click()
        a.get_by_role("button", name="编辑", exact=True).click()
        a.get_by_label("评论正文").fill(content2)
        a.get_by_role("button", name="保存修改").click()
        moved = b.locator('.group[data-kind="negative"] .card').filter(has_text=content2)
        expect(moved).to_have_count(1)
        expect(moved.locator(".card-like")).to_contain_text("1")
        assert moved.evaluate("node => getComputedStyle(node).backgroundColor") == "rgb(253, 232, 236)"
        b.locator("#overview summary").click()
        expect(b.locator("#breakdown")).to_be_visible()
        expect(b.locator("#breakdown [data-kind=negative]")).to_contain_text("负面")
        b.locator("#overview summary").click()
        grouped_content = "本周分享会安排在周三下午三点。" + uuid4().hex[:6]
        post_at(b, 34, 490, grouped_content)
        expect(a.locator('.group[data-kind="neutral"] .card').filter(has_text=grouped_content)).to_have_count(
            1
        )
        for group in a.locator(".group-cards").all():
            # The IDs are monotonic because both creations and wall revisions are serialized in PostgreSQL.
            ids = group.locator(".card").evaluate_all("nodes => nodes.map(node => Number(node.dataset.id))")
            assert ids == sorted(ids)
    finally:
        b.once("dialog", lambda confirmation: confirmation.accept())
        b.locator("#tool-layout").click()
        expect(a.locator("#surface")).to_have_attribute("data-layout", "free")
    expect(a.locator(".card").filter(has_text=content2)).to_have_attribute("data-x", str(x))
    expect(a.locator(".card").filter(has_text=grouped_content)).to_have_attribute("data-x", "34")
    percentages = a.evaluate("""async () => {
        const {percentages} = await import('/static/overview.js');
        return [
          percentages({total: 0, positive: 0, neutral: 0, negative: 0}),
          percentages({total: 1, positive: 0, neutral: 1, negative: 0}),
          percentages({total: 3, positive: 1, neutral: 1, negative: 1}),
          percentages({total: 500, positive: 499, neutral: 0, negative: 1}),
        ];
    }""")
    assert percentages == [[0, 0, 0], [0, 100, 0], [34, 33, 33], [100, 0, 0]]
    a_ctx.close()
    b_ctx.close()


def test_event_arriving_during_snapshot(browser, server, passwords, account):
    context = browser.new_context()
    page = context.new_page()
    waiting = []
    page.route("**/api/board", lambda route: waiting.append(route), times=1)
    page.goto(server + "/login")
    page.get_by_label("账号").fill("alice")
    page.get_by_label("密码").fill(passwords["alice"])
    with page.expect_websocket() as websocket:
        page.get_by_role("button", name="登录", exact=True).click()
    socket = websocket.value
    page.wait_for_url("**/wall")
    expect(page.locator("#member-count")).not_to_have_text("0")
    # Let the intercepted HTTP request remain open while the WS delivers a later revision.
    with account("alice") as actor:
        stale = actor.get("/api/board").json()
        content = "快照读取期间 " + uuid4().hex
        with socket.expect_event("framereceived", predicate=lambda value: content in value):
            posted = actor.post(
                "/api/comments",
                json={"x": 1, "y": 1300, "content": content},
                headers={"Idempotency-Key": uuid4().hex},
            )
            assert posted.status_code == 201
        expect(page.locator("#sync-status")).to_have_text("正在重连")
        assert len(waiting) == 1
        waiting[0].fulfill(json=stale, status=200)
        expect(page.locator("#surface")).to_have_attribute("data-revision", str(posted.json()["revision"]))
        expect(page.locator(".card").filter(has_text=content)).to_have_count(1)
    context.close()


def test_narrow_touch_and_literal_text(browser, server, passwords):
    context = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    page = context.new_page()
    login(page, server, "bob", passwords)
    x, y = page.evaluate("""() => {
        for (let y = 100; y < 600; y += 28) {
          for (let x = 110; x < 210; x += 26) {
            if (document.elementFromPoint(x, y)?.id === 'surface') return [x, y];
          }
        }
        throw new Error('No blank touch point');
    }""")
    page.touchscreen.tap(x, y)
    expect(page.get_by_role("dialog")).to_be_visible()
    content = '<img src=x onerror="window.mark=1"> ' + uuid4().hex
    page.get_by_label("评论正文").fill(content)
    page.get_by_role("button", name="发布便签").tap()
    card = page.locator(".card").filter(has_text=content)
    expect(card).to_be_visible()
    assert card.locator(".card-content img").count() == 0
    assert page.evaluate("() => typeof window.mark") == "undefined"
    original_x = int(card.get_attribute("data-x"))
    page.locator("#tool-move").tap()
    box = card.locator(".card-content").bounding_box()
    devtools = context.new_cdp_session(page)
    x, y = box["x"] + 30, box["y"] + 12
    devtools.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
    devtools.send(
        "Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x + 18, "y": y + 12}]}
    )
    devtools.send(
        "Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x + 36, "y": y + 25}]}
    )
    devtools.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    expect(card).to_have_attribute("data-x", str(original_x + 36))
    assert page.locator(".toolbar").bounding_box()["width"] < 390
    context.close()


@pytest.mark.skipif(os.environ.get("WALL_EXPECT_EMPTY") != "1", reason="Requires a freshly migrated wall.")
def test_empty_wall(browser, server, passwords):
    context = browser.new_context()
    page = context.new_page()
    login(page, server, "alice", passwords)
    expect(page.locator("#empty-wall")).to_be_visible()
    expect(page.locator("#card-count")).to_have_text("0 条评论")
    expect(page.locator(".card")).to_have_count(0)
    page.locator("#overview summary").click()
    expect(page.locator("#breakdown strong")).to_have_text(["0 条 · 0%", "0 条 · 0%", "0 条 · 0%"])
    context.close()


def test_members_overflow_and_pending_save(browser, server, passwords):
    context = browser.new_context(viewport={"width": 1250, "height": 620})
    page = context.new_page()
    users = [{"id": index, "displayName": f"成员 {index}", "avatarUrl": None} for index in range(1, 28)]

    def access_roster(route):
        peer = route.connect_to_server()

        def deliver(raw):
            message = json.loads(raw)
            if message["type"] == "presence.changed":
                route.send(json.dumps({"type": "presence.changed", "users": users}))
            else:
                route.send(raw)

        peer.on_message(deliver)

    page.route_web_socket("**/ws/board", access_roster)
    login(page, server, "alice", passwords)
    expect(page.locator("#members li")).to_have_count(27)
    last = page.get_by_role("button", name="成员 27，在线")
    last.scroll_into_view_if_needed()
    assert page.locator("#members").evaluate("node => node.scrollTop") > 0
    last.focus()
    expect(last.locator(".member-name")).to_be_visible()

    writes = []
    page.route("**/api/comments", lambda route: writes.append(route), times=1)
    page.locator("#tool-add").click()
    page.get_by_label("评论正文").fill("保存状态 " + uuid4().hex)
    with page.expect_request("**/api/comments"):
        page.get_by_role("button", name="发布便签").click()
    expect(page.get_by_role("button", name="正在保存…")).to_be_disabled()
    assert len(writes) == 1
    writes[0].continue_()
    expect(page.get_by_role("dialog")).to_be_hidden()
    context.close()
