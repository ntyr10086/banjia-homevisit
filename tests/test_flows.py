"""角色與簽核流程測試：對應使用者 2026-12-07 的四點修正。"""
import pytest


def case_by_no(db, no):
    return db.cases.find_one({"case_no": no})


# ---------------------------------------------------------------- 1. 角色定位
def test_roles_are_distinct(db):
    import codes
    assert codes.ROLES["window"] == "集中篩派案窗口"
    assert codes.ROLES["org_window"] == "受案單位服務窗口"
    win = db.users.find_one({"username": "window"})
    orgw = db.users.find_one({"username": "orgwin"})
    assert "家防中心" in win["org"]                    # 集中篩派案窗口在縣市家防中心
    assert orgw["org"] == db.users.find_one({"username": "worker1"})["org"]  # 受案單位窗口在社區組織


def test_org_window_only_sees_own_org(db, login):
    other = case_by_no(db, "C115-0090")               # 乙單位的案件
    assert login("orgwin").get(f"/cases/{other['_id']}").status_code == 404
    assert login("orgwin2").get(f"/cases/{other['_id']}").status_code == 200


# ---------------------------------------------------------------- 2. 派案單需督導／主管簽核
def new_dispatch(login, db):
    c = login("window")
    r = c.post("/cases/new", data={
        "case_no": "C115-9001", "report_date": "2026-12-01", "case_type": "其他",
        "org": "幸福社區發展協會", "phone": "", "address": "", "summary": "測試",
        "m_name": ["甲", "", ""], "m_relation": ["母", "", ""], "m_birth": ["", "", ""],
        "m_role": ["caregiver", "target", "other"], "item_0": "1", "note_0": "",
    })
    assert r.status_code == 302
    return case_by_no(db, "C115-9001")


def test_dispatch_form_has_no_default_member_role(db, login):
    c = login("window")
    page = c.get("/cases/new").get_data(as_text=True)
    assert "selected>被通報兒少" not in page and 'value="target" selected' not in page
    r = c.post("/cases/new", data={
        "case_no": "C115-9002", "report_date": "2026-12-01", "case_type": "其他",
        "org": "幸福社區發展協會", "phone": "", "address": "", "summary": "測試",
        "m_name": ["甲", "乙"], "m_relation": ["母", ""], "m_birth": ["", ""],
        "m_role": ["caregiver", ""], "item_0": "1", "note_0": "",
    })
    assert r.status_code == 200 and "請選擇每位案家成員的身分" in r.get_data(as_text=True)
    assert case_by_no(db, "C115-9002") is None


def test_dispatch_requires_supervisor_sign(db, login):
    case = new_dispatch(login, db)
    assert case["status"] == "待主管簽核"
    assert [s["role"] for s in case["dispatch_signs"]] == ["集中篩派案窗口"]
    # 主管簽署前，受案單位看不到這筆派案
    assert login("orgwin").get(f"/cases/{case['_id']}").status_code == 404
    # 集中篩派案窗口不能自己簽主管那一欄
    assert login("window").post(f"/cases/{case['_id']}/dispatch-sign", data={"action": "簽署"}).status_code == 403
    login("super").post(f"/cases/{case['_id']}/dispatch-sign", data={"action": "簽署"})
    case = case_by_no(db, "C115-9001")
    assert case["status"] == "待指派"
    assert [s["role"] for s in case["dispatch_signs"]] == ["集中篩派案窗口", "縣市督導／主管"]
    # 派出後由受案單位窗口指派關訪員
    assert login("window").post(f"/cases/{case['_id']}/assign", data={"worker_id": "u_worker1"}).status_code == 403
    login("orgwin").post(f"/cases/{case['_id']}/assign", data={"worker_id": "u_worker1"})
    case = case_by_no(db, "C115-9001")
    assert case["status"] == "待約訪" and case["worker_id"] == "u_worker1"
    assert login("worker1").get(f"/cases/{case['_id']}").status_code == 200


def test_dispatch_return_and_resubmit(db, login):
    case = new_dispatch(login, db)
    login("super").post(f"/cases/{case['_id']}/dispatch-sign", data={"action": "退回", "comment": "案情不清楚"})
    assert case_by_no(db, "C115-9001")["status"] == "派案退回"
    login("window").post(f"/cases/{case['_id']}/dispatch-resubmit", data={"comment": "已補充"})
    assert case_by_no(db, "C115-9001")["status"] == "待主管簽核"


