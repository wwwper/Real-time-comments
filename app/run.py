import asyncio
import logging
import os
import sys

import uvicorn


def select_event_loop():
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


def main():
    select_event_loop()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    uvicorn.run(
        "app.main:app",
        host=os.environ.get("WALL_HOST", "0.0.0.0"),
        port=int(os.environ.get("WALL_PORT", "8000")),
        workers=1,
        access_log=False,
        loop="none" if sys.platform == "win32" else "auto",
        ws_max_size=1024,
        ws_ping_interval=10,
        ws_ping_timeout=10,
    )


if __name__ == "__main__":
    main()
