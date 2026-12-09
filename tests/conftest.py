"""測試設定：一律使用 JSON 資料庫，資料放在暫存資料夾，不影響展示資料。"""
import os
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["USE_JSON_DB"] = "1"
os.environ["AI_MODE"] = "rule"
os.environ["STT_MODE"] = "demo"  # 不下載語音模型，回傳示範逐字稿
os.environ.setdefault("RECORDING_KEY", "Bf4mJ8i2B0xW8tq6E9Uo1g5l3cG2vX0zQyH7kRrN1sA=")

import db as dbmod  # noqa: E402

_tmp = tempfile.mkdtemp(prefix="banjia-test-")
dbmod.DATA_DIR = _tmp
for _name in dbmod.COLLECTIONS:
    getattr(dbmod.db, _name).path = os.path.join(_tmp, f"{_name}.json")

import app as appmod  # noqa: E402
from seed import seed  # noqa: E402

appmod.app.config["CSRF_ENABLED"] = False  # 流程測試不帶 token；CSRF 另有專門測試
appmod.app.config["SIGNATURE_REQUIRED"] = False  # 流程測試不附手寫簽名；簽名另有專門測試
appmod.app.config["STT_SYNC"] = True       # 轉錄在請求裡做完，測試不用等背景工作


@pytest.fixture
def db():
    seed(force=True)
    return dbmod.db


@pytest.fixture
def login(db):
    """回傳一個函式：以指定帳號登入，取得獨立的 test client。"""
    def _login(username):
        c = appmod.app.test_client()
        r = c.post("/login", data={"username": username, "password": "demo1234"})
        assert r.status_code == 302, f"{username} 登入失敗"
        return c
    return _login


def make_signature():
    """測試用的手寫簽名：產生一張真的 PNG（隨機雜點，避免壓得太小）。"""
    import base64
    import struct
    import zlib
    w, h = 60, 30
    raw = b"".join(b"\x00" + os.urandom(w * 3) for _ in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) \
        + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    return "data:image/png;base64," + base64.b64encode(png).decode()


@pytest.fixture
def signing(monkeypatch):
    """打開「必須手寫簽名」，回傳一個產生簽名的函式。"""
    monkeypatch.setitem(appmod.app.config, "SIGNATURE_REQUIRED", True)
    return make_signature
