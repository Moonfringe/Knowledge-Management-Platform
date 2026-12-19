# 个人知识管理平台

一个笔记 + 标签管理的全栈学习项目：**FastAPI 后端**（RESTful API + JWT 鉴权）+ **Streamlit 前端**（Web 界面）。
支持笔记的增删改查、置顶与归档、关键词搜索、标签筛选，以及标签维度的笔记计数。

后端 **FastAPI + SQLAlchemy 2.0（异步）+ MySQL 8 + Alembic**，全异步实现；前端 **Streamlit**，通过 `requests` 调后端接口。

> 学习项目，按周迭代。当前进度：第 13 周完成（Streamlit 前端打通登录与笔记增删改查），第 14 周做测试迁移与收尾。

---

## 技术栈

| 组件 | 版本 | 说明 |
|---|---|---|
| Python | 3.13 | |
| FastAPI | 0.163 | 路由、依赖注入、`response_model` 出参校验 |
| SQLAlchemy | 2.1 | `Mapped[]` 声明式模型 + `AsyncSession` |
| aiomysql | 0.3 | MySQL 异步驱动 |
| Pydantic | 2.14 | 入参/出参模型、字段校验 |
| pydantic-settings | 2.16 | `.env` 配置加载 |
| Alembic | 1.20 | 数据库迁移（异步 `env.py`） |
| MySQL | 8.0 | `utf8mb4` / `utf8mb4_0900_ai_ci` |
| cryptography | 50.0 | MySQL 8 `caching_sha2_password` 认证必需 |
| bcrypt | 5.0 | 密码哈希，`gensalt(12)` |
| PyJWT | 2.15 | 签发 / 校验 JWT（包名 `PyJWT`，import 写 `jwt`） |
| python-multipart | 0.0.34 | `OAuth2PasswordRequestForm` 解析 form 表单必需 |
| coverage | 7.17 | 覆盖率统计，需 `--concurrency=greenlet`（见「测试与覆盖率」） |
| pytest | 9.2 | 测试框架：单元测试 + 接口集成测试（见「测试与覆盖率」） |
| httpx | 0.28 | 测试里打真实服务的同步客户端（不用 FastAPI 的 `TestClient`，原因见开发备注） |
| Docker / Compose | 29.10 / v2 | 镜像构建与多容器编排（见「部署」） |
| Streamlit | 1.68 | 前端界面（登录/注册、列表与详情两栏），依赖见 `frontend/requirements-frontend.txt` |
| requests | 2.34 | 前端调后端 API（`trust_env=False` 绕开本机代理） |

> `cryptography` 不是可选项。MySQL 8 默认认证方式在非 TLS 连接下需要 RSA 加密，缺少它会报
> `RuntimeError: 'cryptography' package is required for caching_sha2_password auth methods`。

---

## 快速开始

### 1. 准备数据库

```sql
CREATE DATABASE knowledge_management
    DEFAULT CHARACTER SET utf8mb4
    COLLATE utf8mb4_0900_ai_ci;
```

### 2. 安装依赖

```bash
python -m venv .venv
.venv/Scripts/activate          # Windows
# source .venv/bin/activate     # macOS / Linux

pip install -r requirements.txt
```

依赖清单见根目录 `requirements.txt`，只锁直接依赖，每项带注释说明用途。三个容易被误删的：

- `sqlalchemy[asyncio]` —— 裸 `sqlalchemy` 不带 greenlet，`create_async_engine` 会直接 ImportError
- `uvicorn[standard]` —— 裸 `uvicorn` 不带 watchfiles，`--reload` 不生效
- `cryptography` —— 不装则 MySQL 8 的 `caching_sha2_password` 认证失败

### 3. 配置环境变量

项目根目录新建 `.env`（已在 `.gitignore` 中）：

```
DATABASE_URL=mysql+aiomysql://root:your_password@127.0.0.1:3306/knowledge_management?charset=utf8mb4
SECRET_KEY=把下面生成的一串贴进来
```

`SECRET_KEY` 用于 JWT 签名，**没有默认值，缺失会直接启动失败**（`ValidationError: SECRET_KEY Field required`）。
生成方式：

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

这串东西换掉后，所有已签发的 token 立刻失效——这是唯一的"强制所有人重新登录"手段。

### 4. 建表

```bash
alembic upgrade head
```

### 5. 启动

```bash
uvicorn main:app --reload
```

- 接口文档：http://127.0.0.1:8000/docs
- 健康检查：http://127.0.0.1:8000/health

> `.env` 是相对**当前工作目录**查找的，必须从项目根启动。
> 容器里没有 `.env`（已被 `.dockerignore` 排除），pydantic-settings 找不到文件时**静默忽略**，
> 转而读环境变量——所以 compose 用 `environment` 注入的值能正常生效，`env_file` 的路径不用改。

### 6. 启动前端（可选）

前端依赖单独放在 `frontend/requirements-frontend.txt`，**不要和后端装进同一个环境镜像**：
streamlit 会连带装 pandas / pyarrow 等，合在一起 API 镜像会从 75MB 涨到 400MB 以上。

```bash
pip install -r frontend/requirements-frontend.txt
streamlit run frontend/app.py
```

- 打开 http://localhost:8501 ，**先确保后端已在 8000 端口跑着**
- 前端默认连 `http://127.0.0.1:8000`，可用环境变量 `KM_API_BASE` 改成别的地址（如 `http://api:8000`）

界面包含：注册 / 登录、侧边栏搜索与筛选、笔记列表（分页）、详情查看、新建 / 编辑 / 删除、置顶与归档、标签编辑。
写操作全部包在 `st.form` 里，只有点提交按钮才发请求——原因见 `frontend/app.py` 开头的注释（Streamlit 每次交互会重跑整个脚本）。

---

## 部署

本地开发按上面的「快速开始」，容器化运行用 `compose.yaml`。两者唯一的差别是**数据库地址**：

| | 本地开发 | compose |
|---|---|---|
| 数据库在哪 | 宿主机的 MySQL | `mysql` 容器 |
| `DATABASE_URL` 主机名 | `127.0.0.1` | `mysql`（服务名即 DNS 名） |

