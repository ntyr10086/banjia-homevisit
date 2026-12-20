"""學姐訪談回饋（12/20）：社工直接退件、欄位可填「不詳」並提醒補問、案件頁以家系圖為主要動作。"""
import codes
from logic import case_progress


def case_by_no(db, no):
    return db.cases.find_one({"case_no": no})


# ---------------------------------------------------------------- 社工退件
def test_worker_rejects_case_directly_to_window(db, login):
    case = case_by_no(db, "C115-0101")  # worker1 承辦、待約訪、還沒訪視
    c = login("worker1")
    r = c.post(f"/cases/{case['_id']}/reject", data={"reason": "名額已滿"})
    assert r.status_code == 302
    case = case_by_no(db, "C115-0101")
    assert case["status"] == "社工退件" and case["worker_id"] == ""
    assert case["dispatch_signs"][-1]["action"] == "社工退件" and "名額已滿" in case["dispatch_signs"][-1]["comment"]
    assert case["rejects"][0]["by"] == "王小明"
    # 退件後社工與受案單位窗口都看不到，集中篩派案窗口的待辦看得到
    assert c.get(f"/cases/{case['_id']}").status_code == 404
    assert login("orgwin").get(f"/cases/{case['_id']}").status_code == 404
    assert "C115-0101" in login("window").get("/dashboard").get_data(as_text=True)
    assert case_progress(case)["tasks"] == []  # 時限停止


def test_reject_other_needs_note_and_only_before_first_visit(db, login):
    case = case_by_no(db, "C115-0101")
    c = login("worker1")
    c.post(f"/cases/{case['_id']}/reject", data={"reason": "其他（請說明）"})
    assert case_by_no(db, "C115-0101")["status"] == "待約訪"
    c.post(f"/cases/{case['_id']}/reject", data={"reason": "不在清單的原因"})
    assert case_by_no(db, "C115-0101")["status"] == "待約訪"
    served = db.cases.find_one({"status": "服務中", "worker_id": "u_worker1"})
    assert c.post(f"/cases/{served['_id']}/reject", data={"reason": "名額已滿"}).status_code == 400
    # 別人的案件不能退
    assert login("worker2").post(f"/cases/{case['_id']}/reject", data={"reason": "名額已滿"}).status_code == 404


def test_window_redispatches_rejected_case(db, login):
    case = case_by_no(db, "C115-0101")
    login("worker1").post(f"/cases/{case['_id']}/reject", data={"reason": "交通車排不到"})
    other = db.users.find_one({"_id": "u_orgwin2"})["org"]
    r = login("window").post(f"/cases/{case['_id']}/redispatch", data={"org": other})
    assert r.status_code == 302
    case = case_by_no(db, "C115-0101")
    assert case["status"] == "待指派" and case["org"] == other
    assert login("orgwin2").get(f"/cases/{case['_id']}").status_code == 200


def test_case_page_offers_reject_only_when_allowed(db, login):
    case = case_by_no(db, "C115-0101")
    assert "評估後不接，退件" in login("worker1").get(f"/cases/{case['_id']}").get_data(as_text=True)
    served = db.cases.find_one({"status": "服務中", "worker_id": "u_worker1"})
    assert "評估後不接，退件" not in login("worker1").get(f"/cases/{served['_id']}").get_data(as_text=True)


# ---------------------------------------------------------------- 不詳 → 待補問
def visit_data(**extra):
    data = {"visit_date": "2026-12-06", "accept_status": "到宅後接受服務", "has_risk": "無",
            "summary": "測試", "action": "submit", "saw_child": "1"}
    data.update({f"grade_{i}": "1" for i in range(10)})
    data.update(extra)
    return data


def test_unknown_fields_become_followups(db, login):
    case = case_by_no(db, "C115-0098")
    c = login("worker1")
    c.post(f"/cases/{case['_id']}/visits/new", data=visit_data(child_view="不詳", gnote_8="不詳"))
    case = case_by_no(db, "C115-0098")
    labels = [fu["label"] for fu in case["followups"]]
    assert labels == ["兒少意見與觀察", "家庭支持・資源連結能力"]
    assert all(fu["status"] == "待補問" and fu["due"] == "2026-12-13" for fu in case["followups"])
    tasks = [t["label"] for t in case_progress(case)["tasks"]]
    assert "補問「兒少意見與觀察」" in tasks
    assert "待補問" in c.get(f"/cases/{case['_id']}").get_data(as_text=True)


def test_followup_answer_clears_task(db, login):
    case = case_by_no(db, "C115-0098")
    c = login("worker1")
    c.post(f"/cases/{case['_id']}/visits/new", data=visit_data(place="不詳"))
    fu = case_by_no(db, "C115-0098")["followups"][0]
    # 補問內容不能空白、也不能又是不詳
    c.post(f"/cases/{case['_id']}/followups/{fu['_id']}", data={"answer": codes.UNKNOWN, "method": "電話"})
    assert case_by_no(db, "C115-0098")["followups"][0]["status"] == "待補問"
    c.post(f"/cases/{case['_id']}/followups/{fu['_id']}", data={"answer": "案家客廳", "method": "電話"})
    case = case_by_no(db, "C115-0098")
    assert case["followups"][0]["status"] == "已補問" and case["followups"][0]["answer"] == "案家客廳"
    assert not any(t["label"].startswith("補問") for t in case_progress(case)["tasks"])


def test_no_followups_without_unknown(db, login):
    case = case_by_no(db, "C115-0098")
    login("worker1").post(f"/cases/{case['_id']}/visits/new", data=visit_data(child_view="孩子說最近睡得好"))
    assert not case_by_no(db, "C115-0098").get("followups")


# ---------------------------------------------------------------- 家系圖是主要動作、錄音是選用
def test_case_page_puts_family_map_first(db, login):
    case = case_by_no(db, "C115-0101")
    html = login("worker1").get(f"/cases/{case['_id']}").get_data(as_text=True)
    head = html[html.index('class="head-actions"'):html.index('id="dispatch"')]
    assert head.index("畫家系圖與生態圖") < head.index("填寫關懷訪視紀錄")
    assert 'class="btn" href="/cases/%s/family"' % case["_id"] in head  # 主按鈕
    assert "家訪錄音</a>（選用，需案主與家屬同意）" in head
    assert html.index('id="family"') < html.index('id="dispatch"')
