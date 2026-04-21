"""
林之紘 Discord 求職助理 Bot v3
- Gemini AI 透過 JSON 模式理解指令（不使用 function calling，相容性更好）
- 透過 GitHub API 動態修改 config.json
- 支援多輪對話
"""
import discord
from google import genai as google_genai
from google.genai import types as genai_types
import os, json, requests, base64

# ── 環境變數 ────────────────────────────────────────────────────────────────
DISCORD_TOKEN  = os.environ["DISCORD_BOT_TOKEN"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
GITHUB_TOKEN   = os.environ["GITHUB_TOKEN"]
GITHUB_REPO    = "jhihhong-1681/job-search"
GITHUB_BRANCH  = "master"

# 使用 v1 API（不是 v1beta），相容更多模型
gemini = google_genai.Client(
    api_key=GEMINI_API_KEY,
    http_options=genai_types.HttpOptions(api_version="v1")
)

CANDIDATE_MODELS = [
    "gemini-1.5-flash",
    "gemini-1.5-flash-001",
    "gemini-2.0-flash",
    "gemini-1.5-pro",
]
ACTIVE_MODEL = "gemini-1.5-flash"

# ── GitHub API 工具函式 ─────────────────────────────────────────────────────
def _gh_headers():
    return {"Authorization": f"token {GITHUB_TOKEN}",
            "Accept": "application/vnd.github.v3+json"}

def _gh_get(path):
    r = requests.get(f"https://api.github.com/repos/{GITHUB_REPO}/contents/{path}",
                     headers=_gh_headers(), timeout=10)
    if r.status_code == 200:
        data = r.json()
        return base64.b64decode(data["content"]).decode(), data["sha"]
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
    if content:
        return json.loads(content), sha
    return None, None

def _save_config(cfg, sha, msg):
    return _gh_put("config.json", json.dumps(cfg, ensure_ascii=False, indent=2), sha, msg)

# ── 執行動作 ────────────────────────────────────────────────────────────────
def _execute_action(action: str, params: dict) -> str:
    """執行 Gemini 決定的動作，回傳結果描述"""
    if action == "show_settings":
        cfg, _ = _load_config()
        if cfg:
            return f"設定讀取成功：{json.dumps(cfg, ensure_ascii=False)}"
        return "錯誤：無法讀取 config.json"

    elif action == "update_salary":
        amount = int(params.get("amount", 0))
        if not (20000 <= amount <= 200000):
            return "錯誤：金額需在 20,000 ~ 200,000 之間"
        cfg, sha = _load_config()
        if not cfg: return "錯誤：讀取設定失敗"
        old = cfg["salary_min"]
        cfg["salary_min"] = amount
        ok = _save_config(cfg, sha, f"[Bot] 薪資門檻 {old}→{amount}")
        return f"{'成功' if ok else '失敗'}：薪資門檻 {old:,} → {amount:,}"

    elif action == "update_score":
        score = int(params.get("score", 0))
        if not (0 <= score <= 100):
            return "錯誤：分數需在 0 ~ 100 之間"
        cfg, sha = _load_config()
        if not cfg: return "錯誤：讀取設定失敗"
        old = cfg["score_min"]
        cfg["score_min"] = score
        ok = _save_config(cfg, sha, f"[Bot] 適配度門檻 {old}→{score}")
        return f"{'成功' if ok else '失敗'}：適配度門檻 {old} → {score}"

    elif action == "update_keywords":
        platform = params.get("platform", "")
        keywords = params.get("keywords", [])
        key_map = {"104": "keywords_104", "yourator": "keywords_yourator", "linkedin": "keywords_linkedin"}
        if platform not in key_map:
            return "錯誤：platform 只能是 104、yourator、linkedin"
        cfg, sha = _load_config()
        if not cfg: return "錯誤：讀取設定失敗"
        old = cfg[key_map[platform]]
        cfg[key_map[platform]] = keywords
        ok = _save_config(cfg, sha, f"[Bot] 更新 {platform} 關鍵字")
        return f"{'成功' if ok else '失敗'}：{platform} 關鍵字 {old} → {keywords}"

    elif action == "trigger_search":
        r = requests.post(
            f"https://api.github.com/repos/{GITHUB_REPO}/actions/workflows/daily-job-search.yml/dispatches",
            headers=_gh_headers(), json={"ref": GITHUB_BRANCH}, timeout=10)
        return f"{'成功觸發搜尋' if r.status_code == 204 else f'觸發失敗 ({r.status_code})'}"

    return "無需執行操作"

# ── Gemini 對話 ─────────────────────────────────────────────────────────────
SYSTEM_PROMPT = """你是林之紘的求職助理，管理他的自動求職系統。

林之紘背景：政大國際貿易系2024畢業，目標職類是金融研究、社群行銷、數位行銷、內容企劃、財經編輯、品牌行銷。

你必須用以下 JSON 格式回應（只回傳 JSON，不要加其他文字）：
{
  "action": "none" | "show_settings" | "update_salary" | "update_score" | "update_keywords" | "trigger_search",
  "params": {},
  "reply": "給用戶看的繁體中文回應"
}

params 格式：
- update_salary: {"amount": 數字}
- update_score: {"score": 數字}
- update_keywords: {"platform": "104"|"yourator"|"linkedin", "keywords": ["關鍵字列表"]}
- 其他: {}

做不到的事（改城市、新增平台、查歷史紀錄）：action="none"，在reply說明原因。
回應語氣：親切的繁體中文。"""

# 每位用戶的對話歷史
_histories: dict[str, list] = {}

def _ask_gemini(uid: str, user_text: str, action_result: str = "") -> tuple[str, str, dict]:
    """回傳 (reply文字, action名稱, params)"""
    global ACTIVE_MODEL

    history = _histories.get(uid, [])

    # 加入用戶訊息
    user_content = user_text
    if action_result:
        user_content += f"\n[系統：上個動作結果 = {action_result}]"

    new_messages = history + [
        genai_types.Content(role="user", parts=[genai_types.Part.from_text(user_content)])
    ]

    for model in ([ACTIVE_MODEL] + [m for m in CANDIDATE_MODELS if m != ACTIVE_MODEL]):
        try:
            resp = gemini.models.generate_content(
                model=model,
                contents=new_messages,
                config=genai_types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    response_mime_type="application/json",
                )
            )
            ACTIVE_MODEL = model

            data = json.loads(resp.text)
            reply  = data.get("reply", "（無回應）")
            action = data.get("action", "none")
            params = data.get("params", {})

            # 更新歷史
            if uid not in _histories:
                _histories[uid] = []
            _histories[uid].append(
                genai_types.Content(role="user", parts=[genai_types.Part.from_text(user_text)])
            )
            _histories[uid].append(
                genai_types.Content(role="model", parts=[genai_types.Part.from_text(resp.text)])
            )
            # 只保留最近 20 則
            _histories[uid] = _histories[uid][-20:]

            return reply, action, params

        except Exception as e:
            print(f"[{model}] 失敗: {str(e)[:80]}")
            continue

    return "⚠️ 所有 AI 模型都無法使用，請稍後再試。", "none", {}

# ── Discord Bot ─────────────────────────────────────────────────────────────
intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)

@client.event
async def on_ready():
    print(f"✅ {client.user} 已上線！使用模型：{ACTIVE_MODEL}")

@client.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return

    is_dm        = isinstance(message.channel, discord.DMChannel)
    is_mentioned = client.user in message.mentions
    if not is_dm and not is_mentioned:
        return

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
            reply, action, params = _ask_gemini(uid, text)

            # 執行動作
            if action != "none":
                result = _execute_action(action, params)
                print(f"[動作] {action} → {result}")
                # 把執行結果告訴 Gemini，讓它產生最終回應
                final_reply, _, _ = _ask_gemini(uid, f"動作執行完成，結果：{result}，請用中文告訴用戶結果。")
                reply = final_reply

            if len(reply) > 1990:
                reply = reply[:1990] + "…"

            await message.reply(reply)

        except Exception as e:
            _histories.pop(uid, None)
            print(f"[ERROR] {e}")
            await message.reply(f"⚠️ 發生錯誤，對話已重置。\n```{str(e)[:200]}```")

client.run(DISCORD_TOKEN)