`compose.yaml` 用 `environment` 覆盖 `DATABASE_URL`，而 `environment` 的优先级高于 `env_file`，
所以**同一份 `.env` 在两种场景下都能用**，不用改来改去。

### 1. 本地跑 compose

```bash
docker compose up -d
docker compose ps                          # mysql 要显示 (healthy)
docker compose exec api alembic upgrade head
```

- 接口文档：http://127.0.0.1:8000/docs
- 停止并保留数据：`docker compose down`
- **`down -v` 会连命名卷一起删**，数据全丢

### 2. 部署到服务器

以腾讯云轻量 2核4G / Ubuntu 24.04 为例。

**① 装 Docker**

`get.docker.com` 在国内经常报 `curl: (35) Recv failure: Connection reset by peer`，改用镜像站：

```bash
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://mirrors.cloud.tencent.com/docker-ce/linux/ubuntu/gpg \
  -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc

echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
https://mirrors.cloud.tencent.com/docker-ce/linux/ubuntu noble stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io \
  docker-buildx-plugin docker-compose-plugin
```

`noble` 是 Ubuntu 24.04 的代号（`lsb_release -cs` 可查）。`chmod a+r` 不能漏——apt 以 `_apt`
用户身份读公钥，权限不够会报 `NO_PUBKEY`。

**② 配镜像加速**

```bash
sudo mkdir -p /etc/docker
sudo tee /etc/docker/daemon.json > /dev/null <<'EOF'
{
  "registry-mirrors": ["https://mirror.ccs.tencentyun.com"]
}
EOF
sudo systemctl daemon-reload && sudo systemctl restart docker
```

`mirror.ccs.tencentyun.com` 是腾讯云内网源，走内网不计流量。换其他厂商就用公共的
`https://docker.m.daocloud.io`。验证：`docker info | tail -8` 末尾出现 `Registry Mirrors:`。

**③ 免 sudo 用 docker**

```bash
sudo usermod -aG docker $USER
newgrp docker
```

`-aG` 里的 `a` 不能省，写成 `-G` 会覆盖已有组。

**④ 拉代码、建 `.env`**

```bash
git clone https://github.com/Moonfringe/Knowledge-Management-Platform.git
cd Knowledge-Management-Platform
cat > .env <<'EOF'
DATABASE_URL=mysql+aiomysql://root:your_password@127.0.0.1:3306/knowledge_management?charset=utf8mb4
SECRET_KEY=...
MYSQL_ROOT_PASSWORD=your_password
EOF
```

三个变量分别被谁读，值得分清：

| 变量 | 读取方 | 用途 |
|---|---|---|
| `DATABASE_URL` | pydantic `Settings` | 本地裸跑用；容器里被 compose 覆盖成 `@mysql:3306` |
| `SECRET_KEY` | pydantic `Settings` | JWT 签名，缺失直接 `ValidationError` 启动失败 |
| `MYSQL_ROOT_PASSWORD` | **compose 变量插值** | 同时决定 MySQL 的 root 密码和 api 连接串里的密码 |

`MYSQL_ROOT_PASSWORD` **不要写进 `Settings` 类**：应用用不到它（连库靠 `DATABASE_URL`），
写进去只会多一个必填项——哪天服务器上的 `.env` 少这行，应用会崩，而它根本不需要这个值。

> **坑**：一定要在服务器上用 `cat > .env <<'EOF'` 新建，不要从 Windows 传文件上去。
> Windows 的 CRLF 会让每行末尾多一个不可见的 `\r`，表现是密码看起来完全正确、但连接一直失败，
> 报错信息里看不出任何异常。

**⑤ 启动**

```bash
docker compose up -d --build
docker compose ps                          # api 是 Up，mysql 是 Up (healthy)
docker compose exec api alembic upgrade head
```

**迁移这步不能漏。** 服务器上是全新的空 MySQL，只有库没有表，不跑迁移注册接口直接 500。
`/docs` 能打开不代表没问题——那个页面不查库。

`up` 会拉基础镜像并构建，2核5M 的机器上 5–10 分钟是正常的，`pip install` 那步长时间没输出
不代表卡死，不要 Ctrl+C。

**⑥ 开放端口**

轻量应用服务器在控制台里叫**「防火墙」**（不是「安全组」，那是 CVM/ECS 的说法），默认只开
22 / 80 / 443。要手动加一条：

| 协议 | 端口 | 来源 |
|---|---|---|
| TCP | 8000 | 0.0.0.0/0 |

「应用类型」必须选**自定义**，否则端口框是灰的、锁死成 `1-65535`（等于全开）。
SSH 那条 22 端口不要动。

### 3. 更新已部署的代码

```bash
git pull
docker compose up -d --build
```

只有 `COPY . .` 那一层会重建（几百 KB），`pip install` 层命中缓存。改了 `requirements.txt`
才会重装依赖。**如果这次包含迁移，再跑一次 `alembic upgrade head`。**

### 4. 备份与恢复

```bash
# 备份
docker compose exec -T mysql sh -c \
  'mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" knowledge_management' \
  > ~/backups/backup_$(date +%F).sql

# 恢复
docker compose exec -T mysql sh -c \
  'mysql -uroot -p"$MYSQL_ROOT_PASSWORD" knowledge_management' \
  < ~/backups/backup_2026-12-09.sql
```

`-T` 不能省：不加的话 compose 会分配 TTY，换行符被改成 `\r\n`，SQL 文件里混进一堆 `\r`，
恢复时报语法错误。

**备份文件不要放在项目目录**：里面有 `users.password_hash`，放在项目里容易被 `git add .` 带进仓库。

导出后验证完整性，避免「看起来成功、实际是空文件」：

```bash
grep -c "CREATE TABLE" backup_*.sql    # 应为 5（五张表）
grep -c "INSERT INTO"  backup_*.sql    # 每张有数据的表一条语句
grep -c $'\r'          backup_*.sql    # 应为 0
```

### 5. 容器化的三个坑

**① 时区差 8 小时**

