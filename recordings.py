"""家訪錄音：加密保存、保存期限、逐字稿整理成訪視摘要。

個資保護的做法
- 錄音前必須記錄案家同意（誰同意、口頭或書面），沒有同意不能上傳。
- 音檔用 Fernet（AES-128-CBC＋HMAC）加密後才寫入硬碟，金鑰放在 .env 的 RECORDING_KEY，不跟資料放一起。
- 音檔保存 RECORDING_DAYS 天（預設 30 天）後自動刪除，只留逐字稿；關訪員確認逐字稿後也可以提早刪除。
- 每次播放、下載、刪除都寫入 audit_logs。
"""
import os
import re
from datetime import timedelta

from cryptography.fernet import Fernet
from dotenv import load_dotenv

import db as dbmod
from logic import FMT, now

load_dotenv()

MAX_BYTES = 50 * 1024 * 1024        # 單檔 50 MB（約 1 小時的 opus 錄音）
RETENTION_DAYS = int(os.getenv("RECORDING_DAYS", "30"))
ALLOWED_TYPES = ("audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav", "audio/x-wav", "audio/x-m4a",
                 "audio/aac", "video/webm")  # 部分瀏覽器把只有聲音的 webm 標成 video/webm
EXT = {"audio/webm": "webm", "video/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/x-m4a": "m4a",
       "audio/aac": "aac", "audio/mpeg": "mp3", "audio/wav": "wav", "audio/x-wav": "wav"}

_fernet = None


def _key():
    key = os.getenv("RECORDING_KEY", "").strip()
    if key:
        return key.encode()
    # 沒設定時產生一把存在 data/ 外層，提醒正式環境一定要放進 .env 或金鑰管理服務
    path = os.path.join(os.path.dirname(dbmod.DATA_DIR.rstrip("/")) or ".", ".recording.key")
    if os.path.exists(path):
        return open(path, "rb").read().strip()
    key = Fernet.generate_key()
    with open(path, "wb") as f:
        f.write(key)
    print(f"[recordings] 未設定 RECORDING_KEY，已產生金鑰檔 {path}。正式環境請改放 .env")
    return key


def fernet():
    global _fernet
    if _fernet is None:
        _fernet = Fernet(_key())
    return _fernet


def storage_dir():
    path = os.path.join(dbmod.DATA_DIR, "recordings")
    os.makedirs(path, exist_ok=True)
    return path


def base_mime(mime):
    return (mime or "").split(";")[0].strip().lower()


def save_encrypted(rid, raw):
    path = os.path.join(storage_dir(), f"{rid}.bin")
    with open(path, "wb") as f:
        f.write(fernet().encrypt(raw))
    return path


def load_decrypted(path):
    with open(path, "rb") as f:
        return fernet().decrypt(f.read())


def delete_file(path):
    if path and os.path.exists(path):
        os.remove(path)


def delete_after():
    return (now() + timedelta(days=RETENTION_DAYS)).strftime(FMT)


# ---------------------------------------------------------------- 逐字稿 → 訪視摘要
SUMMARY_PROMPT = """你是協助兒少家庭關訪員整理紀錄的助手。以下是一次家訪的逐字稿。
請用繁體中文、客觀陳述，整理成 3 到 5 句的「訪視摘要」，只寫逐字稿裡出現的事實，
不要推測、不要做風險判定、不要寫出案家全名、電話或地址。
如果逐字稿提到可能的兒少保護情事，最後另起一行寫「請關訪員確認是否需勾選保護情事」。

逐字稿：
{transcript}"""

_PII = [
    (re.compile(r"09\d{2}[-\s]?\d{3}[-\s]?\d{3}"), "（電話已遮蔽）"),
    (re.compile(r"\S{1,6}[路街]\S{0,6}\d+號"), "（地址已遮蔽）"),
]
_PROTECTION_WORDS = ("打", "揍", "體罰", "不給吃", "獨自在家", "關在", "摸", "自殺", "一起死")


def strip_pii(text):
    for pat, rep in _PII:
        text = pat.sub(rep, text)
    return text


def _rule_summary(transcript):
    """沒有 Ollama 時：取照顧者說的話當重點，最多 4 句。"""
    lines = [re.sub(r"^\[\d\d:\d\d\]\s*", "", ln).strip() for ln in transcript.splitlines() if ln.strip()]
    said = [ln.split("：", 1)[1] for ln in lines if ln.startswith(("照顧者", "母", "父", "媽媽", "爸爸")) and "：" in ln]
    picked = (said or lines)[:4]
    text = "照顧者表示：" + "；".join(s.rstrip("。") for s in picked) + "。" if said else "。".join(picked)
    if any(w in transcript for w in _PROTECTION_WORDS):
        text += "\n請關訪員確認是否需勾選保護情事。"
    return text


def summarize(transcript):
    """回傳 (摘要, 模式)。逐字稿先遮蔽電話與地址，再交給本機 Ollama；失敗就用規則式。"""
    clean = strip_pii(transcript)
    if os.getenv("AI_MODE", "auto") != "rule":
        try:
            from langchain_ollama import ChatOllama

            from ai_assistant import OLLAMA_MODEL, OLLAMA_URL
            llm = ChatOllama(model=OLLAMA_MODEL, base_url=OLLAMA_URL, temperature=0.1)
            return llm.invoke(SUMMARY_PROMPT.format(transcript=clean[:6000])).content.strip(), \
                f"LLM（Ollama {OLLAMA_MODEL}）"
        except Exception as exc:
            print(f"[recordings] 摘要改用規則式（{exc.__class__.__name__}）")
    return _rule_summary(clean), "規則式（Ollama 未啟動）"
