"""家訪錄音：同意、加密、轉錄、存取範圍、播放稽核、保存期限、摘要帶入紀錄表。"""
import io
import os

import app as appmod
import codes

FAKE_AUDIO = b"\x1aE\xdf\xa3" + b"fake-webm-audio" * 200


def case_by_no(db, no):
    return db.cases.find_one({"case_no": no})


def upload(c, case, consent=True, data=FAKE_AUDIO, mime="audio/webm", parties=None):
    form = {"audio": (io.BytesIO(data), "visit.webm", mime), "duration": "65"}
    if consent:
        form.update(informed="1", consent_by="母親", consent_method=codes.CONSENT_METHODS[0])
        form.update({k: "1" for k in (codes.CONSENT_PARTIES if parties is None else parties)})
    return c.post(f"/cases/{case['_id']}/recordings", data=form, content_type="multipart/form-data")


def test_upload_requires_consent(db, login):
    case = case_by_no(db, "C115-0098")
    r = upload(login("worker1"), case, consent=False)
    assert r.status_code == 400 and "同意" in r.get_json()["error"]
    assert db.recordings.count() == 0


def test_upload_requires_client_and_family_consent(db, login):
    """訪談：錄音要先取得案主和家屬同意，只有一方同意不能錄。"""
    case = case_by_no(db, "C115-0098")
    for parties in ([], ["consent_client"], ["consent_family"]):
        r = upload(login("worker1"), case, parties=parties)
        assert r.status_code == 400 and "案主與家屬" in r.get_json()["error"]
    assert db.recordings.count() == 0


def test_only_audio_files(db, login):
    case = case_by_no(db, "C115-0098")
    r = upload(login("worker1"), case, data=b"%PDF", mime="application/pdf")
    assert r.status_code == 400


def test_upload_encrypts_and_transcribes(db, login):
    case = case_by_no(db, "C115-0098")
    r = upload(login("worker1"), case)
    assert r.status_code == 200 and r.get_json()["ok"]
    doc = db.recordings.find()[0]
    stored = open(doc["file"], "rb").read()
    assert FAKE_AUDIO not in stored and b"fake-webm-audio" not in stored  # 硬碟上是密文
    assert doc["status"] == "已轉錄" and "[00:00]" in doc["transcript"]
    assert doc["consent"]["by"] == "母親"
    assert db.audit_logs.find({"action": "上傳家訪錄音"})


def test_who_can_see_recordings(db, login):
    case = case_by_no(db, "C115-0098")
    upload(login("intern1"), case)  # 實習生隨同外訪時錄音
    rid = db.recordings.find()[0]["_id"]
    assert login("intern1").get(f"/recordings/{rid}").status_code == 200   # 錄音的人
    assert login("worker1").get(f"/recordings/{rid}").status_code == 200   # 帶領社工
    assert login("super").get(f"/recordings/{rid}").status_code == 200     # 主管
    for who in ("orgwin", "window", "worker2"):
        assert login(who).get(f"/recordings/{rid}").status_code in (403, 404)
    assert login("orgwin").get(f"/cases/{case['_id']}/recordings/new").status_code == 403


def test_playback_is_audited_and_supervisor_needs_reason(db, login):
    case = case_by_no(db, "C115-0098")
    upload(login("worker1"), case)
    rid = db.recordings.find()[0]["_id"]
    r = login("worker1").post(f"/recordings/{rid}/audio")
    assert r.status_code == 200 and r.data == FAKE_AUDIO
    assert r.headers["Cache-Control"] == "no-store"
    assert login("super").post(f"/recordings/{rid}/audio").status_code == 400
    assert login("super").post(f"/recordings/{rid}/audio", data={"reason": codes.REVEAL_REASONS[2]}).status_code == 200
    plays = db.audit_logs.find({"action": "播放家訪錄音"})
    assert len(plays) == 2 and plays[-1]["user_name"] == "林督導"


def test_delete_audio_keeps_transcript(db, login):
    case = case_by_no(db, "C115-0098")
    upload(login("worker1"), case)
    doc = db.recordings.find()[0]
    login("worker1").post(f"/recordings/{doc['_id']}/delete-audio")
    after = db.recordings.find_one({"_id": doc["_id"]})
    assert not os.path.exists(doc["file"]) and after["file"] == "" and after["transcript"]
    assert login("worker1").post(f"/recordings/{doc['_id']}/audio").status_code == 410


def test_expired_audio_is_purged(db, login):
    case = case_by_no(db, "C115-0098")
    upload(login("worker1"), case)
    doc = db.recordings.find()[0]
    db.recordings.update_one({"_id": doc["_id"]}, {"$set": {"delete_after": "2000-01-01 00:00"}})
    with appmod.app.app_context():
        assert appmod.purge_expired_recordings() == 1
    assert not os.path.exists(doc["file"])


def test_transcript_edit_and_summary_into_visit(db, login):
    case = case_by_no(db, "C115-0098")
    c = login("worker1")
    upload(c, case)
    rid = db.recordings.find()[0]["_id"]
    c.post(f"/recordings/{rid}/transcript", data={
        "transcript": "[00:01] 照顧者：孩子最近睡得比較好，電話 0912-345-678\n[00:10] 關訪員：好的"})
    assert db.recordings.find_one({"_id": rid})["status"] == "已校對"
    c.post(f"/recordings/{rid}/summary")
    summary = db.recordings.find_one({"_id": rid})["summary"]
    assert "睡得比較好" in summary and "0912" not in summary  # 電話先遮蔽才整理
    page = c.get(f"/cases/{case['_id']}/visits/new?rec={rid}").get_data(as_text=True)
    assert "睡得比較好" in page and f'value="{rid}"' in page
    data = {"visit_date": "2026-12-06", "accept_status": "到宅後接受服務", "has_risk": "無", "summary": summary,
            "action": "submit", "recording_id": rid}
    data.update({f"grade_{i}": "1" for i in range(10)})
    c.post(f"/cases/{case['_id']}/visits/new", data=data)
    v = db.visits.find({"case_id": case["_id"]})[0]
    assert v["recording_id"] == rid and db.recordings.find_one({"_id": rid})["visit_id"] == v["_id"]


def test_protection_words_flagged_in_summary():
    import recordings
    text, mode = recordings.summarize("[00:01] 照顧者：他不聽話我就會打他")
    assert "保護情事" in text and mode.startswith("規則式")


def test_failed_transcription_can_retry(db, login):
    case = case_by_no(db, "C115-0098")
    c = login("worker1")
    upload(c, case)
    rid = db.recordings.find()[0]["_id"]
    db.recordings.update_one({"_id": rid}, {"$set": {"status": "轉錄失敗", "error": "還沒安裝語音辨識套件"}})
    assert "重新轉錄" in c.get(f"/recordings/{rid}").get_data(as_text=True)
    c.post(f"/recordings/{rid}/retry")
    assert db.recordings.find_one({"_id": rid})["status"] == "已轉錄"   # 測試環境用示範轉錄
    assert login("worker2").post(f"/recordings/{rid}/retry").status_code in (400, 404)
