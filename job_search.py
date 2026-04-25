"""
林之紘 求職自動化腳本 v5
- 104：API 直接抓取
- Yourator：Playwright 瀏覽器抓取
- LinkedIn：Guest API 抓取（不需登入）
- Google Sheets 同步 + Discord Webhook 推送
"""

import sys, os, ast, time, json, re, requests
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# ── 設定區 ────────────────────────────────────────────────────────────────────
DISCORD_WEBHOOK = os.environ.get("DISCORD_WEBHOOK",
    "https://discord.com/api/webhooks/1494594412834062380/vkmFB6S0LV5qVBnUa-l9BP2iRDIjkpVejd12mWaqYJKiIrmJokbY5nlpZkC4hHKTjBF-")
SPREADSHEET_ID  = os.environ.get("SPREADSHEET_ID", "1-jYn4cXTSuNbRrRoDmFWVCLf1rBrpp_1_ZiQRYRJZeY")

_LOCAL_CREDS = r"C:\Users\abc\Desktop\Claude Code\job-research-493607-55307546c4d3.json"
if os.environ.get("GSHEET_CREDENTIALS"):
    GSHEET_CREDS_JSON = os.environ.get("GSHEET_CREDENTIALS")
elif os.path.exists(_LOCAL_CREDS):
    with open(_LOCAL_CREDS, encoding="utf-8") as _f:
        GSHEET_CREDS_JSON = _f.read()
else:
    GSHEET_CREDS_JSON = ""

# ── 讀取 config.json（Bot 可動態修改此檔案）────────────────────────────────
def _load_config():
    config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    if os.path.exists(config_path):
        with open(config_path, encoding="utf-8") as f:
            return json.load(f)
    return {}

_cfg = _load_config()

SALARY_MIN   = _cfg.get("salary_min", 42000)
SCORE_MIN    = _cfg.get("score_min", 70)
KEYWORDS_104 = _cfg.get("keywords_104", ["社群行銷","數位行銷","內容企劃","金融研究","財經編輯","品牌行銷","社群經營"])
KEYWORDS_YOU = _cfg.get("keywords_yourator", ["社群行銷","數位行銷","內容企劃","品牌行銷","財經"])
KEYWORDS_LI  = _cfg.get("keywords_linkedin", [
    "social media marketing", "digital marketing", "content marketing",
    "brand marketing", "financial research", "content creator",
])

# ── 工作年資篩選設定 ─────────────────────────────────────────────────────────
# 104 period 值：0=不拘, 1=不拘(另一形式), 2=1年以下, 3=1~3年, 4=3~5年, 5=5~10年, 6=10年以上
EXP_PERIODS_104   = set(_cfg.get("exp_periods_104", [0, 1, 2, 3]))
EXP_KW_ALLOW      = [k.lower() for k in _cfg.get("exp_keywords_allow", [
    "無經驗", "不拘", "不限", "應屆", "1年以下", "一年以下",
    "1~3年", "1-3年", "一至三年", "三年以下", "3年以下",
])]
EXP_KW_DENY       = [k.lower() for k in _cfg.get("exp_keywords_deny", [
    "3年以上", "三年以上", "5年以上", "五年以上", "10年", "十年",
    "資深", "senior", "manager", "lead", "director", "head of",
])]

def _check_exp_text(title: str, desc: str) -> bool:
    """
    對 Yourator / LinkedIn 文字做年資判斷。
    回傳 True = 符合（可以應徵），False = 排除。
    優先順序：deny > allow > 預設通過。
    """
    text = (title + " " + desc).lower()
    # 有明確排除詞 → 過濾掉
    if any(k in text for k in EXP_KW_DENY):
        return False
    # 有明確允許詞 → 保留（不需再判斷）
    if any(k in text for k in EXP_KW_ALLOW):
        return True
    # 沒有任何年資關鍵字 → 預設保留（無資訊不過濾）
    return True

