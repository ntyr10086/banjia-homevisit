"""伴家同行：兒少家庭追蹤訪視管理系統（期末專題 Demo）

技術：Flask + Jinja2 模板、Flask-SocketIO（WebSocket 即時通知）、MongoDB（pymongo，無法連線時改用 JSON 檔）、
      LangChain + Ollama 本地 LLM（AI 督導小幫手，Ollama 未啟動時改用規則式回覆）
執行：uv run python app.py  →  http://localhost:5000
"""
import base64
import binascii
import hmac
import os
import secrets
from datetime import timedelta
from functools import wraps

from dotenv import load_dotenv
from flask import Flask, Response, abort, flash, jsonify, redirect, render_template, request, session, url_for
from flask_socketio import SocketIO, emit, join_room
from werkzeug.security import check_password_hash

import codes
import custody_form as cf
import family_map as fm
import family_vision as fv
import recordings as rec
import stt
from ai_assistant import ask_assistant
from db import db, new_id
from logic import (FMT, can_see, case_progress, ends_too_late, interval_too_short, mask_address, mask_name,
                   mask_phone, now, now_str, parse, qualification_missing, visible_cases)
from seed import seed

load_dotenv()

app = Flask(__name__)
if os.getenv("RENDER"):  # 部署在 Render 時前面有一層代理，稽核紀錄才記得到使用者真正的 IP
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
_secret = os.getenv("SECRET_KEY", "")
if not _secret or _secret.startswith("請改成"):  # 沒設定，或直接沿用 .env.example 的範例值
    # 沒設定就每次啟動隨機產生：不會有人拿到固定的預設值偽造 session，代價是重新啟動後要重新登入
    _secret = secrets.token_hex(32)
    print("[app] 未設定 SECRET_KEY，已隨機產生（重新啟動後需重新登入）。正式環境請寫在 .env")
app.config["SECRET_KEY"] = _secret
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SIGNATURE_REQUIRED"] = True  # 簽署、核定、簽收都要手寫簽名；流程測試關掉，另有專門測試
app.config["CSRF_ENABLED"] = True  # 測試時關掉，另有專門測試 CSRF 的案例
app.config["MAX_CONTENT_LENGTH"] = rec.MAX_BYTES + 1024 * 1024  # 錄音上限 50 MB，再留一點給表單欄位
app.config["STT_SYNC"] = False  # 測試時設 True，轉錄直接在請求裡做完
app.json.ensure_ascii = False  # API 與 tojson 直接輸出中文
# WebSocket 只接受同源連線；要開放其他網域時在 .env 設 CORS_ORIGINS=https://a.example,https://b.example
_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()] or None
# 課程範例使用 eventlet；本專案的 AI 呼叫是同步阻塞的，改用 threading 模式（搭配 simple-websocket 仍走 WebSocket）
socketio = SocketIO(app, cors_allowed_origins=_origins, async_mode="threading")


