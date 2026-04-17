"""
林之紘 求職自動化腳本 v3
搜尋 104（即時）、Yourator、CakeResume（直接連結）
同步更新：Google Sheets + Discord Webhook
支援本機執行 & GitHub Actions 雲端執行
"""

import sys, os, ast, time, json, requests
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# ── 設定區 ───────────────────────────────────────────────────────────────────
# 本機執行：直接填值
# GitHub Actions 執行：從環境變數讀取（在 GitHub Secrets 設定）
DISCORD_WEBHOOK  = os.environ.get("DISCORD_WEBHOOK",
    "https://discord.com/api/webhooks/1494594412834062380/vkmFB6S0LV5qVBnUa-l9BP2iRDIjkpVejd12mWaqYJKiIrmJokbY5nlpZkC4hHKTjBF-")
SPREADSHEET_ID   = os.environ.get("SPREADSHEET_ID", "1-jYn4cXTSuNbRrRoDmFWVCLf1rBrpp_1_ZiQRYRJZeY")

# 本機：直接讀取憑證檔案；GitHub Actions：從環境變數讀取
_LOCAL_CREDS = r"C:\Users\abc\Desktop\Claude Code\job-research-493607-55307546c4d3.json"
if os.environ.get("GSHEET_CREDENTIALS"):
    GSHEET_CREDS_JSON = os.environ.get("GSHEET_CREDENTIALS")
elif os.path.exists(_LOCAL_CREDS):
    with open(_LOCAL_CREDS, encoding="utf-8") as _f:
        GSHEET_CREDS_JSON = _f.read()
else:
    GSHEET_CREDS_JSON = ""

SALARY_MIN    = 42000
SCORE_MIN     = 70

SEARCH_KEYWORDS = [
    "社群行銷", "數位行銷", "內容企劃",
    "金融研究", "財經編輯", "品牌行銷", "社群經營",
]

PROFILE = {
    "finance_kw": ["金融","證券","期貨","投資","理財","銀行","保險","基金","財經","finance"],
    "content_kw": ["社群","行銷","媒體","內容","企劃","編輯","youtube","電子報","品牌","數位","marketing","content"],
    "skill_kw":   ["canva","powerpoint","剪映","chatgpt","gemini","ai","社群","youtube",
                   "電子報","活動","行銷","內容","企劃","數位","品牌","ig","facebook","線上行銷"],
}

HEADERS_104 = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0",
    "Referer":    "https://www.104.com.tw/",
    "Accept":     "application/json, text/plain, */*",
}

# ── 適配度計算 ────────────────────────────────────────────────────────────────
def calc_score(title, desc, salary_min):
    text = (title + " " + desc).lower()
    total, parts = 0, []

    edu = 15; total += edu; parts.append(f"學歷{edu}/15")

    lic = 20 if any(k in text for k in PROFILE["finance_kw"]) else \
          12 if any(k in text for k in PROFILE["content_kw"]) else 5
    total += lic; parts.append(f"證照{lic}/20")

    c = sum(1 for k in ["媒體","編輯","社群","行銷","youtube","內容","企劃"] if k in text)
    f = sum(1 for k in ["金融","研究","分析","財經"] if k in text)
    exp = 23 if c >= 3 else 19 if (c >= 2 or f >= 2) else 14 if (c or f) else 8
    total += exp; parts.append(f"經驗{exp}/25")

    skill = min(sum(1 for k in PROFILE["skill_kw"] if k in text) * 3, 20)
    total += skill; parts.append(f"技能{skill}/20")

    ind = 10 if any(k in text for k in PROFILE["finance_kw"]) else \
           7 if any(k in text for k in PROFILE["content_kw"]) else 3
    total += ind; parts.append(f"產業{ind}/10")

    sal = 10 if salary_min >= SALARY_MIN else 5 if salary_min >= 35000 else 0
    total += sal; parts.append(f"薪資{sal}/10")

    return min(total, 100), " | ".join(parts)

