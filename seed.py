"""建立展示用假資料（人名、電話、地址皆為虛構，畫面上依角色遮罩）。日期以「今天」往前推算，讓時限提醒在任何時候展示都有效果。"""
import os
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

from codes import ASSESSMENT_ITEMS
from db import db, new_id

FMT = "%Y-%m-%d %H:%M"


def ago(days=0, hours=0):
    return (datetime.now() - timedelta(days=days, hours=hours)).strftime(FMT)


def make_visit(case_id, worker_id, seq, days_ago, grades, status="核定", **extra):
    assessments = [
        {"dim": dim, "item": item, "grade": g,
         "note": "" if g <= 2 else "需持續關注，已與照顧者討論改善方式"}
        for (dim, item), g in zip(ASSESSMENT_ITEMS, grades)
    ]
    visit = {
        "_id": new_id("v"), "case_id": case_id, "worker_id": worker_id, "seq": seq,
        "visit_date": ago(days_ago)[:10], "place": "案家", "contact_changed": False,
        "accept_status": "到宅後接受服務", "participants": ["主要照顧者", "被通報兒少"],
        "saw_child": True, "no_child_reason": "", "child_view": "孩子願意分享在幼兒園的生活，情緒穩定。",
        "assessments": assessments, "services": ["情緒關懷", "資訊提供"],
        "has_risk": False, "vulnerable": [], "protection": [], "risk_factors": [], "risk_note": "",
        "summary": f"第 {seq} 次訪視，照顧者配合度佳，持續關心兒少日常照顧安排。",
        "status": status, "submitted_at": ago(days_ago - 1), "reviews": [],
    }
    # 三關簽核：受案單位窗口簽署 → 集中篩派案窗口審核 → 縣市督導／主管覆核
    signs = [("周雅雯", "受案單位服務窗口", "簽署", "紀錄完整，轉送集中篩派案窗口。"),
             ("陳怡君", "集中篩派案窗口", "審核通過", "紀錄完整。"),
             ("林督導", "縣市督導／主管", "覆核通過", "同意。")]
    done = {"待受案單位簽署": 0, "待派案窗口審核": 1, "待主管覆核": 2, "核定": 3}.get(status, 0)
    for by, role, action, comment in signs[:done]:
        visit["reviews"].append({"by": by, "role": role, "action": action, "comment": comment,
                                 "at": ago(max(days_ago - 2, 0))})
    visit.update(extra)
    return visit