`python:3.13-slim` 默认 UTC，而模型里用的是 `datetime.now()`（读进程所在系统的本地时区）。
结果写入的 `created_at` 比本地时间少 8 小时。**这个问题本地开发永远暴露不出来**——Windows 上
系统就是 CST，一进容器才出现。

解法是给 api 和 mysql 都设 `TZ: Asia/Shanghai`（容器已自带 tzdata，不用额外装）。

> 更规范的做法是统一用 UTC 存储、展示时再转本地时区，但那要改 Pydantic 序列化和前端展示，
> 留到真需要跨时区时再做。

**② `.env` 不能打进镜像**

`.env` 必须写进 `.dockerignore`。一旦被 `COPY . .` 带进镜像，密码就永久留在镜像层里，
`docker history` 能挖出来，后面用 `RUN rm` 也删不掉。正确做法是运行时注入（`--env-file`
或 compose 的 `env_file`）。

**③ `DATETIME` 只精确到秒**

`POST /notes` 返回的 `created_at` 带微秒，`GET /notes` 返回的不带。原因是 MySQL `DATETIME`
不指定 `fsp` 时精度为秒，入库即截断；而 POST 返回的是 **commit 前的内存对象**
（`expire_on_commit=False` 使对象不失效、不会重新查库），GET 则是新查询、从库里读。

不是 bug，是精度限制。

---

## 接口一览

统一前缀无版本号。除 `/auth/*` 与 `/health` 外，**所有接口都要求 `Authorization: Bearer <token>`**，
`user_id` 由服务端从 JWT 解析后注入，不接受客户端传参。

| 方法 | 路径 | 说明 | 成功状态码 |
|---|---|---|---|
| POST | `/auth/register` | 用户注册，用户名唯一；重名返回 409 | 201 |
| POST | `/auth/login` | 登录，**form 提交**（`username` / `password`），返回 JWT | 200 |
| POST | `/notes` | 创建笔记（笔记与标签关联在同一事务内） | 201 |
| GET | `/notes` | 笔记列表，支持分页 / 关键词 / 标签筛选 | 200 |
| GET | `/notes/{note_id}` | 笔记详情 | 200 |
| PATCH | `/notes/{note_id}` | 局部更新，只改传入的字段 | 200 |
| PUT | `/notes/{note_id}/tags` | 标签整体替换 | 200 |
| DELETE | `/notes/{note_id}` | 删除笔记 | 204 |
| GET | `/tags` | 标签列表 + 每个标签关联的笔记数 | 200 |
| GET | `/health` | 健康检查 | 200 |

### 认证怎么用

登录接口收的是 **form**（`application/x-www-form-urlencoded`），不是 JSON：

```bash
TOKEN=$(curl -s --noproxy "*" -X POST http://127.0.0.1:8000/auth/login \
  -d "username=alice&password=yourpassword" \
  | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")

curl -s --noproxy "*" http://127.0.0.1:8000/notes -H "Authorization: Bearer $TOKEN"
```

> 用 JSON 打登录接口会得到 **422**，`loc` 指向 `body.username` —— 这是提交格式错了，不是字段名错了。

打开 `/docs` 点右上角 **Authorize** 可以直接用：填用户名密码，Swagger UI 会照着 `tokenUrl`
自己换 token。能这样是因为 `OAuth2PasswordBearer(tokenUrl="/auth/login")` 把登录地址告诉了文档页。

### `GET /notes` 查询参数

| 参数 | 类型 | 默认 | 约束 | 说明 |
|---|---|---|---|---|
| `keyword` | str | 无 | — | 标题或正文包含该词，`%` / `_` 会被转义 |
| `tag` | str | 无 | — | 按标签名筛选，大小写不敏感 |
| `page` | int | 1 | `>= 1` | 页码 |
| `size` | int | 20 | `1 ~ 100` | 每页条数 |

响应为分页包装：

```json
{
  "total": 4,
  "items": [
    {
      "id": 8,
      "title": "自填时间",
      "created_at": "2026-11-19T22:35:42",
      "updated_at": "2026-11-19T22:35:42",
      "is_pinned": false,
      "is_archived": false,
      "tags": ["Python"]
    }
  ]
}
```

排序固定为 `is_pinned DESC, updated_at DESC, id DESC`。最后的 `id DESC` 是兜底，原因见设计决策 17。
列表项不含 `content`，详情才返回全文。

### `GET /tags` 响应

```json
[
  { "name": "FastAPI", "note_count": 2 },
  { "name": "Python", "note_count": 1 }
]
```

`note_count` 只统计**未归档**的笔记，与 `GET /notes?tag=xxx` 返回的 `total` 严格一致。

### 错误响应

**成功响应不包信封**，直接返回资源本身；**HTTP 状态码就是契约**。错误侧统一成 `{"detail": "一句话"}`，
只有字段级校验失败（422）额外带一个 `errors` 数组。

| 场景 | 状态码 | 响应体 |
|---|---|---|
| 未知路由 / 方法不对 | 404 / 405 | `{"detail": "资源不存在"}` / `{"detail": "请求方法不允许"}` |
| 未带 token | 401 | `{"detail": "未认证，请先通过 /auth/login 换取 token"}` + `WWW-Authenticate: Bearer` |
| 业务错误（自己抛的） | 4xx | `{"detail": "笔记不存在"}`（原样透出，不进映射表） |
| 字段校验失败 | 422 | `{"detail": "请求参数校验失败", "errors": [{"field": "password", "msg": "..."}]}` |
| 未捕获异常 | 500 | `{"detail": "服务器内部错误"}`，堆栈只进服务端日志 |

422 的 `field` 是从 `loc` 拼出来的字段路径，嵌套结构用 `.` 连接（`tags.0` 表示 `tags` 数组第 0 项）；
body 整体不是合法 JSON 时 `field` 为 `"body"`。

`errors` 里**只有 `field` 和 `msg`**——pydantic 原始错误对象里的 `input`（用户提交的原文）和 `ctx`
（异常的原始对象）一律丢弃。前者会导致密码明文回显，后者不可 JSON 序列化。

---

## 测试与覆盖率

`tests/` 下共 **49 条** pytest 用例，分三层。集成测试用 `httpx` 打真实 `uvicorn`，
**不能用 `TestClient`**，原因见文末开发备注。

