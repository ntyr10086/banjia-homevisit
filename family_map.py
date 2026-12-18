"""家系圖與生態圖：存成「資料」而不是圖片。

社工在網頁上手繪（static/genogram.js 把潦草的筆畫辨識成符號），存檔時送來的是
成員、關係、外部系統三種資料；畫面再依資料重畫，所以每次都是工整的圖，也能帶入表單。

符號依專案文件「家系圖與生態圖畫法整理」：
- 人物：方形＝男、圓形＝女、三角形＝懷孕或性別不詳；雙框＝案主；圖形內 X＝過世；斜線＝疾病或身障
- 伴侶線：實線＝婚姻、一條斜線＝分居、兩條斜線＝離婚、虛線＝同居、線上 X＝喪偶
- 親子線：實線＝親生、虛線＝收養、點線＝寄養
- 關係線：三條線＝過度緊密、兩條線＝親近、虛線＝疏遠、鋸齒＝衝突、截斷＝斷絕、鋸齒加箭頭＝暴力
- 生態圖：實線粗細＝強弱、虛線＝薄弱、鋸齒＝壓力、箭頭＝資源流向、沒有線＝尚未往來
"""
from logic import mask_name

SEX = {"M": "男", "F": "女", "U": "懷孕或性別不詳"}
PARTNER = {"marriage": "婚姻", "separated": "分居", "divorced": "離婚", "cohabit": "同居", "widowed": "喪偶"}
CHILD = {"birth": "親生", "adopted": "收養", "foster": "寄養"}
EMOTION = {"very_close": "過度緊密", "close": "親近", "distant": "疏遠", "conflict": "衝突",
           "cutoff": "斷絕往來", "violence": "暴力"}
SYSTEM_CAT = {"formal": "正式系統", "informal": "非正式系統"}
SYSTEM_LINK = {"strong": "強", "normal": "普通", "weak": "薄弱", "stress": "壓力或衝突", "none": "尚未往來"}
FLOW = {"none": "", "to_family": "資源流向案家", "to_system": "案家付出", "both": "互相"}

LIMITS = {"people": 40, "partners": 20, "children": 60, "emotions": 60, "systems": 20}
TEXT_MAX = 40


def _txt(v, n=TEXT_MAX):
    return str(v or "").strip()[:n]


def _num(v, lo=-5000, hi=5000):
    try:
        return max(lo, min(hi, round(float(v))))
    except (TypeError, ValueError):
        return 0


def _age(v):
    v = str(v if v is not None else "").strip()
    if not v:
        return ""
    try:
        n = int(float(v))
    except ValueError:
        raise ValueError("年齡要填數字")
    if not 0 <= n <= 120:
        raise ValueError("年齡要在 0～120 之間")
    return n


def clean(data):
    """檢查前端送來的家系圖資料，回傳 (乾淨的資料, 錯誤清單)。

    只留下認得的欄位與代碼，數量有上限；關係的兩端必須是存在的成員，避免存進斷掉的線。"""
    errors = []
    if not isinstance(data, dict):
        return None, ["資料格式不對"]

    def items(key):
        v = data.get(key) or []
        if not isinstance(v, list):
            errors.append("資料格式不對")
            return []
        if len(v) > LIMITS[key]:
            errors.append(f"{ {'people': '成員', 'partners': '伴侶關係', 'children': '親子關係', 'emotions': '關係線', 'systems': '外部系統'}[key]}太多了")
        return [x for x in v[:LIMITS[key]] if isinstance(x, dict)]

    people, ids = [], set()
    for p in items("people"):
        pid = _txt(p.get("id"), 20)
        if not pid or pid in ids:
            errors.append("成員編號重複")
            continue
        if p.get("sex") not in SEX:
            errors.append("成員性別代碼不對")
            continue
        try:
            age = _age(p.get("age"))
        except ValueError as e:
            errors.append(f"{_txt(p.get('name')) or '成員'}：{e}")
            age = ""
        ids.add(pid)
        people.append({"id": pid, "sex": p["sex"], "name": _txt(p.get("name"), 20), "age": age,
                       "deceased": bool(p.get("deceased")), "target": bool(p.get("target")),
                       "ill": bool(p.get("ill")), "household": bool(p.get("household")),
                       "caregiver": bool(p.get("caregiver")), "relation": _txt(p.get("relation"), 12),
                       "note": _txt(p.get("note")), "x": _num(p.get("x")), "y": _num(p.get("y"))})
    if sum(p["target"] for p in people) > 1:
        errors.append("案主只能標一位")

    partners, pids = [], set()
    for r in items("partners"):
        rid, a, b = _txt(r.get("id"), 20), r.get("a"), r.get("b")
        if not rid or rid in pids or a not in ids or b not in ids or a == b or r.get("type") not in PARTNER:
            errors.append("伴侶關係有誤（兩端要是不同的成員）")
            continue
        pids.add(rid)
        partners.append({"id": rid, "a": a, "b": b, "type": r["type"]})

    children = []
    for r in items("children"):
        parent, child = r.get("parent"), r.get("child")
        # 父母那端可以是一位成員，或一條伴侶線（表示是這段關係生的）
        if (parent not in ids and parent not in pids) or child not in ids or parent == child \
                or r.get("type") not in CHILD:
            errors.append("親子關係有誤")
            continue
        children.append({"id": _txt(r.get("id"), 20), "parent": parent, "child": child, "type": r["type"]})

    emotions = []
    for r in items("emotions"):
        a, b = r.get("a"), r.get("b")
        if a not in ids or b not in ids or a == b or r.get("type") not in EMOTION:
            errors.append("關係線有誤（兩端要是不同的成員）")
            continue
        emotions.append({"id": _txt(r.get("id"), 20), "a": a, "b": b, "type": r["type"]})

    systems = []
    for s in items("systems"):
        if not _txt(s.get("name")):
            errors.append("外部系統要寫名稱")
            continue
        systems.append({"id": _txt(s.get("id"), 20), "name": _txt(s.get("name")),
                        "cat": s.get("cat") if s.get("cat") in SYSTEM_CAT else "formal",
                        "link": s.get("link") if s.get("link") in SYSTEM_LINK else "none",
                        "flow": s.get("flow") if s.get("flow") in FLOW else "none",
                        "note": _txt(s.get("note")), "x": _num(s.get("x")), "y": _num(s.get("y"))})

    if not people:
        errors.append("家系圖至少要有一位成員")
    out = {"people": people, "partners": partners, "children": children, "emotions": emotions,
           "systems": systems, "informant": _txt(data.get("informant"), 20)}
    return out, sorted(set(errors), key=errors.index)


def keep_real_names(new, old):
    """看不到完整個資的人（例如實習生）畫面上的姓名是遮罩過的；存檔時沿用原本的姓名，
    不會把「張○芳」寫回資料庫蓋掉真名。"""
    if not old:
        return new
    before = {p["id"]: p.get("name", "") for p in old.get("people", [])}
    for p in new["people"]:
        real = before.get(p["id"])
        if real and p["name"] == mask_name(real):
            p["name"] = real
    return new


def masked(fmap):
    """給看不到完整個資的人看的版本：只遮姓名，關係與年齡照常顯示。"""
    if not fmap:
        return fmap
    return dict(fmap, people=[dict(p, name=mask_name(p["name"])) for p in fmap.get("people", [])])


def label(p):
    """成員在文字摘要裡的稱呼：優先用「與案主關係」，沒有就用姓名。"""
    return p.get("relation") or p.get("name") or SEX[p["sex"]] + "性成員"
