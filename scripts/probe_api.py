import httpx
import asyncio

async def main():
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", trust_env=False) as client:
        try:
            r = await client.get("/health")
        except httpx.TransportError as e:
            print(f"服务没起来（{type(e).__name__}）：先在项目根执行 uvicorn main:app --reload")
            raise SystemExit(1)
        if r.status_code != 200:
            print(f"/health 返回 {r.status_code}，服务没正常起来：{r.text[:80]}")
            raise SystemExit(1)
        resp_register = await client.post("/auth/register", json={"username": "probe_user", "password": "probe123456"})
        print(resp_register.status_code, resp_register.json())

        resp_login = await client.post("/auth/login", data={"username": "probe_user", "password": "probe123444"})
        print(resp_login.status_code, resp_login.json())

        resp_right_login = await client.post("/auth/login", data={"username": "probe_user", "password": "probe123456"})
        token_info = {"access_token": resp_right_login.json().get("access_token"), "token_type": resp_right_login.json().get("token_type")}
        

        resp_notes = await client.get("/notes")
        print(resp_notes.status_code, resp_notes.json(), resp_notes.headers)

        resp_create_notes = await client.post("/notes", json={
            "title": "很多话在被说出来之前，其实已经被环境、习惯和气氛提前安排好了。我们只是顺着那个方向，把心里模糊的感觉整理成几句比较完整的表达。出门前多看一眼桌面，确认杯子有没有放稳，窗户是不是还留着一条缝，钥匙和手机有没有被压在书本下面；这些动作本身不一定改变结果，却能让人觉得心里更踏实。路上的天色、风的方向、路边店铺开门的节奏，也会悄悄影响一整天的状态。有些人习惯把事情解释得很完整，有些人更愿意用简短的话带过，方式不同，但都在尝试把自己理解到的信息传递出去。所谓废话，往往不是完全没有意义，而是它的意义比较轻、比较散，不像结论、步骤或命令那样直接解决问题。它更像是在对话之间留下一点空隙，让节奏慢下来，也让彼此有机会接上后面真正想讲的内容。所以偶尔说一些不那么紧急、不那么关键的话，也不是什么坏事，它只是说明我们还在和周围的世界保持联系，还在慢慢确认自己此刻站在哪里、接下来要往哪里走。", 
            "content": "probe content", 
            "tags": ["tag1", "tag2"]},
            headers={"Authorization": f'Bearer {token_info.get("access_token")}'}
            )
        print(resp_create_notes.status_code, resp_create_notes.json())

        resp_get_notes = await client.get("/notes/999999", headers={"Authorization": f'Bearer {token_info.get("access_token")}'})
        print(resp_get_notes.status_code, resp_get_notes.json())

if __name__ == "__main__":
    asyncio.run(main())