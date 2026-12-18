"""資料存取層：優先連線 MongoDB，連不到時自動改用 JSON 檔案（課程 ch6 兩種做法）。

- MongoDB：使用 pymongo，連線字串讀自 .env 的 MONGO_URI（本地或 Atlas 皆可）
- JSON：資料存放在 data/*.json，每個集合一個檔案，方便沒有安裝 MongoDB 時展示

兩種後端都提供同一組簡化介面：find / find_one / insert_one / update_one / count / delete_many
"""
import json
import os
import threading
import uuid

from dotenv import load_dotenv

load_dotenv()

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
DB_NAME = os.getenv("MONGO_DB", "banjia")
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

COLLECTIONS = ["users", "cases", "safety_checks", "visits", "alerts", "closures", "ai_logs", "audit_logs", "recordings", "custody_reports", "family_maps", "family_photos"]


def new_id(prefix=""):
    """產生字串型主鍵，讓 MongoDB 與 JSON 兩種後端的 _id 格式一致。"""
    return prefix + uuid.uuid4().hex[:8]


# ---------------------------------------------------------------- JSON 後端
def _match(doc, flt):
    """支援等值比對與 $in / $ne，足夠本系統使用。"""
    for key, cond in (flt or {}).items():
        val = doc.get(key)
        if isinstance(cond, dict):
            if "$in" in cond and val not in cond["$in"]:
                return False
            if "$ne" in cond and val == cond["$ne"]:
                return False
        elif val != cond:
            return False
    return True


class JsonCollection:
    _lock = threading.Lock()

    def __init__(self, name):
        self.path = os.path.join(DATA_DIR, f"{name}.json")

    def _load(self):
        if not os.path.exists(self.path):
            return []
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)

    def _save(self, docs):
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(docs, f, ensure_ascii=False, indent=2)

    def find(self, flt=None, sort=None):
        docs = [d for d in self._load() if _match(d, flt)]
        if sort:
            key, direction = sort
            docs.sort(key=lambda d: d.get(key) or "", reverse=direction < 0)
        return docs

    def find_one(self, flt):
        for d in self._load():
            if _match(d, flt):
                return d
        return None

    def count(self, flt=None):
        return len(self.find(flt))

    def insert_one(self, doc):
        with self._lock:
            docs = self._load()
            doc.setdefault("_id", new_id())
            docs.append(doc)
            self._save(docs)
        return doc["_id"]

    def update_one(self, flt, update):
        with self._lock:
            docs = self._load()
            for d in docs:
                if _match(d, flt):
                    d.update(update.get("$set", {}))
                    for k, v in update.get("$push", {}).items():
                        d.setdefault(k, []).append(v)
                    break
            self._save(docs)

    def delete_many(self, flt=None):
        with self._lock:
            self._save([d for d in self._load() if not _match(d, flt)])


# ---------------------------------------------------------------- MongoDB 後端
class MongoCollection:
    def __init__(self, col):
        self.col = col

    def find(self, flt=None, sort=None):
        cur = self.col.find(flt or {})
        if sort:
            cur = cur.sort(*sort)
        return list(cur)

    def find_one(self, flt):
        return self.col.find_one(flt)

    def count(self, flt=None):
        return self.col.count_documents(flt or {})

    def insert_one(self, doc):
        doc.setdefault("_id", new_id())
        self.col.insert_one(doc)
        return doc["_id"]

    def update_one(self, flt, update):
        self.col.update_one(flt, update)

    def delete_many(self, flt=None):
        self.col.delete_many(flt or {})


# ---------------------------------------------------------------- 初始化
class Database:
    def __init__(self):
        self.backend = "json"
        force_json = os.getenv("USE_JSON_DB", "").lower() in ("1", "true", "yes")
        if not force_json:
            try:
                from pymongo import MongoClient

                client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=1500)
                client.admin.command("ping")
                mdb = client[DB_NAME]
                for name in COLLECTIONS:
                    setattr(self, name, MongoCollection(mdb[name]))
                mdb.cases.create_index("worker_id")
                mdb.visits.create_index("case_id")
                mdb.alerts.create_index("status")
                self.backend = "mongodb"
                return
            except Exception as exc:  # 連不到 MongoDB 就改用 JSON
                print(f"[db] MongoDB 無法連線（{exc.__class__.__name__}），改用 JSON 檔案模式")
        for name in COLLECTIONS:
            setattr(self, name, JsonCollection(name))


db = Database()
