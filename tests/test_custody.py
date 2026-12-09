"""社工訪視（調查）報告：填寫、送出必填檢查、主管覆核、權限與密封列印。"""

BASE = {
    "court_no": "115 年度家親聲字第 1 號", "visit_dates": "12/01 家訪", "visit_type": "酌定親權",
    "pt_role": ["聲請人", "相對人"], "pt_relation": ["母", "父"], "pt_name": ["林甲", "張乙"],
    "pt_gender": ["女", "男"], "pt_age": ["35", "37"], "pt_job": ["", ""], "pt_edu": ["", ""],
    "pt_nationality": ["", ""], "pt_ethnic": ["", ""], "pt_phone": ["", ""], "pt_address": ["", ""],
    "ch_name": ["張小丙"], "ch_gender": ["女"], "ch_age": ["8"], "ch_edu": [""], "ch_school": [""],
    "ch_others": [""], "ch_residence": ["同聲請人"], "ch_residence_note": [""],
    "ct_date": ["2026-12-01", ""], "ct_method": ["電訪", ""], "ct_target": ["母", ""],
    "ct_content": ["聯繫成功", ""], "ct_place": ["母住處", ""],
    "p2_background__a": "教師", "p2_background__b": "司機",
    "p5_custody": "建議由一方單獨行使親權", "p5_custody_reason": "母照顧穩定",
    "p4_care_history": "子女說平日由媽媽照顧",
}


def test_worker_creates_and_submits_report(db, login):
    c = login("worker1")
    assert c.get("/custody/new").status_code == 200
    r = c.post("/custody/new", data=dict(BASE, action="submit"))
    assert r.status_code == 302
    rep = [x for x in db.custody_reports.find({"author_id": "u_worker1"}) if x["data"]["court_no"] == BASE["court_no"]][0]
    assert rep["status"] == "待主管覆核"
    assert [p["name"] for p in rep["parties"]] == ["林甲", "張乙"]
    assert len(rep["contacts"]) == 1                      # 空白列不存
    assert rep["data"]["p2_background__a"] == "教師"
    # 送出後鎖定，不能再改
    assert c.get(f"/custody/{rep['_id']}/edit").status_code == 403


def test_submit_requires_recommendation(db, login):
    c = login("worker1")
    data = dict(BASE, action="submit", p5_custody="", p5_custody_reason="")
    r = c.post("/custody/new", data=data)
    assert r.status_code == 200 and "親權的建議及理由" in r.get_data(as_text=True)
    # 存草稿不檢查
    r = c.post("/custody/new", data=dict(data, action="draft"))
    assert r.status_code == 302


def test_only_author_and_supervisor_can_see(db, login):
    assert login("worker2").get("/custody/cr_demo1").status_code == 404
    assert login("window").get("/custody").status_code == 403
    page = login("super").get("/custody/cr_demo1").get_data(as_text=True)
    assert "張小宇" in page and "密封" in page
    assert db.audit_logs.find({"action": "查看社工訪視報告"})     # 主管查看留稽核紀錄


def test_supervisor_review_and_return(db, login):
    s = login("super")
    r = s.post("/custody/cr_demo1/review", data={"action": "退回修改", "comment": ""})
    assert db.custody_reports.find_one({"_id": "cr_demo1"})["status"] == "待主管覆核"  # 退回要寫意見
    s.post("/custody/cr_demo1/review", data={"action": "退回修改", "comment": "補家系圖"})
    rep = db.custody_reports.find_one({"_id": "cr_demo1"})
    assert rep["status"] == "退回修改" and rep["reviews"][-1]["comment"] == "補家系圖"
    w = login("worker1")
    assert w.get("/custody/cr_demo1/edit").status_code == 200
    w.post("/custody/cr_demo1/edit", data=dict(BASE, action="submit"))
    s.post("/custody/cr_demo1/review", data={"action": "核定", "comment": ""})
    assert db.custody_reports.find_one({"_id": "cr_demo1"})["status"] == "核定"


def test_list_masks_child_name(db, login):
    page = login("super").get("/custody").get_data(as_text=True)
    assert "張小宇" not in page and "115 年度家親聲字第 88 號" in page
