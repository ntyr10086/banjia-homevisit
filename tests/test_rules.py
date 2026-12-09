"""審查後補上的規則：教材時限與資格、資安、法定通報欄位、實習生紀錄、待確認假設。"""
import re
from datetime import datetime


import app as appmod
import codes
from logic import mask_address, mask_name, mask_phone


def case_by_no(db, no):
    return db.cases.find_one({"case_no": no})


def visit_data(day, **extra):
    data = {"visit_date": day, "accept_status": "到宅後接受服務", "has_risk": "無",
            "summary": "測試", "action": "submit"}
    data.update({f"grade_{i}": "1" for i in range(10)})
    data.update(extra)
    return data


# ---------------------------------------------------------------- 教材規則
def test_unqualified_worker_cannot_be_assigned(db, login):
    case = case_by_no(db, "C115-0101")
    r = login("orgwin").post(f"/cases/{case['_id']}/assign", data={"worker_id": "u_worker4"})
    assert r.status_code == 302
    assert case_by_no(db, "C115-0101")["worker_id"] == "u_worker1"  # 沒有被改派


def test_qualified_worker_can_be_assigned(db, login):
    case = case_by_no(db, "C115-0101")
    login("orgwin").post(f"/cases/{case['_id']}/assign", data={"worker_id": "u_worker2"})
    assert case_by_no(db, "C115-0101")["worker_id"] == "u_worker2"


def test_visit_within_a_week_needs_reason(db, login):
    case = case_by_no(db, "C115-0072")  # 上次訪視在 3 天前
    c = login("worker1")
    today = datetime.now().strftime("%Y-%m-%d")
    before = db.visits.count({"case_id": case["_id"]})
    c.post(f"/cases/{case['_id']}/visits/new", data=visit_data(today))
    assert db.visits.count({"case_id": case["_id"]}) == before
    c.post(f"/cases/{case['_id']}/visits/new", data=visit_data(today, interval_note="案家臨時需要加訪"))
    assert db.visits.count({"case_id": case["_id"]}) == before + 1


def test_outing_needs_day_before_confirmation(db, login):
    case = case_by_no(db, "C115-0098")
    c = login("worker1")
    c.post(f"/cases/{case['_id']}/safety", data={"duration": "60", "late_reason": "測試"})
    assert db.safety_checks.count({"case_id": case["_id"]}) == 0
    c.post(f"/cases/{case['_id']}/safety", data={"duration": "60", "late_reason": "測試",
                                                 "unconfirmed_reason": "案家今天才約成"})
    chk = db.safety_checks.find({"case_id": case["_id"]})[0]
    assert chk["day_before_confirmed"] is False and chk["unconfirmed_reason"]


def test_outing_after_8pm_needs_reason(db, login, monkeypatch):
    late = datetime.now().replace(hour=19, minute=30)
    monkeypatch.setattr("logic.now", lambda: late)
    monkeypatch.setattr("app.now", lambda: late)
    case = case_by_no(db, "C115-0098")
    c = login("worker1")
    c.post(f"/cases/{case['_id']}/safety", data={"duration": "60", "confirmed": "1"})
    assert db.safety_checks.count({"case_id": case["_id"]}) == 0
    c.post(f"/cases/{case['_id']}/safety", data={"duration": "60", "confirmed": "1", "late_reason": "案家只能晚上"})
    chk = db.safety_checks.find({"case_id": case["_id"]})[0]
    assert chk["after_hours"] is True


def test_progress_lists_month_and_confirm_tasks(db):
    from logic import case_progress
    labels = [t["label"] for t in case_progress(case_by_no(db, "C115-0098"))["tasks"]]
    assert any(x.startswith("本月訪視") for x in labels)
    assert any(x.startswith("前 1 日電話確認") for x in labels)  # 種子資料約了明天訪視


