"""拍照辨識手繪家系圖：交給「本機」Ollama 的看圖模型，把照片轉成成員、關係、外部系統資料。

- 不自己訓練模型：把符號表寫進提示詞，請會看圖的模型（預設 qwen2.5vl）照表判讀，回傳 JSON
- 只連本機（或機構內部）的 Ollama，照片不送到外部公司；OLLAMA_URL 與 AI 小幫手共用
- 結果只是草稿：前端會把它放進畫布，社工逐一確認、修改後才存檔
- Ollama 沒開、模型沒下載、或 AI_MODE=rule 時，回傳一張示範結果，Demo 不會壞掉
"""
import base64
import json
import os
import urllib.request

from family_map import CHILD, EMOTION, FLOW, PARTNER, SEX, SYSTEM_CAT, SYSTEM_LINK, clean

VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", "qwen2.5vl:7b")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
TIMEOUT = int(os.getenv("OLLAMA_VISION_TIMEOUT", "180"))
MAX_BYTES = 10 * 1024 * 1024
ALLOWED_TYPES = ("image/jpeg", "image/png", "image/webp")

PROMPT = """你是協助台灣社工判讀手繪「家系圖」與「生態圖」的助手。請看照片，依下面的符號表找出每個人物、關係與外部系統，只回傳 JSON。

【人物】方形＝男(M)、圓形＝女(F)、三角形＝懷孕或性別不詳(U)；雙框（框中再一框）＝案主；
圖形內畫 X＝已過世；圖形塗色或畫斜線＝疾病或身障；圖形內的數字＝年齡；圖形旁的字＝稱謂、姓名、註記。
虛線圈起來的一群人＝同住。同一代畫在同一高度，最上面一代 generation=0，往下每一代加 1。
【伴侶線】兩人間實線＝marriage、線上一條斜線＝separated、兩條斜線＝divorced、虛線＝cohabit、線上打 X＝widowed。
【親子線】從伴侶線或父母往下的實線＝birth、虛線＝adopted、點線＝foster。
【關係線】三條平行線＝very_close、兩條平行線＝close、虛線＝distant、鋸齒＝conflict、中間截斷＝cutoff、鋸齒加箭頭＝violence（a 是施暴者、b 是受害者）。
【生態圖】中間大圓是案家，外圍小圓是外部系統。實線＝normal、粗線或多條線＝strong、虛線＝weak、鋸齒或斜線＝stress、沒有線＝none；
箭頭指向案家＝to_family、指向系統＝to_system、雙向＝both。學校、醫院、社福、公所、法院、警察、職場＝formal；親友、鄰居、宗教團體＝informal。

回傳格式（沒有的項目給空陣列；看不清楚的字留空字串，並把 unsure 設成 true；不要猜測沒畫出來的人）：
{"people":[{"key":"1","sex":"M","relation":"父","name":"","age":40,"deceased":false,"target":false,"ill":false,
  "household":true,"generation":1,"x":0.3,"y":0.4,"unsure":false}],
 "partners":[{"a":"1","b":"2","type":"marriage"}],
 "children":[{"father":"1","mother":"2","child":"3","type":"birth"}],
 "emotions":[{"a":"1","b":"3","type":"conflict"}],
 "systems":[{"name":"國小輔導室","cat":"formal","link":"strong","flow":"to_family","note":""}],
 "informant":""}
x、y 是人物在照片中的位置（0～1，左上角是 0,0）。"""

