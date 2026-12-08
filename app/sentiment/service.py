import asyncio
import logging
import multiprocessing
from contextlib import suppress
from dataclasses import dataclass
from time import monotonic
from uuid import uuid4

from app.sentiment.model import MODEL_VERSION, worker
from app.sentiment.rules import rule_label

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Job:
    id: str
    text: str
    deadline: float
    result: asyncio.Future


def result(label, source, version):
    return {"sentiment": label, "sentiment_source": source, "sentiment_version": version}


class Classifier:
    def __init__(self, folder, *, budget=2.0, queue_size=16, worker_target=worker):
        self.folder = folder
        self.budget = budget
        self.worker_target = worker_target
        self.queue = asyncio.Queue(maxsize=queue_size)
        self.context = multiprocessing.get_context("spawn")
        self.ready = False

    async def classify(self, text):
        started = monotonic()
        reason = "model_unavailable"
        if self.ready:
            future = asyncio.get_running_loop().create_future()
            job = Job(uuid4().hex, text, started + self.budget, future)
            try:
                self.queue.put_nowait(job)
                label = await asyncio.wait_for(future, timeout=self.budget)
                if label is not None:
                    log.info(
                        "sentiment_source=model version=%s elapsed_ms=%.1f",
                        MODEL_VERSION,
                        (monotonic() - started) * 1000,
                    )
                    return result(label, "model", MODEL_VERSION)
            except asyncio.QueueFull:
                reason = "queue_full"
            except TimeoutError:
                reason = "timeout"
        log.info("sentiment_source=rules reason=%s elapsed_ms=%.1f", reason, (monotonic() - started) * 1000)
        return result(rule_label(text), "rules", "office-rules-v1")

    async def read(self, connection, timeout):
        end = monotonic() + timeout
        while monotonic() < end:
            if await asyncio.to_thread(connection.poll, 0.05):
                return connection.recv()
        raise TimeoutError

    async def serve(self, process, connection):
        key, value = await self.read(connection, 25)
        if key != "ready":
            log.warning("sentiment_model_load_failed kind=%s", value)
            return
        self.ready = True
        log.info("sentiment_model_ready version=%s", MODEL_VERSION)
        while process.is_alive():
            try:
                job = await asyncio.wait_for(self.queue.get(), timeout=1)
            except TimeoutError:
                continue
            if job.result.done() or job.deadline <= monotonic():
                if not job.result.done():
                    job.result.set_result(None)
                continue
            try:
                connection.send((job.id, job.text))
                job_id, label = await self.read(connection, 8)
                if job_id != job.id or label not in {"positive", "neutral", "negative"}:
                    raise ValueError("Invalid worker result")
                if not job.result.done():
                    job.result.set_result(label)
            finally:
                if not job.result.done():
                    job.result.set_result(None)

    async def run(self):
        delay = 1
        while True:
            parent, child = self.context.Pipe()
            process = self.context.Process(target=self.worker_target, args=(child, self.folder), daemon=True)
            started = monotonic()
            try:
                process.start()
                child.close()
                await self.serve(process, parent)
            except (OSError, EOFError, TimeoutError, ValueError) as error:
                log.warning("sentiment_worker_restart kind=%s", type(error).__name__)
            finally:
                self.ready = False
                while not self.queue.empty():
                    future = self.queue.get_nowait().result
                    if not future.done():
                        future.set_result(None)
                child.close()
                parent.close()
                if process.pid is not None:
                    if process.is_alive():
                        process.terminate()
                    await asyncio.to_thread(process.join, 2)
                    if process.is_alive():
                        process.kill()
                        await asyncio.to_thread(process.join)
                with suppress(ValueError):
                    process.close()
            if monotonic() - started > 30:
                delay = 1
            await asyncio.sleep(delay)
            delay = min(delay * 2, 20)