PROFILE = {
    "finance_kw": ["金融","證券","期貨","投資","理財","銀行","保險","基金","財經","finance"],
    "content_kw": ["社群","行銷","媒體","內容","企劃","編輯","youtube","電子報","品牌","數位","marketing","content"],
    "skill_kw":   ["canva","powerpoint","剪映","chatgpt","gemini","ai","社群","youtube",
                   "電子報","活動","行銷","內容","企劃","數位","品牌","ig","facebook"],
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

    c = sum(1 for k in ["媒體","編輯","社群","行銷","youtube","內容","企劃",
                        "media","editor","social","marketing","content","brand","creator","digital"] if k in text)
    f = sum(1 for k in ["金融","研究","分析","財經","finance","financial","research","analyst"] if k in text)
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

def _parse_salary_str(s):
    """從薪資字串取出最低月薪（整數）"""
    if not s: return 0
    nums = re.findall(r"\d[\d,]*", s.replace(",",""))
    if not nums: return 0
    val = int(nums[0])
    if val > 500000: val = val // 12  # 年薪換算
    return val

# ── 104 搜尋 ──────────────────────────────────────────────────────────────────
def search_104():
    jobs = []
    for kw in KEYWORDS_104:
        try:
            resp = requests.get(
                "https://www.104.com.tw/jobs/search/api/jobs",
                headers=HEADERS_104,
                params={"keyword": kw, "area": "6001001000", "order": "1",
                        "asc": "0", "page": "1", "mode": "s", "jobsource": "2018indexpoc"},
                timeout=12,
            )
            if resp.status_code != 200:
                time.sleep(1); continue

            raw = resp.json()
            job_list = raw.get("data", [])
            if isinstance(job_list, dict):
                job_list = job_list.get("list", [])
            print(f"  104 [{kw}] 第1頁 {len(job_list)} 筆")

            for job in job_list[:25]:
                # ── 工作年資篩選（104 period 欄位）──────────────────────
                period = int(job.get("period", 0) or 0)
                if period not in EXP_PERIODS_104:
                    continue

                sal_low  = int(job.get("salaryLow",  0) or 0)
                sal_high = int(job.get("salaryHigh", 0) or 0)
                if 0 < sal_low < SALARY_MIN: continue

                sal_str = (f"月薪 {sal_low:,}~{sal_high:,}" if sal_low and sal_high
                           else f"月薪 {sal_low:,} 起" if sal_low else "面議")

                link_raw = job.get("link", {})
                if isinstance(link_raw, str):
                    try: link_raw = ast.literal_eval(link_raw)
                    except: link_raw = {}
                job_url = link_raw.get("job", "") if isinstance(link_raw, dict) else ""
                if not job_url:
                    job_url = f"https://www.104.com.tw/job/{job.get('jobNo','')}"

                appear = str(job.get("appearDate", ""))
                posted = f"{appear[:4]}-{appear[4:6]}-{appear[6:8]}" if len(appear)==8 \
                         else datetime.now().strftime("%Y-%m-%d")

                title = job.get("jobName", "")
                desc  = job.get("description", "") or job.get("descSnippet", "") or ""
                score, detail = calc_score(title, desc, sal_low or SALARY_MIN)

                if score >= SCORE_MIN:
                    jobs.append({
                        "platform": "104",
                        "company":  job.get("custName", ""),
                        "title":    title,
                        "salary":   sal_str,
                        "salary_min": sal_low,
                        "url":      job_url,
                        "posted_date": posted,
                        "location": job.get("jobAddrNoDesc", "台北市"),
                        "score":    score,
                        "details":  detail,
                        "status":   "待投遞",
                    })
            # 第2頁
            try:
                resp2 = requests.get(
                    "https://www.104.com.tw/jobs/search/api/jobs",
                    headers=HEADERS_104,
                    params={"keyword": kw, "area": "6001001000", "order": "1",
                            "asc": "0", "page": "2", "mode": "s", "jobsource": "2018indexpoc"},
                    timeout=12,
                )
                if resp2.status_code == 200:
                    raw2 = resp2.json()
                    job_list2 = raw2.get("data", [])
                    if isinstance(job_list2, dict):
                        job_list2 = job_list2.get("list", [])
                    print(f"  104 [{kw}] 第2頁 {len(job_list2)} 筆")
                    for job in job_list2[:25]:
                        # ── 工作年資篩選 ──────────────────────────────
                        period = int(job.get("period", 0) or 0)
                        if period not in EXP_PERIODS_104:
                            continue

                        sal_low  = int(job.get("salaryLow",  0) or 0)
                        sal_high = int(job.get("salaryHigh", 0) or 0)
                        if 0 < sal_low < SALARY_MIN: continue

                        sal_str = (f"月薪 {sal_low:,}~{sal_high:,}" if sal_low and sal_high
                                   else f"月薪 {sal_low:,} 起" if sal_low else "面議")

                        link_raw = job.get("link", {})
                        if isinstance(link_raw, str):
                            try: link_raw = ast.literal_eval(link_raw)
                            except: link_raw = {}
                        job_url = link_raw.get("job", "") if isinstance(link_raw, dict) else ""
                        if not job_url:
                            job_url = f"https://www.104.com.tw/job/{job.get('jobNo','')}"

                        appear = str(job.get("appearDate", ""))
                        posted = f"{appear[:4]}-{appear[4:6]}-{appear[6:8]}" if len(appear)==8 \
                                 else datetime.now().strftime("%Y-%m-%d")

                        title = job.get("jobName", "")
                        desc  = job.get("description", "") or job.get("descSnippet", "") or ""
                        score, detail = calc_score(title, desc, sal_low or SALARY_MIN)

                        if score >= SCORE_MIN:
                            jobs.append({
                                "platform": "104",
                                "company":  job.get("custName", ""),
                                "title":    title,
                                "salary":   sal_str,
                                "salary_min": sal_low,
                                "url":      job_url,
                                "posted_date": posted,
                                "location": job.get("jobAddrNoDesc", "台北市"),
                                "score":    score,
                                "details":  detail,
                                "status":   "待投遞",
                            })
            except Exception as e2:
                print(f"  104 [{kw}] 第2頁錯誤: {e2}")

            time.sleep(1.5)
        except Exception as e:
            print(f"  104 [{kw}] 錯誤: {e}")
    return jobs

# ── LinkedIn 搜尋（Guest API，不需登入）──────────────────────────────────────
def search_linkedin():
    jobs = []
    seen = set()
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8",
    }
    for kw in KEYWORDS_LI:
        try:
            r = requests.get(
                "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search",
                headers=headers,
                params={"keywords": kw, "location": "Taipei, Taiwan", "f_TPR": "r604800", "start": 0},
                timeout=15,
            )
            if r.status_code != 200 or len(r.text) < 200:
                time.sleep(1); continue

            html = r.text
            job_ids   = re.findall(r'data-entity-urn="[^"]*jobPosting:(\d+)"', html)
            titles    = re.findall(r'class="base-search-card__title"[^>]*>\s*(.*?)\s*</h3>', html, re.DOTALL)
            companies = re.findall(r'class="base-search-card__subtitle"[^>]*>.*?<a[^>]*>\s*(.*?)\s*</a>', html, re.DOTALL)
            locations = re.findall(r'class="job-search-card__location"[^>]*>\s*(.*?)\s*</span>', html, re.DOTALL)
            dates     = re.findall(r'<time[^>]*datetime="([^"]+)"', html)

            print(f"  LinkedIn [{kw}] {len(job_ids)} 筆")

            for i, jid in enumerate(job_ids):
                if jid in seen: continue
                seen.add(jid)

                title   = re.sub(r'\s+', ' ', titles[i]).strip()   if i < len(titles)    else ""
                company = re.sub(r'\s+', ' ', companies[i]).strip() if i < len(companies) else ""
                loc     = re.sub(r'\s+', ' ', locations[i]).strip() if i < len(locations) else "台北市"
                posted  = dates[i][:10] if i < len(dates) else datetime.now().strftime("%Y-%m-%d")
                # 解碼 HTML entities
                title   = title.replace("&amp;","&").replace("&#39;","'")
                company = company.replace("&amp;","&").replace("&#39;","'")
                job_url = f"https://www.linkedin.com/jobs/view/{jid}/"

                if not title or len(title) < 3: continue

                score, detail = calc_score(title, kw, SALARY_MIN)
                if score >= SCORE_MIN and _check_exp_text(title, kw):
                    jobs.append({
                        "platform":    "LinkedIn",
                        "company":     company or "（見連結）",
                        "title":       title,
                        "salary":      "見職缺說明",
                        "salary_min":  SALARY_MIN,
                        "url":         job_url,
                        "posted_date": posted,
                        "location":    loc,
                        "score":       score,
                        "details":     detail,
                        "status":      "待投遞",
                    })
            time.sleep(2)
        except Exception as e:
            print(f"  LinkedIn [{kw}] 錯誤: {e}")

    return jobs


