"""
林之紘 Discord 求職助理 Bot v5
- 使用 Groq AI（免費，Llama 3.3 70B）
- 透過 GitHub API 動態修改 config.json
- 支援多輪對話
"""
import discord
import os, json, requests, base64

# ── 環境變數 ────────────────────────────────────────────────────────────────
DISCORD_TOKEN     = os.environ["DISCORD_BOT_TOKEN"]
GROQ_API_KEY      = os.environ["GROQ_API_KEY"]
GITHUB_TOKEN      = os.environ["GITHUB_TOKEN"]
GITHUB_REPO       = "jhihhong-1681/job-search"
GITHUB_BRANCH     = "master"
SPREADSHEET_ID    = os.environ.get("SPREADSHEET_ID", "1-jYn4cXTSuNbRrRoDmFWVCLf1rBrpp_1_ZiQRYRJZeY")
GSHEET_CREDS_JSON = os.environ.get("GSHEET_CREDENTIALS", "")

# ── Groq AI ─────────────────────────────────────────────────────────────────
SYSTEM_PROMPT = """你是林之紘的求職助理，管理他的自動求職系統。
林之紘背景：政大國際貿易系2024畢業，目標職類是金融研究、社群行銷、數位行銷、內容企劃、財經編輯、品牌行銷。

你必須只回傳以下格式的 JSON（不要加任何其他文字）：
{
  "action": "...",
  "params": {},
  "reply": "給用戶看的繁體中文回應（動作執行前的說明）"
}

可用 action 及 params：

1. "none" — 純聊天或做不到的事，params: {}
2. "show_settings" — 顯示目前設定（薪資門檻、關鍵字等），params: {}
3. "show_stats" — 顯示職缺統計（投遞進度、待投遞數量），params: {}
4. "update_salary" — 修改薪資門檻，params: {"amount": 數字}
5. "update_score" — 修改適配度門檻，params: {"score": 數字}
6. "update_keywords" — 完全取代某平台關鍵字，params: {"platform": "104"|"yourator"|"linkedin", "keywords": ["字串"]}
7. "add_keyword" — 新增一個或多個關鍵字到某平台（不影響其他關鍵字），params: {"platform": "104"|"yourator"|"linkedin", "keywords": ["字串"]}
8. "remove_keyword" — 從某平台移除指定關鍵字，params: {"platform": "104"|"yourator"|"linkedin", "keywords": ["字串"]}
9. "trigger_search" — 立刻觸發搜尋，params: {}
10. "update_exp" — 修改年資篩選，params: {"periods": [0,1,2,3] 的子集合}（0=不拘,1=不拘,2=1年以下,3=1~3年,4=3~5年,5=5~10年,6=10年以上）

判斷規則：
- 「加入/新增/追加 XX 關鍵字」→ add_keyword
- 「移除/刪除/取消 XX 關鍵字」→ remove_keyword
- 「把關鍵字改成/換成/設定為 [列表]」→ update_keywords
- 「把薪資/薪水改成/調成/設成 XXXXX」→ update_salary
- 「把適配度/分數門檻改成/降到/調到 XX」→ update_score
- 「查看/顯示設定/目前設定/關鍵字」→ show_settings
- 「統計/投遞進度/有幾個職缺/待投遞」→ show_stats
- 「立刻搜尋/馬上執行/觸發搜尋/更新職缺」→ trigger_search
- 「只要無經驗/不拘/1年以下/3年以下/3年以上的職缺/修改年資條件」→ update_exp，根據需求選對應的 periods 數字組合

做不到的事（改城市、新增平台、查看歷史紀錄）：action="none"，reply 說明原因。
語氣：親切的繁體中文，回覆簡潔。"""

def _groq(messages: list) -> dict:
    """呼叫 Groq API，回傳解析後的 JSON dict"""
    r = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {GROQ_API_KEY}",
                 "Content-Type": "application/json"},
        json={
            "model": "llama-3.3-70b-versatile",
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}] + messages,
            "response_format": {"type": "json_object"},
            "max_tokens": 1024,
        },
        timeout=30
    )
    r.raise_for_status()
    text = r.json()["choices"][0]["message"]["content"]
    return json.loads(text)

# ── GitHub API 工具函式 ─────────────────────────────────────────────────────
def _gh_headers():
    return {"Authorization": f"token {GITHUB_TOKEN}",
            "Accept": "application/vnd.github.v3+json"}

def _gh_get(path):
    r = requests.get(f"https://api.github.com/repos/{GITHUB_REPO}/contents/{path}",
                     headers=_gh_headers(), timeout=10)
    if r.status_code == 200:
        d = r.json()
        return base64.b64decode(d["content"]).decode(), d["sha"]
    return None, None

def _load_config():
    content, sha = _gh_get("config.json")
    return (json.loads(content), sha) if content else (None, None)