# ── 104 搜尋 ──────────────────────────────────────────────────────────────────
def search_104():
    jobs = []
    for kw in SEARCH_KEYWORDS:
        try:
            resp = requests.get(
                "https://www.104.com.tw/jobs/search/api/jobs",
                headers=HEADERS_104,
                params={"keyword": kw, "area": "6001001000", "order": "1",
                        "asc": "0", "page": "1", "mode": "s", "jobsource": "2018indexpoc"},
                timeout=12,
            )
            if resp.status_code != 200:
                print(f"  104 [{kw}] HTTP {resp.status_code}"); time.sleep(1); continue

            raw = resp.json()
            job_list = raw.get("data", [])
            if isinstance(job_list, dict):
                job_list = job_list.get("list", [])
            print(f"  104 [{kw}] {len(job_list)} 筆")

            for job in job_list[:10]:
                sal_low  = int(job.get("salaryLow",  0) or 0)
                sal_high = int(job.get("salaryHigh", 0) or 0)
                if 0 < sal_low < SALARY_MIN:
                    continue

                sal_str = (f"月薪 {sal_low:,}~{sal_high:,}" if sal_low and sal_high
                           else f"月薪 {sal_low:,} 起" if sal_low else "面議")

                link_raw = job.get("link", {})
                if isinstance(link_raw, str):
                    try: link_raw = ast.literal_eval(link_raw)
                    except: link_raw = {}
                job_url = (link_raw.get("job", "") if isinstance(link_raw, dict)
                           else f"https://www.104.com.tw/job/{job.get('jobNo','')}")

                appear = str(job.get("appearDate", ""))
                posted = f"{appear[:4]}-{appear[4:6]}-{appear[6:8]}" if len(appear)==8 \
                         else datetime.now().strftime("%Y-%m-%d")

                title = job.get("jobName", "")
                desc  = job.get("description", "") or job.get("descSnippet", "") or ""
                score, detail = calc_score(title, desc, sal_low or SALARY_MIN)

                if score >= SCORE_MIN:
                    jobs.append({
                        "platform": "104", "company": job.get("custName",""),
                        "title": title, "salary": sal_str, "salary_min": sal_low,
                        "url": job_url, "posted_date": posted,
                        "location": job.get("jobAddrNoDesc","台北市"),
                        "score": score, "details": detail, "status": "待投遞",
                    })
            time.sleep(1.5)
        except Exception as e:
            print(f"  104 [{kw}] 錯誤: {e}")
    return jobs

# ── Yourator 直接搜尋連結 ────────────────────────────────────────────────────
def search_yourator():
    jobs = []
    for kw in SEARCH_KEYWORDS[:5]:
        enc = requests.utils.quote(kw)
        url = f"https://www.yourator.co/jobs?term={enc}&location%5B%5D=%E5%8F%B0%E5%8C%97%E5%B8%82"
        jobs.append({
            "platform": "Yourator", "company": "點連結手動瀏覽",
            "title": f"搜尋：{kw}", "salary": "請手動篩選", "salary_min": SALARY_MIN,
            "url": url, "posted_date": datetime.now().strftime("%Y-%m-%d"),
            "location": "台北市", "score": 75,
            "details": "Yourator 直接搜尋連結｜API 不開放，請點連結手動查看", "status": "待確認",
        })
    return jobs

# ── CakeResume 說明 ──────────────────────────────────────────────────────────
# CakeResume 職缺為 JavaScript 動態渲染，無法程式化抓取
# 提供直接篩選連結供手動查看
def search_cakeresume():
    jobs = []
    keywords_cake = ["社群行銷", "數位行銷", "內容企劃", "財經編輯", "品牌行銷"]
    for kw in keywords_cake:
        enc = requests.utils.quote(kw)
        url = (f"https://www.cakeresume.com/jobs?q={enc}"
               f"&location=Taipei+City&salary_type=monthly&salary_min=42000")
        jobs.append({
            "platform": "CakeResume", "company": "點連結手動瀏覽",
            "title": f"搜尋：{kw}", "salary": "請手動篩選≥42,000", "salary_min": SALARY_MIN,
            "url": url, "posted_date": datetime.now().strftime("%Y-%m-%d"),
            "location": "台北市", "score": 75,
            "details": "CakeResume 職缺為動態載入，無法自動抓取｜請點連結手動篩選薪資≥42,000", "status": "待確認",
        })
    return jobs