# ── Playwright 瀏覽器抓取（Yourator）────────────────────────────────────────
def _playwright_scrape():
    """用 Playwright 抓 Yourator 的真實職缺"""
    yourator_jobs = []

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("  安裝 Playwright...")
        os.system("pip install playwright -q && python -m playwright install chromium --with-deps")
        from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox","--disable-dev-shm-usage"])
        ctx = browser.new_context(
            locale="zh-TW",
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"
        )
        page = ctx.new_page()

        # ── Yourator ────────────────────────────────────────────────────────
        print("  Yourator 瀏覽器抓取...")
        seen_you = set()
        for kw in KEYWORDS_YOU:
            try:
                enc = requests.utils.quote(kw)
                url = f"https://www.yourator.co/jobs?term={enc}&location%5B%5D=%E5%8F%B0%E5%8C%97%E5%B8%82"
                page.goto(url, wait_until="networkidle", timeout=25000)
                page.wait_for_timeout(2000)

                links = page.query_selector_all('a[href*="/companies/"][href*="/jobs/"]')
                for link in links[:30]:
                    href = link.get_attribute("href") or ""
                    if not href or href in seen_you: continue
                    seen_you.add(href)
                    full_url = f"https://www.yourator.co{href}" if href.startswith("/") else href

                    try:
                        card = link.query_selector("xpath=ancestor::article") or \
                               link.query_selector("xpath=ancestor::li") or \
                               link.query_selector("xpath=ancestor::div[@class]")
                        title   = (link.inner_text() or "").strip()[:80]
                        company = ""
                        salary  = "面議"
                        if card:
                            card_text = card.inner_text()
                            lines = [l.strip() for l in card_text.split("\n") if l.strip()]
                            if len(lines) >= 2:
                                company = lines[0][:50] if lines[0] != title else (lines[1][:50] if len(lines)>1 else "")
                            # 薪資：只抓含「萬」或「K」的格式，避免誤抓年薪
                            sal_match = re.search(
                                r'NT\$\s*[\d,]+(?:\s*[~～]\s*[\d,]+)?\s*(?:/月|月薪)?|'
                                r'[\d]+萬\s*[~～]\s*[\d]+萬|'
                                r'[\d]+K\s*[~～]\s*[\d]+K',
                                card_text, re.IGNORECASE)
                            if sal_match:
                                salary = sal_match.group(0).strip()[:30]
                    except:
                        title = href.split("/jobs/")[-1][:50]
                        company = href.split("/companies/")[1].split("/")[0][:40]
                        salary  = "面議"

                    if not title or len(title) < 2: continue

                    sal_min = _parse_salary_str(salary) if salary != "面議" else SALARY_MIN
                    # 避免誤把年薪當月薪：超過 20 萬視為異常，設為面議
                    if sal_min > 200000:
                        salary = "面議"
                        sal_min = SALARY_MIN

                    score, detail = calc_score(title, kw, sal_min)
                    if score >= SCORE_MIN and _check_exp_text(title, kw):
                        yourator_jobs.append({
                            "platform":    "Yourator",
                            "company":     company or "（見連結）",
                            "title":       title,
                            "salary":      salary,
                            "salary_min":  sal_min,
                            "url":         full_url,
                            "posted_date": datetime.now().strftime("%Y-%m-%d"),
                            "location":    "台北市",
                            "score":       score,
                            "details":     detail,
                            "status":      "待投遞",
                        })
            except Exception as e:
                print(f"    Yourator [{kw}] 錯誤: {e}")

        print(f"  Yourator 取得 {len(yourator_jobs)} 筆")
        browser.close()

    return yourator_jobs

