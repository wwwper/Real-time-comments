import asyncio
import os
import time
from pathlib import Path

import pytest

from app.sentiment.model import LocalModel
from app.sentiment.rules import choose_label, rule_label
from app.sentiment.service import Classifier

CALIBRATION = [
    ("新版报销流程很顺畅，节省了不少时间，感谢支持。", "positive"),
    ("本周分享会安排在周三下午三点。", "neutral"),
    ("审批已经拖了两周，体验很差，希望尽快修复。", "negative"),
    ("审批体验并不好，重复填写太多了。", "negative"),
    ("检索更方便了，导出仍然不稳定。", "neutral"),
    ("12345 🤔", "neutral"),
    ("The new process is excellent. Thank you!", "positive"),
    ("The export keeps failing and is frustrating.", "negative"),
    ("The next meeting is on Wednesday.", "neutral"),
    ("值班表已经发到工作群。", "neutral"),
    ("报销页面支持上传三张凭证。", "neutral"),
    ("客服回复及时，问题很快解决了。", "positive"),
]
HOLDOUT = [
    ("键盘很好用，屏幕也挺清晰。", "positive"),
    ("一直打不开附件，进度被严重拖慢。", "negative"),
    ("加载比以前更快，但保存还是会失败。", "neutral"),
    ("附件清单将在明天上午发送。", "neutral"),
    ("这次更新太糟糕了，保存按钮一直报错。", "negative"),
    ("Thanks for making the onboarding process much easier.", "positive"),
]


@pytest.mark.parametrize(("text", "expected"), CALIBRATION[:9])
def test_fallback_samples(text, expected):
    assert rule_label(text) == expected


def test_model_holdout():
    folder = Path(os.environ.get("WALL_MODELS", "models"))
    if not (folder / "model_quantized.onnx").is_file():
        pytest.skip("Fetch the pinned model or point WALL_MODELS to its directory.")
    model = LocalModel(folder)
    for text, expected in CALIBRATION + HOLDOUT:
        assert model.classify(text) == expected, (text, model.scores(text))


def test_low_confidence_and_low_margin():
    assert choose_label("体验差", {"positive": 0.06, "neutral": 0.31, "negative": 0.63}) == "neutral"
    assert choose_label("体验差", {"positive": 0.34, "neutral": 0.30, "negative": 0.36}) == "neutral"


def slow_worker(connection, _folder):
    with connection:
        connection.send(("ready", None))
        job_id, _ = connection.recv()
        time.sleep(0.55)
        connection.send((job_id, "positive"))


def test_worker_timeout_and_queue_capacity(tmp_path):
    async def scenario():
        from contextlib import suppress

        classifier = Classifier(tmp_path, budget=0.22, queue_size=1, worker_target=slow_worker)
        supervisor = asyncio.create_task(classifier.run())
        try:
            async with asyncio.timeout(6):
                while not classifier.ready:
                    await asyncio.sleep(0.02)
            tasks = [asyncio.create_task(classifier.classify("体验太差了。")) for _ in range(4)]
            classified = await asyncio.gather(*tasks)
            assert all(
                result["sentiment"] == "negative" and result["sentiment_source"] == "rules"
                for result in classified
            )
        finally:
            supervisor.cancel()
            with suppress(asyncio.CancelledError):
                await supervisor

    asyncio.run(scenario())
