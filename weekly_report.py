"""
林之紘 每週求職週報 v1
- 每週一自動執行（GitHub Actions）
- 從 Google Sheets 讀取投遞狀況
- 送 Discord 週報摘要
"""
import os, json, requests
from datetime import datetime

DISCORD_WEBHOOK   = os.environ.get("DISCORD_WEBHOOK", "")
SPREADSHEET_ID    = os.environ.get("SPREADSHEET_ID", "")
GSHEET_CREDS_JSON = os.environ.get("GSHEET_CREDENTIALS", "")


def get_sheet_data():
    if not GSHEET_CREDS_JSON or not SPREADSHEET_ID:
        return None, None, None, None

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

    by_status: dict = {}
    by_platform: dict = {}
    top_pending = []

    for rec in records:
        status = rec.get("投遞狀態", "待投遞") or "待投遞"
        platform = rec.get("平台", "")
        score_raw = str(rec.get("適配度", "0"))
        # 適配度欄格式可能是 "★★★ 90分"，取數字
        import re
        nums = re.findall(r"\d+", score_raw)
        score = int(nums[0]) if nums else 0

        by_status[status] = by_status.get(status, 0) + 1
        by_platform[platform] = by_platform.get(platform, 0) + 1

        if status == "待投遞":
            top_pending.append({
                "title":   rec.get("職位名稱", ""),
                "company": rec.get("公司名稱", ""),
                "platform": platform,
                "score":   score,
                "url":     rec.get("職缺連結", ""),
                "salary":  rec.get("薪資範圍", ""),
            })

    top_pending.sort(key=lambda x: x["score"], reverse=True)

    # 封存數
    try:
        arc_count = max(0, len(sh.worksheet("封存").col_values(1)) - 1)
    except:
        arc_count = 0

    # 累計已通知數
    try:
        notified_count = max(0, len(sh.worksheet("已通知").col_values(1)) - 1)
    except:
        notified_count = 0

    sheet_url = f"https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}"
    return by_status, by_platform, top_pending, arc_count, notified_count, sheet_url


def send_weekly_report():
    run_time = datetime.now().strftime("%Y-%m-%d")
    try:
        result = get_sheet_data()
        if result[0] is None:
            print("Google Sheets 未設定，略過週報")
            return
        by_status, by_platform, top_pending, arc_count, notified_count, sheet_url = result
    except Exception as e:
        print(f"讀取 Sheets 失敗：{e}")
        return

    pending  = by_status.get("待投遞", 0)
    applied  = by_status.get("已投遞", 0)
    unsuitable = by_status.get("不適合", 0) + by_status.get("不感興趣", 0)
    total_active = sum(by_status.values())

    platform_str = "｜".join([f"{p}：{c}筆" for p, c in by_platform.items()])

    lines = [
        f"📊 **林之紘 求職週報** {run_time}",
        "",
        "**本週投遞概況**",
        f"• 待投遞：**{pending}** 筆",
        f"• 已投遞：**{applied}** 筆",
        f"• 不適合/不感興趣：{unsuitable} 筆",
        f"• 清單中共 {total_active} 筆（另封存 {arc_count} 筆）",
        f"• 系統累計通知過 {notified_count} 筆",
        "",
        f"**各平台分布**：{platform_str}",
    ]

    if top_pending:
        lines += ["", "**待投遞 Top 5（建議盡快出手）：**"]
        for i, j in enumerate(top_pending[:5], 1):
            star = "★★★" if j["score"] >= 85 else "★★" if j["score"] >= 70 else "★"
            lines += [
                f"**{i}. {star} {j['title']}** — {j['company']} [{j['platform']}]",
                f"　薪資：{j['salary']}　適配：{j['score']}分",
                f"　<{j['url']}>",
                "",
            ]
    else:
        lines.append("\n✅ 目前沒有待投遞的職缺！")

    lines.append(f"**完整清單：** {sheet_url}")

    content = "\n".join(lines)
    if len(content) > 1990:
        content = content[:1990] + "…"

    try:
        r = requests.post(DISCORD_WEBHOOK, json={"content": content}, timeout=10)
        print(f"週報發送：{'成功' if r.status_code == 204 else f'失敗 {r.status_code}'}")
    except Exception as e:
        print(f"Discord 發送失敗：{e}")


if __name__ == "__main__":
    send_weekly_report()