# ── Google Sheets 更新 ─────────────────────────────────────────────────────────
def update_google_sheet(jobs):
    if not SPREADSHEET_ID or not GSHEET_CREDS_JSON:
        print("  Google Sheets 未設定，略過")
        return None, set(), [], 0

    try:
        import gspread
        from google.oauth2.service_account import Credentials

        creds_dict = json.loads(GSHEET_CREDS_JSON)
        scopes = ["https://spreadsheets.google.com/feeds",
                  "https://www.googleapis.com/auth/drive"]
        creds = Credentials.from_service_account_info(creds_dict, scopes=scopes)
        gc = gspread.authorize(creds)
        sh = gc.open_by_key(SPREADSHEET_ID)

        try:
            ws = sh.worksheet("職缺清單")
        except gspread.exceptions.WorksheetNotFound:
            ws = sh.add_worksheet(title="職缺清單", rows=500, cols=12)

        # ── 讀取封存名單（永久不再顯示的職缺）──────────────────────────
        EXCLUDED_STATUSES = {"不適合", "已投遞", "不感興趣"}
        try:
            ws_archive = sh.worksheet("封存")
        except gspread.exceptions.WorksheetNotFound:
            ws_archive = sh.add_worksheet(title="封存", rows=1000, cols=3)
            ws_archive.update(values=[["職缺Key","封存原因","封存時間"]], range_name="A1")

        try:
            archive_keys = set(ws_archive.col_values(1)[1:])  # 跳過標題
        except:
            archive_keys = set()

        # ── 讀取現有狀態，找出新增的「不適合/已投遞」──────────────────
        existing = {}
        newly_excluded = []
        try:
            records = ws.get_all_records()
            now_str_exc = datetime.now().strftime("%Y-%m-%d %H:%M")
            for rec in records:
                key = f"{rec.get('平台','')}|{rec.get('公司名稱','')}|{rec.get('職位名稱','')}"
                if not key: continue
                status = rec.get("投遞狀態", "待投遞")
                existing[key] = {"status": status, "note": rec.get("備注", "")}
                if status in EXCLUDED_STATUSES and key not in archive_keys:
                    newly_excluded.append([key, status, now_str_exc])
        except: pass

        # 把新封存的職缺寫進封存tab
        if newly_excluded:
            ws_archive.append_rows(newly_excluded)
            for row in newly_excluded:
                archive_keys.add(row[0])
            print(f"  封存 {len(newly_excluded)} 筆職缺（{', '.join(r[1] for r in newly_excluded[:3])}）")

        # ── 過濾掉封存名單中的職缺 ────────────────────────────────────
        active_jobs = [j for j in jobs
                       if f"{j['platform']}|{j['company']}|{j['title']}" not in archive_keys]
        print(f"  封存過濾後：{len(active_jobs)}/{len(jobs)} 筆")

        # ── 讀取「已通知」清單（#1 只推送新職缺）────────────────────
        try:
            ws_notified = sh.worksheet("已通知")
        except gspread.exceptions.WorksheetNotFound:
            ws_notified = sh.add_worksheet(title="已通知", rows=3000, cols=2)
            ws_notified.update(values=[["職缺Key", "通知時間"]], range_name="A1")
        try:
            notified_keys = set(ws_notified.col_values(1)[1:])  # 跳過標題
        except:
            notified_keys = set()

        # 僅計算這次新出現的職缺
        new_jobs = [j for j in active_jobs
                    if f"{j['platform']}|{j['company']}|{j['title']}" not in notified_keys]
        print(f"  新職缺：{len(new_jobs)} 筆（歷史已通知 {len(notified_keys)} 筆）")

        headers = ["平台","公司名稱","職位名稱","薪資範圍","職缺連結",
                   "刊登日期","地點","適配度","投遞狀態","備注","最後更新"]
        ws.clear()
        ws.update(values=[headers], range_name="A1")
        ws.format("A1:K1", {
            "backgroundColor": {"red": 0.12, "green": 0.22, "blue": 0.39},
            "textFormat": {"bold": True, "foregroundColor": {"red":1,"green":1,"blue":1}},
            "horizontalAlignment": "CENTER",
        })

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
        rows = []
        for job in active_jobs:
            key = f"{job['platform']}|{job['company']}|{job['title']}"
            prev = existing.get(key, {})
            sc = job["score"]
            sc_label = ("★★★ " if sc >= 85 else "★★ " if sc >= 70 else "★ ") + f"{sc}分"
            rows.append([
                job["platform"],
                job["company"],
                job["title"],
                job["salary"],
                job["url"],
                job["posted_date"],
                job["location"],
                sc_label,
                prev.get("status", job.get("status","待投遞")),
                prev.get("note", ""),
                now_str,
            ])

        if rows:
            ws.update(values=rows, range_name=f"A2:K{len(rows)+1}")
            # URL 欄設為可點擊格式
            ws.format(f"E2:E{len(rows)+1}", {
                "textFormat": {
                    "foregroundColor": {"red": 0.02, "green": 0.39, "blue": 0.75},
                    "underline": True
                }
            })

        # 凍結首列 + 投遞狀態下拉選單
        sh.batch_update({"requests": [
            # 凍結首列
            {"updateSheetProperties": {
                "properties": {"sheetId": ws.id, "gridProperties": {"frozenRowCount": 1}},
                "fields": "gridProperties.frozenRowCount"
            }},
            # J欄（投遞狀態）下拉選單
            {"setDataValidation": {
                "range": {
                    "sheetId": ws.id,
                    "startRowIndex": 1, "endRowIndex": 500,
                    "startColumnIndex": 9, "endColumnIndex": 10
                },
                "rule": {
                    "condition": {
                        "type": "ONE_OF_LIST",
                        "values": [
                            {"userEnteredValue": "待投遞"},
                            {"userEnteredValue": "已投遞"},
                            {"userEnteredValue": "不適合"},
                            {"userEnteredValue": "不感興趣"},
                        ]
                    },
                    "showCustomUi": True,
                    "strict": False
                }
            }}
        ]})

        # 適配度欄顏色
        for i, job in enumerate(active_jobs, 2):
            sc = job["score"]
            color = ({"red": 0.78, "green": 0.94, "blue": 0.80} if sc >= 85
                     else {"red": 1.0, "green": 0.92, "blue": 0.61} if sc >= 70
                     else {"red": 0.99, "green": 0.89, "blue": 0.84})
            ws.format(f"H{i}", {"backgroundColor": color, "textFormat": {"bold": True}})

        # ── 把新職缺記錄到「已通知」(#1) ─────────────────────────────
        if new_jobs:
            notify_time = datetime.now().strftime("%Y-%m-%d %H:%M")
            notify_rows = [[f"{j['platform']}|{j['company']}|{j['title']}", notify_time]
                           for j in new_jobs]
            ws_notified.append_rows(notify_rows)

        # ── 計算「待投遞」總數（#9）──────────────────────────────────
        pending_count = sum(
            1 for j in active_jobs
            if existing.get(
                f"{j['platform']}|{j['company']}|{j['title']}", {}
            ).get("status", "待投遞") == "待投遞"
        )

        sheet_url = f"https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}"
        print(f"  Google Sheets 更新完成：{len(active_jobs)} 筆（新增 {len(new_jobs)} 筆，待投遞 {pending_count} 筆）")
        return sheet_url, archive_keys, new_jobs, pending_count

    except Exception as e:
        print(f"  Google Sheets 錯誤: {e}")
        return None, set(), [], 0