| 文件 | 类型 | 条数 | 要先起服务 |
|---|---|---|---|
| `tests/test_security.py` | 单元测试：bcrypt 哈希、JWT 签发与解析（纯函数） | 13 | 否 |
| `tests/test_notes_api.py` | 接口集成测试：单身份调接口，看返回对不对（含 401 / 422 / 404、参数边界） | 28 | 是 |
| `tests/test_authz.py` | 越权测试：**B 持合法 token 打 A 的资源**，应读不到、改不了、删不掉 | 8 | 是 |

```powershell
# 只跑单元测试：不用起服务
.venv\Scripts\python -m pytest tests/test_security.py -v

# 终端 1：起后端（要统计覆盖率时不要带 --reload）
.venv\Scripts\python -m uvicorn main:app

# 终端 2：全部 49 条
.venv\Scripts\python -m pytest -v
```

常用参数：`-k pagination` 只跑名字含关键字的；`-x` 第一条失败就停；
`--setup-show tests/test_notes_api.py::test_list_notes` 打印每条 fixture 的 SETUP / TEARDOWN 顺序。

`pytest.ini` 里两行配置别删：

- `testpaths = tests` —— 只收集 `tests/`。`scripts/` 只放探针等一次性脚本，别往里放 `test_*.py`；
  否则其中若带模块级 `asyncio.run(...)`，pytest 一启动就会把它整段执行一遍
- `pythonpath = .` —— 把项目根加入 `sys.path`，否则 `tests/` 里 `from app.security import ...` 会 `ModuleNotFoundError`

### `tests/conftest.py`：共享夹具

- **`anon_client`（session）**：未带 token 的客户端，开跑前先 GET `/health`。服务没起就
  `pytest.exit(..., returncode=1)`——不用 assert，否则几十条用例会挨个报 setup error，满屏红看不出真因
- **`user_client` / `other_client`（session）**：用户 A、B 各一个客户端。幂等注册（已存在忽略 409）+ 各只登录一次，
  token 写进 client 的默认 header。客户端用**同步** `httpx.Client`：被测的是服务端，同步异步没区别，
  而 `pytest-asyncio` 每个用例新 event loop 会带来 fixture 作用域问题
- **`make_note`（function）**：工厂函数，`yield` 出 `_make(title, content, tags)`；创建后记下 id，
  用例结束（不管成败）逐条 DELETE，404 忽略。测试之间**不共享 note_id**，任意一条可单跑、乱序跑

### 越权测试的三个设计点

- **两个同步 `httpx.Client` 各持一个 token**，不靠切换 header。这批用例的核心动作是"B 打完 404 之后 A 再查一遍"，一个 client 就得来回改 header，改错一次整批测试假绿，而且假绿得毫无痕迹。
- **B 自己也建一条笔记和一个标签**。否则 B 的列表本来就空，"看不到 A 的笔记"这条恒真——这就是"空数据让断言恒真"的坑，第 10 周已经踩过一次。
- **每条 404 后跟一次 A 视角复查**。404 只证明接口返回了 404，不证明数据没被改：请求可能写完半条记录才撞上 404。**断言 404 是断言接口行为，断言数据没变才是断言安全。**

删除那条用例（`test_b_delete_after_a_deleted_still_404`）还要额外断言"A 自己删返回 204"这个前提。实测过：当前提不成立时，"A 删掉后 B 再删仍是 404"会**虚假通过**——因为它通过的理由（笔记确实不存在）和它想验证的性质（不是你的就删不掉）毫无关系。

### 断言的可信度靠变异验证

覆盖率不回答"断言能不能守住"，只回答"代码跑过没有"。验证方法是**把实现改坏，看测试红不红**。
下表是迁移到 pytest 之前、对旧 check 脚本（15 条越权断言，已删除）做的验证；合并成 8 条用例后条数口径变了，
但方法不变——改坏 `get_owned_note` 再跑 `pytest tests/test_authz.py`，必须能看到红：

| 改动 | 结果 | 说明 |
|---|---|---|
| 删掉 `get_owned_note` 的 `or note.user_id != user_id` | 15 条红 **9** 条 | 4 组"B 打 A"的接口各红 2 条（行为 + 数据复查），第 8 条的前提也红 |
| 把整个 `if` 三行都删掉 | 15 条红 **10** 条 | 多出的一条不是越权：`db.get` 返回 `None` 没有兜底，变成 500 |
| 不改代码 | 15 条全绿 | |

**红 0 条 = 这批测试没写**。反过来，改坏一次只红一条、或红的理由需要看日志才猜得出来，说明断言的 `detail` 没写实际值。

同一套 15 条在两个变异下失败理由不同（一次是复查接口拿到 404，一次是 500），所以断言信息必须能看出期望与实际：
迁移到 pytest 后靠断言重写自动打印两边的值；自己额外写消息时也要带"期望 X，实际 Y"，不能只写"失败"。

### 覆盖率怎么跑

```bash
.venv\Scripts\python -m coverage run --branch --concurrency=greenlet --source=app -m uvicorn main:app
# 另开终端跑完 pytest（tests/test_security.py 那 13 条在测试进程里跑，不计入服务端覆盖率），回终端 1 按 Ctrl+C
.venv\Scripts\python -m coverage report -m
.venv\Scripts\python -m coverage html      # 生成 htmlcov/index.html，红色行 = 未覆盖
```

**`--concurrency=greenlet` 不能省。** SQLAlchemy 异步靠 greenlet 切执行栈把同步驱动包成异步，coverage 默认只追线程栈，切过去就不再记录。症状极具迷惑性：**测试全绿，但每个 `await db.xxx()` 之后的代码行都显示未执行**。同一套测试、同一份代码，不加这个参数 81%，加了 90%。

`.coverage` 和 `htmlcov/` 已在 `.gitignore` 里。

当前：**316 条语句 / 34 个分支 / 100%**。

其中有四处 `# pragma` 排除，都是单进程测试造不出来的**防御性分支**，不是死代码：

