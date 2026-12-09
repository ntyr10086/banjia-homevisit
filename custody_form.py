"""社工訪視（調查）報告：依「社工訪視(調查)報告之統一參考指標及格式」（法院酌定／改定未成年子女親權、會面探視事件）。

表單結構集中寫在這裡，畫面與存檔都依這份結構產生；格式改版時只要改這個檔案。
欄位型態：
  text / date / textarea  單一值
  radio                    單選，options 為選項
  checks                   複選，options 為選項
  compare                  兩造對照（聲請人／相對人各一欄），存成 key__a、key__b
身分證統一編號不在系統登錄：格式要求「注意有無保密必要，並另以適當方式妥慎處理」，由社工另行保管。
"""

VISIT_TYPES = ["酌定親權", "改定親權", "酌定會面探視", "改定會面探視"]
STATUS = ["草稿", "待主管覆核", "核定", "退回修改"]

PARTY_ROLES = ["聲請人", "相對人", "其他關係人"]
GENDERS = ["男", "女"]
NATIONALITY = ["本國籍（一般）", "本國籍（原住民）", "本國籍（外裔）", "非本國籍"]
CHILD_RESIDENCE = ["同聲請人", "同相對人", "目前仍與兩造同住", "安置中", "目前與其他親友同住", "其他"]
CONTACT_METHODS = ["電訪", "家訪", "其他"]
CONTACT_TARGETS = ["父", "母", "父及母", "未成年子女", "其他"]


def F(key, label, kind="textarea", hint="", options=None, other=False, secret=False):
    return {"key": key, "label": label, "kind": kind, "hint": hint, "options": options or [],
            "other": other, "secret": secret}


def S(title, fields, hint="", key=""):
    return {"title": title, "hint": hint, "fields": fields, "key": key}


# ---------------------------------------------------------------- 報告首頁
HEAD = S("案件與訪視資料", [
    F("court_no", "法院案號", "text", "例：115 年度家親聲字第 123 號"),
    F("court_date", "法院發文日期", "date"),
    F("recv_date", "收件日期", "date", "實際辦理訪視的地方政府或受委託機構填寫"),
    F("visit_dates", "訪視日期", "text", "可填多次，例：12/03 家訪聲請人、12/05 家訪相對人"),
    F("visit_type", "訪視類型", "radio", options=VISIT_TYPES),
    F("court_progress", "司法程序進度", hint="依所知悉的法院進行情形記載：是否進行調解、調解次數、有無家事調查官、有無選任程序監理人等"),
    F("out_of_area", "非本轄所管個案", "checks", options=["非本轄所管個案，請參照其他縣市的評估與調查"]),
])

# ---------------------------------------------------------------- 第一部分（人員、聯繫紀錄另用表格）
PART1 = [
    S("（三）訪視情形", [
        F("visit_situation", "訪視情形", hint="各關係人的配合意願、態度、有無干擾或影響訪視的行為、是否曾意圖操控或影響未成年子女的意願表達，及其他與親權判斷相關的情事"),
    ]),
    S("（四）家族系統資料（家系圖暨生態圖）", [
        F("genogram", "家族系統說明", hint="盡量呈現到未成年子女的祖父母、外祖父母及其他家庭成員，與彼此關係及資源；家系圖可另附紙本"),
    ]),
    S("（五）未成年子女目前的生活居家環境", [
        F("env_food", "食", "text"), F("env_house", "住", "text"), F("env_move", "行", "text"),
        F("env_edu", "育", "text"), F("env_fun", "樂", "text"),
        F("env_other", "其他", "text", "有無其他危險或不良環境因素"),
        F("env_intro", "居住環境介紹", hint="住家外觀、內部、子女專屬空間或其他相關事項；以文字說明，得併以照片輔助"),
    ]),
]