# ---------------------------------------------------------------- 資安
def test_csrf_blocks_post_without_token(db):
    appmod.app.config["CSRF_ENABLED"] = True
    try:
        c = appmod.app.test_client()
        page = c.get("/login").get_data(as_text=True)
        token = re.search(r'name="_csrf" value="([^"]+)"', page).group(1)
        assert c.post("/login", data={"username": "worker1", "password": "demo1234"}).status_code == 400
        r = c.post("/login", data={"username": "worker1", "password": "demo1234", "_csrf": token})
        assert r.status_code == 302
        # fetch 走標頭
        assert c.post("/api/assistant", json={"question": "我有哪些待辦"}).status_code == 400
        assert c.post("/api/assistant", json={"question": "我有哪些待辦"},
                      headers={"X-CSRFToken": token}).status_code == 200
    finally:
        appmod.app.config["CSRF_ENABLED"] = False


def test_secret_key_is_not_a_known_default():
    assert appmod.app.config["SECRET_KEY"] not in ("change-me-in-env", "dev", "")
    assert len(appmod.app.config["SECRET_KEY"]) >= 32


def test_masking_helpers():
    assert mask_name("張雅芳") == "張○芳"
    assert mask_phone("0900-112-233") == "0900-***-233"
    assert mask_address("○○市東區勝利路 12 巷 5 號") == "○○市東區＊＊＊"


def test_org_window_sees_masked_until_reason_given(db, login):
    case = case_by_no(db, "C115-0098")
    c = login("orgwin")
    page = c.get(f"/cases/{case['_id']}").get_data(as_text=True)
    assert "0900-224-561" not in page and "黃建誠" not in page
    c.post(f"/cases/{case['_id']}/reveal", data={"reason": "其他（請說明）"})  # 其他沒寫說明
    assert db.audit_logs.count() == 0
    c.post(f"/cases/{case['_id']}/reveal", data={"reason": "約訪或聯繫案家"})
    page = c.get(f"/cases/{case['_id']}").get_data(as_text=True)
    assert "0900-224-561" in page and "黃建誠" in page
    log = db.audit_logs.find()[0]
    assert log["user_name"] == "周雅雯" and log["detail"] == "約訪或聯繫案家"
    assert login("super").get("/audit").status_code == 200
    assert login("window").get("/audit").status_code == 403


def test_assigned_worker_sees_full_contact(db, login):
    case = case_by_no(db, "C115-0098")
    assert "0900-224-561" in login("worker1").get(f"/cases/{case['_id']}").get_data(as_text=True)


def test_intern_cannot_reveal(db, login):
    case = case_by_no(db, "C115-0098")
    c = login("intern1")
    assert "0900-224-561" not in c.get(f"/cases/{case['_id']}").get_data(as_text=True)
    assert c.post(f"/cases/{case['_id']}/reveal", data={"reason": "約訪或聯繫案家"}).status_code == 403


def test_only_supervisor_can_reset_demo(db, login):
    assert login("worker1").post("/demo/reset").status_code == 403
    assert login("super").post("/demo/reset").status_code == 302


# ---------------------------------------------------------------- 保護情事簽收要填法定通報
def protection_alert(db, login):
    case = case_by_no(db, "C115-0098")
    login("worker1").post(f"/cases/{case['_id']}/visits/new", data=visit_data(
        "2026-12-06", has_risk="有", protection=["責打虐待體罰"], risk_note="手臂瘀青"))
    return db.alerts.find({"type": "保護情事"})[0]


def test_protection_ack_requires_report_fields(db, login, signing):
    a = protection_alert(db, login)
    c = login("window")
    r = c.post(f"/alerts/{a['_id']}/ack", headers={"X-Requested-With": "fetch"})
    assert r.status_code == 400
    assert db.alerts.find_one({"_id": a["_id"]})["status"] == "待簽收"
    form = {"reported_to": codes.REPORT_TARGETS[0], "reported_at": "2026-12-06T15:30", "report_note": "單號 123"}
    c.post(f"/alerts/{a['_id']}/ack", data=form)                       # 沒簽名不收
    assert db.alerts.find_one({"_id": a["_id"]})["status"] == "待簽收"
    c.post(f"/alerts/{a['_id']}/ack", data=dict(form, signature=signing()))
    saved = db.alerts.find_one({"_id": a["_id"]})
    assert saved["status"] == "已簽收" and saved["reported_at"] == "2026-12-06 15:30"
    assert saved["ack_signature"].startswith("data:image/png;base64,")