| 位置 | 标注 | 为什么测不到 |
|---|---|---|
| `exceptions.py` 的 `isinstance(detail, str)` | `no branch` | 本项目没有 dict 类型的 `detail`，条件永不为假 |
| `exceptions.py` 的 500 兜底 handler | `no cover` | 没有路由会抛未捕获异常 |
| `security.py` 的 `except ValueError` | `no cover` | 库里存了非 bcrypt 格式的哈希才会走 |
| `routers/auth.py` 的 `except IntegrityError` | `no cover` | 要两个注册请求撞在同一毫秒（只能用并发赌时序，且赌不中时测试照样通过） |

为凑覆盖率给生产代码加"专用触发路由"是反向的，标注才是正确做法。

---

## 数据模型

四张表，`users 1:N notes`、`users 1:N tags`、`notes M:N tags`（经 `note_tags`）。

```
users ──1:N──> notes ──┐
  │                    ├── note_tags ──> tags
  └────1:N─────────────┘                  │
                                          └── (UNIQUE user_id+name)
```

| 表 | 关键字段 | 备注 |
|---|---|---|
| `users` | `username` 唯一、`password_hash` | 密码存 bcrypt 哈希，绝不存明文 |
| `notes` | `user_id`(FK, 索引)、`title`、`content`(MEDIUMTEXT)、`created_at`、`updated_at`、`is_pinned`、`is_archived` | 外键 `ON DELETE CASCADE` |
| `tags` | `user_id`(FK)、`name` | 联合唯一 `UNIQUE(user_id, name)`；不另建 `user_id` 单列索引，靠联合索引最左前缀 |
| `note_tags` | `note_id` + `tag_id` 联合主键 | 两个外键均 `ON DELETE CASCADE`；`tag_id` 单独建索引以支撑按标签反查 |

---

## 目录结构

```
Knowledge_Management/
├── main.py                  # FastAPI 入口，注册异常处理器 + 挂载 api_router + /health
├── requirements.txt         # 后端直接依赖，每项带注释说明用途
├── Dockerfile               # python:3.13-slim，依赖层与代码层分开以命中缓存
├── .dockerignore            # 排除 .venv / .git / .env / docs / 测试产物
├── compose.yaml             # api + mysql 编排，命名卷持久化，healthcheck 控制启动顺序
├── alembic.ini
├── alembic/
│   ├── env.py               # 异步迁移环境
│   └── versions/
├── app/
│   ├── config.py            # pydantic-settings 读取 .env
│   ├── database.py          # engine / AsyncSessionFactory / Base / get_db
│   ├── dependencies.py      # OAuth2PasswordBearer + get_current_user_id + get_owned_note
│   ├── exceptions.py        # 三个全局异常处理器 + register_exception_handlers(app)
│   ├── security.py          # bcrypt 哈希 / JWT 签发与解析（纯工具，不 import fastapi）
│   ├── schemas.py           # 全部 Pydantic 模型
│   ├── services.py          # 可复用的业务函数（get_or_create_tags）
│   ├── models/              # users / notes / tags / note_tags
│   └── routers/
│       ├── __init__.py      # api_router 汇总各子路由
│       ├── auth.py          # 注册 / 登录
│       ├── notes.py
│       └── tags.py
├── frontend/                # Streamlit 前端（依赖单独一份，不进 API 镜像）
│   ├── app.py               # 页面：登录注册 + 列表/详情两栏；写操作全走 st.form
│   ├── api_client.py        # requests 封装，8 个接口统一收敛成 ApiError
│   └── requirements-frontend.txt
├── tests/                   # pytest 用例 49 条
│   ├── conftest.py          # session 探活、双用户登录客户端、make_note 工厂与清理
│   ├── test_security.py     # 13 条单元测试：hash / verify / JWT 编解码
│   ├── test_notes_api.py    # 28 条接口集成测试（单身份）
│   └── test_authz.py        # 8 条越权测试（双身份）
├── pytest.ini               # testpaths=tests + pythonpath=.
├── scripts/
│   └── probe_api.py         # 接口响应探针：打印原始 status / JSON，不做断言
└── .env                     # 不提交
```

---

## 设计决策

这一节记录的是"为什么这样写"，每条都是权衡后的选择。

### 1. user_id 走依赖注入，换鉴权方式时业务接口一行不用改

第 10 周所有接口就通过 `Depends(get_current_user_id)` 拿用户身份，那时函数体是写死的 `return 1`。
第 11 周接 JWT，只改 `dependencies.py` 里这一个函数的实现，**七个业务接口的代码一个字都没动**。

反过来如果让前端传 `?user_id=5`，等于任何人都能读别人的笔记。这一行是整个服务的安全底座。

### 2. 标签关联用"整体替换"，不是"追加"

`PUT /notes/{note_id}/tags` 的语义是"我给的列表就是最终结果"。幂等、可预测、支持清空（`"tags": []`）。

若用 POST 追加，用户取消一个标签就没有对应接口，还得再设计一套删除语义。

### 3. `PATCH` 里的 `tags` 走"三分法"

| 请求体 | 语义 |
|---|---|
| 没有 `tags` 字段 | 标签**不动** |
| `"tags": []` | **清空** |
| `"tags": ["a", "b"]` | **整体替换** |

靠 `pop("tags", None)` 之后 `None` 与 `[]` 的区分来表达这三种情况。

注意数组在这里是**替换**语义而非 PATCH 常见的合并语义——数组"合并"如何定义去重与顺序没有共识，约定成替换更稳定。

### 4. 改标签时必须手动刷新 `updated_at`

`updated_at` 的 `onupdate=datetime.now` 只在 `notes` 行真的发出 `UPDATE` 时触发。
只改标签时，变的是 `note_tags` 中间表，`notes` 行一列都没动，`onupdate` 不会执行。

后果很具体：列表按 `updated_at DESC` 排序，用户给笔记加完标签、刷新列表，这篇还在原位置。
所以在标签分支里显式写 `note.updated_at = datetime.now()`。

### 5. 拒绝软删除

软删（加 `is_deleted` 字段）看似安全，实际代价是**每一次查询都要记得过滤**，而 `db.get()` 无法附加条件——
现有四个接口都靠 `db.get(Note, note_id)` 取对象，加了软删后会静默返回已删除的笔记，必须全部改写。