# ---------------------------------------------------------------- 第二部分：酌定親權／會面探視
PART2 = [
    S("（一）聲請人／相對人基本訪視內容與評估", [
        F("p2_background", "1. 個人背景與現況", "compare", "年齡、人格特質、職業、學經歷、興趣嗜好、成長歷程中未完成事件、重大創傷、個人議題等"),
        F("p2_health", "2. 健康狀況", "compare", "菸酒或檳榔癮、熬夜、運動習慣、慢性疾病、精神心理疾病或其他影響照顧的健康問題"),
        F("p2_economy", "3. 經濟狀況及就業史", "compare", "工作性質、職稱、工作時間、收入、支出、存款、債務及扶養狀況"),
        F("p2_support", "4. 資源或社會支持系統", "compare", "親屬、朋友、鄰里能否在經濟、照顧教養、就醫就學提供協助；與子女互動情形；有無正式資源連結或福利補助"),
        F("p2_marriage", "5. 婚姻與社交狀況", "compare", "過去及現在婚姻、交友狀況、再婚計畫、生育狀況"),
        F("p2_future_home", "6. 對未成年子女未來居住環境的安排", "compare", "未來能提供的居住處所、同住成員及房間安排"),
        F("p2_motive", "7. 爭取擔任親權人的意願及動機", "compare", "含個人優勢與劣勢"),
    ], hint="以可能影響親職或照顧能力的事項為主，兩造並列對照。"),
    S("8. 親職能力", [
        F("p2_care_history", "（1）子女照顧史", "compare", "生活照顧經驗與分工、對作息與需求的瞭解、陪同就醫或看護、教育（作業、接送、聯絡簿、學校活動）、親子衝突處理"),
        F("p2_good_active", "（2）善意父母的積極內涵", "compare", "撫育規劃（照顧計畫、同住時間、就學、接送）、與未同住方會面探視規劃、扶養費用及支付方式"),
        F("p2_good_passive", "（3）善意父母的消極內涵", "compare", "有無隱匿子女、拐帶出國、不告知所在、虛偽陳述為主要照顧者、灌輸不當觀念、詆毀他方、妨礙訪視或調查，並評估背後原因"),
        F("p2_cognition", "（4）對擔任親權有無正確的瞭解及認知", "compare", "親權人的責任義務、會面交往的必要性、協助子女經歷家庭改變、重大事項如何與他方共同協商"),
        F("p2_interaction", "（5）親子互動的觀察與對照", "compare", "與任一方或雙方相處的互動；久未謀面而無法觀察時，可建議法院先進行結構式親子會面觀察"),
        F("p2_parenting_other", "（6）其他", "compare"),
    ]),
    S("9–10. 文化與其他", [
        F("p2_culture", "9. 族群的傳統習俗、文化及價值觀", "compare", "考量城鄉差距與族群、習俗、宗教信仰對教養的影響；以多元文化觀點評估子女最佳利益"),
        F("p2_other", "10. 其他", "compare"),
    ]),
    S("（二）其他必要事項", [
        F("p2_harm", "1. 對未成年子女有無危害身心健康的不當言行", hint="遺棄、身心虐待、家暴、性侵、不當碰觸、酗酒、賭博等"),
        F("p2_neglect", "2. 對未成年子女有無照顧不當或疏忽情事", hint="管教過度、疏忽照顧、主要照顧者重大身心障礙或疾病且不穩定等"),
        F("p2_cases", "3. 有無涉及其他民、刑事案件", hint="民事保護令、公共危險、傷害、毒品、妨害性自主、違反保護令、家庭暴力等"),
        F("p2_order", "4. 有無聲請保護令及有效期限，或違反兒少權益保障法等規定"),
        F("p2_parent_edu", "5. 主管機關要求接受強制親職教育等情事"),
        F("p2_third", "6. 兩造均不適於行使親權時，有無合適的第三人及其監護意願", hint="第三人的姓名、年齡、職業、收入與子女關係；身心、經濟與支持系統；監護意願與實際照顧狀況；教養規劃與費用；親子會面交往方案"),
        F("p2_special", "7. 其他特殊事項", hint="不同族群間應考量事項；家庭成員曾有自殺意圖、嚴重衝突或離家念頭；子女有繼承或大量財產等"),
    ]),
]

