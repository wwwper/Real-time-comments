# 实时评论墙

员工登录同一面墙后，可以发布便签、点赞和查看在线成员。作者可以修改、移动和删除自己的便签。已提交的变更会实时同步到其他会话，断线重连后会取回最新状态。服务端在本地识别情绪，卡片颜色、情绪概览和智能整理都使用同一份分类结果。

## 选择本地部署方式

| 方式 | 适用情况 | 默认访问地址 |
| --- | --- | --- |
| [Docker Compose 部署](#docker-compose-部署) | 第一次部署、交给同事或评审演示。Compose 会启动 PostgreSQL、执行迁移，并启动应用。 | `http://localhost:8000` |
| [直接在本机运行](#直接在本机运行) | 已有 PostgreSQL，或希望在本机调试 Python。 | 按下文示例访问 `http://127.0.0.1:8000` |

以下命令以 **Windows PowerShell** 为例。拿到仓库或解压项目后，用 IDE 打开项目目录，再从该目录打开终端。可以运行 `Get-Item README.md, compose.yaml, pyproject.toml` 确认目录正确。之前在开发机器上启动的演示用了 `8856`。在另一台电脑部署时，按这次实际设置的地址访问。

## Docker Compose 部署

### 1. 安装并确认 Docker 可以运行

Windows 上按官方指南安装并打开 Docker Desktop，等待 Docker 引擎就绪。然后在项目目录运行以下命令。前两条检查命令是否可用，第三条会连接 Docker 引擎。 [Docker Desktop 安装指南](https://docs.docker.com/desktop/setup/install/windows-install/)

```powershell
docker --version
docker compose version
docker info
```

### 2. 配置端口和数据库密码

首次部署时复制配置模板，并打开复制出来的文件。已有 `.env` 时直接编辑它，保留原有部署配置。

```powershell
Copy-Item .env.example .env
notepad .env
```

将下列示例的数据库密码替换成你自行设置的密码，其余配置可沿用。

```dotenv
POSTGRES_PASSWORD='请替换成自己的数据库密码'
WALL_ORIGIN=http://localhost:8000
WALL_BIND=127.0.0.1
WALL_PUBLIC_PORT=8000
WALL_SESSION_HOURS=12
```

- `POSTGRES_PASSWORD` 用于初始化数据库连接。已有部署需要沿用该数据库用户当前的密码。网页登录密码会在创建账号时另外设置。
- `WALL_PUBLIC_PORT` 是浏览器访问的宿主机端口。`WALL_ORIGIN` 必须与浏览器地址的协议、主机名和端口一致，填写时省略 `/wall`。
- 如果 `8000` 已被占用，可把 `WALL_PUBLIC_PORT` 改为 `8080`，同时把 `WALL_ORIGIN` 改为 `http://localhost:8080`。下文的浏览器地址和健康检查地址也要使用新端口。容器内部端口仍为 `8000`。

### 3. 构建、启动和检查状态

```powershell
docker compose config --quiet
docker compose up -d --build --wait
docker compose ps -a
curl.exe --fail --silent --show-error http://localhost:8000/health/ready
```

首次构建需要联网拉取镜像、安装依赖并下载约 136 MB 的情绪模型。启动成功时，`app` 和 `db` 显示健康，迁移服务 `migrate` 执行一次后以状态码 `0` 退出。健康检查应返回 `{"status":"ok"}`。运行时应用从镜像读取模型文件。

### 4. 创建账号并登录

下面两条命令分别创建 `alice` 和 `bob`。每条命令都会提示输入密码，长度为 12–256 个字符。输入时终端会隐藏密码字符，输完按 Enter。

```powershell
docker compose exec app .venv/bin/python -m app.cli create-user alice 林晓 --avatar lin
docker compose exec app .venv/bin/python -m app.cli create-user bob 陈远 --avatar chen
```

打开 [http://localhost:8000](http://localhost:8000)，用用户名 `alice` 或 `bob` 和刚设置的密码登录。用户名是命令里的英文标识，中文姓名用于墙上的显示。账号保存在数据库中，重启后可继续使用。需要增加账号时，可换一个用户名和显示名再次执行 `create-user` 命令。

如需预置便签，在空墙上运行下面的命令一次，按提示依次输入 `alice` 和 `bob` 的密码。想从空墙开始时可以直接跳到[日常操作](#日常操作)。

```powershell
docker compose exec app .venv/bin/python -m app.seed
```

### 5. 日常启动、停止和升级

```powershell
# 停止服务并保留数据库中的评论和账号
docker compose down

# 下次使用时重新启动已有部署
docker compose up -d --wait

# 获取新版源码后，重新构建镜像并运行数据库迁移
docker compose up -d --build --wait
```

数据库使用 Compose 持久卷保存数据。升级前可按[数据库备份与恢复](#数据库备份与恢复)保存一份备份。现有部署升级时，迁移会调整评论与点赞的关联规则，保留现有评论和点赞。默认绑定回环地址，供本机浏览器访问。共享部署时，使用同源 HTTPS 代理页面、API 和 `/ws/board`，并把代理空闲超时设为至少 30 秒。

## 直接在本机运行

这条路径使用本机的 PostgreSQL 17、Python 3.12 和 `uv`。PowerShell 的环境变量只对当前终端及其启动的进程生效。建议在同一个项目终端里完成配置、迁移、创建账号和启动应用。

### 1. 准备 Python 和 PostgreSQL

按官方指南安装 `uv` 和 PostgreSQL 17。PostgreSQL 安装时记下管理员 `postgres` 的密码和端口，以下示例使用 `5432`。在项目终端安装 Python 并同步锁定的依赖。 [uv 安装指南](https://docs.astral.sh/uv/getting-started/installation/) · [PostgreSQL Windows 安装指南](https://www.postgresql.org/download/windows/)

```powershell
uv --version
uv python install 3.12
uv sync --locked
uv run --locked python --version
```

### 2. 创建应用专用用户与数据库

先确认 PostgreSQL 服务已启动，再从 PowerShell 打开 `psql`。输入安装 PostgreSQL 时设置的管理员密码。若安装目录不同，请替换命令里的路径。

```powershell
& 'C:\Program Files\PostgreSQL\17\bin\psql.exe' -h 127.0.0.1 -p 5432 -U postgres -d postgres -v ON_ERROR_STOP=1
```

进入 `psql` 后，依次执行以下命令。`\password wall` 会提示设置应用数据库用户的密码，请记下来。若已有专用用户和数据库，可以直接用现有配置进入下一步。

```text
CREATE ROLE wall LOGIN;
\password wall
CREATE DATABASE wall OWNER wall;
\q
```

### 3. 设置应用环境并启动

回到 PowerShell，配置刚创建的数据库用户和应用监听地址。在密码提示中输入 `wall` 用户的数据库密码。

```powershell
$env:WALL_DB_HOST = '127.0.0.1'
$env:WALL_DB_PORT = '5432'
$env:WALL_DB_NAME = 'wall'
$env:WALL_DB_USER = 'wall'
$env:WALL_DB_PASSWORD = [System.Net.NetworkCredential]::new('', (Read-Host 'wall 数据库用户的密码' -AsSecureString)).Password
$env:WALL_HOST = '127.0.0.1'
$env:WALL_PORT = '8000'
$env:WALL_ORIGIN = 'http://127.0.0.1:8000'

uv run --locked python scripts/fetch_model.py
uv run --locked alembic upgrade head
uv run --locked python -m app.cli create-user alice 林晓 --avatar lin
uv run --locked python -m app.cli create-user bob 陈远 --avatar chen
uv run --locked python -m app.run
```

首次运行时完成模型下载和账号创建。想预置演示便签时，在最后一条启动命令之前执行 `uv run --locked python -m app.seed`，按提示输入两个应用账号的密码。

保持运行应用的终端打开，在浏览器访问 [http://127.0.0.1:8000](http://127.0.0.1:8000)，也可以另开终端用 `curl.exe http://127.0.0.1:8000/health/ready` 检查就绪状态。按 Ctrl+C 可停止应用，账号和评论保存在 PostgreSQL 中。换了终端时，重新设置上述环境变量再运行 `uv run --locked python -m app.run`。升级后先运行 `uv run --locked alembic upgrade head` 再启动。若本机启动时需改端口，同时调整 `WALL_PORT` 和 `WALL_ORIGIN`。

## 日常操作

| 想做什么 | 怎么操作 |
| --- | --- |
| 发布便签 | 选中底部「新增」，点击画布空白处，输入 1–500 字并点击「发布便签」。 |
| 查看完整正文 | 在新增模式下点击便签正文文字。长评论的完整内容可在弹窗中阅读。 |
| 点赞或撤销点赞 | 点击他人便签上的爱心。也可选中底部「点赞」工具，再点击他人的便签正文切换点赞。再次点击可撤销。 |
| 修改自己的便签 | 点开自己的便签正文，在弹窗中选择「编辑」，修改后点「保存修改」。 |
| 移动自己的便签 | 在自由布局中选中「拖动」，按住自己的便签并拖到目标位置后松开。用键盘时，聚焦自己的便签正文，按方向键移动，Enter 提交，Esc 取消。 |
| 删除自己的便签 | 点开自己的便签正文，点击「删除」并确认。关联点赞会随便签移除，已删除的便签无法在页面内撤销。 |
| 查看情绪统计 | 点击顶部情绪分段条，展开正面、中性、负面的数量和占比。 |
| 整理或恢复布局 | 点击「智能整理」并确认，所有会话看到按情绪分组的三列。点击「恢复自由布局」并确认，便签回到各自保存的自由位置。 |
| 导航或退出 | 可用滚动、空格加鼠标拖动，或触屏空白处滑动来浏览画布。点击左下角头像可退出。 |

### 用两个账号验收实时同步

使用**普通窗口 + 无痕窗口**、两个独立浏览器配置文件，或 Chrome 和 Edge。两个普通窗口若属于同一配置文件，会共享登录 Cookie，第二次登录会替换第一次登录。

1. 两端分别登录 `alice` 和 `bob`，确认左侧显示两名在线成员。
2. Alice 发布“新版报销很顺畅，感谢支持。”，Bob 无需刷新即可读到，并点击爱心点赞。
3. Alice 拖动自己的便签，再把正文改成“审批拖了两周，体验很差。”。Bob 核对位置、颜色和顶部统计。
4. Bob 切换到智能整理布局，双方核对三列。恢复自由布局后查看便签是否回到此前的位置。
5. Alice 删除便签并确认，Bob 的页面应移除该便签并更新情绪概览。

## 常见问题

| 现象 | 处理方法 |
| --- | --- |
| Docker 命令有响应，但提示无法连接 Docker 引擎 | 打开 Docker Desktop，等它启动完成后再运行 `docker info`。 |
| 浏览器打不开页面 | 确认服务已启动，访问实际配置的端口，并请求相同地址下的 `/health/ready`。Compose 部署失败时查看 `docker compose ps -a` 和 `docker compose logs --tail=100 app migrate db`。 |
| 页面能打开，但登录提示请求来源无效 | 使用与 `WALL_ORIGIN` 完全一致的地址。例如配置用 `localhost` 时，浏览器也访问 `localhost`。改配置后重启相应应用。 |
| 首次构建时模型下载失败 | 检查网络是否能访问模型仓库，再重试 `docker compose up -d --build --wait`。直接运行时可重试 `uv run --locked python scripts/fetch_model.py`。 [模型来源](docs/model/NOTICE.md) |
| 登录后点击卡片没有弹出阅读窗 | 切到「新增」工具，再点击便签上的文字。正文文字是阅读入口，点赞模式下点击他人的正文会切换点赞。 |
| 找不到编辑或删除按钮 | 用发布该便签的账号打开正文弹窗。作者账号会看到编辑和删除操作。 |
| 整理后拖不动便签 | 点击「恢复自由布局」并确认，再切换到「拖动」。 |

## 数据库备份与恢复

以下命令适用于默认的 Compose 数据库 `wall`。如果当前应用已经切换到另一个数据库，备份时把 `-d wall` 改成当前的数据库名。先把二进制备份写进容器文件，再复制出来，避免 PowerShell 的重定向改变文件内容。

```powershell
docker compose exec -T db pg_dump -U wall -d wall -Fc -f /tmp/wall.dump
docker compose cp db:/tmp/wall.dump ./wall.dump
```

恢复到新的数据库 `wall_restore`，原数据库可供回退。

```powershell
docker compose cp ./wall.dump db:/tmp/wall-restore.dump
docker compose exec -T db createdb -U wall wall_restore
docker compose exec -T db pg_restore --exit-on-error -U wall -d wall_restore /tmp/wall-restore.dump
```

恢复成功后，在 `.env` 中设置 `WALL_DB_NAME=wall_restore`，运行 `docker compose up -d --no-deps --force-recreate app`。验证 `/health/ready`、账号和评论后再继续使用。要切回原数据库，从 `.env` 移除 `WALL_DB_NAME` 并重新执行同一条重建应用的命令。

## 开发验证

测试需使用独立的测试墙。设置 `WALL_TEST_ORIGIN` 为测试源，`WALL_TEST_ALICE_PASSWORD` 和 `WALL_TEST_BOB_PASSWORD` 为相应账号的密码。浏览器测试默认使用 Playwright Chromium，也支持通过 `WALL_TEST_BROWSER=msedge` 使用本机 Edge。指定 `WALL_TEST_DATABASE_URL` 可运行事务失败注入。该值需指向同一个测试实例使用的专用本机库，名字以 `_test` 结尾。

```powershell
uv run playwright install chromium
uv run ruff check app migrations scripts tests
uv run ruff format --check app migrations scripts tests
uv run pytest -q
```

首次迁移的空墙可设置 `WALL_EXPECT_EMPTY=1`，再执行 `uv run pytest -q tests/test_browser.py::test_empty_wall`。容器级故障和恢复测试可在专用 Compose 栈设置 `WALL_TEST_DEPLOYMENT=compose`，执行 `uv run pytest -q tests/test_deployment.py`。该用例会暂时停止测试数据库，并把备份恢复到另一个数据库。

用专用本机 `_bench` 数据库、两个测试账号和启动在 `8860` 的测试应用，执行 `uv run python -m scripts.benchmark --origin http://127.0.0.1:8860` 可复测 500 张卡和 20 条实时连接的性能。

[项目说明书](实时评论墙-项目说明书.md) · [技术与架构设计](实时评论墙-技术与架构设计.md) · [模型来源及许可](docs/model/NOTICE.md) · [验收记录与运行截图](docs/acceptance.md)
