"""共用商業邏輯：時間處理與案件時限計算（app.py 與 ai_assistant.py 共用）。"""
from datetime import datetime, timedelta

import codes
from db import db

FMT = "%Y-%m-%d %H:%M"


def now():
    return datetime.now()


def now_str():
    return now().strftime(FMT)


def parse(s):
    return datetime.strptime(s[:16], FMT) if len(s) > 10 else datetime.strptime(s, "%Y-%m-%d")


def can_see(user, case):
    """資料範圍（app.py 與 ai_assistant.py 共用）：
    關訪員看自己的案件；實習生看帶領社工的案件；受案單位窗口看本單位已派出的案件；
    集中篩派案窗口與縣市督導／主管看全縣市。"""
    role = user["role"]
    if role == "worker":
        return case.get("worker_id") == user["_id"]
    if role == "intern":
        return bool(user.get("mentor_id")) and case.get("worker_id") == user["mentor_id"]
    if role == "org_window":
        return case.get("org") == user["org"] and case["status"] not in codes.NOT_DISPATCHED
    return True


def qualification_missing(user):
    """關訪員還沒完成的資格項目；空清單代表可以被指派訪視。"""
    q = user.get("qualification", {})
    return [label for key, label in codes.QUALIFICATION_STEPS.items() if not q.get(key)]


# ---------------------------------------------------------------- 個資遮罩
def mask_name(name):
    name = name or ""
    if len(name) <= 1:
        return name
    if len(name) == 2:
        return name[0] + "○"
    return name[0] + "○" * (len(name) - 2) + name[-1]


def mask_phone(phone):
    digits = [c for c in phone or "" if c.isdigit()]
    if len(digits) < 7:
        return "***"
    return "".join(digits[:4]) + "-***-" + "".join(digits[-3:])


def mask_address(addr):
    """只留到「區／鄉／鎮／市」，後面全部遮掉。"""
    addr = addr or ""
    for i, ch in enumerate(addr):
        if i >= 3 and ch in "區鄉鎮":
            return addr[:i + 1] + "＊＊＊"
    return addr[:3] + "＊＊＊"


def visible_cases(user):
    return [c for c in db.cases.find(sort=("dispatch_date", -1)) if can_see(user, c)]


def case_progress(case):
    """依派案時間與訪視紀錄，計算各項時限與待辦（系統化的核心：由資料自動算時限）。"""
    d = codes.DEADLINES
    dispatched = parse(case["dispatch_date"])
    visits = db.visits.find({"case_id": case["_id"]}, sort=("seq", 1))
    done_visits = [v for v in visits if v["accept_status"] == "到宅後接受服務"]
    contacted = bool(visits) or any(c["result"] == "約成" for c in case.get("contacts", []))
    tasks = []

    def add(label, due, done):
        if done:
            state = "done"
        elif now() > due:
            state = "overdue"
        elif due - now() <= timedelta(days=2):
            state = "warn"
        else:
            state = "ok"
        tasks.append({"label": label, "due": due.strftime("%m/%d"), "state": state,
                      "left": (due.date() - now().date()).days})

    closed = case["status"] in ("已結案", "已轉派")
    if case["status"] in codes.NOT_DISPATCHED:  # 主管還沒簽署派案單，時限不起算
        return {"visits": visits, "visit_count": len(done_visits), "target": d["target_visits"],
                "tasks": [], "service_end": "—", "pending_review": [], "alerts": [], "followups": []}
    add(f"{d['contact_days']} 日內約訪", dispatched + timedelta(days=d["contact_days"]), contacted or closed)
    add(f"{d['first_visit_days']} 日內首訪", dispatched + timedelta(days=d["first_visit_days"]), bool(visits) or closed)
    for v in visits:
        if v["status"] in codes.VISIT_BEFORE_CENTER:
            add(f"第 {v['seq']} 次紀錄 1 週內送達派案窗口",
                parse(v["visit_date"]) + timedelta(days=d["record_days"]), False)
    for fu in case.get("followups", []):  # 填「不詳」的欄位：期限內打電話補問
        if fu["status"] == "待補問" and not closed:
            add(f"補問「{fu['label']}」", parse(fu["due"]), False)
    if not closed and case["status"] == "服務中":
        add_month_task(case, done_visits, add)
        add_confirm_tasks(case, add)
    service_end = dispatched + timedelta(days=30 * d["service_months"])
    last = max((v["visit_date"] for v in visits), default="")
    return {
        "last_visit": last,
        "visits": visits, "visit_count": len(done_visits), "target": d["target_visits"],
        "tasks": tasks, "service_end": service_end.strftime("%Y-%m-%d"),
        "pending_review": [v for v in visits if v["status"] in codes.VISIT_STAGES],
        "alerts": [t for t in tasks if t["state"] in ("warn", "overdue")],
        "followups": [fu for fu in case.get("followups", []) if fu["status"] == "待補問"],
    }


def add_month_task(case, done_visits, add):
    """原則每月至少訪視 2 次：本月實際到宅接受服務的次數未達標，就列一個月底到期的待辦。"""
    r = codes.VISIT_RULES
    today = now()
    month = today.strftime("%Y-%m")
    count = sum(1 for v in done_visits if v["visit_date"].startswith(month))
    next_month = (today.replace(day=28) + timedelta(days=4)).replace(day=1, hour=0, minute=0)
    add(f"本月訪視 {count}/{r['per_month']} 次", next_month - timedelta(minutes=1), count >= r["per_month"])


def add_confirm_tasks(case, add):
    """家訪前 1 日要電話再確認：約成且訪視日在今天之後的約訪，前一天要有一筆聯繫紀錄。"""
    contacts = case.get("contacts", [])
    today = now().date()
    for c in contacts:
        appt = c.get("appointment", "")[:10]
        if c["result"] != "約成" or not appt or parse(appt).date() < today:
            continue
        day_before = (parse(appt) - timedelta(days=1)).strftime("%Y-%m-%d")
        done = any(x["at"][:10] == day_before for x in contacts)
        add(f"前 1 日電話確認（{appt[5:]} 訪視）", parse(day_before) + timedelta(hours=23, minutes=59), done)


def interval_too_short(case_id, visit_date, exclude_id=None):
    """回傳與本次訪視間隔不到 1 週的前一次訪視日期（沒有則回 None）。"""
    min_days = codes.VISIT_RULES["min_interval_days"]
    day = parse(visit_date)
    for v in db.visits.find({"case_id": case_id}):
        if v["_id"] == exclude_id:
            continue
        if abs((day - parse(v["visit_date"])).days) < min_days:
            return v["visit_date"]
    return None


def ends_too_late(expected_return):
    """預計返回時間晚於 20:00（或跨日）就算超過訪視時段。"""
    hh, mm = map(int, codes.VISIT_RULES["latest_end"].split(":"))
    limit = now().replace(hour=hh, minute=mm, second=0, microsecond=0)
    return expected_return > limit