# ---------------------------------------------------------------- 第三部分：改定親權／會面探視
PART3 = [
    S("原親權人有無未盡保護教養義務或對子女不利的情事", [
        F("p3_health", "1-（1）健康狀況", hint="患有重大疾病、精神疾病，難以保護教養子女等"),
        F("p3_economy", "1-（2）經濟情況", hint="無固定工作、負擔鉅額債務，無法給予適當照顧或良好生活環境等"),
        F("p3_special", "1-（3）特殊情況", hint="行蹤不明、在監服刑等"),
        F("p3_daily_care", "2-（1）生活照顧", hint="未給予適當飲食、醫藥、就學，疏忽照顧或管教過度等"),
        F("p3_property", "2-（2）財產管理", hint="破壞子女財產、無正當理由贈與或廉售、使子女負擔不當債務等"),
        F("p3_harm", "3-（1）有無危害子女身心健康的不當言行", hint="遺棄、身心虐待、家庭暴力、性侵、酗酒、賭博等"),
        F("p3_danger", "3-（2）使子女從事危險或不當行為", hint="帶入有礙身心的場所、強迫行乞、工作或從事不正當行為等"),
        F("p3_other", "4. 其他情況"),
    ], hint="依民法第 1055 條第 2、3 項及兒少權益保障法第 71 條的精神記載。"),
]

# ---------------------------------------------------------------- 第四部分：未成年子女（密封）
CHILD_AGE = ["0–3 歲", "3–7 歲", "7–12 歲", "12–18 歲", "18 歲以上未滿 20 歲"]
CHILD_ABILITY = [
    "還沒有語言能力，無法表達",
    "年齡過小，不懂親權意義，但可表達被照顧經驗及互動情形",
    "了解親權意義，且可表達被照顧經驗及互動情形",
    "不願意表達對親權的看法，也不願意表達被照顧經驗",
    "其他",
]
PART4 = [
    S("未成年子女訪視內容與評估", [
        F("p4_age", "1. 未成年子女年齡", "radio", options=CHILD_AGE),
        F("p4_ability", "2. 回答問題的能力或意願", "radio", options=CHILD_ABILITY, other=True),
        F("p4_care_history", "3. 子女受照顧史", hint="過去、現在的受照顧經驗、內容、對主要照顧者的認知、未來期待"),
        F("p4_needs", "4. 子女自身狀況及需求", hint="健康、發展、精神狀況、因應改變及壓力的狀況、作息情形"),
    ]),
    S("5. 未成年子女意願及評估的探求重點", [
        F("p4_behavior", "（1）外顯行為表現"),
        F("p4_expect_marriage", "（2）對父母婚姻或雙方關係的期待"),
        F("p4_cognition", "（3）對父母離異／改定親權的認知、心理及情緒狀況"),
        F("p4_attachment", "（4）情感依附情形", hint="親子、手足、父母或其他重要他人的關係"),
        F("p4_respect", "（5）被管教、身心需求被滿足或受尊重的情形"),
        F("p4_mood", "（6）訪視當下心理、情緒狀況及專注情形"),
        F("p4_court_will", "（7）對受監護照顧、會面探視、參與調解或出庭陳述的意願與態度", hint="適當的訊問時間、場域、方法及陪同人員；身心受創時宜先接受何種專業協助"),
        F("p4_expect_parents", "（8）對父母的期待", hint="含與非主要照顧者的聯絡、通信、通話期待"),
        F("p4_visit_will", "（9）對會面探視的意願、態度", hint="含對時間與方式的期待"),
        F("p4_privacy_will", "（10）對訪視內容公開或保密的理解與意願"),
        F("p4_understand", "（11）對本案司法事件類型的理解程度"),
        F("p4_best_interest", "（12）其他符合未成年子女最佳利益的協助事項"),
    ]),
    S("附件：未成年子女對訪視內容保密及出庭意願", [
        F("w_privacy", "對訪談內容保密的表意", "radio", options=[
            "不同意公開，僅提供給法官參考", "同意公開，可供兩造當事人閱卷",
            "僅同意對特定人公開", "無法明確表示是否同意公開"], other=True),
        F("w_mediation", "出席家事調解陳述意見", "radio", options=["願意", "不願意", "無法明確表示"]),
        F("w_escort", "希望由誰陪同出庭（出席調解）", "radio", options=["社會工作師（社工人員）", "心理師", "其他", "不希望有人陪同"], other=True),
        F("w_judge", "向法官陳述意見的時間與地點", "text", "例：寒假期間，法庭外（家事服務中心）"),
        F("w_guardian", "希望法院選任程序監理人", "radio", options=["希望", "不希望", "無法明確表示"]),
        F("w_reserve", "希望保留的意願", "checks", options=["對訪談內容是否公開的意願，希望保留", "對是否參與調解或出庭陳述的意願，希望保留"]),
    ], hint="意願書紙本由未成年子女自行勾選、簽名並註明日期（7 歲以下用勾選），這裡登錄結果，紙本隨報告密封陳送法院。"),
]

