# 实时评论墙

员工登录同一面墙后，可以发布便签、点赞和查看在线成员。作者可以修改、移动和删除自己的便签。已提交的变更实时同步到其他会话，断线重连会取回最新状态。服务端在本地识别情绪，卡片着色、情绪概览和共享整理都使用保存的同一分类。

## Docker Compose 启动

1. 将 `.env.example` 复制为 `.env`，设置 `POSTGRES_PASSWORD`。默认访问地址为 `http://localhost:8000`。更改域名或端口时，请将 `WALL_ORIGIN` 设为浏览器实际访问的源。
2. 启动数据库、迁移和应用。首次构建会下载约 136 MB 的量化模型和 tokenizer，应用运行时使用镜像中的模型文件。

   ```sh
   docker compose up -d --build --wait
   docker compose ps -a
   curl http://localhost:8000/health/ready
   ```

3. 创建两个评审账号，各自输入至少 12 个字符的密码。用户初始化命令也适用于其他账号，头像参数可省略。

   ```sh
   docker compose exec app .venv/bin/python -m app.cli create-user alice 林晓 --avatar lin
   docker compose exec app .venv/bin/python -m app.cli create-user bob 陈远 --avatar chen
   ```

4. 在浏览器打开 `http://localhost:8000`。如果需要带便签的演示，在初次部署的空墙上运行一次 `docker compose exec app .venv/bin/python -m app.seed`，并输入刚设置的两个密码。

普通启动使用 PostgreSQL 17 持久卷。用 `docker compose down` 停止应用和数据库，数据卷会保留。应用使用单个 Uvicorn worker 和一个本地推理子进程。共享部署时通过同源 HTTPS 代理页面、API 与 `/ws/board`，将代理的空闲超时设为至少 30 秒。配置 HTTPS 源后应用会给会话 Cookie 加上 `Secure`。

已有部署升级时，重新执行 `docker compose up -d --build --wait`。迁移会为评论与点赞的关联加上级联删除规则，现有评论和点赞会保留。本机直接运行时，先执行 `uv run alembic upgrade head` 再重启应用。

## 双窗口演示

1. 在两个独立的浏览器配置文件或窗口中分别登录 Alice 和 Bob，确认左栏显示两位成员。
2. Alice 点击空白处发布“新版报销很顺畅，感谢支持。”，Bob 无需刷新即可阅读并点赞。
3. Alice 切到拖动工具，移动卡片，然后将正文改为“审批拖了两周，体验很差。”。Bob 核对位置、颜色和情绪统计。
4. Bob 点击“智能整理”并确认，双方核对正面、中性、负面三列。刷新其中一端后，点击“恢复自由布局”，核对便签回到此前的位置。
5. Alice 打开自己的便签，点击“删除”并确认。Bob 的界面会移除便签并更新情绪概览。删除后无法在评论墙内撤销，关联点赞会随便签移除。

工具栏的新增按钮支持键盘操作。拖动模式下，聚焦自己的便签后可用方向键移动、Enter 保存、Esc 取消。鼠标滚动、空格加拖动及触屏空白处滑动可浏览画布。点击情绪分段条可展开各类数量和占比。

## 数据库备份与恢复

在 POSIX shell 或 PowerShell 执行以下命令。先将 PostgreSQL 自定义格式备份写入容器文件，再通过 Compose 复制，可避免 Windows PowerShell 对二进制重定向的编码转换。

```sh
docker compose exec -T db pg_dump -U wall -d wall -Fc -f /tmp/wall.dump
docker compose cp db:/tmp/wall.dump ./wall.dump
```

恢复到新的数据库，保留当前的数据库供回退。

```sh
docker compose cp ./wall.dump db:/tmp/wall-restore.dump
docker compose exec -T db createdb -U wall wall_restore
docker compose exec -T db pg_restore --exit-on-error -U wall -d wall_restore /tmp/wall-restore.dump
```

确认恢复文件、数据库及账号后，在 `.env` 中设置 `WALL_DB_NAME=wall_restore`，运行 `docker compose up -d --no-deps --force-recreate app`，验证 `/health/ready`、登录和评论墙快照。回退时，从 `.env` 移除 `WALL_DB_NAME` 再重建应用容器。

## 本机开发与验证

本机使用 Python 3.12、`uv` 和已有的 PostgreSQL 17。创建专用数据库后，在运行应用的终端中设置 `DATABASE_URL`，例如 `postgresql+psycopg://wall:密码@127.0.0.1:5432/wall_test`。也可以用 `WALL_DB_HOST`、`WALL_DB_PORT`、`WALL_DB_NAME`、`WALL_DB_USER` 和 `WALL_DB_PASSWORD` 分别传入连接参数。应用端端口由 `WALL_PORT` 配置，默认 8000。用 `WALL_HOST=127.0.0.1` 可限制本机监听。Windows 和 Linux 均通过以下入口启动。

```sh
uv sync --locked
uv run python scripts/fetch_model.py
uv run alembic upgrade head
uv run python -m app.cli create-user alice 林晓 --avatar lin
uv run python -m app.cli create-user bob 陈远 --avatar chen
uv run python -m app.run
```

测试需使用独立的测试墙。设置 `WALL_TEST_ORIGIN` 为测试源，`WALL_TEST_ALICE_PASSWORD` 和 `WALL_TEST_BOB_PASSWORD` 为相应账号的密码。浏览器测试默认使用 Playwright Chromium，也支持通过 `WALL_TEST_BROWSER=msedge` 使用本机 Edge。指定 `WALL_TEST_DATABASE_URL` 可运行事务失败注入，要求该数据库是同一个测试实例使用的专用本机库，名称以 `_test` 结尾。

```sh
uv run playwright install chromium
uv run ruff check app migrations scripts tests
uv run ruff format --check app migrations scripts tests
uv run pytest -q
```

首次迁移的空墙可设置 `WALL_EXPECT_EMPTY=1`，再执行 `uv run pytest -q tests/test_browser.py::test_empty_wall`。容器级故障和恢复测试可在专用 Compose 栈设置 `WALL_TEST_DEPLOYMENT=compose`，执行 `uv run pytest -q tests/test_deployment.py`。该用例会暂时停止测试数据库，并把备份恢复到另一个数据库。使用专用本机 `_bench` 数据库、两个测试账号和已经启动的测试应用，运行 `uv run python -m scripts.benchmark --origin http://127.0.0.1:8860` 可复测 500 张卡和 20 条实时连接的性能。

项目的 [模型来源及许可](docs/model/NOTICE.md)和[验收记录](docs/acceptance.md)包含固定权重、中文校准、截图和实测环境。业务与交互定义参阅《实时评论墙项目说明书》，实现选型和数据协议以《实时评论墙技术与架构设计》为准。