# ── Discord 推送 ──────────────────────────────────────────────────────────────
def send_discord(new_jobs, sheet_url, run_time, pending_count=0):
    """只推送 new_jobs（本次新出現的職缺），並顯示統計數字。"""
    if not DISCORD_WEBHOOK: return

    # 若無新職缺，只發簡短提醒
    if not new_jobs:
        lines = [
            f"**林之紘 求職更新** {run_time}",
            f"✅ 本次搜尋無新增職缺｜待投遞中：{pending_count} 筆",
        ]
        if sheet_url:
            lines.append(f"**完整清單（Google Sheet）：** {sheet_url}")
        try:
            requests.post(DISCORD_WEBHOOK, json={"content": "\n".join(lines)}, timeout=10)
        except: pass
        return

    count_104 = len([j for j in new_jobs if j["platform"] == "104"])
    count_you  = len([j for j in new_jobs if j["platform"] == "Yourator"])
    count_li   = len([j for j in new_jobs if j["platform"] == "LinkedIn"])

    # Top 5：先104再其他，取最高分
    top5 = sorted(new_jobs, key=lambda x: x["score"], reverse=True)[:5]

    lines = [
        f"**林之紘 求職更新** {run_time}",
        f"🆕 **本次新增：{len(new_jobs)} 筆** ｜ 待投遞中：{pending_count} 筆",
        f"104：{count_104}筆 ｜ Yourator：{count_you}筆 ｜ LinkedIn：{count_li}筆",
        "",
        "**Top 5 推薦（新職缺）：**",
    ]
    for i, j in enumerate(top5, 1):
        star = "★★★" if j["score"] >= 85 else "★★"
        lines += [
            f"**{i}. {star} {j['title']}** — {j['company']}",
            f"　薪資：{j['salary']}　適配：{j['score']}分",
            f"　<{j['url']}>",
            "",
        ]
    if sheet_url:
        lines.append(f"**完整清單（Google Sheet）：** {sheet_url}")

    try:
        r = requests.post(DISCORD_WEBHOOK, json={"content": "\n".join(lines)}, timeout=10)
        print(f"  Discord 推送：{'成功' if r.status_code == 204 else f'失敗 {r.status_code}'}")
    except Exception as e:
        print(f"  Discord 錯誤: {e}")

