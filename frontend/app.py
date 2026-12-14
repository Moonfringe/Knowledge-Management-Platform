"""第 13 周 · Streamlit 前端 —— 给 FastAPI 后端套一层网页界面。

启动前先确认后端在跑：
    本地      uvicorn main:app --reload        （或 docker compose up -d）
然后：
    streamlit run frontend/app.py

浏览器打开 http://localhost:8501。
后端地址默认 http://127.0.0.1:8000，可用环境变量 KM_API_BASE 覆盖
（部署进 compose 后改成 http://api:8000）。


★ 读这份代码之前，先理解 Streamlit 的执行模型
────────────────────────────────────────────────────────────
FastAPI 的模型是「服务启动一次，每个请求调一次函数」。
Streamlit 完全不是这样：

    用户每动一次控件（点按钮、敲一个字、切标签），
    整个脚本就从第一行重新执行到最后一行。

这不是「刷新页面」，是「在你的进程里重跑一遍代码」。由此推出三条规矩：

  1. 普通局部变量不跨次存活。每次重跑都是全新的执行，上次算出来的值全没了。
  2. 唯一能跨重跑存活的容器是 st.session_state（一个存在会话里的 dict）。
  3. 脚本会被执行很多遍，所以「创建笔记」「删除笔记」这类有副作用的调用，
     必须挂在按钮的返回值上，绝不能裸写在顶层 —— 否则每重跑一次就发一次请求。

下面每个 st.form 的存在，都是为了压住第 3 条：
表单内部的控件改动不会触发重跑，只有点提交按钮才触发一次。
（搜索框是唯一刻意不放 form 的，理由见 render_sidebar。）
"""

from __future__ import annotations

import streamlit as st

from api_client import ApiClient, ApiError, base_url

PAGE_SIZE = 10


# ══════════════════════════════════════════════════════════
# 小工具
# ══════════════════════════════════════════════════════════

def flash(message: str, kind: str = "success") -> None:
    """把提示消息暂存起来，等下一次重跑时再显示。

    为什么要绕这一下：写操作成功后我们想调到最新数据，就得 st.rerun()；
    但 st.rerun() 会立刻中断当前执行，紧跟着的 st.success() 根本不会画出来。
    所以先把消息塞进 session_state，重跑后由 show_flash() 取出来展示一次。
    """
    st.session_state["_flash"] = (kind, message)


def show_flash() -> None:
    item = st.session_state.pop("_flash", None)   # pop：只显示一次，重跑两遍不会重复
    if item:
        kind, message = item
        getattr(st, kind)(message)


def parse_tags(raw: str) -> list[str]:
    """把「a, b，c」解析成 ["a", "b", "c"]。

    中文输入法下很容易打出全角逗号「，」或顿号「、」，直接 split(",") 会
    把整串当成一个标签。这里先统一成半角再切。
    """
    for sep in ("，", "、", ";", "；"):
        raw = raw.replace(sep, ",")
    return [t.strip() for t in raw.split(",") if t.strip()]


def get_client() -> ApiClient:
    """每次重跑都要新建一个 —— 因为上一次的对象早就随脚本执行结束消失了。

    这也正是 token 必须存 session_state 而不能存成实例属性的原因：
    实例每次都是新的，只有 session_state 里的东西能活下来。
    """
    return ApiClient(token=st.session_state.get("token"))


def init_state() -> None:
    """给 session_state 的键设初始值。

    用 setdefault 而不是直接赋值：直接赋值会在每次重跑时把已有状态冲掉，
    这正是新手最容易犯的错 —— 表现为「点了按钮，状态马上又变回去了」。
    """
    st.session_state.setdefault("token", None)
    st.session_state.setdefault("username", "")
    st.session_state.setdefault("selected_id", None)      # 右侧当前展示哪条笔记
    st.session_state.setdefault("page", 1)
    st.session_state.setdefault("keyword", "")
    st.session_state.setdefault("tag", None)


# ══════════════════════════════════════════════════════════
# 页面：未登录
# ══════════════════════════════════════════════════════════