另外 `is_archived` 已经存在，再加一个删除标记会让笔记有三个状态，语义边界不清。恢复功能属于回收站产品需求，不在本题范围内。

### 6. `total` 与 `items` 必须共用同一份 `conditions`

分页的 `total` 和列表查询用 `where(*conditions)` 展开同一个列表。
若两处条件不一致，就会出现"total 说有 5 条，翻页只有 3 条"的问题，而且页数少时根本看不出来。

两条语句因 Session 的 autobegin 落在同一事务、MySQL 默认 REPEATABLE READ 读同一快照，所以数字不会互相打架。
这也是**不需要**显式写 `async with db.begin()` 的原因——只读查询没有事务语义收益，还多一次 `COMMIT` 往返。

### 7. 标签筛选用 `EXISTS` 子查询，不用 `JOIN`

```python
Note.tags.any(Tag.name == tag)
```

生成 `EXISTS (...)`。若改成 `join(Note.tags).where(...)`，一篇笔记有几个匹配标签结果集就有几行，`count(*)` 会被放大。

### 8. `GET /tags` 用 `LEFT JOIN` + `count(Note.id)`

三处细节都有实测依据：

- **必须 `LEFT JOIN`**：零引用的标签也要出现在列表里（`note_count: 0`），`INNER JOIN` 会让它整条消失。
- **必须 `count(Note.id)` 而不是 `count(*)`**：`count(*)` 数的是结果行数，LEFT JOIN 产生的 (标签, NULL) 行会被算成 1，孤儿标签会显示成 1。
- **归档过滤必须写在 `ON` 里**，写在 `WHERE` 里会把 LEFT JOIN 降级成 INNER JOIN，零引用的标签又会被筛掉。

```python
.outerjoin(Note, and_(
    Note.id == NoteTag.note_id,
    Note.is_archived.is_(False),
    Note.user_id == user_id,
))
```

### 9. 关键词搜索用 `LIKE '%kw%'`，不用全文索引

`contains(keyword, autoescape=True)`，`autoescape` 会把用户输入里的 `%` 和 `_` 转义。
不加的话，搜索「100%」会变成 `LIKE '%100%%'`，匹配全表。

`relationship` 相关：`Note.tags` / `Tag.notes` 一组多对多关系，`lazy="selectin"` 避免异步下的懒加载异常，
不加 `cascade delete-orphan`——多对多的 `secondary` 表，SQLAlchemy 删除父对象时本来就会主动清理关联行，
数据库侧的 `ON DELETE CASCADE` 是第二道保险。

### 10. 统一用 404，不区分"不存在"和"不是你的"

"存在但无权访问"返回 403、"不存在"返回 404，攻击者能靠状态码差异枚举出哪些 `id` 真实存在。
统一返回 404，外部无法区分。这是安全惯例，不是偷懒。

### 11. 鉴权时不查库确认用户存在

`get_current_user_id()` 只解析 token，不 `db.get(User, user_id)`。代价是已删除用户的 token 在过期前仍能过鉴权，
但它的请求会全部因为 `Note.user_id == user_id` 过滤不到数据而返回空列表，不会越权。

换来的是每个请求省一次 SELECT——鉴权是**每个请求都要走**的路径，省在这里收益最大。
若将来需要"封禁即生效"，再引入黑名单或 `token_version` 字段。

### 12. 登录失败不区分"用户不存在"和"密码错误"

两种情况返回完全相同的 401 `{"detail": "用户名或密码错误"}`。分开说就等于送了一个用户名枚举接口。

判断写成 `if not user or not verify_password(...)` 也利用了短路求值：用户不存在时**不会**再跑一次 bcrypt，
既省掉约 200ms 的哈希开销，也避免响应时间泄露"这个用户名到底存不存在"。

### 13. 成功响应不包 `{code, msg, data}` 信封

国内教程常见的做法是把所有响应包成 `200 + {"code": 0, "message": "success", "data": {...}}`。本项目的取舍是**不做**：

- **HTTP 状态码本身就是统一格式。** 业务异常一律返回 200，等于关掉 `curl -f`、网关重试、监控告警、
  云平台健康检查这些所有读状态码的东西，上面的「成功状态码」表格也会立刻变成谎话
- **`response_model` 会废掉。** 包信封要写 `ApiResponse[NoteDetail]` 这类泛型，`/docs` 里每个接口两层套娃，
  看不到真实字段结构
- 唯一的收益是"前端只判 `code`"，而前端本来就要处理非 2xx 的响应，省不掉

统一的是**错误侧**，不是成功侧。

### 14. 422 丢弃 `input` 和 `ctx`

只保留 `field` 和 `msg`。两个键各有理由：

- `input` 是用户提交的原文——密码校验失败时它就是密码明文。今天只进响应，一旦第 13 周前端接了
  Sentry 之类的错误上报，密码就进了第三方日志
- `ctx` 里装着原始异常对象（`ctx: {"error": ValueError(...)}`）。**`JSONResponse` 不经过 `jsonable_encoder`**，
  直接塞进 `content` 会让 422 处理器自己炸成 500——正好发生在它最该工作的场景上

顺带解决可读性：前端不用再处理 `loc` 可能是 `["body","tags",0]` 这种带下标的形态。

### 15. 框架英文文案按 `detail` 映射，不按状态码覆盖

`FRAMEWORK_MESSAGES` 的键是文案（`"Not Found"` → `"资源不存在"`），不是状态码。

若按状态码写 `{404: "资源不存在"}`，会把接口自己抛的 `HTTPException(404, detail="笔记不存在")`
一并抹成笼统的四个字，比英文更糟。按文案查表就能区分"框架抛的"和"业务抛的"——后者不在表里，原样返回。

`"Not authenticated"` 要单独列一条：它是 `OAuth2PasswordBearer` 在 `auto_error=True` 时抛的，
不是状态码 401 对应的标准 phrase（那个是 `"Unauthorized"`）。

### 16. 依赖函数一律抛 `HTTPException`，不返回 `None`

