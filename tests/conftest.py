"""集成测试共用夹具：探活、登录、建笔记与清理。

前置条件：本地后端已启动（项目根执行 uvicorn main:app），且本机 MySQL 可用。
全部用同步 httpx.Client：被测的是服务端行为，客户端同步/异步不影响结果；
用异步反而要处理 pytest-asyncio 的 event loop 作用域问题。

为什么 fixture 放这里：test_notes_api.py 和 test_authz.py 都要"先登好一个用户"，
写两份就会有两套账号和两套探活逻辑。
"""

import os

import httpx
import pytest

from collections.abc import Iterator

BASE_URL = os.environ.get("KM_API_BASE", "http://127.0.0.1:8000")

USER_A = ("zz_api_user", "TestPass123")
USER_B = ("zz_api_other", "TestPass123")


@pytest.fixture(scope="session")
def anon_client() -> Iterator[httpx.Client]:
    """未带 token 的客户端。服务没起就在这里停掉，避免后面几十条全红被误认成代码问题。"""
    with httpx.Client(base_url=BASE_URL, trust_env=False) as client:
        try:
            r = client.get("/health")
        except httpx.TransportError as e:
            pytest.exit(f"服务没起来（{type(e).__name__}）：先在项目根执行 uvicorn main:app", returncode=1)
        if r.status_code != 200:
            pytest.exit(f"/health 返回 {r.status_code}，服务没正常起来：{r.text[:80]}", returncode=1)
        yield client


@pytest.fixture(scope="session")
def user_a_credentials() -> tuple[str, str]:
    return USER_A


def _logged_in(username: str, password: str) -> httpx.Client:
    client = httpx.Client(base_url=BASE_URL, trust_env=False)
    # 幂等注册：已存在返回 409，不看返回值
    client.post("/auth/register", json={"username": username, "password": password})
    r = client.post("/auth/login", data={"username": username, "password": password})
    assert r.status_code == 200, f"{username} 登录失败：{r.status_code} {r.text[:100]}"
    client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    return client


@pytest.fixture(scope="session")
def user_client(anon_client):
    """已登录的主用户 A（zz_api_user），只登一次，整个会话共用。"""
    client = _logged_in(*USER_A)
    yield client
    client.close()


@pytest.fixture(scope="session")
def other_client(anon_client):
    """已登录的第二个用户 B（zz_api_other），越权测试用。"""
    client = _logged_in(*USER_B)
    yield client
    client.close()


@pytest.fixture
def make_note(user_client):
    """建一条 A 的笔记，测试结束后不管成败都删掉。

    工厂函数只负责创建、不替测试做业务断言；测试可自定义标题/正文/标签。
    """
    created: list[int] = []

    def _make(title: str = "zz测试笔记", content: str = "随便写点东西", tags: list[str] | None = None) -> dict:
        payload: dict[str, str | list[str]] = {"title": title, "content": content}
        if tags is not None:
            payload["tags"] = tags
        r = user_client.post("/notes", json=payload)
        assert r.status_code == 201, f"建笔记失败：{r.status_code} {r.text[:120]}"
        note = r.json()
        created.append(note["id"])
        return note

    yield _make

    for nid in created:
        try:
            r = user_client.delete(f"/notes/{nid}")
            if r.status_code not in (204, 404):
                print(f"[清理] 笔记 {nid} 未删掉：{r.status_code} {r.text[:60]}")
        except Exception as e:
            print(f"[清理] 笔记 {nid} 请求失败：{type(e).__name__}: {e}")