# ---------------------------------------------------------------- 第五部分：綜合評估及具體建議
CUSTODY_SUGGEST = [
    "建議由父母共同行使親權，並指定主要照顧者",
    "建議引導父母進行具體教養計畫的會商及撰寫",
    "建議由一方單獨行使親權",
    "建議由不同人分別擔任各子女的親權人",
    "建議選任第三人為監護人",
    "其他（不宜提出具體建議或有其他建議）",
]
VISIT_SUGGEST = [
    "一般探視", "依年齡或實際需要採漸進式或分階段探視", "由第三人監督探視",
    "尊重未成年子女意願", "限制或禁止非任親權的一方探視", "其他（不宜提出具體建議或有其他建議）",
]
OTHER_SUGGEST = [
    "一方目前未與子女會面交往，建議暫定會面方式與期間後再進行第 2 次訪視",
    "經多次聯繫僅訪視到一造，無法具體評估，建議自為裁定",
    "經多次聯繫僅訪視到未成年子女，無法具體評估，建議自為裁定",
    "建議尊重未成年子女意願",
    "建請兒少心理專家協助調查與評估",
    "建議通知主管機關指派社工或適當人員陪同子女出庭陳述意見",
    "其他",
]
PART5 = [
    S("（一）綜合評估", [
        F("p5_ability", "1. 親權能力評估", "compare", "身心健康、經濟、支持體系及親職執行狀況"),
        F("p5_time", "2. 親職時間評估", "compare", "用以照護子女的時間與互動"),
        F("p5_env", "3. 照護環境評估", "compare", "居家、社區、就學、就醫等環境"),
        F("p5_will", "4. 親權意願評估", "compare", "親權意願與持續扮演友善父母的態度"),
        F("p5_edu", "5. 教育規劃評估", "compare", "過去、現在及未來的教育規劃與費用來源"),
        F("p5_child", "6. 未成年子女意願的綜合評估", hint="陳述能力、訪視時心理及情緒、外顯行為、意願表達的真實性；論述時注意對子女陳述內容保密"),
    ], hint="含每項優劣勢與限制（高危險因子），以及將來發展的評估，兩造對照比較。"),
    S("（二）親權的建議及理由", [
        F("p5_custody", "建議", "radio", options=CUSTODY_SUGGEST),
        F("p5_custody_who", "建議人選", "text", "例：由母擔任主要照顧者；或某某為某某（子女）的親權人"),
        F("p5_custody_reason", "理由", hint="共同行使親權宜以父母能「友善、合作」為前提，並列舉需雙方同意的重大事項（重大醫療、就讀學校、出入境、更改姓氏等）"),
    ], key="custody"),
    S("（三）會面探視方案的建議及理由", [
        F("p5_visit", "建議", "radio", options=VISIT_SUGGEST),
        F("p5_visit_reason", "具體方案及理由", hint="父母仍有嚴重衝突而造成子女身心創傷時，宜先為子女安排心理諮商，再進行漸進式會面"),
    ], key="visitation"),
    S("（四）其他具體建議", [
        F("p5_other", "其他具體建議", "checks", options=OTHER_SUGGEST),
        F("p5_other_note", "說明", "textarea"),
    ]),
]

# ---------------------------------------------------------------- 第六部分：檢附資料
ATTACHMENTS = [
    "未成年子女希望保密的訪視內容密封信函或意願書", "接受訪視調查錄音、錄影同意書",
    "扣繳憑單", "存款證明", "稅捐資料", "不動產所有權狀", "在職證明", "健康檢查報告",
    "警察刑事紀錄證明", "股票", "其他",
]
PART6 = [
    S("檢附的相關資料", [
        F("p6_attach", "檢附資料", "checks", options=ATTACHMENTS),
        F("p6_sealed_count", "密封信函封數", "text", "例：1"),
        F("p6_other", "其他資料說明", "text"),
    ], hint="可由訪視人員酌情代為轉陳法院，或請受訪者自行向法院提出。"),
]

