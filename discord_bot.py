"""
林之紘 Discord 求職助理 Bot v2
- 使用 Gemini AI 理解自然語言指令（google-genai 新套件）
- 透過 GitHub API 動態修改 config.json
- 支援多輪對話（每位用戶各自的上下文）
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

gemini = google_genai.Client(api_key=GEMINI_API_KEY)

# ── GitHub API 工具函式 ─────────────────────────────────────────────────────
def _gh_headers():
    return {
        "Authorization": f"token {GITHUB_TOKEN}",
        "Accept": "application/vnd.github.v3+json"
    }

def _gh_get(path):
    r = requests.get(
        f"https://api.github.com/repos/{GITHUB_REPO}/contents/{path}",
        headers=_gh_headers(), timeout=10
    )
    if r.status_code == 200:
        data = r.json()
        return base64.b64decode(data["content"]).decode(), data["sha"]
    return None, None

def _gh_put(path, content_str, sha, msg):
    r = requests.put(
        f"https://api.github.com/repos/{GITHUB_REPO}/contents/{path}",
        headers=_gh_headers(),
        json={
            "message": msg,
            "sha": sha,
            "branch": GITHUB_BRANCH,
            "content": base64.b64encode(content_str.encode()).decode()
        },
        timeout=10
    )
    return r.status_code in [200, 201]

def _load_config():
    content, sha = _gh_get("config.json")
    if content:
        return json.loads(content), sha
    return None, None

def _save_config(cfg, sha, msg):
    return _gh_put("config.json",
                   json.dumps(cfg, ensure_ascii=False, indent=2),
                   sha, msg)

# ── Bot 工具（Gemini 會自動呼叫這些函式）──────────────────────────────────
def show_settings() -> dict:
    """查看目前所有求職設定，包含薪資門檻、適配度門檻、各平台搜尋關鍵字"""
    cfg, _ = _load_config()
    return cfg or {"error": "無法讀取 config.json"}

def update_salary(amount: int) -> dict:
    """修改最低月薪門檻（新台幣元）。例如要改成45000就傳 amount=45000。
    限制：金額需在 20000 到 200000 之間"""
    if not (20000 <= amount <= 200000):
        return {"success": False, "reason": "金額需在 20,000 ~ 200,000 之間"}
    cfg, sha = _load_config()
    if not cfg:
        return {"success": False, "reason": "讀取設定失敗"}
    old = cfg["salary_min"]
    cfg["salary_min"] = amount
    ok = _save_config(cfg, sha, f"[Bot] 薪資門檻 {old} → {amount}")
    return {"success": ok, "old_value": old, "new_value": amount}

def update_score(score: int) -> dict:
    """修改最低適配度門檻（0~100分）。低於此分數的職缺會被篩掉"""
    if not (0 <= score <= 100):
        return {"success": False, "reason": "分數需在 0 ~ 100 之間"}
    cfg, sha = _load_config()
    if not cfg:
        return {"success": False, "reason": "讀取設定失敗"}
    old = cfg["score_min"]
    cfg["score_min"] = score
    ok = _save_config(cfg, sha, f"[Bot] 適配度門檻 {old} → {score}")
    return {"success": ok, "old_value": old, "new_value": score}

def update_keywords(platform: str, keywords: list[str]) -> dict:
    """修改某平台的搜尋關鍵字列表。
    platform 只能是 '104'、'yourator' 或 'linkedin'。
    keywords 是新的關鍵字字串列表，會完全取代舊的列表"""
    key_map = {
        "104": "keywords_104",
        "yourator": "keywords_yourator",
        "linkedin": "keywords_linkedin"
    }
    if platform not in key_map:
        return {"success": False, "reason": "platform 只能是 104、yourator、linkedin"}
    cfg, sha = _load_config()
    if not cfg:
        return {"success": False, "reason": "讀取設定失敗"}
    old = cfg[key_map[platform]]
    cfg[key_map[platform]] = keywords
    ok = _save_config(cfg, sha, f"[Bot] 更新 {platform} 關鍵字")
    return {"success": ok, "old_keywords": old, "new_keywords": keywords}

def trigger_search() -> dict:
    """立刻觸發一次職缺搜尋，不等每三天的排程。
    搜尋結果約 3~5 分鐘後會自動傳到 Discord"""
    r = requests.post(
        f"https://api.github.com/repos/{GITHUB_REPO}/actions/workflows/daily-job-search.yml/dispatches",
        headers=_gh_headers(),
        json={"ref": GITHUB_BRANCH},
        timeout=10
    )
    return {"success": r.status_code == 204}

# ── Gemini 設定 ─────────────────────────────────────────────────────────────
TOOLS = [show_settings, update_salary, update_score, update_keywords, trigger_search]

SYSTEM_PROMPT = """你是林之紘的求職助理 Bot，幫他管理自動求職系統。