# ── Google Sheets 更新 ─────────────────────────────────────────────────────────
def update_google_sheet(jobs):
    if not SPREADSHEET_ID or not GSHEET_CREDS_JSON:
        print("  Google Sheets 未設定，略過")
        return None

    try:
        import gspread
        from google.oauth2.service_account import Credentials

        creds_dict = json.loads(GSHEET_CREDS_JSON)
        scopes = ["https://spreadsheets.google.com/feeds",
                  "https://www.googleapis.com/auth/drive"]
        creds = Credentials.from_service_account_info(creds_dict, scopes=scopes)
        gc = gspread.authorize(creds)
        sh = gc.open_by_key(SPREADSHEET_ID)

        # ── 工作表1：職缺清單 ──────────────────────────────────────────────────
        try:
            ws = sh.worksheet("職缺清單")
        except gspread.exceptions.WorksheetNotFound:
            ws = sh.add_worksheet(title="職缺清單", rows=500, cols=12)

        # 讀取現有狀態（保留用戶填寫的投遞狀態）
        existing = {}
        try:
            records = ws.get_all_records()
            for rec in records:
                key = f"{rec.get('公司名稱','')}|{rec.get('職位名稱','')}"
                if key:
                    existing[key] = {
                        "status": rec.get("投遞狀態", "待投遞"),
                        "note":   rec.get("備注", ""),
                    }
        except: pass

        # 標題列
        headers = ["平台","公司名稱","職位名稱","薪資範圍","職缺連結",
                   "刊登日期","地點","適配度","評分說明","投遞狀態","備注","最後更新"]
        ws.clear()
        ws.update(values=[headers], range_name="A1")

        # 格式化標題（粗體 + 背景色）
        ws.format("A1:L1", {
            "backgroundColor": {"red": 0.12, "green": 0.22, "blue": 0.39},
            "textFormat": {"bold": True, "foregroundColor": {"red":1,"green":1,"blue":1}},
            "horizontalAlignment": "CENTER",
        })

        # 資料列
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
        rows = []
        for job in jobs:
            key = f"{job['company']}|{job['title']}"
            prev = existing.get(key, {})
            sc = job["score"]
            sc_label = ("★★★ " if sc >= 85 else "★★ " if sc >= 70 else "★ ") + f"{sc}分"
            # 超連結格式：=HYPERLINK("url","點擊查看")
            link_formula = f'=HYPERLINK("{job["url"]}","點擊查看")' if job["url"] else ""
            rows.append([
                job["platform"],
                job["company"],
                job["title"],
                job["salary"],
                link_formula,
                job["posted_date"],
                job["location"],
                sc_label,
                job["details"],
                prev.get("status", job.get("status","待投遞")),
                prev.get("note", ""),
                now_str,
            ])

        if rows:
            ws.update(values=rows, range_name=f"A2:L{len(rows)+1}", value_input_option="USER_ENTERED")

        # 凍結首列
        sh.batch_update({"requests": [{"updateSheetProperties": {
            "properties": {"sheetId": ws.id, "gridProperties": {"frozenRowCount": 1}},
            "fields": "gridProperties.frozenRowCount"
        }}]})

        # 適配度欄顏色標示
        for i, job in enumerate(jobs, 2):
            sc = job["score"]
            if sc >= 85:
                color = {"red": 0.78, "green": 0.94, "blue": 0.80}   # 綠
            elif sc >= 70:
                color = {"red": 1.0,  "green": 0.92, "blue": 0.61}   # 黃
            else:
                color = {"red": 0.99, "green": 0.89, "blue": 0.84}   # 橘
            ws.format(f"H{i}", {"backgroundColor": color, "textFormat": {"bold": True}})

        # 超連結欄提示
        ws.format("E2:E500", {"textFormat": {"foregroundColor": {"red":0.02,"green":0.39,"blue":0.75}, "underline": True}})

        # ── 工作表2：個人履歷 ─────────────────────────────────────────────────
        try:
            ws_p = sh.worksheet("個人履歷")
        except gspread.exceptions.WorksheetNotFound:
            ws_p = sh.add_worksheet(title="個人履歷", rows=20, cols=3)
            profile_data = [
                ["欄位","內容"],
                ["姓名","林之紘"],
                ["學歷","國立政治大學 國際貿易系（2024畢業）"],
                ["現職","金融研究編輯暨社群經營（門G就真的）"],
                ["證照","金融市場常規照 / 證券商營業員 / 期貨商營業員"],
                ["語言","多益 TOEIC 850"],
                ["技能","Canva, PowerPoint, 剪映, ChatGPT, Gemini, 社群行銷, YouTube製作, 電子報, 活動策劃"],
                ["求職條件","月薪≥42,000 | 台北市 | 全職"],
                ["目標職類","金融研究、社群行銷、數位行銷、內容企劃、財經編輯"],
                ["最後更新", now_str],
            ]
            ws_p.update("A1", profile_data)
            ws_p.format("A1:B1", {"textFormat": {"bold": True},
                "backgroundColor": {"red":0.12,"green":0.22,"blue":0.39},
                "textFormat": {"bold":True,"foregroundColor":{"red":1,"green":1,"blue":1}}})

        sheet_url = f"https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}"
        print(f"  Google Sheets 更新完成：{sheet_url}")
        return sheet_url

    except ImportError:
        print("  安裝 gspread 中...")
        os.system("pip install gspread google-auth -q")
        print("  請重新執行腳本")
        return None
    except Exception as e:
        print(f"  Google Sheets 錯誤: {e}")
        return None