# 頁面上的分段：(錨點, 頁籤名稱, 部分標題, 區塊)。人員與聯繫紀錄是表格，在模板中另外處理
PARTS = [
    ("head", "首頁", "報告首頁", [HEAD]),
    ("p1", "一、基本資料", "第一部分：訪視對象基本資料與聯繫過程", PART1),
    ("p2", "二、酌定評估", "第二部分：酌定親權／會面探視的訪視事項及評估", PART2),
    ("p3", "三、改定評估", "第三部分：改定親權／會面探視的訪視事項及評估", PART3),
    ("p4", "四、子女（密封）", "第四部分：未成年子女訪視內容與評估", PART4),
    ("p5", "五、綜合建議", "第五部分：綜合評估及具體建議", PART5),
    ("p6", "六、檢附資料", "第六部分：檢附的相關資料", PART6),
]

# 依訪視類型決定要填第二部分（酌定）或第三部分（改定）
PART_BY_TYPE = {"酌定親權": "p2", "酌定會面探視": "p2", "改定親權": "p3", "改定會面探視": "p3"}


def all_fields():
    for _, _, _, sections in PARTS:
        for sec in sections:
            yield from sec["fields"]


PARTY_COLS = ["role", "relation", "name", "gender", "age", "job", "edu", "nationality", "ethnic", "phone", "address"]
CHILD_COLS = ["name", "gender", "age", "edu", "school", "others", "residence", "residence_note"]
CONTACT_COLS = ["date", "method", "target", "content", "place"]


def _rows(f, prefix, cols, must):
    """把 prefix_col 的多筆欄位組回一列一列；must 欄位空白的列略過。"""
    lists = {c: f.getlist(f"{prefix}_{c}") for c in cols}
    n = max((len(v) for v in lists.values()), default=0)
    rows = []
    for i in range(n):
        row = {c: (lists[c][i].strip() if i < len(lists[c]) else "") for c in cols}
        if row[must]:
            rows.append(row)
    return rows


def parse_form(f):
    data = {}
    for fd in all_fields():
        k = fd["key"]
        if fd["kind"] == "checks":
            data[k] = f.getlist(k)
        elif fd["kind"] == "compare":
            data[k + "__a"] = f.get(k + "__a", "").strip()
            data[k + "__b"] = f.get(k + "__b", "").strip()
        else:
            data[k] = f.get(k, "").strip()
        if fd["other"]:
            data[k + "__other"] = f.get(k + "__other", "").strip()
    return {
        "data": data,
        "parties": _rows(f, "pt", PARTY_COLS, "name"),
        "children": _rows(f, "ch", CHILD_COLS, "name"),
        "contacts": _rows(f, "ct", CONTACT_COLS, "date"),
    }


def missing_for_submit(report):
    """送主管覆核前必填：首頁基本資料、至少一位關係人與子女、依訪視類型的建議。"""
    d = report["data"]
    miss = []
    if not d.get("court_no"):
        miss.append("法院案號")
    if not d.get("visit_dates"):
        miss.append("訪視日期")
    if d.get("visit_type") not in VISIT_TYPES:
        miss.append("訪視類型")
    if not report["parties"]:
        miss.append("至少一位聲請人／相對人")
    if not report["children"]:
        miss.append("至少一位未成年子女")
    vt = d.get("visit_type", "")
    if "親權" in vt and not (d.get("p5_custody") and d.get("p5_custody_reason")):
        miss.append("親權的建議及理由")
    if "會面" in vt and not (d.get("p5_visit") and d.get("p5_visit_reason")):
        miss.append("會面探視的建議及理由")
    return miss


def filled_count(report, sections):
    """計算某一部分已填幾題，給頁籤顯示進度。"""
    d = report.get("data", {}) if report else {}
    total = done = 0
    for sec in sections:
        for fd in sec["fields"]:
            total += 1
            k = fd["key"]
            if fd["kind"] == "compare":
                done += 1 if (d.get(k + "__a") or d.get(k + "__b")) else 0
            else:
                done += 1 if d.get(k) else 0
    return done, total