# ================================================================ CSRF 防護
# 課程沒有教 Flask-WTF，這裡用 session 存一組隨機 token，每個 POST 表單帶隱藏欄位、fetch 帶標頭
def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_urlsafe(32)
    return session["_csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


@app.before_request
def csrf_protect():
    if request.method != "POST" or not app.config["CSRF_ENABLED"]:
        return
    sent = request.form.get("_csrf") or request.headers.get("X-CSRFToken", "")
    if not sent or not hmac.compare_digest(sent, session.get("_csrf", "")):
        abort(400, description="csrf")


# ================================================================ 共用工具
def current_user():
    uid = session.get("uid")
    return db.users.find_one({"_id": uid}) if uid else None


def login_required(*roles):
    """登入檢查；若指定 roles，只允許這些角色進入。"""
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                return redirect(url_for("login", next=request.path))
            if roles and user["role"] not in roles:
                abort(403)
            return fn(user, *args, **kwargs)
        return wrapper
    return deco


def get_case_or_404(user, cid):
    """資料範圍規則集中在 logic.can_see：看不到的案件一律回 404，不透露案件是否存在。"""
    case = db.cases.find_one({"_id": cid})
    if not case or not can_see(user, case):
        abort(404)
    return case


def latest_closure(cid):
    items = db.closures.find({"case_id": cid}, sort=("created_at", -1))
    return items[0] if items else None


def notify_role(role, text, org=None):
    """站內通知：依角色（與受案單位）找出要通知的人。"""
    flt = {"role": role}
    if org:
        flt["org"] = org
    for u in db.users.find(flt):
        socketio.emit("notify", {"text": text}, to=f"user_{u['_id']}")


def user_name(uid):
    u = db.users.find_one({"_id": uid})
    return u["name"] if u else "—"


def push_alert(atype, case, message, items=None, visit_id=None, level="danger", hours=None, by="", mentor_id=""):
    """建立一筆警示並透過 WebSocket 推播給集中篩派案窗口、主管，以及案件所屬的受案單位窗口。"""
    hours = hours or codes.DEADLINES["protection_hours"]
    alert = {
        "_id": new_id("a"), "type": atype, "level": level, "case_id": case["_id"],
        "case_no": case["case_no"], "visit_id": visit_id, "items": items or [], "message": message,
        "created_at": now_str(), "due_at": (now() + timedelta(hours=hours)).strftime(FMT),
        "status": "待簽收", "ack_by": "", "ack_at": "", "by": by,
    }
    db.alerts.insert_one(alert)
    socketio.emit("alert_new", alert, to="staff")
    socketio.emit("alert_new", alert, to=f"org_{case.get('org', '')}")
    if mentor_id:  # 實習生觸發時另外通知帶領社工
        socketio.emit("alert_new", alert, to=f"user_{mentor_id}")
    return alert


@app.context_processor
def inject_globals():
    user = current_user()
    pending = db.alerts.count({"status": "待簽收"}) if user and user["role"] in ("window", "supervisor") else 0
    # 手機版底部的外訪中列：關訪員自己建立的、或實習生同行中的外訪
    outing = None
    if user and user["role"] in ("worker", "intern"):
        key = "worker_id" if user["role"] == "worker" else "companion_id"
        mine = [o for o in db.safety_checks.find({"status": {"$in": ["外訪中", "逾時未回報", "求救"]}},
                                                 sort=("depart_at", -1)) if o.get(key) == user["_id"]]
        outing = mine[0] if mine else None
    return {"me": user, "codes": codes, "pending_alerts": pending, "db_backend": db.backend,
            "user_name": user_name, "mask_name": mask_name, "my_outing": outing}


# ================================================================ 個資遮罩與查看稽核
def pii_open(user, case):
    """承辦關訪員需要聯繫案家，直接看完整資料；其他角色預設遮罩，選擇事由後 10 分鐘內可看。"""
    if user["role"] == "worker" and case.get("worker_id") == user["_id"]:
        return True
    until = session.get("reveal", {}).get(case["_id"], "")
    return bool(until) and until > now_str()


def masked_case(user, case):
    """回傳給畫面用的案件副本：未開放時把姓名、電話、地址遮起來（資料庫內仍是原值）。"""
    if pii_open(user, case):
        return dict(case, pii_open=True)
    members = [dict(m, name=mask_name(m["name"])) for m in case.get("members", [])]
    return dict(case, phone=mask_phone(case.get("phone")), address=mask_address(case.get("address")),
                members=members, pii_open=False)


def audit(user, action, case=None, detail=""):
    db.audit_logs.insert_one({
        "_id": new_id("log"), "user_id": user["_id"], "user_name": user["name"],
        "role": codes.ROLES[user["role"]], "action": action, "case_id": case["_id"] if case else "",
        "case_no": case["case_no"] if case else "", "detail": detail, "ip": request.remote_addr or "",
        "at": now_str(),
    })


# ================================================================ 登入
# ================================================================ 首頁與登入
@app.route("/")
def home():
    """首頁：系統介紹與服務流程；已登入就直接進案件總覽。"""
    if current_user():
        return redirect(url_for("dashboard"))
    return render_template("home.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    """登入獨立成一頁，不跟首頁介紹放在一起。"""
    if request.method == "GET" and current_user():
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        user = db.users.find_one({"username": request.values.get("username", "")})
        if user and check_password_hash(user["password"], request.values.get("password", "")):
            session["uid"] = user["_id"]
            return redirect(request.args.get("next") or url_for("dashboard"))
        flash("帳號或密碼錯誤", "error")
    demo_users = db.users.find()
    return render_template("login.html", demo_users=demo_users)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


# ================================================================ 儀表板
@app.route("/dashboard")
@login_required()
def dashboard(user):
    status = request.args.get("status", "")
    cases = visible_cases(user)
    rows = []
    for c in cases:
        if status and c["status"] != status:
            continue
        rows.append({"case": c, "p": case_progress(c), "worker": user_name(c["worker_id"])})
    all_cases = visible_cases(user)
    # 只顯示這個角色會遇到的狀態：關訪員、實習生不會看到還沒派出或還沒指派的案件，少放幾格空的統計
    hidden = {"worker": codes.NOT_DISPATCHED + ["待指派"], "intern": codes.NOT_DISPATCHED + ["待指派"],
              "org_window": codes.NOT_DISPATCHED}.get(user["role"], [])
    stats = {s: sum(1 for c in all_cases if c["status"] == s) for s in codes.CASE_STATUS if s not in hidden}
    case_map = {c["_id"]: c for c in all_cases}
    role = user["role"]
    outings = db.safety_checks.find({"status": {"$in": ["外訪中", "逾時未回報", "求救"]}}, sort=("depart_at", -1))
    if role == "worker":
        outings = [o for o in outings if o["worker_id"] == user["_id"]]
    elif role == "intern":
        outings = [o for o in outings if o.get("companion_id") == user["_id"]]
    else:
        outings = [o for o in outings if o["case_id"] in case_map]
    alerts = [a for a in db.alerts.find({"status": "待簽收"}, sort=("created_at", -1)) if a["case_id"] in case_map] \
        if role in ("window", "supervisor", "org_window") else []
    # 待辦：每個角色只看到輪到自己這一關的紀錄、結案與派案單
    my_stage = {stage for stage, (r, _, _) in codes.VISIT_STAGES.items() if r == role}
    reviews = [v for v in db.visits.find() if v["status"] in my_stage and v["case_id"] in case_map]
    closure_stage = {"org_window": "待受案單位簽署", "window": "待窗口決定", "supervisor": "待主管覆核"}.get(role)
    closures = [cl for cl in db.closures.find({"status": closure_stage}) if cl["case_id"] in case_map] \
        if closure_stage else []
    dispatch_todo = {"supervisor": ["待主管簽核"], "window": ["派案退回", "社工退件"], "org_window": ["待指派"]}.get(role, [])
    dispatches = [c for c in all_cases if c["status"] in dispatch_todo]
    t = now()
    today_label = f"{t:%Y.%m.%d} 週{'一二三四五六日'[t.weekday()]}"
    return render_template("dashboard.html", rows=rows, stats=stats, status=status, outings=outings,
                           today_label=today_label,
                           alerts=alerts, reviews=reviews, closures=closures, case_map=case_map,
                           dispatches=dispatches)


# ================================================================ 派案單
@app.route("/cases/new", methods=["GET", "POST"])
@login_required("window")
def case_new(user):
    orgs = sorted({u["org"] for u in db.users.find({"role": "org_window"})})
    if request.method == "POST":
        f = request.form
        members = []
        for i in range(len(f.getlist("m_name"))):
            if f.getlist("m_name")[i].strip():
                members.append({
                    "name": f.getlist("m_name")[i], "relation": f.getlist("m_relation")[i],
                    "birth": f.getlist("m_birth")[i],
                    "is_target": f.getlist("m_role")[i] == "target",
                    "is_caregiver": f.getlist("m_role")[i] == "caregiver",
                })
        items = [{"item": it, "note": f.get(f"note_{i}", "")}
                 for i, it in enumerate(codes.DISPATCH_ITEMS) if f.get(f"item_{i}")]
        roles = f.getlist("m_role")
        if any(f.getlist("m_name")[i].strip() and not (roles[i] if i < len(roles) else "")
               for i in range(len(f.getlist("m_name")))):
            flash("請選擇每位案家成員的身分", "error")
            return render_template("case_new.html", orgs=orgs, form=f)
        if f.get("case_type") not in codes.CASE_TYPES:
            flash("請選擇案件類型", "error")
            return render_template("case_new.html", orgs=orgs, form=f)
        if not members or not items:
            flash("請至少填寫一位案家成員，並勾選至少一項協助事項", "error")
            return render_template("case_new.html", orgs=orgs, form=f)
        if f.get("org") not in orgs:
            abort(400)
        signature = take_signature()
        if signature is None:
            flash(SIGN_MSG, "error")
            return render_template("case_new.html", orgs=orgs, form=f)
        cid = new_id("c")
        db.cases.insert_one({
            "_id": cid, "case_no": f["case_no"], "report_date": f["report_date"],
            "dispatch_date": now_str(), "case_type": f["case_type"], "summary": f["summary"],
            "address": f["address"], "phone": f["phone"], "members": members, "dispatch_items": items,
            "window_id": user["_id"], "org": f["org"], "worker_id": "", "status": "待主管簽核",
            "dispatch_signs": [{"role": codes.ROLES["window"], "by": user["name"], "action": "填寫並簽署",
                                "comment": "", "at": now_str(), "signature": signature}],
            "contacts": [], "created_at": now_str(),
        })
        notify_role("supervisor", f"派案單 {f['case_no']} 待你檢核簽署")
        flash(f"已建立並簽署派案單 {f['case_no']}，等縣市督導／主管簽署後才會派到 {f['org']}", "ok")
        return redirect(url_for("case_detail", cid=cid))
    next_no = f"C115-{db.cases.count() + 102:04d}"
    return render_template("case_new.html", orgs=orgs, form={}, next_no=next_no,
                           today=now().strftime("%Y-%m-%d"))


@app.route("/cases/<cid>/dispatch-sign", methods=["POST"])
@login_required("supervisor")
def dispatch_sign(user, cid):
    """縣市督導／主管檢核派案單：簽署後才正式派出，3 日約訪、7 日首訪從這時起算。"""
    case = get_case_or_404(user, cid)
    if case["status"] != "待主管簽核":
        abort(400)
    action = request.form.get("action")
    comment = request.form.get("comment", "").strip()
    if action not in ("簽署", "退回") or (action == "退回" and not comment):
        flash("退回時請寫明原因", "error")
        return redirect(url_for("case_detail", cid=cid))
    signature = take_signature() if action == "簽署" else ""
    if signature is None:
        flash(SIGN_MSG, "error")
        return redirect(url_for("case_detail", cid=cid))
    sign = {"role": codes.ROLES["supervisor"], "by": user["name"], "action": action, "comment": comment,
            "at": now_str(), "signature": signature}
    update = {"dispatch_signs": case["dispatch_signs"] + [sign]}
    if action == "簽署":
        update.update(status="待指派", dispatch_date=now_str())
        notify_role("org_window", f"新派案 {case['case_no']}，請指派關訪員", org=case["org"])
        flash(f"已簽署，派案單已派到 {case['org']}", "ok")
    else:
        update["status"] = "派案退回"
        notify_role("window", f"派案單 {case['case_no']} 被退回：{comment}")
        flash("已退回集中篩派案窗口", "ok")
    db.cases.update_one({"_id": cid}, {"$set": update})
    return redirect(url_for("case_detail", cid=cid))


@app.route("/cases/<cid>/dispatch-resubmit", methods=["POST"])
@login_required("window")
def dispatch_resubmit(user, cid):
    case = get_case_or_404(user, cid)
    if case["status"] != "派案退回":
        abort(400)
    signature = take_signature()
    if signature is None:
        flash(SIGN_MSG, "error")
        return redirect(url_for("case_detail", cid=cid))
    sign = {"role": codes.ROLES["window"], "by": user["name"], "action": "修正後重新簽署",
            "comment": request.form.get("comment", ""), "at": now_str(), "signature": signature}
    db.cases.update_one({"_id": cid}, {"$set": {"status": "待主管簽核",
                                                "dispatch_signs": case["dispatch_signs"] + [sign]}})
    notify_role("supervisor", f"派案單 {case['case_no']} 已修正，待你檢核簽署")
    flash("已重新送主管簽署", "ok")
    return redirect(url_for("case_detail", cid=cid))


@app.route("/cases/<cid>/assign", methods=["POST"])
@login_required("org_window", "window")
def case_assign(user, cid):
    """指派（或改派）受案單位的關訪員。
    【待訪談確認】目前假設由受案單位服務窗口指派，角色設定在 codes.ASSIGNER_ROLE。"""
    if user["role"] != codes.ASSIGNER_ROLE:
        abort(403)
    case = get_case_or_404(user, cid)
    worker = db.users.find_one({"_id": request.form.get("worker_id", ""), "role": "worker"})
    if not worker or worker["org"] != case.get("org") or case["status"] in ("已結案", "已轉派") \
            or case["status"] in codes.NOT_DISPATCHED:
        abort(400)
    missing = qualification_missing(worker)
    if missing:  # 基礎課程 1：完成培訓、見習並經審查合格，才能進行家庭訪視
        flash(f"{worker['name']} 尚未{('、'.join(missing))}，不能指派訪視", "error")
        return redirect(url_for("case_detail", cid=cid) + "#dispatch")
    update = {"worker_id": worker["_id"]}
    if case["status"] == "待指派":
        update["status"] = "待約訪"
    db.cases.update_one({"_id": cid}, {"$set": update})
    socketio.emit("notify", {"text": f"你有一筆新派案：{case['case_no']}（{case['case_type']}），請於 3 日內約訪"},
                  to=f"user_{worker['_id']}")
    flash(f"已指派關訪員 {worker['name']}", "ok")
    return redirect(url_for("case_detail", cid=cid))


def can_reject(user, case):
    """社工評估後不接：還沒訪視過的案件，承辦社工可以直接退回集中篩派案窗口，不用經過受案單位。"""
    return user["role"] == "worker" and case.get("worker_id") == user["_id"] and case["status"] == "待約訪" \
        and not db.visits.count({"case_id": case["_id"]})


@app.route("/cases/<cid>/reject", methods=["POST"])
@login_required("worker")
def case_reject(user, cid):
    case = get_case_or_404(user, cid)
    if not can_reject(user, case):
        abort(400)
    reason = request.form.get("reason", "")
    note = request.form.get("note", "").strip()
    if reason not in codes.REJECT_REASONS or (reason.startswith("其他") and not note):
        flash("請選擇退件原因；選「其他」時請寫說明", "error")
        return redirect(url_for("case_detail", cid=cid))
    text = reason.replace("（請說明）", "") + (f"：{note}" if note else "")
    sign = {"role": codes.ROLES["worker"], "by": user["name"], "action": "社工退件", "comment": text,
            "at": now_str(), "signature": ""}
    db.cases.update_one({"_id": cid}, {"$set": {
        "status": "社工退件", "worker_id": "", "dispatch_signs": case["dispatch_signs"] + [sign],
        "rejects": case.get("rejects", []) + [{"by_id": user["_id"], "by": user["name"], "org": case.get("org", ""),
                                                "reason": reason, "note": note, "at": now_str()}]}})
    audit(user, "社工退件", case, text)
    notify_role("window", f"{case['case_no']} 被 {case.get('org', '')} {user['name']} 退件：{text}")
    notify_role("org_window", f"{case['case_no']} 已由 {user['name']} 退回集中篩派案窗口：{text}", org=case.get("org"))
    flash(f"已退件給集中篩派案窗口（{text}）", "ok")
    return redirect(url_for("dashboard"))


@app.route("/cases/<cid>/redispatch", methods=["POST"])
@login_required("window")
def case_redispatch(user, cid):
    """社工退件後，集中篩派案窗口改派給其他（或同一個）受案單位，時限重新起算。"""
    case = get_case_or_404(user, cid)
    orgs = sorted({u["org"] for u in db.users.find({"role": "org_window"})})
    org = request.form.get("org", "")
    if case["status"] != "社工退件" or org not in orgs:
        abort(400)
    signature = take_signature()
    if signature is None:
        flash(SIGN_MSG, "error")
        return redirect(url_for("case_detail", cid=cid))
    sign = {"role": codes.ROLES["window"], "by": user["name"], "action": f"改派到 {org}",
            "comment": request.form.get("comment", "").strip(), "at": now_str(), "signature": signature}
    db.cases.update_one({"_id": cid}, {"$set": {"status": "待指派", "org": org, "worker_id": "",
                                                "dispatch_date": now_str(),
                                                "dispatch_signs": case["dispatch_signs"] + [sign]}})
    notify_role("org_window", f"新派案 {case['case_no']}，請指派關訪員", org=org)
    flash(f"已改派到 {org}", "ok")
    return redirect(url_for("case_detail", cid=cid))


@app.route("/cases/<cid>")
@login_required()
def case_detail(user, cid):
    case = get_case_or_404(user, cid)
    p = case_progress(case)
    closure = latest_closure(cid)
    safety = db.safety_checks.find({"case_id": cid}, sort=("depart_at", -1))
    alerts = db.alerts.find({"case_id": cid}, sort=("created_at", -1))
    org_workers = []
    if user["role"] == codes.ASSIGNER_ROLE:
        org_workers = [dict(w, missing=qualification_missing(w))
                       for w in db.users.find({"role": "worker", "org": case.get("org", "")})]
    recs = [r for r in db.recordings.find({"case_id": cid}, sort=("created_at", -1))
            if can_use_recording(user, r, case)]
    fmap = latest_family_map(cid)
    if fmap and not pii_open(user, case):
        fmap = fm.masked(fmap)
    orgs = sorted({u["org"] for u in db.users.find({"role": "org_window"})}) \
        if user["role"] == "window" and case["status"] == "社工退件" else []
    return render_template("case_detail.html", case=masked_case(user, case), p=p, closure=closure,
                           safety=safety, alerts=alerts, recordings=recs, now_value=now().strftime("%Y-%m-%dT%H:%M"),
                           org_workers=org_workers, fmap=fmap, can_draw=can_draw_family(user, case),
                           can_reject=can_reject(user, case), orgs=orgs)


@app.route("/cases/<cid>/reveal", methods=["POST"])
@login_required("org_window", "window", "supervisor")  # 實習生不開放查看完整個資
def case_reveal(user, cid):
    case = get_case_or_404(user, cid)
    reason = request.form.get("reason", "")
    note = request.form.get("note", "").strip()
    if reason not in codes.REVEAL_REASONS or (reason.startswith("其他") and not note):
        flash("請選擇查看事由；選「其他」時請說明", "error")
        return redirect(url_for("case_detail", cid=cid))
    reveal = session.get("reveal", {})
    reveal[cid] = (now() + timedelta(minutes=codes.REVEAL_MINUTES)).strftime(FMT)
    session["reveal"] = reveal
    audit(user, "查看完整個資", case, reason + (f"：{note}" if note else ""))
    flash(f"已開放完整聯絡資料 {codes.REVEAL_MINUTES} 分鐘，這次查看已記錄", "ok")
    return redirect(url_for("case_detail", cid=cid))


# ================================================================ 家系圖與生態圖
def latest_family_map(cid):
    items = db.family_maps.find({"case_id": cid}, sort=("version", -1))
    return items[0] if items else None


def can_draw_family(user, case):
    """承辦關訪員與實習生（帶領社工的案件）可以畫；結案、轉派後只能看。"""
    return user["role"] in ("worker", "intern") and case["status"] not in ("已結案", "已轉派")


@app.route("/cases/<cid>/family")
@login_required()
def family_map(user, cid):
    case = get_case_or_404(user, cid)
    versions = db.family_maps.find({"case_id": cid}, sort=("version", -1))
    want = request.args.get("v", type=int)
    current = next((m for m in versions if m["version"] == want), None) if want else (versions[0] if versions else None)
    if want and not current:
        abort(404)
    shown = current if not current or pii_open(user, case) else fm.masked(current)
    photo = db.family_photos.find_one({"_id": current["photo_id"]}) if current and current.get("photo_id") else None
    sync = fm.members_from_map(current, case.get("members")) if current and current is (versions[0] if versions else None) \
        and user["role"] == "worker" and case.get("worker_id") == user["_id"] else None
    return render_template("family_map.html", case=masked_case(user, case), fmap=shown, versions=versions, sync=sync,
                           can_draw=can_draw_family(user, case) and (not want or current is versions[0]),
                           photo=photo if photo and photo.get("file") and user["role"] in ("worker", "intern", "supervisor") else None,
                           today=now().strftime("%Y-%m-%d"))


@app.route("/cases/<cid>/family", methods=["POST"])
@login_required("worker", "intern")
def family_map_save(user, cid):
    case = get_case_or_404(user, cid)
    if not can_draw_family(user, case):
        abort(403)
    data, errors = fm.clean(request.get_json(silent=True))
    if errors:
        return jsonify({"ok": False, "error": "；".join(errors)}), 400
    old = latest_family_map(cid)
    data = fm.keep_real_names(data, old)
    photo_id = str((request.get_json(silent=True) or {}).get("photo_id") or "")
    photo = db.family_photos.find_one({"_id": photo_id, "case_id": cid}) if photo_id else None
    doc = dict(data, _id=new_id("fm"), case_id=cid, case_no=case["case_no"],
               version=(old["version"] + 1) if old else 1, drawn_at=now().strftime("%Y-%m-%d"),
               by_id=user["_id"], by_name=user["name"], source="拍照辨識" if photo else "手繪",
               photo_id=photo["_id"] if photo else "", created_at=now_str())
    db.family_maps.insert_one(doc)
    audit(user, "更新家系圖與生態圖", case, f"第 {doc['version']} 版，成員 {len(data['people'])} 位")
    return jsonify({"ok": True, "version": doc["version"], "url": url_for("family_map", cid=cid)})


@app.route("/cases/<cid>/family/members", methods=["POST"])
@login_required("worker")
def family_sync_members(user, cid):
    """承辦關訪員確認後，用最新一版家系圖（同住成員＋案主）更新派案單的案家成員。"""
    case = get_case_or_404(user, cid)
    current = latest_family_map(cid)
    if not current or not can_draw_family(user, case):
        abort(403)
    members = fm.members_from_map(current, case.get("members"))
    if not members or sum(m["is_target"] for m in members) != 1:
        flash("家系圖上要標出案主，並圈出同住的人，才能更新案家成員", "error")
        return redirect(url_for("family_map", cid=cid))
    members = [{k: m[k] for k in ("name", "relation", "birth", "is_target", "is_caregiver")} for m in members]
    db.cases.update_one({"_id": cid}, {"$set": {"members": members}})
    audit(user, "依家系圖更新案家成員", case, f"第 {current['version']} 版，{len(members)} 位")
    flash(f"已依家系圖第 {current['version']} 版更新案家成員（{len(members)} 位）", "ok")
    return redirect(url_for("case_detail", cid=cid))


@app.route("/cases/<cid>/family/photo", methods=["POST"])
@login_required("worker", "intern")
def family_photo(user, cid):
    """拍照或掃描手繪的家系圖 → 本機 Ollama 看圖辨識 → 回傳資料放進畫布，社工確認後才存檔。"""
    case = get_case_or_404(user, cid)
    if not can_draw_family(user, case):
        abort(403)
    f = request.files.get("photo")
    mime = rec.base_mime(f.mimetype) if f else ""
    if not f or mime not in fv.ALLOWED_TYPES:
        return jsonify({"ok": False, "error": "請上傳照片（jpg、png、webp）"}), 400
    raw = f.read()
    if not raw or len(raw) > fv.MAX_BYTES:
        return jsonify({"ok": False, "error": "照片是空的或超過 10 MB"}), 400
    data, mode = fv.recognize(raw, mime)
    pid = new_id("ph")
    db.family_photos.insert_one({"_id": pid, "case_id": cid, "file": rec.save_encrypted(pid, raw), "mime": mime,
                                 "by_id": user["_id"], "by_name": user["name"], "mode": mode,
                                 "created_at": now_str(), "delete_after": rec.delete_after()})
    audit(user, "上傳家系圖照片", case, mode)
    return jsonify({"ok": True, "data": data, "mode": mode, "photo_id": pid})


@app.route("/family-photos/<pid>")
@login_required("worker", "intern", "supervisor")
def family_photo_view(user, pid):
    ph = db.family_photos.find_one({"_id": pid})
    if not ph or not ph.get("file"):
        abort(404)
    case = get_case_or_404(user, ph["case_id"])
    audit(user, "查看家系圖照片", case)
    resp = Response(rec.load_decrypted(ph["file"]), mimetype=ph["mime"])
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/audit")
@login_required("supervisor")
def audit_logs(user):
    return render_template("audit.html", items=db.audit_logs.find(sort=("at", -1)))


@app.route("/cases/<cid>/contacts", methods=["POST"])
@login_required("worker", "intern", "window")
def contact_add(user, cid):
    case = get_case_or_404(user, cid)
    f = request.form
    contact = {"at": f["at"].replace("T", " "), "method": f["method"], "target": f["target"],
               "result": f["result"], "appointment": f.get("appointment", ""), "note": f.get("note", "")}
    update = {"$push": {"contacts": contact}}
    if f["result"] == "約成" and case["status"] == "待約訪":
        update["$set"] = {"status": "服務中"}
    db.cases.update_one({"_id": cid}, update)
    if f["result"] == "拒訪":
        push_alert("案家拒訪", case, f"電話聯繫時案家表示拒訪：{f.get('note', '')}", level="warn", hours=72,
                   by=user["name"])
    flash("已新增聯繫紀錄", "ok")
    return redirect(url_for("case_detail", cid=cid) + "#contacts")


# ================================================================ 訪前安全評估與外訪報備
@app.route("/cases/<cid>/safety", methods=["GET", "POST"])
@login_required("worker")  # 實習生不能單獨外訪：只有關訪員能建立出發報備，實習生只能被列為同行者
def safety_new(user, cid):
    case = get_case_or_404(user, cid)
    interns = db.users.find({"role": "intern", "mentor_id": user["_id"]})
    yesterday = (now() - timedelta(days=1)).strftime("%Y-%m-%d")
    # 家訪前 1 日電話確認：聯繫紀錄裡有昨天的聯繫就算已確認
    confirmed_by_log = any(c["at"][:10] == yesterday for c in case.get("contacts", []))
    if request.method == "POST":
        f = request.form
        minutes = int(f["duration"])
        companion_id = f.get("companion_id", "")
        if companion_id and companion_id not in {i["_id"] for i in interns}:
            abort(400)  # 只能帶自己指導的實習生同行
        expected = now() + timedelta(minutes=minutes)
        late = ends_too_late(expected)
        confirmed = confirmed_by_log or f.get("confirmed") == "1"
        errors = []
        if late and not f.get("late_reason", "").strip():
            errors.append(f"預計 {expected.strftime('%H:%M')} 才結束，超過晚上 8 點，請填寫原因（例如案家只能晚上受訪）")
        if not confirmed and not f.get("unconfirmed_reason", "").strip():
            errors.append("沒有前 1 日電話確認的紀錄，請勾選已確認，或寫明未確認的原因")
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("safety.html", case=masked_case(user, case), interns=interns, form=f,
                                   confirmed_by_log=confirmed_by_log)
        check = {
            "_id": new_id("s"), "case_id": cid, "case_no": case["case_no"], "worker_id": user["_id"],
            "worker_name": user["name"], "risks": f.getlist("risks"), "companion": f.get("companion", ""),
            "companion_id": companion_id, "companion_name": user_name(companion_id) if companion_id else "",
            "emergency_contact": f.get("emergency_contact", ""), "notes": f.get("notes", ""),
            "depart_at": now_str(), "expected_return": expected.strftime(FMT),
            "status": "外訪中", "checkin_at": "",
            "after_hours": late, "late_reason": f.get("late_reason", "").strip() if late else "",
            "day_before_confirmed": confirmed, "unconfirmed_reason": f.get("unconfirmed_reason", "").strip(),
        }
        db.safety_checks.insert_one(check)
        socketio.emit("outing_update", check, to="staff")
        flash(f"已報備出發，預計 {check['expected_return'][11:]} 返回。訪視結束請記得按「報平安」", "ok")
        return redirect(url_for("dashboard"))
    return render_template("safety.html", case=masked_case(user, case), interns=interns, form={},
                           confirmed_by_log=confirmed_by_log)


def my_outing(user, sid):
    """外訪報備的建立者（關訪員）或同行的實習生都可以報平安、求救。"""
    check = db.safety_checks.find_one({"_id": sid})
    if check and user["_id"] in (check["worker_id"], check.get("companion_id")):
        return check
    return None


@app.route("/safety/<sid>/<action>", methods=["POST"])
@login_required("worker", "intern")
def safety_action(user, sid, action):
    check = my_outing(user, sid)
    if not check or action not in ("checkin", "sos"):
        abort(404)
    case = db.cases.find_one({"_id": check["case_id"]})
    if action == "checkin":
        db.safety_checks.update_one({"_id": sid}, {"$set": {"status": "已報平安", "checkin_at": now_str()}})
        check.update(status="已報平安", checkin_at=now_str())
        msg = "已報平安，辛苦了！請於 1 週內完成關懷訪視紀錄。"
    else:
        db.safety_checks.update_one({"_id": sid}, {"$set": {"status": "求救"}})
        check["status"] = "求救"
        push_alert("訪視人員求救", case, f"{user['name']} 訪視中按下求救，請立即聯繫", hours=1,
                   by=user["name"])
        msg = "已發出求救通知給窗口與主管。若有立即危險請直接撥打 110。"
    socketio.emit("outing_update", check, to="staff")
    socketio.emit("outing_update", check, to=f"org_{case.get('org', '')}")
    if request.headers.get("X-Requested-With") == "fetch":
        return jsonify({"ok": True, "message": msg})
    flash(msg, "ok")
    return redirect(url_for("dashboard"))


def watch_outings():
    """背景工作：超過預計返回時間仍未報平安，自動升級通知（每 15 秒檢查一次）。"""
    while True:
        socketio.sleep(15)
        with app.app_context():
            purge_expired_recordings()
            for chk in db.safety_checks.find({"status": "外訪中"}):
                if now() > parse(chk["expected_return"]):
                    db.safety_checks.update_one({"_id": chk["_id"]}, {"$set": {"status": "逾時未回報"}})
                    chk["status"] = "逾時未回報"
                    case = db.cases.find_one({"_id": chk["case_id"]})
                    push_alert("逾時未報平安", case,
                               f"{chk['worker_name']} 預計 {chk['expected_return'][11:]} 返回，至今未報平安，請立即聯繫",
                               hours=1, by="系統")
                    socketio.emit("outing_update", chk, to="staff")
                    socketio.emit("notify", {"text": "你已超過預計返回時間，請盡快報平安"},
                                  to=f"user_{chk['worker_id']}")


# ================================================================ 關懷訪視紀錄表
def visit_from_form(f, case, user, seq):
    assessments = []
    for i, (dim, item) in enumerate(codes.ASSESSMENT_ITEMS):
        g = int(f.get(f"grade_{i}") or 0)
        assessments.append({"dim": dim, "item": item, "grade": g, "note": f.get(f"gnote_{i}", "")})
    accept = f["accept_status"]
    stop = accept != "到宅後接受服務"  # 表單跳題：拒絕、未遇、非實際居住不續填
    vulnerable = f.getlist("vulnerable") if f.get("has_risk") == "有" and not stop else []
    protection = f.getlist("protection") if f.get("has_risk") == "有" and not stop else []
    return {
        "case_id": case["_id"], "worker_id": case["worker_id"], "seq": seq,
        "author_id": user["_id"], "author_name": user["name"], "author_role": user["role"],
        "interval_note": f.get("interval_note", "").strip(),
        "recording_id": f.get("recording_id", ""),
        "visit_date": f["visit_date"], "place": f.get("place") or "案家",
        "contact_changed": f.get("contact_changed") == "1", "accept_status": accept,
        "participants": f.getlist("participants"), "saw_child": f.get("saw_child") == "1",
        "no_child_reason": f.get("no_child_reason", ""), "child_view": f.get("child_view", ""),
        "assessments": [] if stop else assessments, "services": [] if stop else f.getlist("services"),
        "has_risk": bool(vulnerable or protection), "vulnerable": vulnerable, "protection": protection,
        "risk_factors": [] if stop else f.getlist("risk_factors"), "risk_note": f.get("risk_note", ""),
        "summary": f.get("summary", ""),
    }


# ---------------------------------------------------------------- 填「不詳」與補問
def unknown_fields(visit):
    """訪視紀錄裡填「不詳」的欄位名稱（現場問不到，之後再打電話補問）。"""
    u = codes.UNKNOWN
    labels = [label for key, label in (("place", "服務地點"), ("no_child_reason", "未見到兒少的原因"),
                                       ("child_view", "兒少意見與觀察"), ("risk_note", "脆弱需求或保護情事描述"))
              if visit.get(key, "").strip() == u]
    labels += [f"{a['dim']}・{a['item']}" for a in visit["assessments"] if a["note"].strip() == u]
    return labels


def add_followups(case, visit):
    if not visit["unknowns"]:
        return
    due = (parse(visit["visit_date"]) + timedelta(days=codes.FOLLOWUP_DAYS)).strftime("%Y-%m-%d")
    items = [{"_id": new_id("fu"), "label": label, "visit_id": visit["_id"], "visit_seq": visit["seq"],
              "due": due, "status": "待補問", "created_at": now_str(), "answer": "", "method": "", "by": "",
              "done_at": ""} for label in visit["unknowns"]]
    current = db.cases.find_one({"_id": case["_id"]}) or case
    db.cases.update_one({"_id": case["_id"]}, {"$set": {"followups": current.get("followups", []) + items}})


@app.route("/cases/<cid>/followups/<fid>", methods=["POST"])
@login_required("worker", "intern")
def followup_done(user, cid, fid):
    """補問到了：把答案記下來，待補問就從時限清單拿掉。"""
    case = get_case_or_404(user, cid)
    answer = request.form.get("answer", "").strip()
    method = request.form.get("method", "")
    if not answer or answer == codes.UNKNOWN or method not in codes.FOLLOWUP_METHODS:
        flash("請寫下補問到的內容，並選擇補問方式", "error")
        return redirect(url_for("case_detail", cid=cid) + "#followups")
    items = case.get("followups", [])
    fu = next((x for x in items if x["_id"] == fid and x["status"] == "待補問"), None) or abort(404)
    fu.update(status="已補問", answer=answer, method=method, by=user["name"], done_at=now_str())
    db.cases.update_one({"_id": cid}, {"$set": {"followups": items}})
    flash(f"已記下「{fu['label']}」的補問結果", "ok")
    return redirect(url_for("case_detail", cid=cid) + "#followups")


@app.route("/cases/<cid>/visits/new", methods=["GET", "POST"])
@login_required("worker", "intern")  # 實習生可以寫紀錄，送出後先交帶領社工審核
def visit_new(user, cid):
    case = get_case_or_404(user, cid)
    seq = db.visits.count({"case_id": cid}) + 1
    if request.method == "POST":
        f = request.form
        visit = visit_from_form(f, case, user, seq)
        visit["_id"] = new_id("v")
        submitting = f.get("action") == "submit"
        visit["status"] = codes.first_stage(user["role"]) if submitting else "草稿"
        visit["submitted_at"] = now_str() if submitting else ""
        visit["reviews"] = []
        # 後端再次檢查：不佳、極差必填說明
        missing = [a["item"] for a in visit["assessments"] if a["grade"] >= 3 and not a["note"].strip()]
        if submitting and missing:
            flash("評為「不佳」或「極差」的項目必須填寫說明：" + "、".join(missing), "error")
            return render_template("visit_form.html", case=case, seq=seq, form=f)
        # 每次訪視間隔 1 週以上（基礎課程 2）：不到 1 週要寫原因，例如案家臨時有狀況需要加訪
        too_close = interval_too_short(cid, visit["visit_date"])
        if submitting and too_close and not visit["interval_note"]:
            flash(f"與 {too_close} 的訪視間隔不到 {codes.VISIT_RULES['min_interval_days']} 天，請填寫加訪原因",
                  "error")
            return render_template("visit_form.html", case=case, seq=seq, form=f, too_close=too_close)
        visit["unknowns"] = unknown_fields(visit)
        db.visits.insert_one(visit)
        add_followups(case, visit)
        if visit["recording_id"]:
            db.recordings.update_one({"_id": visit["recording_id"], "case_id": cid}, {"$set": {"visit_id": visit["_id"]}})
        if case["status"] == "待約訪":
            db.cases.update_one({"_id": cid}, {"$set": {"status": "服務中"}})
        mentor = user.get("mentor_id", "") if user["role"] == "intern" else ""
        if visit["protection"]:  # 儲存草稿也立即回報，不等審核
            push_alert("保護情事", case, "訪視發現疑似兒少保護情事：" + "、".join(visit["protection"]),
                       items=visit["protection"], visit_id=visit["_id"], by=user["name"], mentor_id=mentor)
        if visit["vulnerable"]:
            push_alert("脆弱需求", case, "訪視發現脆弱需求：" + "、".join(visit["vulnerable"]),
                       items=visit["vulnerable"], visit_id=visit["_id"], level="warn", hours=72,
                       by=user["name"])
        if visit["accept_status"] in ("到宅後拒絕服務", "非實際居住"):
            push_alert("需評估結案", case, f"第 {seq} 次訪視：{visit['accept_status']}，請評估是否結案",
                       visit_id=visit["_id"], level="warn", hours=72, by=user["name"])
        if submitting and user["role"] == "intern":
            socketio.emit("notify", {"text": f"實習生 {user['name']} 送出 {case['case_no']} 第 {seq} 次訪視紀錄，待你審核"},
                          to=f"user_{case['worker_id']}")
            flash("紀錄已送出，等待帶領社工審核", "ok")
        elif submitting:
            notify_role("org_window", f"{case['case_no']} 第 {seq} 次訪視紀錄待你簽署", org=case.get("org"))
            flash("紀錄已送出，等待受案單位窗口簽署", "ok")
        else:
            flash("已儲存草稿", "ok")
        return redirect(url_for("visit_detail", vid=visit["_id"]))
    last = db.visits.find({"case_id": cid}, sort=("seq", -1))
    prefill = {}
    r = db.recordings.find_one({"_id": request.args.get("rec", "")})
    if r and r["case_id"] == cid and can_use_recording(user, r, case):
        prefill = {"summary": r.get("summary") or "", "recording_id": r["_id"], "visit_date": r["created_at"][:10]}
    fmap = latest_family_map(cid)
    if fmap and not pii_open(user, case):
        fmap = fm.masked(fmap)
    return render_template("visit_form.html", case=case, seq=seq, form=prefill,
                           last=last[0] if last else None, today=now().strftime("%Y-%m-%d"),
                           fmap=fmap, fmap_summary=fm.summary(fmap))


@app.route("/visits/<vid>")
@login_required()
def visit_detail(user, vid):
    visit = db.visits.find_one({"_id": vid}) or abort(404)
    case = get_case_or_404(user, visit["case_id"])
    history = db.visits.find({"case_id": case["_id"]}, sort=("seq", 1))
    at = visit.get("submitted_at") or now_str()
    maps = [m for m in db.family_maps.find({"case_id": case["_id"]}, sort=("version", -1)) if m["created_at"] <= at]
    fmap = maps[0] if maps else None
    if fmap and not pii_open(user, case):
        fmap = fm.masked(fmap)
    return render_template("visit_detail.html", v=visit, case=case, history=history, fmap=fmap)


@app.route("/visits/<vid>/review", methods=["POST"])
@login_required("worker", "org_window", "window", "supervisor")
def visit_review(user, vid):
    """三關簽核：受案單位窗口簽署 → 集中篩派案窗口審核 → 縣市督導／主管覆核，每一關只有一個角色能處理。
    實習生寫的紀錄前面多一關：該案的帶領社工審核。"""
    visit = db.visits.find_one({"_id": vid}) or abort(404)
    case = get_case_or_404(user, visit["case_id"])
    stage = codes.VISIT_STAGES.get(visit["status"])
    if not stage or stage[0] != user["role"]:
        abort(403)
    if stage[0] == "worker" and case["worker_id"] != user["_id"]:
        abort(403)
    _, next_status, pass_label = stage
    passed = request.form.get("action") == "通過"
    comment = request.form.get("comment", "").strip()
    if not passed and not comment:
        flash("退回時請寫明需修正之處", "error")
        return redirect(url_for("visit_detail", vid=vid))
    signature = take_signature() if passed else ""
    if signature is None:
        flash(SIGN_MSG, "error")
        return redirect(url_for("visit_detail", vid=vid))
    new_status = next_status if passed else "退回"
    review = {"by": user["name"], "role": codes.ROLES[user["role"]], "action": pass_label if passed else "退回",
              "comment": comment, "at": now_str(), "signature": signature}
    db.visits.update_one({"_id": vid}, {"$set": {"status": new_status}, "$push": {"reviews": review}})
    for uid in {visit["worker_id"], visit.get("author_id", visit["worker_id"])} - {user["_id"]}:
        socketio.emit("notify", {"text": f"{case['case_no']} 第 {visit['seq']} 次訪視紀錄：{review['action']}"
                                         f"{'（' + comment + '）' if comment else ''}"}, to=f"user_{uid}")
    if new_status in codes.VISIT_STAGES:
        next_role = codes.VISIT_STAGES[new_status][0]
        notify_role(next_role, f"{case['case_no']} 第 {visit['seq']} 次訪視紀錄待你{new_status[1:]}",
                    org=case.get("org") if next_role == "org_window" else None)
    flash(f"已{review['action']}此紀錄", "ok")
    return redirect(url_for("visit_detail", vid=vid))


@app.route("/visits/<vid>/submit", methods=["POST"])
@login_required("worker", "intern")
def visit_submit(user, vid):
    """草稿或退回後重新送出：前面的簽署全部重來。實習生寫的從帶領社工開始，關訪員寫的從受案單位窗口開始。"""
    visit = db.visits.find_one({"_id": vid})
    if not visit or visit.get("author_id", visit["worker_id"]) != user["_id"] or visit["status"] not in ("草稿", "退回"):
        abort(404)
    first = codes.first_stage(user["role"])
    db.visits.update_one({"_id": vid}, {"$set": {"status": first, "submitted_at": now_str()}})
    flash(f"已重新送出，等待{'帶領社工審核' if first == codes.INTERN_FIRST_STAGE else '受案單位窗口簽署'}", "ok")
    return redirect(url_for("visit_detail", vid=vid))


# ================================================================ 結案評估表
@app.route("/cases/<cid>/closure", methods=["GET", "POST"])
@login_required("worker")
def closure_new(user, cid):
    case = get_case_or_404(user, cid)
    p = case_progress(case)
    if request.method == "POST":
        f = request.form
        db.closures.insert_one({
            "_id": new_id("cl"), "case_id": cid, "eval_date": f["eval_date"],
            "status_desc": f["status_desc"], "reasons": f.getlist("reasons"),
            "risk_factors": f.getlist("risk_factors"), "resources_given": f.get("resources_given", ""),
            "status": "待受案單位簽署", "submitted_by": user["name"], "created_at": now_str(),
            "decision": "", "chief_result": "", "steps": [],
        })
        db.cases.update_one({"_id": cid}, {"$set": {"status": "待結案"}})
        notify_role("org_window", f"{case['case_no']} 結案評估表待你簽署", org=case.get("org"))
        flash("結案評估已送出，等待受案單位窗口簽署", "ok")
        return redirect(url_for("case_detail", cid=cid))
    # 系統預帶：依訪視次數與歷次勾選建議結案原因與風險因子
    suggested = []
    if p["visit_count"] >= codes.DEADLINES["target_visits"]:
        suggested.append(codes.CLOSURE_REASONS[0])
    if any(v["has_risk"] for v in p["visits"]):
        suggested.append(codes.CLOSURE_REASONS[1])
    if any(v["accept_status"] == "到宅後拒絕服務" for v in p["visits"]):
        suggested.append(codes.CLOSURE_REASONS[3])
    seen_risks = sorted({r for v in p["visits"] for r in v.get("risk_factors", [])})
    return render_template("closure_form.html", case=case, p=p, suggested=suggested, seen_risks=seen_risks,
                           today=now().strftime("%Y-%m-%d"))


def closure_step(user, clid, expect_status):
    closure = db.closures.find_one({"_id": clid}) or abort(404)
    case = get_case_or_404(user, closure["case_id"])
    if closure["status"] != expect_status:
        abort(400)
    return closure, case


def add_step(closure, user, stage, action, note, new_status, extra=None, signature=""):
    step = {"stage": stage, "by": user["name"], "role": codes.ROLES[user["role"]], "action": action,
            "note": note, "at": now_str(), "signature": signature}
    update = {"status": new_status, "steps": closure.get("steps", []) + [step]}
    update.update(extra or {})
    db.closures.update_one({"_id": closure["_id"]}, {"$set": update})


@app.route("/closures/<clid>/org-sign", methods=["POST"])
@login_required("org_window")
def closure_org_sign(user, clid):
    """受案單位服務窗口檢核結案評估表並簽署，案件轉回集中篩派案窗口。"""
    closure, case = closure_step(user, clid, "待受案單位簽署")
    signature = take_signature()
    if signature is None:
        flash(SIGN_MSG, "error")
        return redirect(url_for("case_detail", cid=case["_id"]) + "#closure")
    add_step(closure, user, "受案單位簽署", "簽署", request.form.get("note", ""), "待窗口決定", signature=signature)
    notify_role("window", f"{case['case_no']} 結案評估已轉回，待你決定")
    flash("已簽署，結案評估轉回集中篩派案窗口", "ok")
    return redirect(url_for("case_detail", cid=case["_id"]) + "#closure")


@app.route("/closures/<clid>/decide", methods=["POST"])
@login_required("window")
def closure_decide(user, clid):
    """集中篩派案窗口決定：結案、繼續追蹤或轉派。主管覆核同意後才生效。"""
    closure, case = closure_step(user, clid, "待窗口決定")
    decision = request.form.get("decision", "")
    if decision not in codes.CLOSURE_DECISIONS:
        abort(400)
    signature = take_signature()
    if signature is None:
        flash(SIGN_MSG, "error")
        return redirect(url_for("case_detail", cid=case["_id"]) + "#closure")
    add_step(closure, user, "窗口決定", decision, request.form.get("note", ""), "待主管覆核",
             {"decision": decision}, signature=signature)
    notify_role("supervisor", f"{case['case_no']} 窗口決定「{decision}」，待你覆核")
    flash(f"已決定「{decision}」，送縣市督導／主管覆核", "ok")
    return redirect(url_for("case_detail", cid=case["_id"]) + "#closure")


@app.route("/closures/<clid>/approve", methods=["POST"])
@login_required("supervisor")
def closure_approve(user, clid):
    """縣市督導／主管覆核：同意則窗口的決定生效；不同意須說明原因，退回窗口重新決定。"""
    closure, case = closure_step(user, clid, "待主管覆核")
    result, note = request.form.get("result"), request.form.get("note", "").strip()
    if result not in ("同意", "不同意"):
        abort(400)
    if result == "不同意" and not note:
        return render_template("error.html", code=400, msg="不同意時請說明原因"), 400
    if result == "同意":
        signature = take_signature()
        if signature is None:
            flash(SIGN_MSG, "error")
            return redirect(url_for("case_detail", cid=case["_id"]) + "#closure")
        add_step(closure, user, "主管覆核", "同意", note, "已核定", {"chief_result": "同意"}, signature=signature)
        db.cases.update_one({"_id": case["_id"]},
                            {"$set": {"status": codes.CLOSURE_DECISIONS[closure["decision"]]}})
    else:
        add_step(closure, user, "主管覆核", "不同意", note, "待窗口決定", {"decision": ""})
        notify_role("window", f"{case['case_no']} 主管不同意結案決定：{note}")
    flash(f"已覆核：{result}", "ok")
    return redirect(url_for("case_detail", cid=case["_id"]) + "#closure")


# ================================================================ 風險回報與警示
@app.route("/alerts")
@login_required("window", "supervisor")
def alerts(user):
    items = db.alerts.find(sort=("created_at", -1))
    return render_template("alerts.html", items=items, now_s=now_str())


SIGN_PREFIX = "data:image/png;base64,"


def valid_signature(sig):
    """手寫簽名：畫布輸出的 PNG（data URL），解得開、是 PNG、不超過 300 KB 才收。"""
    if not sig or not sig.startswith(SIGN_PREFIX) or len(sig) > 400_000:
        return False
    try:
        raw = base64.b64decode(sig[len(SIGN_PREFIX):], validate=True)
    except (binascii.Error, ValueError):
        return False
    return raw.startswith(b"\x89PNG") and len(raw) > 200


def take_signature():
    """同意類的簽核（簽署、審核通過、同意、核定）要附手寫簽名；回傳簽名，缺少時回傳 None。退回不用簽名。"""
    sig = request.form.get("signature", "")
    if valid_signature(sig):
        return sig
    return "" if not app.config["SIGNATURE_REQUIRED"] else None


SIGN_MSG = "簽署前請先手寫簽名"


@app.route("/alerts/<aid>/ack", methods=["POST"])
@login_required("window", "supervisor")
def alert_ack(user, aid):
    """系統簽收不等於法定通報：保護情事要一併填「已通報時間與對象」（兒少權益保障法第 53 條，24 小時內）。"""
    alert = db.alerts.find_one({"_id": aid}) or abort(404)
    data = request.get_json(silent=True) or request.form
    reported_to = data.get("reported_to", "")
    reported_at = data.get("reported_at", "").replace("T", " ")
    signature = data.get("signature", "")
    msg = ""
    if alert["status"] == "已簽收":
        msg = "這筆回報已經有人簽收了"
    elif alert["type"] == "保護情事" and (reported_to not in codes.REPORT_TARGETS or not reported_at):
        msg = "保護情事簽收時要填寫已通報的時間與對象"
    elif not valid_signature(signature) and app.config["SIGNATURE_REQUIRED"]:
        msg = "簽收要手寫簽名"
    if msg:
        if request.headers.get("X-Requested-With") == "fetch":
            return jsonify({"ok": False, "error": msg}), 400
        flash(msg, "error")
        return redirect(url_for("alerts") + f"#alert-{aid}")
    db.alerts.update_one({"_id": aid}, {"$set": {
        "status": "已簽收", "ack_by": user["name"], "ack_at": now_str(),
        "reported_to": reported_to, "reported_at": reported_at, "report_note": data.get("report_note", ""),
        "ack_signature": signature}})
    audit(user, "簽收風險回報", db.cases.find_one({"_id": alert["case_id"]}), f"{alert['type']}（手寫簽名）")
    socketio.emit("alert_ack", {"_id": aid, "by": user["name"]}, to="staff")
    if request.headers.get("X-Requested-With") == "fetch":
        return jsonify({"ok": True})
    flash("已簽收", "ok")
    return redirect(request.referrer or url_for("alerts"))


# ================================================================ 家訪錄音與逐字稿
def can_use_recording(user, r, case):
    """看逐字稿、編輯：錄音的人、該案關訪員（帶領社工）；主管可看。受案單位窗口、派案窗口不開放。"""
    if user["role"] not in codes.RECORDING_LISTEN_ROLES:
        return False
    if user["role"] == "supervisor":
        return True
    return user["_id"] in (r["uploader_id"], case.get("worker_id"))


def get_recording_or_404(user, rid):
    r = db.recordings.find_one({"_id": rid}) or abort(404)
    case = get_case_or_404(user, r["case_id"])
    if not can_use_recording(user, r, case):
        abort(404)
    return r, case


def run_transcription(rid):
    """背景工作：解密到暫存檔 → 本機語音辨識 → 存逐字稿 → 刪暫存檔 → 推播通知錄音的人。"""
    import tempfile
    with app.app_context():
        r = db.recordings.find_one({"_id": rid})
        if not r or not r.get("file"):
            return
        db.recordings.update_one({"_id": rid}, {"$set": {"status": "轉錄中"}})
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(suffix="." + r.get("ext", "webm"), delete=False) as f:
                f.write(rec.load_decrypted(r["file"]))
                tmp = f.name
            out = stt.transcribe(tmp)
            text = stt.format_transcript(out["segments"])
            db.recordings.update_one({"_id": rid}, {"$set": {
                "status": "已轉錄", "transcript": text, "engine": out["engine"], "transcribed_at": now_str(),
                "error": ""}})
            msg = f"{r['case_no']} 的錄音已轉成逐字稿，請校對"
        except Exception as exc:
            db.recordings.update_one({"_id": rid}, {"$set": {"status": "轉錄失敗", "error": str(exc)[:200]}})
            msg = f"{r['case_no']} 的錄音沒有自動轉成逐字稿：{str(exc)[:60]}"
        finally:
            if tmp:
                rec.delete_file(tmp)  # 解密後的暫存檔一定刪掉
        socketio.emit("transcript_done", {"rid": rid, "text": msg}, to=f"user_{r['uploader_id']}")


@app.route("/cases/<cid>/recordings/new")
@login_required("worker", "intern")
def recording_new(user, cid):
    case = get_case_or_404(user, cid)
    items = [r for r in db.recordings.find({"case_id": cid}, sort=("created_at", -1))
             if can_use_recording(user, r, case)]
    return render_template("recording_new.html", case=masked_case(user, case), items=items,
                           engine=stt.engine_name(), days=rec.RETENTION_DAYS,
                           today=now().strftime("%Y-%m-%d"))


@app.route("/cases/<cid>/recordings", methods=["POST"])
@login_required("worker", "intern")
def recording_upload(user, cid):
    case = get_case_or_404(user, cid)
    f = request.form
    audio = request.files.get("audio")
    errors = []
    if f.get("informed") != "1" or f.get("consent_method") not in codes.CONSENT_METHODS \
            or not f.get("consent_by", "").strip() or any(f.get(k) != "1" for k in codes.CONSENT_PARTIES):
        errors.append("錄音要先取得案主與家屬同意（勾選雙方同意、寫下誰同意與同意方式），沒有同意不能錄音")
    if not audio or not audio.filename:
        errors.append("沒有收到錄音檔")
    elif rec.base_mime(audio.mimetype) not in rec.ALLOWED_TYPES:
        errors.append("只接受音訊檔（webm、m4a、mp3、wav）")
    raw = audio.read() if audio and not errors else b""
    if not errors and not raw:
        errors.append("錄音檔是空的")
    if errors:
        return jsonify({"ok": False, "error": "；".join(errors)}), 400
    rid = new_id("r")
    mime = rec.base_mime(audio.mimetype)
    doc = {
        "_id": rid, "case_id": cid, "case_no": case["case_no"], "visit_id": "",
        "uploader_id": user["_id"], "uploader_name": user["name"], "uploader_role": user["role"],
        "consent": {"by": f["consent_by"].strip(), "method": f["consent_method"], "at": now_str(),
                    "parties": list(codes.CONSENT_PARTIES.values())},
        "file": rec.save_encrypted(rid, raw), "mime": mime, "ext": rec.EXT.get(mime, "webm"), "size": len(raw),
        "duration": int(float(f.get("duration") or 0)), "status": "待轉錄", "transcript": "", "engine": "",
        "summary": "", "summary_mode": "", "error": "", "created_at": now_str(),
        "delete_after": rec.delete_after(), "audio_deleted_at": "",
    }
    db.recordings.insert_one(doc)
    audit(user, "上傳家訪錄音", case, f"{doc['duration']} 秒，同意：{doc['consent']['by']}／{doc['consent']['method'][:4]}")
    if app.config["STT_SYNC"]:
        run_transcription(rid)
    else:
        socketio.start_background_task(run_transcription, rid)
    return jsonify({"ok": True, "url": url_for("recording_detail", rid=rid)})


@app.route("/recordings/<rid>")
@login_required("worker", "intern", "supervisor")
def recording_detail(user, rid):
    r, case = get_recording_or_404(user, rid)
    return render_template("recording_detail.html", r=r, case=masked_case(user, case),
                           can_edit=user["_id"] in (r["uploader_id"], case.get("worker_id")),
                           reasons=codes.REVEAL_REASONS)


@app.route("/recordings/<rid>/retry", methods=["POST"])
@login_required("worker", "intern")
def recording_retry(user, rid):
    """轉錄失敗（例如當時還沒安裝語音辨識套件）時，裝好後可以重新轉錄；音檔已刪除就只能手動輸入。"""
    r, case = get_recording_or_404(user, rid)
    if user["_id"] not in (r["uploader_id"], case.get("worker_id")) or r["status"] != "轉錄失敗" or not r.get("file"):
        abort(400)
    db.recordings.update_one({"_id": rid}, {"$set": {"status": "待轉錄", "error": ""}})
    if app.config["STT_SYNC"]:
        run_transcription(rid)
    else:
        socketio.start_background_task(run_transcription, rid)
    flash("已重新開始轉錄，完成後這頁會自動更新", "ok")
    return redirect(url_for("recording_detail", rid=rid))


@app.route("/recordings/<rid>/audio", methods=["POST"])
@login_required("worker", "intern", "supervisor")
def recording_audio(user, rid):
    """播放錄音：用 POST 才能帶 CSRF token 與事由；每次播放都記錄。主管須填事由。"""
    r, case = get_recording_or_404(user, rid)
    if not r.get("file"):
        abort(410)
    reason = request.form.get("reason", "")
    if user["role"] == "supervisor" and reason not in codes.REVEAL_REASONS:
        abort(400)
    audit(user, "播放家訪錄音", case, reason or "本人／帶領社工校對逐字稿")
    resp = Response(rec.load_decrypted(r["file"]), mimetype=r["mime"])
    resp.headers["Cache-Control"] = "no-store"  # 不讓瀏覽器把解密後的音檔留在快取
    resp.headers["Content-Disposition"] = "inline"
    return resp


@app.route("/recordings/<rid>/transcript", methods=["POST"])
@login_required("worker", "intern")
def recording_transcript(user, rid):
    r, case = get_recording_or_404(user, rid)
    if user["_id"] not in (r["uploader_id"], case.get("worker_id")):
        abort(403)
    db.recordings.update_one({"_id": rid}, {"$set": {
        "transcript": request.form.get("transcript", ""), "edited_by": user["name"], "edited_at": now_str(),
        "status": "已校對"}})
    flash("逐字稿已儲存", "ok")
    return redirect(url_for("recording_detail", rid=rid))


@app.route("/recordings/<rid>/summary", methods=["POST"])
@login_required("worker", "intern")
def recording_summary(user, rid):
    r, case = get_recording_or_404(user, rid)
    if not r.get("transcript", "").strip():
        flash("還沒有逐字稿，無法整理摘要", "error")
        return redirect(url_for("recording_detail", rid=rid))
    summary, mode = rec.summarize(r["transcript"])
    db.recordings.update_one({"_id": rid}, {"$set": {"summary": summary, "summary_mode": mode}})
    flash("已整理成訪視摘要草稿，請確認後再帶入紀錄表", "ok")
    return redirect(url_for("recording_detail", rid=rid) + "#summary")


@app.route("/recordings/<rid>/delete-audio", methods=["POST"])
@login_required("worker", "intern", "supervisor")
def recording_delete_audio(user, rid):
    r, case = get_recording_or_404(user, rid)
    rec.delete_file(r.get("file"))
    db.recordings.update_one({"_id": rid}, {"$set": {"file": "", "audio_deleted_at": now_str()}})
    audit(user, "刪除家訪錄音", case, "手動刪除，保留逐字稿")
    flash("音檔已刪除，逐字稿保留", "ok")
    return redirect(url_for("recording_detail", rid=rid))


def purge_expired_recordings():
    """超過保存期限的音檔自動刪除，只留逐字稿。"""
    n = 0
    for r in db.recordings.find():
        if r.get("file") and r["delete_after"] <= now_str():
            rec.delete_file(r["file"])
            db.recordings.update_one({"_id": r["_id"]}, {"$set": {"file": "", "audio_deleted_at": now_str()}})
            n += 1
    for ph in db.family_photos.find():  # 家系圖照片同樣到期刪除，只留辨識後的資料
        if ph.get("file") and ph["delete_after"] <= now_str():
            rec.delete_file(ph["file"])
            db.family_photos.update_one({"_id": ph["_id"]}, {"$set": {"file": ""}})
            n += 1
    return n


# ================================================================ AI 督導小幫手
# ================================================================ 社工訪視（調查）報告（法院酌定／改定親權）
def get_report_or_404(user, rid):
    """撰寫的社工本人與主管才看得到；其他人一律 404。"""
    r = db.custody_reports.find_one({"_id": rid})
    if not r or not (r["author_id"] == user["_id"] or user["role"] == "supervisor"):
        abort(404)
    return r


@app.route("/custody")
@login_required("worker", "supervisor")
def custody_list(user):
    flt = {} if user["role"] == "supervisor" else {"author_id": user["_id"]}
    items = db.custody_reports.find(flt, sort=("updated_at", -1))
    return render_template("custody_list.html", items=items)


def custody_save(user, report, f):
    """草稿直接存；送主管覆核要先通過必填檢查，沒過就留在表單上並列出缺漏。"""
    report.update(cf.parse_form(f))
    report["updated_at"] = now_str()
    if f.get("action") == "submit":
        miss = cf.missing_for_submit(report)
        if miss:
            flash("還缺：" + "、".join(miss), "error")
            return None
        report["status"] = "待主管覆核"
        report["submitted_at"] = now_str()
        notify_role("supervisor", f"{user['name']} 送出社工訪視報告 {report['data']['court_no']}，待你覆核")
    else:
        report["status"] = "草稿"
    return report


@app.route("/custody/new", methods=["GET", "POST"])
@login_required("worker")
def custody_new(user):
    report = {"data": {}, "parties": [], "children": [], "contacts": [], "status": "草稿"}
    if request.method == "POST":
        saved = custody_save(user, report, request.form)
        if saved:
            saved.update({"_id": new_id("cr"), "author_id": user["_id"], "author_name": user["name"],
                          "created_at": now_str(), "reviews": []})
            db.custody_reports.insert_one(saved)
            flash("已送主管覆核" if saved["status"] == "待主管覆核" else "草稿已儲存", "ok")
            return redirect(url_for("custody_detail", rid=saved["_id"]))
    return render_template("custody_form.html", r=report, cf=cf, today=now().strftime("%Y-%m-%d"))


@app.route("/custody/<rid>/edit", methods=["GET", "POST"])
@login_required("worker")
def custody_edit(user, rid):
    report = get_report_or_404(user, rid)
    if report["author_id"] != user["_id"] or report["status"] not in ("草稿", "退回修改"):
        abort(403)  # 送出後就鎖定，退回修改才能再改
    if request.method == "POST":
        saved = custody_save(user, report, request.form)
        if saved:
            db.custody_reports.update_one({"_id": rid}, {"$set": {k: v for k, v in saved.items() if k != "_id"}})
            flash("已送主管覆核" if saved["status"] == "待主管覆核" else "草稿已儲存", "ok")
            return redirect(url_for("custody_detail", rid=rid))
    return render_template("custody_form.html", r=report, cf=cf, today=now().strftime("%Y-%m-%d"))


@app.route("/custody/<rid>")
@login_required("worker", "supervisor")
def custody_detail(user, rid):
    report = get_report_or_404(user, rid)
    if report["author_id"] != user["_id"]:
        audit(user, "查看社工訪視報告", detail=report["data"].get("court_no", ""))
    return render_template("custody_detail.html", r=report, cf=cf)


@app.route("/custody/<rid>/review", methods=["POST"])
@login_required("supervisor")
def custody_review(user, rid):
    report = get_report_or_404(user, rid)
    action = request.form.get("action")
    comment = request.form.get("comment", "").strip()
    if report["status"] != "待主管覆核" or action not in ("核定", "退回修改"):
        abort(400)
    if action == "退回修改" and not comment:
        flash("退回時請寫下要修改的地方", "error")
        return redirect(url_for("custody_detail", rid=rid))
    signature = take_signature() if action == "核定" else ""
    if signature is None:
        flash(SIGN_MSG, "error")
        return redirect(url_for("custody_detail", rid=rid))
    db.custody_reports.update_one({"_id": rid}, {
        "$set": {"status": action, "updated_at": now_str()},
        "$push": {"reviews": {"by": user["name"], "role": codes.ROLES[user["role"]], "action": action,
                              "comment": comment, "at": now_str(), "signature": signature}},
    })
    socketio.emit("notify", {"text": f"社工訪視報告 {report['data'].get('court_no', '')}：{action}"},
                  to=f"user_{report['author_id']}")
    flash(f"已{action}", "ok")
    return redirect(url_for("custody_detail", rid=rid))


@app.route("/assistant")
@login_required()
def assistant(user):
    logs = db.ai_logs.find({"user_id": user["_id"]}, sort=("at", 1))[-20:]
    return render_template("assistant.html", logs=logs)


@app.route("/api/assistant", methods=["POST"])
@login_required()
def api_assistant(user):
    question = (request.get_json() or {}).get("question", "").strip()
    if not question:
        return jsonify({"error": "請輸入問題"}), 400
    result = ask_assistant(question, user)
    db.ai_logs.insert_one({"user_id": user["_id"], "question": question, "answer": result["answer"],
                           "mode": result["mode"], "at": now_str()})
    return jsonify(result)


# ================================================================ RESTful API
@app.route("/api/cases")
@login_required()
def api_cases(user):
    out = []
    for c in visible_cases(user):
        p = case_progress(c)
        out.append({"case_no": c["case_no"], "type": c["case_type"], "status": c["status"],
                    "worker": user_name(c["worker_id"]), "visits": p["visit_count"],
                    "tasks": p["tasks"]})
    return jsonify(out)


@app.route("/api/stats")
@login_required("window", "supervisor")
def api_stats(user):
    cases = db.cases.find()
    visits = db.visits.find()
    by_type = {t: sum(1 for c in cases if c["case_type"] == t) for t in codes.CASE_TYPES}
    first_ok = 0
    for c in cases:
        vs = [v for v in visits if v["case_id"] == c["_id"]]
        if vs and (parse(min(v["visit_date"] for v in vs)) - parse(c["dispatch_date"][:10])).days <= 7:
            first_ok += 1
    acks = [a for a in db.alerts.find({"status": "已簽收"})]
    avg_ack = (sum((parse(a["ack_at"]) - parse(a["created_at"])).total_seconds() for a in acks)
               / len(acks) / 60) if acks else 0
    return jsonify({"by_type": by_type, "first_visit_rate": round(first_ok / max(len(cases), 1) * 100),
                    "avg_ack_minutes": round(avg_ack), "total_cases": len(cases), "total_visits": len(visits)})


@app.route("/demo/reset", methods=["POST"])
@login_required("supervisor")  # 會清掉所有資料，只開放主管
def demo_reset(user):
    seed(force=True)
    session.clear()
    flash("展示資料已重設，請重新登入", "ok")
    return redirect(url_for("login"))


@app.errorhandler(400)
def bad_request(err):
    if getattr(err, "description", "") == "csrf":
        return render_template("error.html", code=400, msg="表單已過期或來源不明，請重新整理頁面後再送出"), 400
    return render_template("error.html", code=400, msg="送出的資料不正確"), 400


@app.errorhandler(413)
def too_large(_):
    if request.path.endswith("/recordings"):
        return jsonify({"ok": False, "error": "錄音檔超過 50 MB，請分段錄音"}), 413
    return render_template("error.html", code=413, msg="檔案太大"), 413


@app.errorhandler(403)
def forbidden(_):
    return render_template("error.html", code=403, msg="你的角色沒有這個功能的權限"), 403


@app.errorhandler(404)
def not_found(_):
    return render_template("error.html", code=404, msg="找不到資料，或這不是你負責的案件"), 404


# ================================================================ SocketIO 事件
@socketio.on("connect")
def on_connect():
    user = current_user()
    if not user:
        return False
    join_room(f"user_{user['_id']}")
    if user["role"] in ("window", "supervisor"):
        join_room("staff")              # 集中篩派案窗口、主管：全縣市
    elif user["role"] == "org_window":
        join_room(f"org_{user['org']}")  # 受案單位窗口：只收本單位
    emit("notify", {"text": f"{user['name']} 已連線即時通知", "silent": True})


@socketio.on("sos")
def on_sos(data):
    """關訪員或同行實習生在手機上按求救（WebSocket 直接送出，不需重新整理頁面）。"""
    user = current_user()
    chk = my_outing(user, data.get("sid")) if user else None
    if not chk:
        return
    db.safety_checks.update_one({"_id": chk["_id"]}, {"$set": {"status": "求救"}})
    chk["status"] = "求救"
    case = db.cases.find_one({"_id": chk["case_id"]})
    push_alert("訪視人員求救", case, f"{user['name']} 訪視中按下求救，請立即聯繫", hours=1, by=user["name"])
    socketio.emit("outing_update", chk, to="staff")
    socketio.emit("outing_update", chk, to=f"org_{case.get('org', '')}")
    emit("notify", {"text": "已發出求救通知給窗口與主管。若有立即危險請直接撥打 110。"})


seed()
socketio.start_background_task(watch_outings)

if __name__ == "__main__":
    print(f"[app] 資料庫模式：{db.backend}　開啟 http://localhost:5000")
    socketio.run(app, host="0.0.0.0", port=int(os.getenv("PORT", 5000)), debug=False,
                 allow_unsafe_werkzeug=True)