# ── Discord 推送 ──────────────────────────────────────────────────────────────
def send_discord(jobs, sheet_url, run_time):
    if not DISCORD_WEBHOOK:
        return

    top5 = [j for j in jobs if j["platform"] == "104"][:5]
    total_104 = len([j for j in jobs if j["platform"] == "104"])
    top_score = top5[0]["score"] if top5 else 0

    lines = [
        f"**林之紘 每日求職更新** {run_time}",
        f"找到 **{total_104}** 個104符合職缺（薪資≥42,000｜台北市）",
        "",
        "**今日 Top 5 推薦：**",
    ]

    for i, j in enumerate(top5, 1):
        star = "★★★" if j["score"] >= 85 else "★★"
        lines.append(f"**{i}. {star} {j['title']}**")
        lines.append(f"　　公司：{j['company']}")
        lines.append(f"　　薪資：{j['salary']}　適配度：{j['score']}分")
        lines.append(f"　　{j['url']}")
        lines.append("")

    if sheet_url:
        lines.append(f"**完整職缺清單（Google Sheet）：**")
        lines.append(sheet_url)
    else:
        enc = requests.utils.quote("社群行銷")
        lines.append(f"Yourator: https://www.yourator.co/jobs?term={enc}&location%5B%5D=%E5%8F%B0%E5%8C%97%E5%B8%82")

    try:
        r = requests.post(DISCORD_WEBHOOK, json={"content": "\n".join(lines)}, timeout=10)
        print(f"  Discord 推送：{'成功' if r.status_code == 204 else f'失敗 {r.status_code}'}")
    except Exception as e:
        print(f"  Discord 推送錯誤: {e}")

# ── 主程式 ────────────────────────────────────────────────────────────────────
def main():
    run_time = datetime.now().strftime("%Y-%m-%d %H:%M")
    print("=" * 55)
    print(f"  林之紘 求職自動搜尋  {run_time}")
    print("=" * 55)

    print("\n[1/3] 搜尋 104.com.tw...")
    jobs_104 = search_104()
    print(f"  => {len(jobs_104)} 個符合職缺")

    print("\n[2/3] 建立 Yourator / CakeResume 連結...")
    jobs_you  = search_yourator()
    jobs_cake = search_cakeresume()

    all_jobs = jobs_104 + jobs_you + jobs_cake
    seen, unique = set(), []
    for j in all_jobs:
        k = f"{j['company']}|{j['title']}"
        if k not in seen:
            seen.add(k); unique.append(j)
    unique.sort(key=lambda x: x["score"], reverse=True)

    print(f"\n合計 {len(unique)} 筆（不重複）")
    print("\nTop 5：")
    for i, j in enumerate(unique[:5], 1):
        print(f"  {i}. [{j['platform']}] {j['company']} - {j['title']} | {j['score']}分 | {j['salary']}")

    print("\n[3/3] 更新 Google Sheets...")
    sheet_url = update_google_sheet(unique)

    print("\n[4/4] 推送 Discord...")
    send_discord(unique, sheet_url, run_time)

    print("\n" + "=" * 55)
    print("完成！")
    print("=" * 55)

if __name__ == "__main__":
    main()