def render_login() -> None:
    st.title("📚 知识管理")
    st.caption(f"后端：{base_url()}")

    tab_login, tab_register = st.tabs(["登录", "注册"])

    with tab_login:
        # with tab_login, st.form("login"): 是合法的（上下文管理器可以并列），
        # 但拆成两层写更容易看清「这个 form 属于哪个 tab」
        with st.form("login_form"):
            username = st.text_input("用户名")
            password = st.text_input("密码", type="password")
            submitted = st.form_submit_button("登录", type="primary", use_container_width=True)
        # 注意 submitted 的作用域：变量定义在 with 块里，但 Python 的函数级作用域
        # 让它在外面也能读。关键是它只在「本次重跑由这个按钮触发」时为 True。
        if submitted:
            do_login(username, password)

    with tab_register:
        with st.form("register_form"):
            new_user = st.text_input("用户名", help="1–50 个字符")
            new_pwd = st.text_input("密码", type="password", help="至少 8 个字符")
            confirmed = st.text_input("确认密码", type="password")
            registered = st.form_submit_button("注册", use_container_width=True)
        if registered:
            do_register(new_user, new_pwd, confirmed)


def do_login(username: str, password: str) -> None:
    if not username or not password:
        st.error("用户名和密码都不能为空")
        return
    client = ApiClient()                       # 登录还没有 token，auth=False 的那两个接口
    try:
        token = client.login(username, password)
    except ApiError as exc:
        st.error(exc.detail)
        return

    st.session_state["token"] = token
    st.session_state["username"] = username
    flash(f"欢迎回来，{username}")
    st.rerun()                                 # 重跑后 token 已在 session_state，会走 render_app


def do_register(username: str, password: str, confirmed: str) -> None:
    if not username or not password:
        st.error("用户名和密码都不能为空")
        return
    if password != confirmed:
        st.error("两次输入的密码不一致")
        return

    client = ApiClient()
    try:
        client.register(username, password)
    except ApiError as exc:
        # 409（用户名已存在）、422（超长 / 太短）都会走到这里，
        # detail 已经是中文了，直接展示即可
        st.error(exc.detail)
        return

    st.success(f"注册成功，请到「登录」标签登录")
    # 这里不自动登录：多一步手动登录，能顺便验证刚设的密码是对的


# ══════════════════════════════════════════════════════════
# 页面：已登录
# ══════════════════════════════════════════════════════════

def render_app() -> None:
    client = get_client()
    render_sidebar(client)

    show_flash()                               # 上次写操作留下的提示，在最上方显示一次

    left, right = st.columns([2, 3], gap="large")
    with left:
        render_note_list(client)
    with right:
        render_note_detail(client)


def render_sidebar(client: ApiClient) -> None:
    with st.sidebar:
        st.subheader(f"👤 {st.session_state['username']}")
        if st.button("退出登录", use_container_width=True):
            # clear() 会清掉 token，但页面配置类的东西要重新 init，
            # 所以先清再补 init_state，重跑后就走回登录页
            st.session_state.clear()
            st.rerun()

        st.divider()

        # 搜索框刻意不放进 st.form：
        # 放进 form 就得「敲字 → 点提交」，搜索体验很差。
        # 代价是每敲一个字符就重跑一次、发一次请求 —— 对本地/内网 API 完全可以接受。
        # 如果以后后端搬到公网、延迟变高，再改成 form + 提交按钮，或者加防抖。
        st.session_state["keyword"] = st.text_input(
            "搜索",
            value=st.session_state["keyword"],
            placeholder="标题或内容里的关键词",
        )

        st.divider()
        st.caption("按标签筛选")
        try:
            tags = client.list_tags()
        except ApiError as exc:
            st.error(exc.detail)
            tags = []

        # 用下标当选项，配 format_func 显示文本。
        # 直接拿「名称（数量）」这种拼接串当选项的话，反解析回标签名要靠 split，
        # 一旦标签名里本身有括号就崩了。
        options = list(range(len(tags) + 1))
        chosen = st.radio(
            "标签",
            options,
            format_func=lambda i: "（全部）" if i == 0 else f"{tags[i-1]['name']}（{tags[i-1]['note_count']}）",
            label_visibility="collapsed",
        )
        st.session_state["tag"] = None if chosen == 0 else tags[chosen - 1]["name"]

        # 筛选条件一变，翻回第 1 页。
        # 不这么做的话，你在第 5 页改搜索词，结果只有 1 条，界面会空着，
        # 看起来像「搜不到」，实际是停在了一个越界的页码上。
        current_filter = (st.session_state["keyword"], st.session_state["tag"])
        if st.session_state.get("_prev_filter") != current_filter:
            st.session_state["page"] = 1
            st.session_state["_prev_filter"] = current_filter