def _save_config(cfg, sha, msg):
    content_str = json.dumps(cfg, ensure_ascii=False, indent=2)
    r = requests.put(
        f"https://api.github.com/repos/{GITHUB_REPO}/contents/config.json",
        headers=_gh_headers(),
        json={"message": msg, "sha": sha, "branch": GITHUB_BRANCH,
              "content": base64.b64encode(content_str.encode()).decode()},
        timeout=10
    )
    return r.status_code in [200, 201]

# ── Google Sheets 統計（#4）──────────────────────────────────────────────────
def _read_sheet_stats() -> str:
    if not GSHEET_CREDS_JSON or not SPREADSHEET_ID:
        return "未設定 Google Sheets 憑證，無法讀取統計"
    try:
        import gspread
        from google.oauth2.service_account import Credentials
        creds_dict = json.loads(GSHEET_CREDS_JSON)
        scopes = ["https://spreadsheets.google.com/feeds",
                  "https://www.googleapis.com/auth/drive"]
        creds = Credentials.from_service_account_info(creds_dict, scopes=scopes)
        gc = gspread.authorize(creds)
        sh = gc.open_by_key(SPREADSHEET_ID)
        ws = sh.worksheet("職缺清單")
        records = ws.get_all_records()

        total = len(records)
        by_status: dict = {}
        for rec in records:
            s = rec.get("投遞狀態", "待投遞") or "待投遞"
            by_status[s] = by_status.get(s, 0) + 1

        try:
            arc_count = max(0, len(sh.worksheet("封存").col_values(1)) - 1)
        except:
            arc_count = 0

        try:
            notified_count = max(0, len(sh.worksheet("已通知").col_values(1)) - 1)
        except:
            notified_count = 0

        sheet_url = f"https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}"
        return json.dumps({
            "total_active": total,
            "by_status": by_status,
            "archived": arc_count,
            "total_notified_ever": notified_count,
            "sheet_url": sheet_url,
        }, ensure_ascii=False)
    except Exception as e:
        return f"讀取失敗: {str(e)[:120]}"


# ── 執行動作 ────────────────────────────────────────────────────────────────
def _execute(action: str, params: dict) -> str:
    if action == "show_settings":
        cfg, _ = _load_config()
        return json.dumps(cfg, ensure_ascii=False) if cfg else "讀取失敗"

    elif action == "show_stats":
        return _read_sheet_stats()

    elif action == "update_salary":
        amount = int(params.get("amount", 0))
        if not (20000 <= amount <= 200000):
            return "金額需在 20,000 ~ 200,000 之間"
        cfg, sha = _load_config()
        if not cfg: return "讀取設定失敗"
        old = cfg["salary_min"]; cfg["salary_min"] = amount
        ok = _save_config(cfg, sha, f"[Bot] 薪資門檻 {old}→{amount}")
        return f"{'成功' if ok else '失敗'}：{old:,} → {amount:,}"

    elif action == "update_score":
        score = int(params.get("score", 0))
        if not (0 <= score <= 100):
            return "分數需在 0 ~ 100 之間"
        cfg, sha = _load_config()
        if not cfg: return "讀取設定失敗"
        old = cfg["score_min"]; cfg["score_min"] = score
        ok = _save_config(cfg, sha, f"[Bot] 適配度 {old}→{score}")
        return f"{'成功' if ok else '失敗'}：{old} → {score}"

    elif action == "update_keywords":
        platform = params.get("platform", "")
        keywords = params.get("keywords", [])
        key_map = {"104": "keywords_104", "yourator": "keywords_yourator",
                   "linkedin": "keywords_linkedin"}
        if platform not in key_map: return "platform 只能是 104、yourator、linkedin"
        cfg, sha = _load_config()
        if not cfg: return "讀取設定失敗"
        old = cfg[key_map[platform]]; cfg[key_map[platform]] = keywords
        ok = _save_config(cfg, sha, f"[Bot] {platform} 關鍵字全替換")
        return f"{'成功' if ok else '失敗'}：完整關鍵字已更新為 {keywords}"

    elif action == "add_keyword":
        platform = params.get("platform", "")
        new_kws = params.get("keywords", [])
        key_map = {"104": "keywords_104", "yourator": "keywords_yourator",
                   "linkedin": "keywords_linkedin"}
        if platform not in key_map: return "platform 只能是 104、yourator、linkedin"
        cfg, sha = _load_config()
        if not cfg: return "讀取設定失敗"
        existing = cfg[key_map[platform]]
        added = [k for k in new_kws if k not in existing]
        if not added: return f"這些關鍵字在 {platform} 已經存在了：{new_kws}"
        cfg[key_map[platform]] = existing + added
        ok = _save_config(cfg, sha, f"[Bot] {platform} 新增關鍵字 {added}")
        return f"{'成功' if ok else '失敗'}：{platform} 新增 {added}，目前共 {len(cfg[key_map[platform]])} 個關鍵字"

    elif action == "remove_keyword":
        platform = params.get("platform", "")
        rm_kws = params.get("keywords", [])
        key_map = {"104": "keywords_104", "yourator": "keywords_yourator",
                   "linkedin": "keywords_linkedin"}
        if platform not in key_map: return "platform 只能是 104、yourator、linkedin"
        cfg, sha = _load_config()
        if not cfg: return "讀取設定失敗"
        existing = cfg[key_map[platform]]
        removed = [k for k in rm_kws if k in existing]
        if not removed: return f"找不到這些關鍵字：{rm_kws}"
        cfg[key_map[platform]] = [k for k in existing if k not in rm_kws]
        ok = _save_config(cfg, sha, f"[Bot] {platform} 移除關鍵字 {removed}")
        return f"{'成功' if ok else '失敗'}：{platform} 移除 {removed}，剩餘 {len(cfg[key_map[platform]])} 個關鍵字"

    elif action == "update_exp":
        periods = params.get("periods", [0, 1, 2, 3])
        if not isinstance(periods, list) or not all(isinstance(p, int) for p in periods):
            return "periods 需為整數列表，例如 [0,1,2,3]"
        valid = {0,1,2,3,4,5,6}
        periods = [p for p in periods if p in valid]
        cfg, sha = _load_config()
        if not cfg: return "讀取設定失敗"
        old = cfg.get("exp_periods_104", [0,1,2,3])
        cfg["exp_periods_104"] = periods
        period_label = {0:"不拘",1:"不拘",2:"1年以下",3:"1~3年",4:"3~5年",5:"5~10年",6:"10年以上"}
        labels = [period_label.get(p, str(p)) for p in periods]
        ok = _save_config(cfg, sha, f"[Bot] 年資篩選 → {labels}")
        return f"{'成功' if ok else '失敗'}：年資篩選已更新為 {labels}"

    elif action == "trigger_search":
        r = requests.post(
            f"https://api.github.com/repos/{GITHUB_REPO}/actions/workflows/daily-job-search.yml/dispatches",
            headers=_gh_headers(), json={"ref": GITHUB_BRANCH}, timeout=10)
        return "成功觸發搜尋" if r.status_code == 204 else f"觸發失敗({r.status_code})"

    return ""