# 示範結果：沒有連上本機 Ollama 時使用（虛構的三代家庭，案主是國小女童）
DEMO = {
    "people": [
        {"key": "1", "sex": "M", "relation": "外公", "age": 68, "deceased": True, "generation": 0, "x": 0.3, "y": 0.12},
        {"key": "2", "sex": "F", "relation": "外婆", "age": 64, "generation": 0, "x": 0.5, "y": 0.12, "household": True},
        {"key": "3", "sex": "M", "relation": "父", "age": 41, "generation": 1, "x": 0.2, "y": 0.45, "unsure": True},
        {"key": "4", "sex": "F", "relation": "母", "age": 37, "generation": 1, "x": 0.45, "y": 0.45, "household": True},
        {"key": "5", "sex": "F", "relation": "案主", "age": 9, "target": True, "generation": 2, "x": 0.3, "y": 0.8, "household": True},
        {"key": "6", "sex": "M", "relation": "弟", "age": 5, "generation": 2, "x": 0.45, "y": 0.8, "household": True},
    ],
    "partners": [{"a": "1", "b": "2", "type": "widowed"}, {"a": "3", "b": "4", "type": "divorced"}],
    "children": [{"father": "1", "mother": "2", "child": "4", "type": "birth"},
                 {"father": "3", "mother": "4", "child": "5", "type": "birth"},
                 {"father": "3", "mother": "4", "child": "6", "type": "birth"}],
    "emotions": [{"a": "4", "b": "2", "type": "close"}, {"a": "3", "b": "4", "type": "conflict"}],
    "systems": [{"name": "國小輔導室", "cat": "formal", "link": "strong", "flow": "to_family", "note": "每週晤談"},
                {"name": "公所社會課", "cat": "formal", "link": "normal", "flow": "to_family", "note": "中低收補助"},
                {"name": "母親職場", "cat": "formal", "link": "stress", "flow": "to_system", "note": "輪夜班"},
                {"name": "教會", "cat": "informal", "link": "none", "flow": "none", "note": "可開發"}],
    "informant": "",
}

ROW, TOP, CENTER, GAP = 110, 60, 480, 150
ECO = (480, 310, 230)  # 生態圖中心與外部系統的半徑


def _layout_people(people):
    """依照片中的位置排版：同一代對齊到同一排，左右順序照照片；照片位置沒給就平均排開。"""
    rows = {}
    for p in people:
        rows.setdefault(p["_gen"], []).append(p)
    for gen, items in rows.items():
        items.sort(key=lambda p: p["_x"] if p["_x"] is not None else 0.5)
        n = len(items)
        for i, p in enumerate(items):
            p["x"] = int(round((CENTER + (i - (n - 1) / 2) * GAP) / 10) * 10)
            p["y"] = TOP + gen * ROW


def _layout_systems(systems):
    import math
    n = max(1, len(systems))
    for i, s in enumerate(systems):
        a = -math.pi / 2 + 2 * math.pi * i / n + math.pi / n
        s["x"] = int(ECO[0] + ECO[2] * math.cos(a))
        s["y"] = int(ECO[1] + ECO[2] * 0.95 * math.sin(a))


def _bool(v):
    return v is True or str(v).lower() in ("true", "1", "yes")


def _float(v):
    try:
        f = float(v)
        return f if 0 <= f <= 1 else None
    except (TypeError, ValueError):
        return None