def render_note_list(client: ApiClient) -> None:
    with st.expander("＋ 新建笔记", expanded=False):
        # clear_on_submit=True：提交后自动清空输入框。
        # 因为创建成功后我们会 st.rerun()，重跑时表单重新渲染，
        # 不清空的话上次的标题还留在里面，容易重复创建。
        with st.form("create_note_form", clear_on_submit=True):
            title = st.text_input("标题", max_chars=200)
            content = st.text_area("内容", height=120)
            tags_raw = st.text_input("标签", placeholder="多个标签用逗号分隔，例如：Python, 数据库")
            created = st.form_submit_button("创建", type="primary", use_container_width=True)
        if created:
            do_create(client, title, content, tags_raw)

    st.divider()

    page = st.session_state["page"]
    try:
        data = client.list_notes(
            keyword=st.session_state["keyword"],
            tag=st.session_state["tag"],
            page=page,
            size=PAGE_SIZE,
        )
    except ApiError as exc:
        st.error(exc.detail)
        return

    items = data["items"]
    total = data["total"]
    if not items:
        st.info("没有笔记。上面点「新建笔记」写第一条。" if total == 0 else "这一页没有内容了，试试上一页。")
        return

    st.caption(f"共 {total} 条")

    for note in items:
        with st.container(border=True):
            row_title, row_pin = st.columns([5, 1])
            # 用按钮承载标题：Streamlit 里没有「可点击的列表项」这种控件，
            # 惯用做法就是把每一项做成按钮，点击后把 id 写进 session_state。
            label = f"📌 {note['title']}" if note["is_pinned"] else note["title"]
            if row_title.button(label, key=f"pick_{note['id']}", use_container_width=True):
                st.session_state["selected_id"] = note["id"]
                st.session_state.pop("confirm_delete", None)   # 换笔记时清掉删除确认
                st.rerun()

            # 置顶状态用图标 + 文字双重表达，不只靠 emoji
            row_pin.caption("置顶" if note["is_pinned"] else "")

            if note["tags"]:
                st.caption("　".join(f"`{t}`" for t in note["tags"]))
            # updated_at 是列表排序依据；MySQL 的 DATETIME 只到秒，显示到秒就够
            st.caption(f"更新于 {note['updated_at'].replace('T', ' ')}")

    # ---------- 分页 ----------
    total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    prev_col, info_col, next_col = st.columns([1, 2, 1])
    if prev_col.button("上一页", disabled=page <= 1, use_container_width=True):
        st.session_state["page"] = page - 1
        st.rerun()
    info_col.caption(f"第 {page} / {total_pages} 页")
    if next_col.button("下一页", disabled=page >= total_pages, use_container_width=True):
        st.session_state["page"] = page + 1
        st.rerun()


def do_create(client: ApiClient, title: str, content: str, tags_raw: str) -> None:
    if not title.strip():
        st.error("标题不能为空")
        return
    try:
        client.create_note(title.strip(), content, parse_tags(tags_raw))
    except ApiError as exc:
        st.error(exc.detail)
        return
    flash("笔记已创建")
    st.rerun()