# ── 主程式 ────────────────────────────────────────────────────────────────────
def main():
    run_time = datetime.now().strftime("%Y-%m-%d %H:%M")
    print("=" * 55)
    print(f"  林之紘 求職自動搜尋 v5  {run_time}")
    print("=" * 55)

    print("\n[1/3] 搜尋 104.com.tw...")
    jobs_104 = search_104()
    print(f"  => {len(jobs_104)} 個符合職缺")

    print("\n[2/3] Yourator（瀏覽器抓取）+ LinkedIn（API）...")
    jobs_you = _playwright_scrape()
    jobs_li  = search_linkedin()

    all_jobs = jobs_104 + jobs_you + jobs_li

    # 去重（platform + company + title）
    seen, unique = set(), []
    for j in all_jobs:
        k = f"{j['platform']}|{j['company']}|{j['title']}"
        if k not in seen:
            seen.add(k); unique.append(j)
    unique.sort(key=lambda x: x["score"], reverse=True)

    print(f"\n合計 {len(unique)} 筆（104:{len(jobs_104)} / Yourator:{len(jobs_you)} / LinkedIn:{len(jobs_li)}）")
    print("\nTop 5：")
    for i, j in enumerate(unique[:5], 1):
        print(f"  {i}. [{j['platform']}] {j['company']} — {j['title']} | {j['score']}分")

    print("\n[3/3] 更新 Google Sheets + Discord...")
    sheet_url, archive_keys, new_jobs, pending_count = update_google_sheet(unique)
    # 只推送本次新出現的職缺 (#1)，附上統計數字 (#9)
    send_discord(new_jobs, sheet_url, run_time, pending_count)

    print("\n" + "=" * 55)
    print(f"完成！共 {len(unique)} 筆職缺")
    print("=" * 55)

if __name__ == "__main__":
    main()