def test_org_window_cannot_assign_other_org_worker(db, login):
    case = new_dispatch(login, db)
    login("super").post(f"/cases/{case['_id']}/dispatch-sign", data={"action": "簽署"})
    r = login("orgwin").post(f"/cases/{case['_id']}/assign", data={"worker_id": "u_worker3"})
    assert r.status_code == 400


# ---------------------------------------------------------------- 3. 紀錄：受案單位簽署 → 窗口審核 → 主管覆核
def submit_visit(login, db, case_no="C115-0098"):
    case = case_by_no(db, case_no)
    c = login("worker1")
    data = {"visit_date": "2026-12-06", "accept_status": "到宅後接受服務", "has_risk": "無",
            "summary": "測試", "action": "submit"}
    data.update({f"grade_{i}": "1" for i in range(10)})
    assert c.post(f"/cases/{case['_id']}/visits/new", data=data).status_code == 302
    return db.visits.find({"case_id": case["_id"]}, sort=("seq", -1))[0]


@pytest.mark.parametrize("who,stage", [("window", 0), ("super", 0), ("super", 1), ("orgwin", 1)])
def test_review_stage_belongs_to_one_role(db, login, who, stage):
    v = submit_visit(login, db)
    if stage == 1:
        login("orgwin").post(f"/visits/{v['_id']}/review", data={"action": "通過"})
    r = login(who).post(f"/visits/{v['_id']}/review", data={"action": "通過"})
    assert r.status_code == 403


def test_visit_three_stage_review(db, login):
    v = submit_visit(login, db)
    assert v["status"] == "待受案單位簽署"
    steps = [("orgwin", "待派案窗口審核"), ("window", "待主管覆核"), ("super", "核定")]
    for who, expect in steps:
        login(who).post(f"/visits/{v['_id']}/review", data={"action": "通過", "comment": "ok"})
        assert db.visits.find_one({"_id": v["_id"]})["status"] == expect
    roles = [r["role"] for r in db.visits.find_one({"_id": v["_id"]})["reviews"]]
    assert roles == ["受案單位服務窗口", "集中篩派案窗口", "縣市督導／主管"]


def test_returned_visit_restarts_from_org_window(db, login):
    v = submit_visit(login, db)
    login("orgwin").post(f"/visits/{v['_id']}/review", data={"action": "通過"})
    login("window").post(f"/visits/{v['_id']}/review", data={"action": "通過"})
    login("super").post(f"/visits/{v['_id']}/review", data={"action": "退回", "comment": "請補兒少意見"})
    assert db.visits.find_one({"_id": v["_id"]})["status"] == "退回"
    login("worker1").post(f"/visits/{v['_id']}/submit")
    assert db.visits.find_one({"_id": v["_id"]})["status"] == "待受案單位簽署"


# ---------------------------------------------------------------- 4. 結案：受案單位簽署 → 窗口決定 → 主管覆核
def propose_closure(login, db, case_no="C115-0098"):
    case = case_by_no(db, case_no)
    login("worker1").post(f"/cases/{case['_id']}/closure", data={
        "eval_date": "2026-12-07", "status_desc": "穩定", "reasons": ["案家拒絕訪視"]})
    return case, db.closures.find({"case_id": case["_id"]}, sort=("created_at", -1))[0]


def test_closure_window_decides_and_chief_approves(db, login):
    case, cl = propose_closure(login, db)
    assert cl["status"] == "待受案單位簽署"
    assert login("window").post(f"/closures/{cl['_id']}/org-sign").status_code == 403
    login("orgwin").post(f"/closures/{cl['_id']}/org-sign")
    assert db.closures.find_one({"_id": cl["_id"]})["status"] == "待窗口決定"
    # 決定權在集中篩派案窗口，主管不能跳過窗口直接決定
    assert login("super").post(f"/closures/{cl['_id']}/decide", data={"decision": "結案"}).status_code == 403
    login("window").post(f"/closures/{cl['_id']}/decide", data={"decision": "結案", "note": "拒訪"})
    assert db.closures.find_one({"_id": cl["_id"]})["status"] == "待主管覆核"
    # 主管不同意 → 回到窗口重新決定
    login("super").post(f"/closures/{cl['_id']}/approve", data={"result": "不同意", "note": "再追蹤一個月"})
    assert db.closures.find_one({"_id": cl["_id"]})["status"] == "待窗口決定"
    login("window").post(f"/closures/{cl['_id']}/decide", data={"decision": "繼續追蹤"})
    login("super").post(f"/closures/{cl['_id']}/approve", data={"result": "同意"})
    assert db.closures.find_one({"_id": cl["_id"]})["status"] == "已核定"
    assert case_by_no(db, "C115-0098")["status"] == "服務中"


