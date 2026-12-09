"""原本按一下就簽署／通過／同意／核定的地方，都要附手寫簽名；退回不用簽名。"""


def case_by_no(db, no):
    return db.cases.find_one({"case_no": no})


def test_dispatch_sign_needs_signature(db, login, signing):
    case = case_by_no(db, "C115-0103")                       # 待主管簽核
    s = login("super")
    s.post(f"/cases/{case['_id']}/dispatch-sign", data={"action": "簽署"})
    assert case_by_no(db, "C115-0103")["status"] == "待主管簽核"
    s.post(f"/cases/{case['_id']}/dispatch-sign", data={"action": "簽署", "signature": signing()})
    saved = case_by_no(db, "C115-0103")
    assert saved["status"] == "待指派" and saved["dispatch_signs"][-1]["signature"].startswith("data:image/png")
    assert "的簽名" in s.get(f"/cases/{case['_id']}").get_data(as_text=True)


def test_reject_does_not_need_signature(db, login, signing):
    case = case_by_no(db, "C115-0103")
    login("super").post(f"/cases/{case['_id']}/dispatch-sign", data={"action": "退回", "comment": "地址不完整"})
    assert case_by_no(db, "C115-0103")["status"] == "派案退回"


def test_visit_review_needs_signature(db, login, signing):
    v = [x for x in db.visits.find() if x["status"] == "待主管覆核"][0]
    s = login("super")
    s.post(f"/visits/{v['_id']}/review", data={"action": "通過"})
    assert db.visits.find_one({"_id": v["_id"]})["status"] == "待主管覆核"
    s.post(f"/visits/{v['_id']}/review", data={"action": "通過", "signature": signing()})
    saved = db.visits.find_one({"_id": v["_id"]})
    assert saved["status"] == "核定" and saved["reviews"][-1]["signature"]


def test_new_dispatch_needs_window_signature(db, login, signing):
    form = {"case_no": "C115-9100", "report_date": "2026-12-01", "case_type": "其他",
            "org": "幸福社區發展協會", "phone": "", "address": "", "summary": "測試",
            "m_name": ["甲"], "m_relation": ["母"], "m_birth": [""], "m_role": ["caregiver"], "item_0": "1", "note_0": ""}
    c = login("window")
    assert c.post("/cases/new", data=form).status_code == 200
    assert case_by_no(db, "C115-9100") is None
    c.post("/cases/new", data=dict(form, signature=signing()))
    assert case_by_no(db, "C115-9100")["dispatch_signs"][0]["signature"]


def test_custody_approve_needs_signature(db, login, signing):
    s = login("super")
    s.post("/custody/cr_demo1/review", data={"action": "核定"})
    assert db.custody_reports.find_one({"_id": "cr_demo1"})["status"] == "待主管覆核"
    s.post("/custody/cr_demo1/review", data={"action": "核定", "signature": signing()})
    rep = db.custody_reports.find_one({"_id": "cr_demo1"})
    assert rep["status"] == "核定" and rep["reviews"][-1]["signature"]


def test_fake_signature_rejected(db, login, signing):
    case = case_by_no(db, "C115-0103")
    login("super").post(f"/cases/{case['_id']}/dispatch-sign",
                        data={"action": "簽署", "signature": "data:image/png;base64,SGVsbG8="})
    assert case_by_no(db, "C115-0103")["status"] == "待主管簽核"
