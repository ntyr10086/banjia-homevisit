"""語音轉文字（本機執行，錄音不離開這台電腦）。

引擎：faster-whisper（OpenAI Whisper 的 CTranslate2 版本，MIT 授權）。
- 在一般筆電 CPU 上用 int8 就能跑，不需要 GPU、PyTorch 或另外安裝 ffmpeg（內建 PyAV 解碼 webm／mp4）。
- 預設模型 small（約 460 MB，第一次使用時自動下載到本機快取）。
- 臺灣華語、中英夾雜較多時，可把 STT_MODEL 換成聯發科 Breeze-ASR-25 的 CTranslate2 版本；
  案家常講臺語時，可換 Breeze-ASR-26（支援臺語）。這兩個模型較大，建議有 GPU 再用。

為什麼不用 Ollama：Ollama 目前只跑文字與影像模型，不能直接轉錄音檔；
為什麼不用雲端語音 API：家訪錄音含案家與兒少的個資，不應上傳到第三方。

STT_MODE（.env）：
  auto    有安裝 faster-whisper 就轉錄，沒有就標示「無法自動轉錄」，關訪員可手動輸入
  whisper 一定用 faster-whisper（沒安裝就報錯）
  demo    不接語音模型，回傳一段固定的示範逐字稿，畫面上會標示「示範」（展示與測試用）
  off     關閉自動轉錄
"""
import os

from dotenv import load_dotenv

load_dotenv()

STT_MODEL = os.getenv("STT_MODEL", "small")
STT_DEVICE = os.getenv("STT_DEVICE", "cpu")
STT_COMPUTE = os.getenv("STT_COMPUTE", "int8")
# 提示詞用繁體中文與家訪常見詞，讓模型傾向輸出繁體並認得專有名詞
INITIAL_PROMPT = "以下是臺灣兒少家庭關懷訪視的對話，使用繁體中文。關訪員、照顧者、孩子、幼兒園、社福中心、家防中心。"

_model = None

DEMO_SEGMENTS = [
    (0, "關訪員：媽媽您好，今天想跟您聊聊最近孩子的狀況，這段對話會錄音，只用來整理訪視紀錄。"),
    (9, "照顧者：好，沒問題。最近晚上比較好睡了，大概十點就睡著。"),
    (17, "關訪員：上次提到樓梯口的安全門，後來有裝嗎？"),
    (22, "照顧者：有，上週末先生裝好了，現在孩子不會自己爬上去。"),
    (30, "關訪員：太好了。那您自己最近身體和心情還好嗎？"),
    (35, "照顧者：有時候還是會累，白天一個人帶比較辛苦，想問有沒有托育的資源。"),
    (44, "關訪員：我這邊有社區公共托育家園的資料，等一下給您，也可以幫您問看看臨托。"),
]


def engine_name():
    mode = os.getenv("STT_MODE", "auto")
    if mode == "demo":
        return "示範模式（未接語音模型）"
    if mode == "off":
        return "已關閉"
    return f"faster-whisper（{STT_MODEL}，本機 {STT_DEVICE}）"


def _load():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel  # 選用套件：pip install faster-whisper
        _model = WhisperModel(STT_MODEL, device=STT_DEVICE, compute_type=STT_COMPUTE)
    return _model


def _to_traditional(text):
    """有安裝 OpenCC 就把簡體轉成臺灣正體（Whisper 小模型偶爾會輸出簡體字）。"""
    try:
        import opencc
        return opencc.OpenCC("s2twp").convert(text)
    except Exception:
        return text


def transcribe(path):
    """回傳 {"segments": [(秒, 文字), ...], "engine": 引擎名稱}；失敗時丟出例外，由呼叫端記錄。"""
    mode = os.getenv("STT_MODE", "auto")
    if mode == "off":
        raise RuntimeError("自動轉錄已關閉")
    if mode == "demo":
        return {"segments": list(DEMO_SEGMENTS), "engine": engine_name()}
    try:
        model = _load()
    except ImportError as exc:
        raise RuntimeError("這台電腦還沒安裝語音辨識套件，無法自動轉成逐字稿。可以先手動輸入，或請系統管理者安裝後按「重新轉錄」。") from exc
    segments, _info = model.transcribe(path, language="zh", initial_prompt=INITIAL_PROMPT,
                                       vad_filter=True, beam_size=5)
    out = [(int(s.start), _to_traditional(s.text.strip())) for s in segments if s.text.strip()]
    return {"segments": out, "engine": engine_name()}


def format_transcript(segments):
    return "\n".join(f"[{sec // 60:02d}:{sec % 60:02d}] {text}" for sec, text in segments)
