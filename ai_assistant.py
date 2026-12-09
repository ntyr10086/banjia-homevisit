"""AI 督導小幫手：LangChain Agent + Ollama 本地 LLM（課程 ch7、ch8）。

設計重點
- 個案資料屬敏感個資，所以使用「本地」LLM（Ollama），資料不送到雲端。
- 以 @tool 包裝三個資料庫查詢工具，Agent 只能查到「目前登入者有權限看的案件」。
- Ollama 沒有啟動或沒有安裝 langchain 時，自動改用規則式回覆，Demo 不會中斷。
- System Prompt 明定：AI 只做整理與提醒，不做風險判定，不取代法定通報。
"""
import os
import re

from dotenv import load_dotenv

import codes
from db import db

load_dotenv()
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")

SYSTEM_PROMPT = """你是「伴家同行」系統裡的 AI 督導小幫手，協助兒少家庭追蹤訪視的關訪員、受案單位窗口、集中篩派案窗口與督導、主管。
規則：
1. 一律使用繁體中文，口吻溫和、精簡、條列重點。
2. 需要案件資料時，必須呼叫工具查詢，不可自行編造案號、日期或內容；查不到就說查不到。
3. 你只做「整理紀錄、提醒時限、建議下次訪視可關注的面向」，不做風險等級判定，也不能取代督導的專業判斷。
4. 涉及兒少保護情事時，提醒使用者：系統回報不等於法定通報，有立即危險請撥打 113 或 110。
"""


def _visible(user):
    from logic import visible_cases
    return visible_cases(user)


def _find_case(user, case_no):
    case_no = case_no.strip().upper()
    for c in _visible(user):
        if c["case_no"].upper() == case_no:
            return c
    return None


def case_overview_text(user, case_no):
    case = _find_case(user, case_no)
    if not case:
        return f"查無案號 {case_no}，或你沒有這個案件的權限。"
    visits = db.visits.find({"case_id": case["_id"]}, sort=("seq", 1))
    lines = [f"案號 {case['case_no']}｜{case['case_type']}｜狀態：{case['status']}",
             f"案情概況：{case['summary']}",
             "派案協助事項：" + "、".join(i["item"] for i in case["dispatch_items"]),
             f"已訪視 {len(visits)} 次（目標 {codes.DEADLINES['target_visits']} 次）"]
    if visits:
        last = visits[-1]
        weak = [f"{a['dim']}-{a['item']}（{codes.GRADES.get(a['grade'], '-')}）"
                for a in last["assessments"] if a["grade"] >= 3]
        lines.append(f"最近一次：第 {last['seq']} 次，{last['visit_date']}，紀錄狀態 {last['status']}")
        lines.append("最近一次評為不佳以下：" + ("、".join(weak) if weak else "無"))
        if last.get("vulnerable") or last.get("protection"):
            lines.append("曾勾選：" + "、".join(last["vulnerable"] + last["protection"]))
        lines.append(f"摘要：{last['summary']}")
    return "\n".join(lines)


def trend_text(user, case_no):
    case = _find_case(user, case_no)
    if not case:
        return f"查無案號 {case_no}，或你沒有這個案件的權限。"
    visits = db.visits.find({"case_id": case["_id"]}, sort=("seq", 1))
    if not visits:
        return "這個案件還沒有訪視紀錄。"
    out = ["面向/子項：" + " → ".join(f"第{v['seq']}次" for v in visits)]
    for i, (dim, item) in enumerate(codes.ASSESSMENT_ITEMS):
        row = []
        for v in visits:
            g = v["assessments"][i]["grade"] if len(v["assessments"]) > i else 0
            row.append(codes.GRADES.get(g, "-"))
        out.append(f"{dim}-{item}：" + " → ".join(row))
    return "\n".join(out)


def todo_text(user):
    from logic import case_progress

    lines = []
    for c in _visible(user):
        for t in case_progress(c)["tasks"]:
            if t["state"] in ("warn", "overdue"):
                tag = "已逾期" if t["state"] == "overdue" else f"剩 {t['left']} 天"
                lines.append(f"{c['case_no']}：{t['label']}（期限 {t['due']}，{tag}）")
    if user["role"] in ("window", "supervisor"):
        for a in db.alerts.find({"status": "待簽收"}):
            lines.append(f"{a['case_no']}：{a['type']}待簽收（{a['message']}）")
    return "\n".join(lines) if lines else "目前沒有即將到期或逾期的事項。"


# ---------------------------------------------------------------- LangChain Agent
def _llm_answer(question, user):
    from langchain.agents import create_agent
    from langchain.tools import tool
    from langchain_ollama import ChatOllama

    @tool
    def get_case_overview(case_no: str) -> str:
        """依案號（例如 C115-0072）查詢案件概況與最近一次訪視重點。"""
        return case_overview_text(user, case_no)

    @tool
    def get_assessment_trend(case_no: str) -> str:
        """依案號查詢五面向十子項在歷次訪視的等第變化。"""
        return trend_text(user, case_no)

    @tool
    def list_due_tasks() -> str:
        """列出目前登入者即將到期或已逾期的約訪、首訪、紀錄與待簽收警示。"""
        return todo_text(user)

    llm = ChatOllama(model=OLLAMA_MODEL, base_url=OLLAMA_URL, temperature=0.2)
    agent = create_agent(llm, tools=[get_case_overview, get_assessment_trend, list_due_tasks],
                         system_prompt=SYSTEM_PROMPT + f"\n目前使用者：{user['name']}（{codes.ROLES[user['role']]}）")
    result = agent.invoke({"messages": [{"role": "user", "content": question}]})
    return result["messages"][-1].content


# ---------------------------------------------------------------- 規則式備援
def _rule_answer(question, user):
    m = re.search(r"C\d{3}-\d{4}", question.upper())
    if m and any(k in question for k in ("趨勢", "變化", "歷次")):
        return trend_text(user, m.group())
    if m:
        text = case_overview_text(user, m.group())
        if "不佳以下：無" not in text or "曾勾選" in text:
            text += "\n\n建議：下次訪視可優先關心上述評為不佳的面向，並與照顧者討論可連結的資源。"
        return text
    if any(k in question for k in ("待辦", "逾期", "到期", "期限", "提醒")):
        return todo_text(user)
    if any(k in question for k in ("保護", "通報", "113")):
        return ("發現疑似兒少保護情事時：\n1. 在關懷訪視紀錄表第十四項勾選，系統會即時通知集中篩派案窗口與主管；\n"
                "2. 系統回報不等於法定通報，有立即危險請撥打 113 或 110；\n3. 集中篩派案窗口須在 24 小時內簽收處理。")
    return ("我可以幫你：\n・輸入案號（例如 C115-0072）查看案件概況\n・輸入「C115-0072 評估趨勢」看歷次等第變化\n"
            "・輸入「我的待辦」列出即將到期的事項\n・詢問「保護情事怎麼回報」")


def ask_assistant(question, user):
    if os.getenv("AI_MODE", "auto") != "rule":
        try:
            return {"answer": _llm_answer(question, user), "mode": f"LLM（Ollama {OLLAMA_MODEL}）"}
        except Exception as exc:  # Ollama 未啟動、模型未下載或套件未安裝
            print(f"[ai] LLM 無法使用（{exc.__class__.__name__}），改用規則式回覆")
    return {"answer": _rule_answer(question, user), "mode": "規則式（Ollama 未啟動）"}
