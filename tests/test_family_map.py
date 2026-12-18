"""家系圖與生態圖：存成資料、資料檢查、誰能畫、個資遮罩、版本。"""
import family_map as fm


def case_by_no(db, no):
    return db.cases.find_one({"case_no": no})


def person(pid, sex="F", **kw):
    return dict({"id": pid, "sex": sex, "name": "", "age": "", "x": 100, "y": 60}, **kw)


SIMPLE = {
    "people": [person("a", "M", name="陳大華", relation="父", age=40), person("b", "F", name="林美玲", relation="母"),
               person("c", "F", name="陳小如", relation="女", age=8, target=True, household=True)],
    "partners": [{"id": "m", "a": "a", "b": "b", "type": "divorced"}],
    "children": [{"id": "k", "parent": "m", "child": "c", "type": "birth"}],
    "emotions": [{"id": "e", "a": "a", "b": "c", "type": "violence"}],
    "systems": [{"id": "s", "name": "國小輔導室", "cat": "formal", "link": "strong", "flow": "to_family"}],
    "informant": "母親口述",
}


def save(c, case, data):
    return c.post(f"/cases/{case['_id']}/family", json=data)


def test_clean_keeps_known_fields_only():
    data, errors = fm.clean(dict(SIMPLE, people=SIMPLE["people"] + [person("d", "M", hack="<script>")]))
    assert not errors
    assert "hack" not in data["people"][-1]
    assert data["partners"][0]["type"] == "divorced" and data["systems"][0]["link"] == "strong"


def test_clean_rejects_broken_links_and_bad_codes():
    bad = dict(SIMPLE, partners=[{"id": "m", "a": "a", "b": "zzz", "type": "marriage"}],
               emotions=[{"id": "e", "a": "a", "b": "c", "type": "hug"}])
    _, errors = fm.clean(bad)
    assert any("伴侶" in e for e in errors) and any("關係線" in e for e in errors)
    _, errors = fm.clean(dict(SIMPLE, people=[person("a", "X")]))
    assert errors
    _, errors = fm.clean(dict(SIMPLE, people=[person("a", age=200)]))
    assert any("年齡" in e for e in errors)
    _, errors = fm.clean({"people": []})
    assert any("至少" in e for e in errors)


def test_only_one_target():
    two = dict(SIMPLE, people=[person("a", target=True), person("b", target=True)], partners=[], children=[], emotions=[])
    _, errors = fm.clean(two)
    assert any("案主" in e for e in errors)


def test_worker_saves_versions(db, login):
    case = case_by_no(db, "C115-0098")
    c = login("worker1")
    r = save(c, case, SIMPLE)
    assert r.status_code == 200 and r.get_json()["version"] == 1
    assert save(c, case, SIMPLE).get_json()["version"] == 2
    maps = db.family_maps.find({"case_id": case["_id"]})
    assert len(maps) == 2 and maps[0]["by_name"]
    assert any(a["action"] == "更新家系圖與生態圖" for a in db.audit_logs.find())
    page = c.get(f"/cases/{case['_id']}/family").get_data(as_text=True)
    assert "第 2 版" in page and "陳大華" in page
    old = c.get(f"/cases/{case['_id']}/family?v=1")
    assert old.status_code == 200
    assert c.get(f"/cases/{case['_id']}/family?v=9").status_code == 404


def test_bad_data_is_rejected(db, login):
    case = case_by_no(db, "C115-0098")
    r = save(login("worker1"), case, {"people": [person("a", "Q")]})
    assert r.status_code == 400 and not r.get_json()["ok"]
    assert db.family_maps.count() == 1  # 只有展示資料那一張


def test_who_can_draw(db, login):
    case = case_by_no(db, "C115-0098")
    assert save(login("worker2"), case, SIMPLE).status_code == 404       # 別人的案件
    assert save(login("window"), case, SIMPLE).status_code == 403        # 窗口只能看
    assert save(login("super"), case, SIMPLE).status_code == 403
    assert save(login("intern1"), case, SIMPLE).status_code == 200       # 實習生畫帶領社工的案件


def test_closed_case_is_read_only(db, login):
    case = case_by_no(db, "C115-0098")
    db.cases.update_one({"_id": case["_id"]}, {"$set": {"status": "已結案"}})
    assert save(login("worker1"), case, SIMPLE).status_code == 403


def test_names_masked_for_others_and_kept_on_intern_save(db, login):
    case = case_by_no(db, "C115-0072")  # 展示資料已有一張家系圖
    page = login("super").get(f"/cases/{case['_id']}/family").get_data(as_text=True)
    assert "吳○婷" in page and "吳佳婷" not in page
    # 實習生看到的是遮罩過的姓名；照原樣存回去，資料庫仍是真名
    seen = db.family_maps.find({"case_id": case["_id"]})[0]
    masked = fm.masked(seen)
    for k in ("_id", "case_id", "case_no", "version", "drawn_at", "by_id", "by_name", "source", "created_at"):
        masked.pop(k)
    r = save(login("intern1"), case, masked)
    assert r.status_code == 200
    latest = db.family_maps.find({"case_id": case["_id"]}, sort=("version", -1))[0]
    assert latest["version"] == 2 and any(p["name"] == "吳佳婷" for p in latest["people"])


def test_case_page_shows_family_map(db, login):
    case = case_by_no(db, "C115-0072")
    page = login("worker1").get(f"/cases/{case['_id']}").get_data(as_text=True)
    assert "家系圖與生態圖" in page and "data-genogram-static" in page and "更新家系圖與生態圖" in page
    other = case_by_no(db, "C115-0098")
    page = login("window").get(f"/cases/{other['_id']}").get_data(as_text=True)
    assert "還沒有家系圖" in page and "畫家系圖與生態圖" not in page