def test_other_alert_can_ack_directly(db, login, signing):
    case = case_by_no(db, "C115-0098")
    login("worker1").post(f"/cases/{case['_id']}/contacts", data={
        "at": "2026-12-06T10:00", "method": "電話", "target": "父", "result": "拒訪", "note": "不需要"})
    a = db.alerts.find({"type": "案家拒訪"})[0]
    c = login("window")
    r = c.post(f"/alerts/{a['_id']}/ack", headers={"X-Requested-With": "fetch"})
    assert r.status_code == 400 and r.get_json()["error"] == "簽收要手寫簽名"
    r = c.post(f"/alerts/{a['_id']}/ack", headers={"X-Requested-With": "fetch"},
               json={"signature": "data:image/png;base64,AAAA"})        # 不是 PNG
    assert r.status_code == 400
    r = c.post(f"/alerts/{a['_id']}/ack", headers={"X-Requested-With": "fetch"}, json={"signature": signing()})
    assert r.status_code == 200
    saved = db.alerts.find_one({"_id": a["_id"]})
    assert saved["ack_by"] == "陳怡君" and saved["ack_signature"]
    assert db.audit_logs.find({"action": "簽收風險回報"})


# ---------------------------------------------------------------- 實習生寫紀錄，帶領社工先審
def intern_visit(db, login):
    case = case_by_no(db, "C115-0098")
    login("intern1").post(f"/cases/{case['_id']}/visits/new", data=visit_data("2026-12-06"))
    return db.visits.find({"case_id": case["_id"]})[0]


def test_intern_visit_goes_to_mentor_first(db, login):
    v = intern_visit(db, login)
    assert v["status"] == "待帶領社工審核" and v["author_id"] == "u_intern1"
    assert login("orgwin").post(f"/visits/{v['_id']}/review", data={"action": "通過"}).status_code == 403
    assert login("worker2").post(f"/visits/{v['_id']}/review", data={"action": "通過"}).status_code == 404
    login("worker1").post(f"/visits/{v['_id']}/review", data={"action": "通過", "comment": "可以"})
    assert db.visits.find_one({"_id": v["_id"]})["status"] == "待受案單位簽署"


def test_returned_intern_visit_restarts_from_mentor(db, login):
    v = intern_visit(db, login)
    login("worker1").post(f"/visits/{v['_id']}/review", data={"action": "退回", "comment": "補兒少意見"})
    assert login("worker1").post(f"/visits/{v['_id']}/submit").status_code == 404  # 只有撰寫的實習生能重送
    login("intern1").post(f"/visits/{v['_id']}/submit")
    assert db.visits.find_one({"_id": v["_id"]})["status"] == "待帶領社工審核"


# ---------------------------------------------------------------- 待訪談確認的假設可以切換
def test_assigner_role_is_configurable(db, login, monkeypatch):
    case = case_by_no(db, "C115-0101")
    monkeypatch.setattr(codes, "ASSIGNER_ROLE", "window")
    assert login("orgwin").post(f"/cases/{case['_id']}/assign", data={"worker_id": "u_worker2"}).status_code == 403
    login("window").post(f"/cases/{case['_id']}/assign", data={"worker_id": "u_worker2"})
    assert case_by_no(db, "C115-0101")["worker_id"] == "u_worker2"


def test_assumptions_are_listed():
    assert set(codes.ASSUMPTIONS) == {"assigner", "record_deadline"}
    assert codes.RECORD_DEADLINE_STOP == "待派案窗口審核"


def test_intern_protection_draft_alerts_mentor(db, login):
    from app import socketio
    mentor = socketio.test_client(appmod.app, flask_test_client=login("worker1"))
    mentor.get_received()
    case = case_by_no(db, "C115-0098")
    login("intern1").post(f"/cases/{case['_id']}/visits/new", data=visit_data(
        "2026-12-06", action="draft", has_risk="有", protection=["責打虐待體罰"], risk_note="瘀青"))
    assert db.alerts.find({"type": "保護情事"})  # 草稿也立即建立
    assert any(m["name"] == "alert_new" for m in mentor.get_received())
