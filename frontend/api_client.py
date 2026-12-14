"""后端 API 的薄封装 —— 只负责发请求、翻译错误，不 import streamlit。

为什么要分成单独一层：
  1. 这一层可以脱离界面单独跑（改个 base_url，用 requests 手打就能验证），
     出问题时能立刻判断是「网络/接口错」还是「界面渲染错」。
  2. Streamlit 每次交互都会从头重跑整个脚本，界面代码执行很多遍。
     把 HTTP 请求混在界面里，一个异常会指向 st.xxx 那行，看不出真实原因。
  3. 换 UI 框架（比如以后想上 React）时，这层一行不用改。

错误处理只有一个出口：ApiError。界面层不需要认识 requests 的任何异常类型。
"""

from __future__ import annotations

import os
from typing import Any

import requests


def base_url() -> str:
    """后端地址。默认本地，部署进 compose 后由环境变量改成 http://api:8000。"""
    return os.getenv("KM_API_BASE", "http://127.0.0.1:8000").rstrip("/")


class ApiError(Exception):
    """把任何失败收敛成「状态码 + 一句话」，界面层只负责展示 detail。

    status_code 为 0 表示请求根本没发出去（网络层失败），
    用它和「服务端返回了 4xx/5xx」区分开 —— 这两种情况的处理方式完全不同。
    """

    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def _detail_of(resp: requests.Response) -> str:
    """从 FastAPI 的错误响应里抠出能给用户看的那句话。

    项目的统一错误格式（见 app/exceptions.py）有两种：
      常规错误  {"detail": "笔记不存在"}
      校验失败  {"detail": "请求参数校验失败", "errors": [{"field": "title", "msg": "..."}]}
    第二种的 detail 只是总述，真正的信息在 errors 里，要拼起来才有用。
    """
    try:
        body = resp.json()
    except ValueError:
        # 不是 JSON（比如 502 的 HTML 错误页），截一段原文，好歹能看出是什么
        return resp.text[:200] or f"HTTP {resp.status_code}"

    if not isinstance(body, dict):
        return str(body)

    detail = body.get("detail")
    if not isinstance(detail, str):
        return str(detail)

    errors = body.get("errors")
    if isinstance(errors, list) and errors:
        parts = (f"{e.get('field')} {e.get('msg')}" for e in errors if isinstance(e, dict))
        return f"{detail}：{'；'.join(parts)}"
    return detail


class ApiClient:
    """一个登录态对应一个实例。token 为 None 时只能调注册和登录。"""

    def __init__(self, token: str | None = None) -> None:
        self.token = token
        self._session = requests.Session()

        # ★ 这一行是本文件最重要的地方，不要删。
        # requests 默认 trust_env=True，会自动读取 HTTP_PROXY / HTTPS_PROXY 环境变量。
        # 本机开着代理软件时，连 http://127.0.0.1:8000 这种本地地址也会被代理接管 ——
        # 之前 uvicorn 明明没启动，curl 却返回 502，就是代理现编的响应。
        # 关掉它，保证对后端的请求直达，不受本机代理干扰。
        self._session.trust_env = False

    # ---------- 内部：所有请求的唯一出口 ----------
    def _request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        data: Any = None,
        params: dict[str, Any] | None = None,
        auth: bool = True,
    ) -> Any:
        headers: dict[str, str] = {}
        if auth and self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        try:
            resp = self._session.request(
                method,
                f"{base_url()}{path}",
                json=json,
                data=data,          # 登录接口要的是表单，不是 JSON，见 login()
                params=params,
                headers=headers,
                timeout=10,         # 不设超时，后端卡住时界面会永远转圈
            )
        except requests.RequestException as exc:
            # 连不上 / 超时 / DNS 失败都落在这里，没有 HTTP 状态码，用 0 表示
            raise ApiError(0, f"无法连接后端 {base_url()}：{exc}") from exc

        if resp.status_code >= 400:
            raise ApiError(resp.status_code, _detail_of(resp))
        if resp.status_code == 204:
            return None             # DELETE 成功没有响应体，直接 json() 会抛异常
        return resp.json()

    # ---------- 鉴权 ----------
    def register(self, username: str, password: str) -> dict:
        # 200 线以下真的会返回 201，这里不判断，异常已在 _request 里统一处理
        return self._request("POST", "/auth/register", json={"username": username, "password": password}, auth=False)

    def login(self, username: str, password: str) -> str:
        """返回 access_token。

        注意这里用 data= 而不是 json=：/auth/login 接收的是 OAuth2PasswordRequestForm，
        即 application/x-www-form-urlencoded 表单，不是 JSON body。
        发 JSON 过去会得到 422。Swagger 上那堆 grant_type / client_id / scope
        也都是这个表单的字段，接口本身只用 username 和 password。
        """
        body = self._request(
            "POST",
            "/auth/login",
            data={"username": username, "password": password},
            auth=False,
        )
        return body["access_token"]

    # ---------- 笔记 ----------
    def list_notes(
        self,
        *,
        keyword: str | None = None,
        tag: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> dict:
        """返回 {"total": int, "items": [...]}。

        items 里没有 content 字段（列表只返回摘要），所以点开详情要再请求一次。
        空字符串不能传过去，否则后端会当成「搜索空字符串」，虽然结果一样，
        但会把 keyword 条件也加上，白白多一次 LIKE 扫描。
        """
        params: dict[str, Any] = {"page": page, "size": size}
        if keyword:
            params["keyword"] = keyword
        if tag:
            params["tag"] = tag
        return self._request("GET", "/notes", params=params)

    def get_note(self, note_id: int) -> dict:
        return self._request("GET", f"/notes/{note_id}")

    def create_note(self, title: str, content: str, tags: list[str]) -> dict:
        return self._request(
            "POST",
            "/notes",
            json={"title": title, "content": content, "tags": tags},
        )

    def update_note(self, note_id: int, **fields: Any) -> dict:
        """PATCH 是局部更新：只传要改的字段，没传的后端不动。

        后端用 exclude_unset=True 处理，所以「传 is_pinned=False」和
        「不传 is_pinned」是两回事 —— 前者会真的把它取消置顶。
        """
        return self._request("PATCH", f"/notes/{note_id}", json=fields)

    def delete_note(self, note_id: int) -> None:
        self._request("DELETE", f"/notes/{note_id}")

    # ---------- 标签 ----------
    def list_tags(self) -> list[dict]:
        """返回 [{"name": str, "note_count": int}, ...]，按名称排序，只含当前用户的标签。"""
        return self._request("GET", "/tags")