def seed(force=False):
    if db.users.count() and not force:
        return
    for name in ["users", "cases", "safety_checks", "visits", "alerts", "closures", "ai_logs", "audit_logs", "recordings", "custody_reports", "family_maps", "family_photos"]:
        getattr(db, name).delete_many({})
    import shutil
    import db as dbmod
    shutil.rmtree(os.path.join(dbmod.DATA_DIR, "recordings"), ignore_errors=True)  # 加密音檔一併清掉

    pw = generate_password_hash("demo1234")
    org_a, org_b = "幸福社區發展協會", "安心家庭服務協會"   # 兩個受案單位（社區組織）
    center = "○○市家防中心"  # 縣市家庭暴力及性侵害防治中心：集中篩派案窗口與主管所在
    ok = {"basic": True, "topic": True, "practicum": True, "review": True}
    users = [
        {"_id": "u_worker1", "username": "worker1", "name": "王小明", "role": "worker", "org": org_a,
         "qualification": ok},
        {"_id": "u_worker2", "username": "worker2", "name": "李美華", "role": "worker", "org": org_a,
         "qualification": ok},
        # 新進關訪員：課程上完、還沒見習與審查，系統不讓窗口指派給他
        {"_id": "u_worker4", "username": "worker4", "name": "楊承恩", "role": "worker", "org": org_a,
         "qualification": {"basic": True, "topic": True, "practicum": False, "review": False}},
        {"_id": "u_intern1", "username": "intern1", "name": "許若晴", "role": "intern", "org": org_a,
         "mentor_id": "u_worker1"},
        {"_id": "u_orgwin", "username": "orgwin", "name": "周雅雯", "role": "org_window", "org": org_a},
        {"_id": "u_worker3", "username": "worker3", "name": "鄭家豪", "role": "worker", "org": org_b,
         "qualification": ok},
        {"_id": "u_orgwin2", "username": "orgwin2", "name": "蔡佩珊", "role": "org_window", "org": org_b},
        {"_id": "u_window", "username": "window", "name": "陳怡君", "role": "window", "org": center},
        {"_id": "u_super", "username": "super", "name": "林督導", "role": "supervisor", "org": center},
    ]
    for u in users:
        u["password"] = pw
        db.users.insert_one(u)

    # 虛構聯絡資料（電話用 0900 開頭的不存在號段）
    contact_info = {
        "C115-0101": ("0900-112-233", "○○市東區勝利路 12 巷 5 號 3 樓"),
        "C115-0098": ("0900-224-561", "○○市北區光明街 88 號"),
        "C115-0072": ("0900-338-907", "○○市南區和平路 3 段 16 號 7 樓"),
        "C115-0031": ("0900-451-276", "○○市西區民生路 210 號"),
        "C115-0087": ("0900-563-148", "○○市東區中山路 45 巷 2 弄 9 號"),
        "C115-0012": ("0900-675-390", "○○市北區自強街 31 號 2 樓"),
        "C115-0103": ("0900-787-412", "○○市南區信義路 77 號"),
        "C115-0090": ("0900-899-635", "○○市西區復興路 150 巷 6 號"),
    }

    def case(no, days, ctype, summary, worker, status, members, items, contacts=None, org=org_a):
        cid = new_id("c")
        signs = [{"role": "集中篩派案窗口", "by": "陳怡君", "action": "填寫並簽署", "comment": "", "at": ago(days, 3)}]
        if status not in ("待主管簽核", "派案退回"):
            signs.append({"role": "縣市督導／主管", "by": "林督導", "action": "簽署", "comment": "", "at": ago(days)})
        db.cases.insert_one({
            "_id": cid, "case_no": no, "report_date": ago(days + 1)[:10], "dispatch_date": ago(days),
            "case_type": ctype, "summary": summary, "address": contact_info[no][1],
            "phone": contact_info[no][0], "members": members, "dispatch_items": items,
            "window_id": "u_window", "org": org, "worker_id": worker, "status": status,
            "dispatch_signs": signs, "contacts": contacts or [], "created_at": ago(days),
        })
        return cid

    mom_kid = [
        {"name": "張雅芳", "relation": "母", "birth": "1992-05-01", "is_target": False, "is_caregiver": True},
        {"name": "張宥安", "relation": "子", "birth": "2022-03-12", "is_target": True, "is_caregiver": False},
    ]
    item = lambda *names: [{"item": n, "note": "請協助了解現況並提供建議"} for n in names]

    # 1. 剛派案、尚未約訪（展示 3 日約訪時限）
    case("C115-0101", 1, "居家安全意外", "2 歲幼兒在家中跌落樓梯送醫，醫院通報。照顧者自述一時疏忽。",
         "u_worker1", "待約訪", mom_kid, item("檢視居家環境", "關心照顧者身心狀況"))

    # 2. 已約訪、首訪期限將到（展示 7 日首訪時限）
    case("C115-0098", 5, "親子口角衝突", "國中生與父親激烈爭吵，鄰居報警。無受傷。",
         "u_worker1", "服務中",
         [{"name": "黃建誠", "relation": "父", "birth": "1980-09-09", "is_target": False, "is_caregiver": True},
          {"name": "黃品宇", "relation": "子", "birth": "2012-11-02", "is_target": True, "is_caregiver": False}],
         item("關心家庭關係", "關心兒少狀況"),
         contacts=[{"at": ago(4), "method": "電話", "target": "父", "result": "未接", "appointment": "", "note": ""},
                   {"at": ago(3), "method": "電話", "target": "父", "result": "約成", "appointment": ago(-1)[:10], "note": "約下班後 7 點"}])

    # 3. 服務中、有一筆紀錄待受案單位窗口簽署
    c3 = case("C115-0072", 40, "哭哭案", "嬰兒夜間長時間哭鬧，鄰居通報。母親為新手媽媽，獨自照顧。",
              "u_worker1", "服務中",
              [{"name": "吳佳婷", "relation": "母", "birth": "1996-02-20", "is_target": False, "is_caregiver": True},
               {"name": "吳語恩", "relation": "女", "birth": "2025-08-15", "is_target": True, "is_caregiver": False}],
              item("關心照顧者身心狀況", "了解家庭支持"),
              contacts=[{"at": ago(39), "method": "電話", "target": "母", "result": "約成", "appointment": ago(36)[:10], "note": ""}])
    db.visits.insert_one(make_visit(c3, "u_worker1", 1, 36, [2, 2, 2, 3, 1, 2, 2, 2, 3, 3]))
    # 家系圖與生態圖（第 1 次家訪時畫的；虛構）
    P = lambda pid, sex, rel, name, age, x, y, **kw: dict(
        {"id": pid, "sex": sex, "relation": rel, "name": name, "age": age, "x": x, "y": y, "deceased": False,
         "target": False, "ill": False, "household": False, "caregiver": False, "note": ""}, **kw)
    db.family_maps.insert_one({
        "_id": new_id("fm"), "case_id": c3, "case_no": "C115-0072", "version": 1, "drawn_at": ago(36)[:10],
        "by_id": "u_worker1", "by_name": "王小明", "source": "手繪", "created_at": ago(36), "informant": "母親口述",
        "people": [P("p1", "M", "外公", "吳志雄", 63, 260, 60, deceased=True, note="三年前病逝"),
                   P("p2", "F", "外婆", "李秀蓮", 60, 460, 60, note="住鄰里，可幫忙帶"),
                   P("p3", "F", "母", "吳佳婷", 30, 360, 170, household=True, caregiver=True, note="育嬰留停"),
                   P("p4", "M", "父", "林冠宇", 32, 600, 170, note="外地工作"),
                   P("p5", "F", "女", "吳語恩", 1, 480, 280, target=True, household=True)],
        "partners": [{"id": "m1", "a": "p1", "b": "p2", "type": "widowed"},
                     {"id": "m2", "a": "p3", "b": "p4", "type": "separated"}],
        "children": [{"id": "k1", "parent": "m1", "child": "p3", "type": "birth"},
                     {"id": "k2", "parent": "m2", "child": "p5", "type": "birth"}],
        "emotions": [{"id": "e1", "a": "p3", "b": "p2", "type": "close"},
                     {"id": "e2", "a": "p3", "b": "p4", "type": "conflict"}],
        "systems": [{"id": "s1", "name": "兒科診所", "cat": "formal", "link": "normal", "flow": "to_family", "note": "定期預防接種", "x": 250, "y": 170},
                    {"id": "s2", "name": "社福中心", "cat": "formal", "link": "weak", "flow": "to_family", "note": "育兒指導員", "x": 720, "y": 160},
                    {"id": "s3", "name": "母親職場", "cat": "formal", "link": "stress", "flow": "to_system", "note": "留停將期滿", "x": 740, "y": 440},
                    {"id": "s4", "name": "外婆", "cat": "informal", "link": "strong", "flow": "to_family", "note": "每週幫忙兩天", "x": 240, "y": 450},
                    {"id": "s5", "name": "社區托育資源中心", "cat": "formal", "link": "none", "flow": "none", "note": "可開發", "x": 480, "y": 540}],
    })
    db.visits.insert_one(make_visit(c3, "u_worker1", 2, 25, [2, 2, 2, 2, 1, 2, 2, 2, 3, 2]))
    db.visits.insert_one(make_visit(c3, "u_worker1", 3, 12, [1, 2, 2, 2, 1, 1, 1, 2, 2, 2], status="待主管覆核"))
    # 第 4 次由同行的實習生撰寫，先交帶領社工（王小明）審核
    db.visits.insert_one(make_visit(c3, "u_worker1", 4, 3, [1, 1, 1, 2, 1, 1, 1, 2, 2, 2], status="待帶領社工審核",
                                    author_id="u_intern1", author_name="許若晴", author_role="intern"))

    # 4. 服務滿 3 個月，結案評估已經受案單位簽署，等集中篩派案窗口決定
    c4 = case("C115-0031", 95, "交通意外", "機車載 5 歲兒童未戴安全帽發生擦撞，醫院通報。",
              "u_worker2", "待結案", mom_kid, item("關心兒少狀況", "了解家庭支持"))
    for i, d in enumerate([88, 75, 60, 46, 30, 15], start=1):
        db.visits.insert_one(make_visit(c4, "u_worker2", i, d, [1, 2, 1, 2, 1, 1, 1, 1, 2, 2]))
    db.closures.insert_one({
        "_id": new_id("cl"), "case_id": c4, "eval_date": ago(2)[:10],
        "status_desc": "照顧者已購置兒童安全帽並改以汽車接送，兒少健康與受照顧狀態良好；家庭支持方面已連結社區托育資源。",
        "reasons": ["服務滿 3 個月且完成 6 次訪視"], "risk_factors": [],
        "resources_given": "當地社會資源表、1957 福利諮詢專線",
        "status": "待窗口決定", "submitted_by": "李美華", "created_at": ago(2),
        "decision": "", "chief_result": "",
        "steps": [{"stage": "受案單位簽署", "by": "周雅雯", "role": "受案單位服務窗口", "action": "簽署",
                   "note": "已檢核訪視紀錄與結案評估表。", "at": ago(1)}],
    })

    # 5. 曾回報脆弱需求（已簽收）
    c5 = case("C115-0087", 20, "其他", "學校通報學童多次未帶午餐，家長近期失業。",
              "u_worker2", "服務中",
              [{"name": "劉志雄", "relation": "父", "birth": "1985-01-30", "is_target": False, "is_caregiver": True},
               {"name": "劉沛萱", "relation": "女", "birth": "2017-06-06", "is_target": True, "is_caregiver": False}],
              item("了解家庭支持", "關心兒少狀況"))
    db.visits.insert_one(make_visit(c5, "u_worker2", 1, 14, [2, 2, 3, 3, 2, 2, 2, 2, 3, 3]))
    v = make_visit(c5, "u_worker2", 2, 6, [2, 2, 3, 3, 2, 3, 2, 2, 3, 4],
                   status="待受案單位簽署",
                   has_risk=True, vulnerable=["經濟困難"], risk_note="父親失業 2 個月，家中積欠房租，孩子午餐常無著落。")
    db.visits.insert_one(v)
    db.alerts.insert_one({
        "_id": new_id("a"), "type": "脆弱需求", "level": "warn", "case_id": c5, "case_no": "C115-0087",
        "visit_id": v["_id"], "items": ["經濟困難"], "message": "訪視發現脆弱需求：經濟困難",
        "created_at": ago(6), "due_at": ago(5), "status": "已簽收", "ack_by": "陳怡君", "ack_at": ago(6, -2),
        "by": "李美華", "reported_to": "", "reported_at": "", "report_note": "脆弱需求不需法定通報，轉介社福中心評估",
    })

    # 6. 已結案
    c6 = case("C115-0012", 130, "居家安全意外", "幼兒誤食清潔劑送醫。", "u_worker2", "已結案",
              mom_kid, item("檢視居家環境"))
    for i, d in enumerate([125, 110, 95, 80, 65, 50], start=1):
        db.visits.insert_one(make_visit(c6, "u_worker2", i, d, [2, 2, 1, 1, 1, 1, 1, 1, 2, 2]))
    db.closures.insert_one({
        "_id": new_id("cl"), "case_id": c6, "eval_date": ago(40)[:10],
        "status_desc": "清潔用品已改放高處並加裝櫃門安全鎖。", "reasons": ["服務滿 3 個月且完成 6 次訪視"],
        "risk_factors": [], "resources_given": "居家安全檢核表、1957 專線", "status": "已核定",
        "submitted_by": "李美華", "created_at": ago(40), "decision": "結案", "chief_result": "同意",
        "steps": [
            {"stage": "受案單位簽署", "by": "周雅雯", "role": "受案單位服務窗口", "action": "簽署", "note": "", "at": ago(40)},
            {"stage": "窗口決定", "by": "陳怡君", "role": "集中篩派案窗口", "action": "結案", "note": "", "at": ago(39)},
            {"stage": "主管覆核", "by": "林督導", "role": "縣市督導／主管", "action": "同意", "note": "同意結案。", "at": ago(38)},
        ],
    })

    # 7. 窗口剛填好派案單，等主管簽署（受案單位還看不到）
    case("C115-0103", 0, "親子口角衝突", "國小學童與母親爭執後離家半天，警察尋獲後通報。",
         "", "待主管簽核", mom_kid, item("關心家庭關係", "關心兒少狀況"))

    # 8. 乙單位（安心家庭服務協會）的案件：用來驗證受案單位之間看不到彼此的案件
    case("C115-0090", 10, "居家安全意外", "幼兒手部被熱水燙傷送醫。", "u_worker3", "服務中",
         mom_kid, item("檢視居家環境"), org=org_b)
    # 9. 法院囑託的社工訪視（調查）報告：王小明寫好一份酌定親權報告，等主管覆核
    db.custody_reports.insert_one({
        "_id": "cr_demo1", "author_id": "u_worker1", "author_name": "王小明", "status": "待主管覆核",
        "created_at": ago(6), "updated_at": ago(1), "submitted_at": ago(1), "reviews": [],
        "data": {
            "court_no": "115 年度家親聲字第 88 號", "court_date": ago(20)[:10], "recv_date": ago(18)[:10],
            "visit_dates": "家訪聲請人（母）、家訪相對人（父）、學校訪視子女各一次", "visit_type": "酌定親權",
            "court_progress": "已進行調解一次未成立，尚未選任程序監理人。", "out_of_area": [],
            "visit_situation": "兩造皆配合訪視，態度平和；相對人訪視時多次詢問子女說了什麼，社工已說明訪視內容不轉述。",
            "env_house": "聲請人租屋兩房一廳，子女有自己的書桌與床。",
            "p2_background__a": "38 歲，國中教師，個性細心。", "p2_background__b": "40 歲，物流司機，輪班工作。",
            "p2_care_history__a": "分居後一年由聲請人負責接送、作業與就醫。", "p2_care_history__b": "假日陪伴，對學校事務較不熟悉。",
            "p5_ability__a": "工作穩定、支持系統足夠。", "p5_ability__b": "收入穩定但輪班，照顧時間受限。",
            "p5_custody": "建議由父母共同行使親權，並指定主要照顧者", "p5_custody_who": "由母擔任主要照顧者",
            "p5_custody_reason": "兩造能就子女事務溝通，子女與雙方依附良好；母過去一年實際照顧穩定。",
            "p5_other": [], "p6_attach": ["接受訪視調查錄音、錄影同意書", "在職證明"], "w_reserve": [],
            "p4_age": "7–12 歲", "p4_ability": "了解親權意義，且可表達被照顧經驗及互動情形",
            "p4_care_history": "表示平日由媽媽照顧，週末想和爸爸去打球。", "w_privacy": "不同意公開，僅提供給法官參考",
        },
        "parties": [
            {"role": "聲請人", "relation": "母", "name": "林淑芬", "gender": "女", "age": "38", "job": "教師",
             "edu": "大學", "nationality": "本國籍（一般）", "ethnic": "", "phone": "0912-000-111", "address": "○○市東區"},
            {"role": "相對人", "relation": "父", "name": "張志明", "gender": "男", "age": "40", "job": "物流司機",
             "edu": "高職", "nationality": "本國籍（一般）", "ethnic": "", "phone": "0933-000-222", "address": "○○市北區"},
        ],
        "children": [{"name": "張小宇", "gender": "男", "age": "9", "edu": "國小三年級", "school": "○○國小",
                      "others": "導師（固定聯繫）", "residence": "同聲請人", "residence_note": ""}],
        "contacts": [
            {"date": ago(16)[:10], "method": "電訪", "target": "母", "content": "聯繫成功，約定家訪", "place": "母住處"},
            {"date": ago(15)[:10], "method": "電訪", "target": "父", "content": "上午無人接聽，傍晚聯繫成功", "place": "父住處"},
        ],
    })
    print("[seed] 已建立展示資料")


if __name__ == "__main__":
    seed(force=True)
