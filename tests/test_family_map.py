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


# ---------------------------------------------------------------- 拍照辨識（本機 Ollama）
import io  # noqa: E402

import family_vision as fv  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"fake-image" * 50


def upload_photo(c, case, data=PNG, mime="image/png"):
    return c.post(f"/cases/{case['_id']}/family/photo", data={"photo": (io.BytesIO(data), "g.png", mime)},
                  content_type="multipart/form-data")


def test_photo_demo_result_when_no_ollama(db, login):
    case = case_by_no(db, "C115-0098")
    r = upload_photo(login("worker1"), case)
    j = r.get_json()
    assert r.status_code == 200 and j["ok"] and "示範" in j["mode"]
    assert len(j["data"]["people"]) == 6 and j["data"]["systems"]
    ph = db.family_photos.find_one({"_id": j["photo_id"]})
    assert PNG not in open(ph["file"], "rb").read()  # 照片加密保存
    # 確認後存檔：記錄來源是拍照辨識
    r = save(login("worker1"), case, dict(j["data"], photo_id=j["photo_id"]))
    latest = db.family_maps.find({"case_id": case["_id"]})[0]
    assert r.status_code == 200 and latest["source"] == "拍照辨識" and latest["photo_id"] == j["photo_id"]
    assert "看原始照片" in login("worker1").get(f"/cases/{case['_id']}/family").get_data(as_text=True)


def test_photo_only_images_and_only_drawers(db, login):
    case = case_by_no(db, "C115-0098")
    assert upload_photo(login("worker1"), case, data=b"%PDF", mime="application/pdf").status_code == 400
    assert upload_photo(login("window"), case).status_code == 403
    assert db.family_photos.count() == 0


def test_photo_view_is_audited_and_scoped(db, login):
    case = case_by_no(db, "C115-0098")
    pid = upload_photo(login("worker1"), case).get_json()["photo_id"]
    r = login("worker1").get(f"/family-photos/{pid}")
    assert r.status_code == 200 and r.data == PNG and r.headers["Cache-Control"] == "no-store"
    assert any(a["action"] == "查看家系圖照片" for a in db.audit_logs.find())
    assert login("worker2").get(f"/family-photos/{pid}").status_code == 404
    assert login("window").get(f"/family-photos/{pid}").status_code == 403


def test_normalize_model_output_is_defensive():
    raw = {
        "people": [{"key": "a", "sex": "M", "relation": "父", "age": 40, "generation": 0, "x": 0.7},
                   {"key": "b", "sex": "F", "relation": "母", "age": "abc", "generation": 0, "x": 0.2},
                   {"key": "c", "sex": "?", "target": "true", "generation": 1, "unsure": True},
                   {"key": "d", "sex": "F", "target": True, "generation": 1}],
        "partners": [{"a": "a", "b": "b", "type": "divorced"}, {"a": "a", "b": "zz", "type": "marriage"}],
        "children": [{"father": "a", "mother": "b", "child": "c"}, {"mother": "b", "child": "d", "type": "weird"}],
        "emotions": [{"a": "a", "b": "c", "type": "violence"}, {"a": "a", "b": "c", "type": "love"}],
        "systems": [{"name": "國小", "link": "strong"}, {"name": ""}],
    }
    d = fv.normalize(raw)
    sexes = {p["relation"] or p["id"]: p["sex"] for p in d["people"]}
    assert sexes["父"] == "M" and "U" in sexes.values()
    mom = next(p for p in d["people"] if p["relation"] == "母")
    dad = next(p for p in d["people"] if p["relation"] == "父")
    assert mom["x"] < dad["x"] and mom["y"] == dad["y"]            # 照片左右順序、同一代同一排
    assert mom["age"] == ""                                          # 年齡亂寫就留空
    assert sum(p["target"] for p in d["people"]) == 1               # 案主只留一位
    assert len(d["partners"]) == 1 and d["partners"][0]["type"] == "divorced"
    assert d["children"][0]["parent"] == d["partners"][0]["id"]     # 父母都在 → 接在伴侶線下
    assert d["children"][1]["type"] == "birth"
    assert [e["type"] for e in d["emotions"]] == ["violence"]
    assert [s["name"] for s in d["systems"]] == ["國小"]
    assert any(p["note"].startswith("（請確認）") for p in d["people"])


def test_recognize_uses_local_ollama(monkeypatch):
    monkeypatch.setenv("AI_MODE", "auto")
    monkeypatch.setattr(fv, "_ask_ollama", lambda img, mime: {"people": [{"key": "1", "sex": "F", "relation": "案主"}]})
    data, mode = fv.recognize(PNG, "image/png")
    assert "本機 Ollama" in mode and data["people"][0]["relation"] == "案主"

    def boom(img, mime):
        raise OSError("connection refused")
    monkeypatch.setattr(fv, "_ask_ollama", boom)
    data, mode = fv.recognize(PNG, "image/png")
    assert "示範" in mode and len(data["people"]) == 6


# ---------------------------------------------------------------- 帶入表單
def test_summary_for_visit_form(db):
    fmap = db.family_maps.find()[0]  # 展示資料 C115-0072
    s = fm.summary(fmap)
    assert "同住：母、女" in s[7] and "母與外婆親近" in s[7] and "母與父衝突" in s[7] and "分居" in s[7]
    assert "兒科診所" in s[8] and "可開發：社區托育資源中心" in s[8]
    assert "外婆（強支持" in s[9] and "母親職場（壓力來源" in s[9]


def test_visit_form_offers_fill_and_detail_shows_map(db, login):
    case = case_by_no(db, "C115-0072")
    c = login("worker1")
    page = c.get(f"/cases/{case['_id']}/visits/new").get_data(as_text=True)
    assert "帶入家系圖整理的內容" in page and "data-genogram-static" in page
    # 表單不預設：帶入是社工自己按按鈕，說明欄本身是空的
    assert 'name="gnote_7" id="gnote_7" placeholder="簡述觀察" data-unknown>' in page
    visit = db.visits.find({"case_id": case["_id"]}, sort=("seq", -1))[0]
    assert "家系圖" in c.get(f"/visits/{visit['_id']}").get_data(as_text=True)


def test_sync_members_from_map(db, login):
    case = case_by_no(db, "C115-0072")
    c = login("worker1")
    assert "更新案家成員" in c.get(f"/cases/{case['_id']}/family").get_data(as_text=True)
    r = c.post(f"/cases/{case['_id']}/family/members")
    assert r.status_code == 302
    members = db.cases.find_one({"_id": case["_id"]})["members"]
    assert [m["relation"] for m in members] == ["母", "女"]
    assert members[1]["is_target"] and members[0]["is_caregiver"] and members[0]["birth"] == "1996-02-20"
    assert set(members[0]) == {"name", "relation", "birth", "is_target", "is_caregiver"}
    assert login("intern1").post(f"/cases/{case['_id']}/family/members").status_code == 403
    assert "更新案家成員" not in login("intern1").get(f"/cases/{case['_id']}/family").get_data(as_text=True)