# ── Discord Bot ─────────────────────────────────────────────────────────────
intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)

_histories: dict[str, list] = {}  # uid -> [{"role": "user/assistant", "content": "..."}]

@client.event
async def on_ready():
    print(f"✅ {client.user} 已上線！（Groq Llama 3.3）")

@client.event
async def on_message(message: discord.Message):
    if message.author.bot: return

    is_dm        = isinstance(message.channel, discord.DMChannel)
    is_mentioned = client.user in message.mentions
    if not is_dm and not is_mentioned: return

    text = message.content
    for u in message.mentions:
        text = text.replace(f"<@{u.id}>", "").replace(f"<@!{u.id}>", "")
    text = text.strip()

    if not text:
        await message.reply(
            "嗨！我是你的求職助理\n"
            "你可以跟我說：\n"
            "• `查看目前設定` / `查看職缺統計`\n"
            "• `把薪資門檻改成 50000`\n"
            "• `幫 104 加入「財務分析」關鍵字`\n"
            "• `把 yourator 的「財經」關鍵字移除`\n"
            "• `把適配度門檻降低到 60`\n"
            "• `立刻搜尋職缺`"
        )
        return

    uid = str(message.author.id)

    async with message.channel.typing():
        try:
            hist = _histories.setdefault(uid, [])
            hist.append({"role": "user", "content": text})

            result = _groq(hist[-20:])
            action = result.get("action", "none")
            params = result.get("params", {})
            reply  = result.get("reply", "（無回應）")

            if action != "none":
                exec_result = _execute(action, params)
                print(f"[動作] {action} → {exec_result}")
                hist.append({"role": "assistant", "content": json.dumps(result, ensure_ascii=False)})
                hist.append({"role": "user", "content": f"動作執行結果：{exec_result}，請用繁體中文告訴用戶。"})
                final = _groq(hist[-20:])
                reply = final.get("reply", reply)
                hist.append({"role": "assistant", "content": json.dumps(final, ensure_ascii=False)})
            else:
                hist.append({"role": "assistant", "content": json.dumps(result, ensure_ascii=False)})

            _histories[uid] = hist[-20:]

            if len(reply) > 1990:
                reply = reply[:1990] + "…"
            await message.reply(reply)

        except Exception as e:
            _histories.pop(uid, None)
            print(f"[ERROR] {e}")
            await message.reply(f"⚠️ 發生錯誤，對話已重置。\n```{str(e)[:200]}```")

client.run(DISCORD_TOKEN)
