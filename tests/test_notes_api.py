"""单身份接口行为测试：一个用户调 /auth、/notes 各接口，看状态码与响应体。

迁移自 scripts/test_api.py（原 check() 脚本）。每条用例独立建数据、结束即删，
不再像脚本那样依赖上一条用例留下的 note_id。
"""

import time

import pytest


# ---------- 鉴权 ----------

def test_requests_without_token_rejected(anon_client):
    r = anon_client.get("/notes")
    assert r.status_code == 401


def test_login_returns_token(anon_client, user_a_credentials):
    username, password = user_a_credentials
    r = anon_client.post("/auth/login", data={"username": username, "password": password})
    assert r.status_code == 200
    assert "access_token" in r.json()


def test_login_wrong_password_401(anon_client, user_a_credentials):
    username, _ = user_a_credentials
    r = anon_client.post("/auth/login", data={"username": username, "password": "wrong_password_123"})
    assert r.status_code == 401


def test_bad_token_401_with_www_authenticate(anon_client):
    # 形状像 Bearer 但解不开：覆盖 dependencies.py 的 user_id is None 和 security.py 的 except
    r = anon_client.get("/notes", headers={"Authorization": "Bearer not-a-real-jwt"})
    assert r.status_code == 401
    assert r.headers.get("WWW-Authenticate") == "Bearer"


def test_register_new_user_then_duplicate_409(anon_client):
    # 固定用户名永远走 409，所以每次用时间戳造一个新的
    new_user = f"zz_api_reg_{int(time.time())}"
    r = anon_client.post("/auth/register", json={"username": new_user, "password": "TestPass123"})
    assert r.status_code == 201
    r = anon_client.post("/auth/register", json={"username": new_user, "password": "TestPass123"})
    assert r.status_code == 409


def test_password_over_72_bytes_422(anon_client):
    # 25 个中文字 = 75 字节 > 72。Field 的 max_length 数的是字符，拦不住，靠 AfterValidator
    r = anon_client.post("/auth/register", json={"username": "zz_api_longpwd", "password": "密" * 25})
    assert r.status_code == 422
    errs = r.json().get("errors", [])
    assert errs and errs[0].get("field") == "password"


# ---------- 创建 ----------

def test_create_note_returns_created_fields(make_note):
    note = make_note(title="zz测试笔记", content="随便写点东西", tags=["zz_test"])
    assert note["title"] == "zz测试笔记"
    assert note["tags"] == ["zz_test"]


def test_create_note_empty_title_422(user_client):
    r = user_client.post("/notes", json={"title": "", "content": "×"})
    assert r.status_code == 422


def test_invalid_json_422_field_body(user_client):
    # 非法 JSON：解析阶段就失败，loc 里没有字段名，field 只能是 body
    r = user_client.post("/notes", content=b'{"title":', headers={"Content-Type": "application/json"})
    assert r.status_code == 422
    errs = r.json().get("errors", [])
    assert errs and errs[0].get("field") == "body"


# ---------- 列表 / 搜索 / 分页 ----------

def test_list_notes(user_client, make_note):
    note = make_note()
    r = user_client.get("/notes")
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body["total"], int)
    assert any(item["id"] == note["id"] for item in body["items"])


def test_search_keyword(user_client, make_note):
    make_note(title="zz测试笔记", content="随便写点东西")
    body = user_client.get("/notes", params={"keyword": "zz测试"}).json()
    assert body["total"] >= 1
    assert all("zz测试" in (i["title"] + i.get("content", "")) for i in body["items"])


def test_search_percent_is_literal(user_client, make_note):
    make_note()
    body = user_client.get("/notes", params={"keyword": "%"}).json()
    assert body["total"] == 0


def test_filter_by_tag(user_client, make_note):
    make_note(tags=["zz_test"])
    body = user_client.get("/notes", params={"tag": "zz_test"}).json()
    assert body["total"] >= 1


@pytest.mark.parametrize("params, field", [
    ({"page": 0}, "page"),
    ({"size": 0}, "size"),
    ({"size": 101}, "size"),
])
def test_query_bounds_422(user_client, params, field):
    # Query 参数越界：同一套 422 校验，但 loc 里是 query 而不是 body。
    # 三条只有参数值不同，写 parametrize；分开写会让人以为它们各测一件事
    r = user_client.get("/notes", params=params)
    assert r.status_code == 422
    errs = r.json().get("errors", [])
    assert errs and errs[0].get("field") == field