def test_disagree_requires_reason(db, login):
    case, cl = propose_closure(login, db)
    login("orgwin").post(f"/closures/{cl['_id']}/org-sign")
    login("window").post(f"/closures/{cl['_id']}/decide", data={"decision": "結案"})
    r = login("super").post(f"/closures/{cl['_id']}/approve", data={"result": "不同意", "note": ""})
    assert r.status_code == 400


@pytest.mark.parametrize("decision,status", [("結案", "已結案"), ("轉社福中心（家庭支持服務）", "已轉派")])
def test_closure_outcome_sets_case_status(db, login, decision, status):
    case, cl = propose_closure(login, db)
    login("orgwin").post(f"/closures/{cl['_id']}/org-sign")
    login("window").post(f"/closures/{cl['_id']}/decide", data={"decision": decision})
    login("super").post(f"/closures/{cl['_id']}/approve", data={"result": "同意"})
    assert case_by_no(db, "C115-0098")["status"] == status


# ---------------------------------------------------------------- 5. 實習生不能單獨外訪
def test_intern_cannot_create_outing(db, login):
    case = case_by_no(db, "C115-0098")
    c = login("intern1")
    assert c.get(f"/cases/{case['_id']}").status_code == 200     # 看得到帶領社工的案件
    assert c.get(f"/cases/{case['_id']}/safety").status_code == 403
    assert c.post(f"/cases/{case['_id']}/safety", data={"duration": "60"}).status_code == 403


def test_intern_goes_out_with_mentor(db, login):
    case = case_by_no(db, "C115-0098")
    login("worker1").post(f"/cases/{case['_id']}/safety", data={"duration": "60", "companion_id": "u_intern1",
                                                               "confirmed": "1", "late_reason": "測試"})
    chk = db.safety_checks.find({"case_id": case["_id"]}, sort=("depart_at", -1))[0]
    assert chk["companion_id"] == "u_intern1"
    r = login("intern1").post(f"/safety/{chk['_id']}/checkin")
    assert r.status_code == 302
    assert db.safety_checks.find_one({"_id": chk["_id"]})["status"] == "已報平安"


def test_worker_cannot_bring_someone_elses_intern(db, login):
    case = case_by_no(db, "C115-0031")
    r = login("worker2").post(f"/cases/{case['_id']}/safety", data={"duration": "60", "companion_id": "u_intern1"})
    assert r.status_code == 400


# ---------------------------------------------------------------- 頁面能正常開啟
@pytest.mark.parametrize("who", ["worker1", "intern1", "orgwin", "window", "super"])
def test_pages_render_for_every_role(db, login, who):
    c = login(who)
    assert c.get("/dashboard").status_code == 200
    assert c.get("/").headers["Location"].endswith("/dashboard")  # 已登入時首頁直接轉到案件總覽
    for case in db.cases.find():
        r = c.get(f"/cases/{case['_id']}")
        assert r.status_code in (200, 404)
        if r.status_code == 200:
            for v in db.visits.find({"case_id": case["_id"]}):
                assert c.get(f"/visits/{v['_id']}").status_code == 200


# ---------------------------------------------------------------- 首頁與登入分開
def test_home_and_login_are_separate_pages(db):
    from app import app
    c = app.test_client()
    home = c.get("/")
    assert home.status_code == 200
    page = home.get_data(as_text=True)
    assert 'href="/login"' in page and 'id="login-form"' not in page   # 首頁只有「登入」按鈕，沒有登入表單
    login_page = c.get("/login").get_data(as_text=True)
    assert 'id="login-form"' in login_page
    assert c.get("/dashboard").status_code == 302                        # 沒登入不能看案件總覽
