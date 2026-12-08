"""Populate the demo wall using two already initialized accounts."""

import asyncio
import os
from getpass import getpass

from app.db import engine
from app.run import select_event_loop
from app.sentiment.rules import rule_label
from app.sentiment.service import result
from app.services.board import write
from app.services.session import authenticate, login, revoke

NOTES = [
    (1, 218, 155, "新版报销流程很顺畅，材料可以一次上传，节省了不少时间。感谢财务团队帮忙测试。"),
    (0, 510, 171, "本周分享会安排在周三下午三点。线上会议链接已发送到工作群。"),
    (1, 802, 154, "导出功能不稳定，上午两次提交都失败了。希望尽快修复。"),
    (0, 1092, 184, "非常喜欢新的检索功能。关键词联想让跨团队找资料变得更方便了。"),
    (0, 281, 365, "办公区门禁记录已经同步。本月设备借用登记表也已发布。"),
    (1, 576, 391, "审批体验并不好，重复填写太多了。附件如果能沿用上一步的记录，会省不少时间。"),
    (1, 878, 379, "客服回复及时，会议室的投屏问题很快解决了。谢谢支持！"),
]


def password(username):
    return os.environ.get(f"WALL_DEMO_{username.upper()}_PASSWORD") or getpass(f"Password for {username}: ")


async def classify_demo(text):
    return result(rule_label(text), "rules", "office-rules-v1")


async def seed():
    identities = []
    try:
        for username in ("alice", "bob"):
            token, _, _ = await login(username, password(username))
            identities.append(await authenticate(token))
        for index, (author, x, y, content) in enumerate(NOTES):
            await write(
                identities[author],
                f"wall-demo-v1-note-{index}",
                "create",
                None,
                {"x": x, "y": y, "content": content},
                classify_demo,
            )
    finally:
        for identity in identities:
            await revoke(identity)
        await engine.dispose()


if __name__ == "__main__":
    select_event_loop()
    asyncio.run(seed())