`get_owned_note` 找不到笔记、或笔记不属于当前用户时，直接 `raise HTTPException(404)`，**没有"返回 `None` 让调用方判断"这条路**。

若改成 `return None`，FastAPI 会拿 `None` 去填 `response_model=NoteDetail`，抛 `ResponseValidationError`，再被兜底 handler 接住变成 **500**——本该是 404 的错误降级成"服务器内部错误"，客户端还会重试。

这不是假想：变异实验里把所有权判断整段删掉后，`GET /notes/{不存在的 id}` 确实返回了 500。所以依赖函数的出口只有两种：**返回实体，或抛 `HTTPException`**。

### 17. 列表排序必须带 `id` 兜底

`GET /notes` 的排序是 `is_pinned DESC, updated_at DESC, id DESC`，最后一个 `id DESC` 不是可选的。

`DATETIME` 精度只到**秒**，同一秒内创建或更新的多条笔记，`updated_at` 完全相同。此时 SQL 只规定了"按 updated_at 降序"，没规定相同值之间谁先谁后——**数据库可以每次返回不同顺序**。配上 `LIMIT / OFFSET` 就是具体故障：第 1 页出现过的笔记又出现在第 2 页，另一些则一次都不出现。

加 `id DESC` 让排序变成**全序**，顺序不再由执行计划决定。

值得记一笔的是**这种缺陷测不出来**：MySQL 上"未定义顺序"往往恰好等于主键顺序，你写不出一条能稳定复现的红。所以它只能靠"加约束"消除，不能靠"加断言"验证——`test_notes_api.py` 里的分页断言只能证明"现在不重叠"，证明不了"当初为什么会重叠"。

### 18. 列表查询用 `load_only` 跳过 `content`

`GET /notes` 返回的是 `NoteListItem`（不含 `content`），但查询原本写的是 `select(Note)`——**SQL 把 `content` 一起查了出来**，只是 Pydantic 在序列化时丢掉了它。省下的是传输量，没省下数据库读取。

`content` 是 `MEDIUMTEXT`，MySQL 对超长文本做**行外存储**：主行只留 20 字节指针，真实内容放在溢出页。读它要多一次随机 IO，而列表页一次取 20 条。

改成：

```python
select(Note).options(load_only(
    Note.id, Note.title, Note.created_at,
    Note.updated_at, Note.is_pinned, Note.is_archived,
))
```

编译后的 SELECT 从 8 列降到 6 列，`content` 与 `user_id` 都不再读取（后者 `NoteListItem` 也不需要）。

两个容易踩的点：

**① `load_only` 不影响 relationship。** `Note.tags` 仍按 `lazy="selectin"` 自动加载，不用写进 `load_only` 的列表里。

**② 被排除的列会变成"延迟加载"。** 异步环境下访问它抛 `MissingGreenlet`。所以序列化必须只碰 `NoteListItem` 声明过的字段——这是一条**隐式约束**，以后改 schema 想给列表加字段时，要同步改 `load_only`，不能直接访问对象属性。

而 `where(Note.content.contains(keyword))` 不受影响：SQL 层的列引用不依赖对象有没有加载，所以按正文搜索照常命中。

---

## 已知局限

| 局限 | 影响 | 后续方案 |
|---|---|---|
| `LIKE '%kw%'` 前缀通配，索引失效 | 数据量大后搜索全表扫描 | 引入全文索引 / 搜索引擎 |
| `OFFSET` 深分页越翻越慢 | 第 1000 页需扫描前 2 万行 | 换游标分页（`WHERE id < 上一页最后一条 id`） |
| 孤儿标签不回收 | 清空标签后 `tags` 表留下零引用记录 | 由 `GET /tags` 暴露 + 定期清理任务 |
| 测试每次跑都留下新数据 | `tests/test_notes_api.py` 每跑一次，多一个 `zz_api_reg_<时间戳>` 用户和一个 `zz_new_<时间戳>` 孤儿标签；笔记本身能删干净 | 注册成功路径**必须**用全新用户名，固定名永远走 409、测不到；标签同理。手动执行下方 SQL 清理 |
| 集成测试依赖外部服务 | 36 条集成用例要求真实 uvicorn + MySQL 已就绪；忘了起服务时 `anon_client` 直接 `pytest.exit(1)`，单元测试也跟着跑不了 | 接 CI 时用 `docker compose up -d` 起服务再跑；只跑单元测试时显式指定 `tests/test_security.py` |
| 测试账号与密码硬编码在 `tests/conftest.py` 里 | 换环境或改密码就得改代码；密码明文进仓库 | 学习项目可接受；正经项目应走环境变量或 fixture |
| 覆盖率 100% 含 4 处 `pragma` 排除 | "测不到的分支"实际有 4 条，只有读代码或读「测试与覆盖率」才知道 | 并发注册那条可用 `asyncio.gather` 试着撞一次，但赌不中时测试照样通过，收益低 |
| token 签发后无法主动失效 | 退出登录或改密码后，旧 token 在 60 分钟内仍有效 | 加黑名单（存 Redis）或短期 access + refresh token 双 token |
| 500 的响应体是固定文案 | 客户端看到的信息量为零，定位问题只能翻服务端日志 | 需要时在响应里带 `trace_id`，与日志关联 |
| `/health` 不返回版本信息 | 服务跑的是旧代码时探活照样返回 200，测试脚本分辨不出来 | `/health` 带上 commit hash 或启动时间 |
| `DATETIME` 只精确到秒 | `POST /notes` 返回带微秒、`GET /notes` 不带，看起来不一致 | 需要毫秒时改用 `DATETIME(6)`，并加一条迁移 |

### 清理测试残留

跑完 pytest 后如果在意 `users` / `tags` 表的干净程度，在 `knowledge_management` 库里执行：

```sql
-- 注册成功用例必须先占用一个全新用户名，故每跑一次产生一个
DELETE FROM users WHERE username LIKE 'zz\_api\_reg\_%';

-- 仓库没有 DELETE /tags，删笔记也不级联删 tag，这些标签会一直零引用
DELETE FROM tags WHERE name LIKE 'zz\_new\_%' OR name LIKE 'zz\_dup\_%';
```

