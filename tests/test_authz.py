"""越权（IDOR）测试：B 拿着完全合法的凭证，去操作 A 的资源，应该什么都拿不到。

A = 资源所有者（user_client，zz_api_user）
B = 入侵者（other_client，zz_api_other）

迁移自 scripts/test_authz.py（原 check() 脚本）。
"""

import pytest

A_TITLE = "zz_A的靶子"
A_TAG = "zz_ta"
B_TITLE = "zz_B自己的"
B_TAG = "zz_tb"


@pytest.fixture
def notes(user_client, other_client):
    """A 的靶子 + B 自己的笔记；测试结束各用各的客户端删掉（用错 client 会删出 404）。

    B 也要建一条自己的，否则"看不到 A 的"和"B 本来就是空的"分不清。
    """
    r = user_client.post("/notes", json={"title": A_TITLE, "content": "A 的内容", "tags": [A_TAG]})
    assert r.status_code == 201, f"A 建靶子失败：{r.status_code} {r.text[:200]}"
    note_a = r.json()["id"]

    r = other_client.post("/notes", json={"title": B_TITLE, "content": "B 的内容", "tags": [B_TAG]})
    assert r.status_code == 201, f"B 建笔记失败：{r.status_code} {r.text[:200]}"
    note_b = r.json()["id"]

    yield note_a, note_b

    for client, nid in ((user_client, note_a), (other_client, note_b)):
        try:
            r = client.delete(f"/notes/{nid}")
            if r.status_code not in (204, 404):
                print(f"[清理] 笔记 {nid} 未删掉：{r.status_code} {r.text[:60]}")
        except Exception as e:
            print(f"[清理] 笔记 {nid} 请求失败：{type(e).__name__}: {e}")


def test_b_cannot_read_a_note(other_client, notes):
    note_a, _ = notes
    r_b = other_client.get(f"/notes/{note_a}")
    r_none = other_client.get("/notes/999999")
    assert r_b.status_code == 404
    # 两个 404 必须不可区分，否则攻击者能靠响应差异枚举出哪些 id 真实存在
    assert r_b.status_code == r_none.status_code
    assert r_b.json() == r_none.json()


def test_b_cannot_patch_a_note(user_client, other_client, notes):
    note_a, _ = notes
    r = other_client.patch(f"/notes/{note_a}", json={"title": "被B改了"})
    assert r.status_code == 404
    # 404 只说明接口返回了 404，不说明数据没被污染，必须用 A 自己再读一遍
    after = user_client.get(f"/notes/{note_a}").json()
    assert after["title"] == A_TITLE


def test_b_cannot_replace_a_tags(user_client, other_client, notes):
    note_a, _ = notes
    r = other_client.put(f"/notes/{note_a}/tags", json={"tags": ["hack"]})
    assert r.status_code == 404
    after = user_client.get(f"/notes/{note_a}").json()
    assert after["tags"] == [A_TAG]


def test_b_cannot_delete_a_note(user_client, other_client, notes):
    note_a, _ = notes
    r = other_client.delete(f"/notes/{note_a}")
    assert r.status_code == 404
    r = user_client.get(f"/notes/{note_a}")
    assert r.status_code == 200


def test_b_list_excludes_a_note(other_client, notes):
    note_a, note_b = notes
    r = other_client.get("/notes", params={"size": 100})
    ids = [i["id"] for i in r.json()["items"]]
    assert note_a not in ids
    assert note_b in ids


def test_b_search_cannot_find_a_note(other_client, notes):
    r = other_client.get("/notes", params={"keyword": A_TITLE, "size": 100})
    assert r.json()["total"] == 0


def test_b_tags_exclude_a_tag(other_client, notes):
    r = other_client.get("/tags")
    tags = {t["name"]: t["note_count"] for t in r.json()}
    assert A_TAG not in tags
    assert tags.get(B_TAG) == 1


def test_b_delete_after_a_deleted_still_404(user_client, other_client, notes):
    # 前置必须是 A 真删成功了，否则 B 的 DELETE 照样返回 404，这条会假绿
    note_a, _ = notes
    r = user_client.delete(f"/notes/{note_a}")
    assert r.status_code == 204
    r = other_client.delete(f"/notes/{note_a}")
    assert r.status_code == 404