def render_note_detail(client: ApiClient) -> None:
    note_id = st.session_state["selected_id"]
    if note_id is None:
        st.info("从左侧选一条笔记查看和编辑。")
        return

    try:
        # 列表接口不返回 content（只返回摘要），所以详情要单独请求一次。
        # 这也是上一周「列表返回摘要还是全文」那个决策的直接后果。
        note = client.get_note(note_id)
    except ApiError as exc:
        if exc.status_code == 404:
            # 常见原因：这条笔记已经在别处被删了，或者页面停留太久后会话换了用户
            st.warning("这条笔记已不存在，可能已被删除。")
            st.session_state["selected_id"] = None
        else:
            st.error(exc.detail)
        return

    head_left, head_right = st.columns([3, 1])
    head_left.subheader(note["title"])
    if head_right.button("取消置顶" if note["is_pinned"] else "置顶", use_container_width=True):
        do_toggle_pin(client, note)

    st.caption(f"创建 {note['created_at'].replace('T', ' ')}　｜　更新 {note['updated_at'].replace('T', ' ')}")
    if note["tags"]:
        st.caption("　".join(f"`{t}`" for t in note["tags"]))

    st.divider()

    # 编辑表单。key 里带上 note_id：切换笔记时 Streamlit 会认为是一个新控件，
    # 从而丢掉旧控件里缓存的值。不带的话，换一条笔记，输入框里还是上一条的内容。
    with st.form(f"edit_form_{note_id}"):
        new_title = st.text_input("标题", value=note["title"], max_chars=200)
        new_content = st.text_area("内容", value=note["content"], height=280)
        new_tags = st.text_input("标签", value=", ".join(note["tags"]))
        saved = st.form_submit_button("保存修改", type="primary")
    if saved:
        do_save(client, note_id, new_title, new_content, new_tags)

    st.divider()

    # 删除做成两步确认。删除是不可逆的，一次点击就没了太危险 ——
    # 而且这个前端每重跑一次都会重新渲染，误点很容易发生。
    if st.session_state.get("confirm_delete") != note_id:
        if st.button("删除这条笔记"):
            st.session_state["confirm_delete"] = note_id
            st.rerun()
    else:
        st.warning("删除后无法恢复，确定吗？")
        yes_col, no_col = st.columns(2)
        if yes_col.button("确定删除", type="primary", use_container_width=True):
            do_delete(client, note_id)
        if no_col.button("取消", use_container_width=True):
            st.session_state.pop("confirm_delete", None)
            st.rerun()


def do_save(client: ApiClient, note_id: int, title: str, content: str, tags_raw: str) -> None:
    if not title.strip():
        st.error("标题不能为空")
        return
    try:
        client.update_note(
            note_id,
            title=title.strip(),
            content=content,
            tags=parse_tags(tags_raw),     # 标签是整体替换，不是追加
        )
    except ApiError as exc:
        st.error(exc.detail)
        return
    flash("已保存")
    st.rerun()


def do_toggle_pin(client: ApiClient, note: dict) -> None:
    try:
        # PATCH 是局部更新，只传 is_pinned，标题内容都不动
        client.update_note(note["id"], is_pinned=not note["is_pinned"])
    except ApiError as exc:
        st.error(exc.detail)
        return
    flash("已取消置顶" if note["is_pinned"] else "已置顶")
    st.rerun()


def do_delete(client: ApiClient, note_id: int) -> None:
    try:
        client.delete_note(note_id)
    except ApiError as exc:
        st.error(exc.detail)
        return
    # 选中项要一并清掉，否则右侧会继续按已删除的 id 请求详情，拿到 404
    st.session_state["selected_id"] = None
    st.session_state.pop("confirm_delete", None)
    flash("笔记已删除")
    st.rerun()


# ══════════════════════════════════════════════════════════
# 入口
# ══════════════════════════════════════════════════════════

st.set_page_config(page_title="知识管理", page_icon="📚", layout="wide")
# set_page_config 必须是第一个 streamlit 调用，放在 main 里会在第二次重跑时报错

init_state()

if st.session_state["token"] is None:
    render_login()
else:
    render_app()