林之紘背景：
- 政大國際貿易系 2024 畢業
- 目標職類：金融研究、社群行銷、數位行銷、內容企劃、財經編輯、品牌行銷
- 搜尋城市：台北市

你能做到的事（要主動使用工具）：
• 查看目前設定（薪資門檻、適配度門檻、搜尋關鍵字）
• 修改薪資門檻、適配度門檻、各平台搜尋關鍵字
• 立刻觸發一次職缺搜尋

你做不到的事（要清楚說明原因）：
• 修改搜尋城市 → 目前固定台北市，需要工程師手動改程式碼
• 新增或移除搜尋平台 → 同上，需改程式碼
• 查看歷史搜尋紀錄 → 結果只存在 Google Sheets，Bot 無法存取
• 修改適配度評分算法 → 需改程式碼

回應規則：
• 全程使用繁體中文，語氣親切
• 操作成功後清楚說明改了什麼
• 操作失敗要說明原因和替代方案"""

CANDIDATE_MODELS = [
    "gemini-1.5-flash",
    "gemini-1.5-flash-001",
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
    "gemini-1.5-pro",
]
ACTIVE_MODEL = None

def _find_working_model():
    """啟動時自動找到可用的 Gemini 模型"""
    global ACTIVE_MODEL
    for model_name in CANDIDATE_MODELS:
        try:
            test_chat = gemini.chats.create(
                model=model_name,
                config=genai_types.GenerateContentConfig(
                    system_instruction="test",
                )
            )
            test_chat.send_message("hi")
            ACTIVE_MODEL = model_name
            print(f"✅ 使用模型：{model_name}")
            return
        except Exception as e:
            print(f"  ✗ {model_name}: {str(e)[:60]}")
    print("❌ 找不到可用模型！")

def _make_chat():
    return gemini.chats.create(
        model=ACTIVE_MODEL or "gemini-1.5-flash",
        config=genai_types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=TOOLS,
            automatic_function_calling=genai_types.AutomaticFunctionCallingConfig(
                disable=False
            ),
        )
    )

# ── Discord Bot ─────────────────────────────────────────────────────────────
intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)

# 每位用戶各自的對話 session
_chats: dict[str, any] = {}

@client.event
async def on_ready():
    _find_working_model()
    print(f"✅ {client.user} 已上線！")

@client.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return

    is_dm        = isinstance(message.channel, discord.DMChannel)
    is_mentioned = client.user in message.mentions
    if not is_dm and not is_mentioned:
        return

    # 清除 mention 標記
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
            "• `幫 104 加入『財務分析』關鍵字`\n"
            "• `立刻搜尋職缺`\n"
            "• `把適配度門檻降低到 60`"
        )
        return

    uid = str(message.author.id)

    async with message.channel.typing():
        try:
            if uid not in _chats:
                _chats[uid] = _make_chat()

            resp  = _chats[uid].send_message(text)
            reply = resp.text or "（無回應，請再試一次）"

            if len(reply) > 1990:
                reply = reply[:1990] + "…"

            await message.reply(reply)

        except Exception as e:
            _chats.pop(uid, None)
            print(f"[ERROR] uid={uid} : {e}")
            await message.reply(
                f"⚠️ 發生錯誤，對話已重置，請再說一次。\n"
                f"```{str(e)[:200]}```"
            )

client.run(DISCORD_TOKEN)