def test_pagination_pages_do_not_overlap(user_client, make_note):
    # 不假设库里有几条，用 total 反推期望值。
    # 不足 3 条就补够：否则第 2 页天然是空的，"两页不重叠"会恒真
    total = user_client.get("/notes", params={"size": 1}).json()["total"]
    for i in range(max(0, 3 - total)):
        make_note(title=f"zz_page_{i}", content="x")
    total = user_client.get("/notes", params={"size": 1}).json()["total"]

    p1 = user_client.get("/notes", params={"page": 1, "size": 2}).json()
    p2 = user_client.get("/notes", params={"page": 2, "size": 2}).json()
    ids1 = [i["id"] for i in p1["items"]]
    ids2 = [i["id"] for i in p2["items"]]

    assert len(ids1) == min(2, total)
    assert not (set(ids1) & set(ids2))
    assert len(set(ids1) | set(ids2)) == min(4, total)


# ---------- 详情 / 更新 / 标签 / 删除 ----------

def test_get_note_detail(user_client, make_note):
    note = make_note()
    r = user_client.get(f"/notes/{note['id']}")
    assert r.status_code == 200
    assert "content" in r.json()


def test_get_nonexistent_note_404(user_client):
    r = user_client.get("/notes/999999")
    assert r.status_code == 404


def test_patch_title_updates_title_and_updated_at(user_client, make_note):
    note = make_note()
    old = user_client.get(f"/notes/{note['id']}").json()
    time.sleep(1.1)  # updated_at 在库里只到秒，不隔一秒看不出变化
    r = user_client.patch(f"/notes/{note['id']}", json={"title": "zz改过的标题"})
    assert r.status_code == 200
    body = r.json()
    assert body["title"] != old["title"]
    assert body["updated_at"] != old["updated_at"]


def test_patch_content_null_is_ignored(user_client, make_note):
    note = make_note(content="随便写点东西")
    r = user_client.patch(f"/notes/{note['id']}", json={"content": None})
    assert r.status_code == 200
    assert r.json()["content"] == "随便写点东西"


def test_patch_nonexistent_note_404(user_client):
    r = user_client.patch("/notes/999999", json={"title": "×"})
    assert r.status_code == 404


def test_put_tags_replaces(user_client, make_note):
    note = make_note(tags=["zz_test"])
    r = user_client.put(f"/notes/{note['id']}/tags", json={"tags": ["FastAPI"]})
    assert r.status_code == 200
    assert r.json()["tags"] == ["FastAPI"]


def test_put_tags_missing_field_422(user_client, make_note):
    note = make_note()
    r = user_client.put(f"/notes/{note['id']}/tags", json={})
    assert r.status_code == 422


def test_patch_tags_set_and_clear(user_client, make_note):
    # PUT /tags 测过了，但 PATCH 里的 tags 是另一段代码
    note = make_note()
    r = user_client.patch(f"/notes/{note['id']}", json={"tags": ["zz_patched"]})
    assert r.status_code == 200
    assert r.json().get("tags") == ["zz_patched"]
    r = user_client.patch(f"/notes/{note['id']}", json={"tags": []})
    assert r.status_code == 200
    assert r.json().get("tags") == []


def test_new_tag_name_is_created(make_note):
    fresh = f"zz_new_{int(time.time())}"
    note = make_note(title="zz_新标签", content="x", tags=[fresh])
    assert note.get("tags") == [fresh]


def test_tags_dedupe_case_insensitive(make_note):
    # 同名不同大小写：清洗阶段就该合并成一个，不会去数据库里查
    fresh = f"zz_new_{int(time.time())}"
    note = make_note(title="zz_去重", content="x", tags=[fresh, fresh.upper()])
    assert len(note.get("tags") or []) == 1


def test_delete_note_204_then_404(user_client, make_note):
    note = make_note()
    r = user_client.delete(f"/notes/{note['id']}")
    assert r.status_code == 204
    assert r.text == ""
    r = user_client.delete(f"/notes/{note['id']}")
    assert r.status_code == 404
