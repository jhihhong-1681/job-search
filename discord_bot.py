"""
林之紘 Discord 求職助理 Bot v4
- 直接呼叫 Gemini REST API（跳過 SDK，完全掌控 API 版本）
- 透過 GitHub API 動態修改 config.json
- 支援多輪對話
"""
import discord
import os, json, requests, base64

# ── 環境變數 ────────────────────────────────────────────────────────────────
DISCORD_TOKEN  = os.environ["DISCORD_BOT_TOKEN"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
GITHUB_TOKEN   = os.environ["GITHUB_TOKEN"]
GITHUB_REPO    = "jhihhong-1681/job-search"
GITHUB_BRANCH  = "master"

# ── Gemini REST API（直接呼叫 v1，不用 SDK）────────────────────────────────
GEMINI_MODELS = ["gemini-1.5-flash", "gemini-2.0-flash", "gemini-1.5-pro", "gemini-1.5-flash-001"]
ACTIVE_MODEL  = GEMINI_MODELS[0]

SYSTEM_PROMPT = """你是林之紘的求職助理，管理他的自動求職系統。
林之紘背景：政大國際貿易系2024畢業，目標職類是金融研究、社群行銷、數位行銷、內容企劃、財經編輯、品牌行銷。

你必須只回傳以下格式的 JSON（不要加任何其他文字）：
{
  "action": "none" | "show_settings" | "update_salary" | "update_score" | "update_keywords" | "trigger_search",
  "params": {},
  "reply": "給用戶看的繁體中文回應"
}

params 格式：
- update_salary: {"amount": 數字}
- update_score: {"score": 數字}
- update_keywords: {"platform": "104"|"yourator"|"linkedin", "keywords": ["字串"]}
- 其他 action: {}

你做不到的事（改城市、新增平台、查歷史紀錄）：action="none"，reply 說明原因。"""

def _gemini(contents: list) -> dict:
    """呼叫 Gemini v1 REST API，自動嘗試多個模型"""
    global ACTIVE_MODEL
    models_to_try = [ACTIVE_MODEL] + [m for m in GEMINI_MODELS if m != ACTIVE_MODEL]

    for model in models_to_try:
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1/models/{model}:generateContent",
                params={"key": GEMINI_API_KEY},
                json={
                    "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                    "contents": contents,
                    "generationConfig": {"responseMimeType": "application/json"}
                },
                timeout=30
            )
            data = r.json()

            if r.status_code == 200 and "candidates" in data:
                ACTIVE_MODEL = model
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                return json.loads(text)

            print(f"[{model}] HTTP {r.status_code}: {str(data)[:120]}")

        except Exception as e:
            print(f"[{model}] 錯誤: {e}")

    return {"action": "none", "params": {}, "reply": "⚠️ 所有 AI 模型目前無法使用，請稍後再試。"}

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

def _gh_put(path, content_str, sha, msg):
    r = requests.put(f"https://api.github.com/repos/{GITHUB_REPO}/contents/{path}",
                     headers=_gh_headers(),
                     json={"message": msg, "sha": sha, "branch": GITHUB_BRANCH,
                           "content": base64.b64encode(content_str.encode()).decode()},
                     timeout=10)
    return r.status_code in [200, 201]

def _load_config():
    content, sha = _gh_get("config.json")
    return (json.loads(content), sha) if content else (None, None)

def _save_config(cfg, sha, msg):
    return _gh_put("config.json", json.dumps(cfg, ensure_ascii=False, indent=2), sha, msg)

# ── 執行動作 ────────────────────────────────────────────────────────────────
def _execute(action: str, params: dict) -> str:
    if action == "show_settings":
        cfg, _ = _load_config()
        return json.dumps(cfg, ensure_ascii=False) if cfg else "讀取失敗"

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
        key_map = {"104": "keywords_104", "yourator": "keywords_yourator", "linkedin": "keywords_linkedin"}
        if platform not in key_map: return "platform 只能是 104、yourator、linkedin"
        cfg, sha = _load_config()
        if not cfg: return "讀取設定失敗"
        old = cfg[key_map[platform]]; cfg[key_map[platform]] = keywords
        ok = _save_config(cfg, sha, f"[Bot] {platform} 關鍵字")
        return f"{'成功' if ok else '失敗'}：{old} → {keywords}"

    elif action == "trigger_search":
        r = requests.post(
            f"https://api.github.com/repos/{GITHUB_REPO}/actions/workflows/daily-job-search.yml/dispatches",
            headers=_gh_headers(), json={"ref": GITHUB_BRANCH}, timeout=10)
        return "成功觸發" if r.status_code == 204 else f"觸發失敗({r.status_code})"

    return ""

# ── Discord Bot ─────────────────────────────────────────────────────────────
intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)

_histories: dict[str, list] = {}  # uid -> [{role, parts}]

@client.event
async def on_ready():
    print(f"✅ {client.user} 已上線！")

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
            "嗨！我是你的求職助理 🤖\n"
            "你可以跟我說：\n"
            "• `查看目前設定`\n"
            "• `把薪資門檻改成 50000`\n"
            "• `幫 104 加入財務分析關鍵字`\n"
            "• `立刻搜尋職缺`\n"
            "• `把適配度門檻降低到 60`"
        )
        return

    uid = str(message.author.id)

    async with message.channel.typing():
        try:
            hist = _histories.setdefault(uid, [])
            hist.append({"role": "user", "parts": [{"text": text}]})

            result = _gemini(hist[-20:])  # 最近 20 則歷史
            action = result.get("action", "none")
            params = result.get("params", {})
            reply  = result.get("reply", "（無回應）")

            # 執行動作並讓 AI 整合結果
            if action != "none":
                exec_result = _execute(action, params)
                hist.append({"role": "model", "parts": [{"text": json.dumps(result, ensure_ascii=False)}]})
                hist.append({"role": "user", "parts": [{"text": f"動作執行結果：{exec_result}，請用繁體中文告訴用戶結果。"}]})
                final = _gemini(hist[-20:])
                reply = final.get("reply", reply)
                hist.append({"role": "model", "parts": [{"text": json.dumps(final, ensure_ascii=False)}]})
            else:
                hist.append({"role": "model", "parts": [{"text": json.dumps(result, ensure_ascii=False)}]})

            _histories[uid] = hist[-20:]

            if len(reply) > 1990:
                reply = reply[:1990] + "…"
            await message.reply(reply)

        except Exception as e:
            _histories.pop(uid, None)
            print(f"[ERROR] {e}")
            await message.reply(f"⚠️ 發生錯誤，對話已重置。\n```{str(e)[:200]}```")

client.run(DISCORD_TOKEN)