两条都只删**测试生成**且**零引用**的行：前者名下没有笔记，后者没被任何笔记引用。
`\_` 是 MySQL `LIKE` 的转义，不写的话 `_` 会匹配任意单字符。
保留 `zz_test` / `zz_ta` / `zz_tb` / `zz_patched` / `FastAPI` 这几类标签不要删——脚本按名字
`get_or_create` 复用它们，删了下次会重建，只是白白让 id 跳一段。

---

## 路线图

- [x] 第 10 周：数据模型、迁移、六个 CRUD 接口 + 标签计数
- [x] 第 11 周：用户注册 / 登录、bcrypt 密码哈希、JWT 鉴权，替换 `get_current_user_id`；所有权校验抽成依赖；全局异常处理与统一错误响应
- [x] 第 12 周：Dockerfile + docker-compose（MySQL + 应用），已部署到腾讯云轻量（2核4G / Ubuntu 24.04），公网可访问
- [x] 第 13 周：Streamlit 前端（登录注册、列表与详情、增删改查与标签），`load_only` 列表查询优化
- [ ] 第 14 周：pytest 单元测试 + 集成测试迁移、README 补全、架构图、阶段 1 验收

---

## 开发备注

- **不要用 `TestClient` 测异步 ORM 接口**：每个请求新建事件循环，连接池错乱、请求交替 500。
  起真实 `uvicorn` 再用 `httpx` 或 `curl` 打。
- 启动后想确认路由是否注册成功，打印 `app.openapi()['paths']`，比翻代码快。
  FastAPI 0.163 下 `app.routes` 里看到的是 `_IncludedRouter`，不可靠。
- 一次性脚本结尾要 `await engine.dispose()`，否则 Windows 上会刷
  `RuntimeError: Event loop is closed`（aiomysql 连接对象 GC 时触发）。uvicorn 下不会出现。
- 异步 ORM 必须设 `expire_on_commit=False`，否则 commit 后再读属性会抛 `MissingGreenlet`。
- **pytest 的退出码约定**：`0` = 全部通过；`1` = 有用例失败；`5` = 一条也没收集到（比如 `-k` 写错）。
  服务没起时 `conftest.py` 的 `anon_client` 直接 `pytest.exit(..., returncode=1)`，同样是 `1`。
  可以直接接在 `&&` 链后面或丢进 CI。
  探活在 fixture 里分两段判断：`try/except httpx.TransportError` 管传输层（连不上、超时），
  紧跟 `if r.status_code != 200` 管应用层（连上了但服务状态不对）。只看前者会漏掉"路由丢了但端口还通"的情况。
- 验退出码时**别接管道**：`python x.py | tail` 之后 `$?` 取的是 `tail` 的状态，永远是 0。
  要么先 `> log 2>&1` 再 `echo $?`，要么 `set -o pipefail`。
- **PyJWT 2.x 校验 `sub` 必须是字符串**：`jwt.encode({"sub": 1})` 能编码成功，但 `decode` 时会抛
  `InvalidSubjectError`。签发时写 `str(user_id)`，解析时再 `int(payload["sub"])`。
- `jwt.decode(..., algorithms=[...])` 的列表**不能省**：省掉等于接受 token 自称的任何算法。
- 所有 decode 失败（过期、签名错、格式错、`sub` 非字符串）都继承 `jwt.InvalidTokenError`，
  一个 `except` 就能全接住；但要额外带上 `KeyError`（无 `sub`）和 `ValueError`（`sub` 不是数字）。
- 密码上限是 **72 字节**（不是 72 字符）：bcrypt 5.x 对超长输入直接抛 `ValueError`，不是静默截断。
  一个汉字占 3 字节，所以 24 个汉字就已经到顶了——校验必须按 `len(v.encode("utf-8"))` 算。
- `Exception` 的处理器挂在最外层 `ServerErrorMiddleware` 上，响应发出后**异常会重新抛一遍**
  （`starlette/middleware/errors.py` 里的 `raise exc`）。所以加了 handler 之后控制台照样打完整 traceback，
  这不是没生效，而是设计如此：日志归日志，响应归响应。
  但 `FastAPI(debug=True)` 会让这个处理器**彻底失效**，改用 HTML 调试页并把源码片段暴露给浏览器——别为了看堆栈开它。
- **`JSONResponse` 不经过 `jsonable_encoder`**。`request_model`/`response_model` 那条路会自动转 `datetime`、
  异常对象等，`JSONResponse(content=...)` 不会，塞进去就是 `TypeError: Object of type X is not JSON serializable`。
  所以 422 处理器要主动丢弃 `ctx`（内含 `ValueError` 实例），而不是靠 encoder 兜底。
- 异常处理器里**不要碰 `db`**：异常可能正发生在事务中间，session 状态未知，再查一次只会套出第二个异常，
  客户端收到的是 `Exception in ASGI application`，连 500 的 JSON 都没了。
- **coverage 必须加 `--concurrency=greenlet`**：SQLAlchemy 异步的 `await` 走 greenlet 切栈，
  默认的线程栈追踪会在切过去之后断掉，表现为「每个 `await db.xxx()` 之后的代码行都未覆盖」。
  同一套测试：81% vs 90%。这条不是配置洁癖，是数字真假的区别。
- coverage 数据只在进程**正常退出**时落盘：`Ctrl+C` 可以，`taskkill`、关窗口、`CTRL_BREAK_EVENT` 都不行，
  数据文件会是空的或旧的，你会对着上上次的报告下结论。
- 想给"单次请求"换个 header（例如测坏 token），直接传 `headers=` 就行：`httpx` 会把它**合并**到 client 的
  header 上并按 key 覆盖，不用改完再改回来。改回去的写法一旦漏改一行，后面的断言全部 401，
  而你会以为是代码坏了——这类"污染式前置"正是假绿的常见来源。
- 覆盖率跑之前先确认 8000 端口没有旧进程：`netstat -ano | findstr :8000`。端口被占时新服务起不来，
  或者更糟——起来了但你打的是旧进程，报告里全显示未覆盖。