def normalize(raw):
    """把模型回傳的 JSON 轉成系統的家系圖格式。模型可能漏欄位、亂給代碼，這裡一律保守處理：
    認不得的代碼丟掉或改成預設值，關係的兩端找不到人就整條不要，最後再交給 family_map.clean 檢查。"""
    if not isinstance(raw, dict):
        raw = {}
    people, key2id = [], {}
    for i, p in enumerate(raw.get("people") or []):
        if not isinstance(p, dict):
            continue
        key = str(p.get("key", i + 1))
        pid = f"p{i + 1}"
        key2id[key] = pid
        try:
            gen = max(0, min(4, int(p.get("generation", 1))))
        except (TypeError, ValueError):
            gen = 1
        age = p.get("age")
        try:
            age = int(age) if age not in (None, "") and 0 <= int(age) <= 120 else ""
        except (TypeError, ValueError):
            age = ""
        unsure = _bool(p.get("unsure"))
        note = str(p.get("note") or "")[:30]
        people.append({"id": pid, "sex": p.get("sex") if p.get("sex") in SEX else "U",
                       "relation": str(p.get("relation") or "")[:12], "name": str(p.get("name") or "")[:20],
                       "age": age, "deceased": _bool(p.get("deceased")), "target": _bool(p.get("target")),
                       "ill": _bool(p.get("ill")), "household": _bool(p.get("household")), "caregiver": False,
                       "note": ("（請確認）" + note) if unsure else note, "_gen": gen, "_x": _float(p.get("x"))})
    if sum(p["target"] for p in people) > 1:  # 案主只能一位：留第一個
        seen = False
        for p in people:
            p["target"], seen = (p["target"] and not seen), seen or p["target"]
    _layout_people(people)
    for p in people:
        p.pop("_gen"), p.pop("_x")

    partners, pair2id = [], {}
    for i, r in enumerate(raw.get("partners") or []):
        a, b = key2id.get(str(r.get("a"))), key2id.get(str(r.get("b")))
        if a and b and a != b:
            rid = f"m{i + 1}"
            partners.append({"id": rid, "a": a, "b": b, "type": r.get("type") if r.get("type") in PARTNER else "marriage"})
            pair2id[frozenset((a, b))] = rid

    children = []
    for i, r in enumerate(raw.get("children") or []):
        child = key2id.get(str(r.get("child")))
        f, m = key2id.get(str(r.get("father"))), key2id.get(str(r.get("mother")))
        parent = pair2id.get(frozenset((f, m))) if f and m else (f or m)
        if child and parent and parent != child:
            children.append({"id": f"k{i + 1}", "parent": parent, "child": child,
                             "type": r.get("type") if r.get("type") in CHILD else "birth"})

    emotions = []
    for i, r in enumerate(raw.get("emotions") or []):
        a, b = key2id.get(str(r.get("a"))), key2id.get(str(r.get("b")))
        if a and b and a != b and r.get("type") in EMOTION:
            emotions.append({"id": f"e{i + 1}", "a": a, "b": b, "type": r["type"]})

    systems = []
    for i, s in enumerate(raw.get("systems") or []):
        if isinstance(s, dict) and str(s.get("name") or "").strip():
            systems.append({"id": f"s{i + 1}", "name": str(s["name"])[:40],
                            "cat": s.get("cat") if s.get("cat") in SYSTEM_CAT else "formal",
                            "link": s.get("link") if s.get("link") in SYSTEM_LINK else "normal",
                            "flow": s.get("flow") if s.get("flow") in FLOW else "none", "note": str(s.get("note") or "")[:40]})
    _layout_systems(systems)

    data, _ = clean({"people": people, "partners": partners, "children": children, "emotions": emotions,
                     "systems": systems, "informant": str(raw.get("informant") or "")})
    return data


def _ask_ollama(image, mime):
    body = json.dumps({
        "model": VISION_MODEL, "stream": False, "format": "json", "options": {"temperature": 0.1},
        "messages": [{"role": "user", "content": PROMPT, "images": [base64.b64encode(image).decode()]}],
    }).encode()
    req = urllib.request.Request(OLLAMA_URL.rstrip("/") + "/api/chat", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        content = json.loads(resp.read())["message"]["content"]
    return json.loads(content)


def recognize(image, mime):
    """回傳 (家系圖資料, 使用的方式)。"""
    if os.getenv("AI_MODE", "auto") != "rule":
        try:
            data = normalize(_ask_ollama(image, mime))
            if data and data["people"]:
                return data, f"本機 Ollama（{VISION_MODEL}）"
        except Exception as exc:  # Ollama 沒開、模型沒下載、回傳格式不對
            print(f"[family_vision] 改用示範結果：{exc.__class__.__name__} {exc}")
    return normalize(DEMO), "示範結果（沒有連上本機 Ollama）"
