# 林之紘 求職自動化系統 — 開發記錄

## 個人背景
- 姓名：林之紘
- 學歷：國立政治大學 國際貿易系（2024畢業）
- 目標職類：金融研究、社群行銷、數位行銷、內容企劃、財經編輯、品牌行銷
- 薪資門檻：月薪 ≥ NT$42,000
- 工作地點：台北市
- 搜尋平台：104、Yourator、LinkedIn

## GitHub Repo
- URL：https://github.com/jhihhong-1681/job-search
- 分支：master
- 本機路徑：C:\Users\jhihh\job-search

## 系統架構（目前狀態）

```
GitHub Actions（每3天自動執行）
    └─ job_search.py          ← 搜尋104/Yourator/LinkedIn，更新Google Sheets，傳Discord通知

Discord Bot（需要部署到雲端，尚未完成）
    └─ discord_bot.py         ← 用Gemini AI理解指令，透過GitHub API改config.json
```

## 已完成的檔案

| 檔案 | 說明 | 狀態 |
|------|------|------|
| `job_search.py` | 主搜尋腳本 v5（104 API + Yourator Playwright + LinkedIn Guest API） | ✅ 完成 |
| `.github/workflows/daily-job-search.yml` | 每3天自動執行的 GitHub Actions | ✅ 完成且測試成功 |
| `config.json` | 可動態修改的設定檔（薪資門檻、關鍵字等） | ✅ 完成 |
| `discord_bot.py` | Discord AI 助理 Bot（Gemini 1.5 Flash） | ✅ 程式碼完成，待部署 |
| `Procfile` | 雲端主機啟動指令 | ✅ 完成 |
| `requirements.txt` | 套件清單（含 discord.py、google-generativeai） | ✅ 完成 |

## GitHub Secrets 已設定

| Secret 名稱 | 用途 | 狀態 |
|-------------|------|------|
| `DISCORD_WEBHOOK` | 傳送職缺通知到 Discord | ✅ 已設定 |
| `SPREADSHEET_ID` | Google Sheets ID | ✅ 已設定 |
| `GSHEET_CREDENTIALS` | Google Service Account JSON | ✅ 已設定 |
| `GEMINI_API_KEY` | Google Gemini AI API（免費方案） | ✅ 已設定 |
| `DISCORD_BOT_TOKEN` | Discord Bot Token | ❌ 尚未設定 |
| `GH_PAT` | GitHub Personal Access Token（Bot改config用） | ❌ 尚未設定 |

## 尚未完成的步驟（下次繼續從這裡開始）

### 步驟一：建立 Discord Bot Token
1. 開啟 `discord.com/developers/applications`
2. 點 **New Application** → 取名「求職助理」
3. 左側點 **Bot** → **Reset Token** → 複製 Token
4. 同頁面開啟 **Message Content Intent**
5. 左側 **OAuth2 → URL Generator** → 勾選 `bot` + `Send Messages` + `Read Message History` → 複製網址 → 把 Bot 加進 Discord 伺服器
6. 到 GitHub Secrets 新增 `DISCORD_BOT_TOKEN`

### 步驟二：建立 GitHub Personal Access Token
1. 開啟 `github.com/settings/tokens`
2. **Generate new token (classic)** → 勾選 **repo**（全選）
3. 複製 Token
4. 到 GitHub Secrets 新增 `GH_PAT`

### 步驟三：部署 Bot 到雲端主機（Railway）
1. 開啟 `railway.app` → 用 GitHub 帳號登入
2. **New Project** → **Deploy from GitHub repo** → 選 `jhihhong-1681/job-search`
3. 在 Railway 專案設定中加入環境變數：
   - `DISCORD_BOT_TOKEN`（從 GitHub Secrets 複製）
   - `GEMINI_API_KEY`（從 GitHub Secrets 複製）
   - `GITHUB_TOKEN`（填入步驟二的 GH_PAT 值）
4. **Settings → Deploy** → Start Command 填入 `python discord_bot.py`
5. Deploy → 等待上線

## Discord Bot 功能說明

部署完成後，在 Discord 裡 @ 機器人就能對話：

| 你說的 | Bot 做的事 |
|--------|------------|
| `查看目前設定` | 顯示薪資門檻、關鍵字等 |
| `把薪資門檻改成 50000` | 修改 config.json 並推送到 GitHub |
| `幫104加入『財務分析』關鍵字` | 更新 104 關鍵字列表 |
| `把適配度門檻降低到 60` | 修改最低分數 |
| `立刻搜尋職缺` | 觸發 GitHub Actions 立即執行 |

Bot 做不到的事（會說明原因）：
- 修改搜尋城市（固定台北市，需改程式碼）
- 新增搜尋平台（需改程式碼）
- 查看歷史紀錄（結果在 Google Sheets）

## 適配度評分（滿分100分）

| 維度 | 權重 | 說明 |
|------|------|------|
| 學歷 | 15 | 政大國貿固定滿分 |
| 證照 | 20 | 金融職缺20分，行銷12分 |
| 工作經驗 | 25 | 媒體/內容/行銷關鍵字重疊率 |
| 技能工具 | 20 | Canva/AI/社群/YouTube等 |
| 產業背景 | 10 | 金融→金融=10，→行銷=7 |
| 薪資 | 10 | ≥42,000=10分 |

## 重要帳號資訊
- GitHub：jhihhong-1681
- Google：jhihhong0810@gmail.com
- Discord Webhook：已設定在 GitHub Secrets
- Google Sheets ID：已設定在 GitHub Secrets
