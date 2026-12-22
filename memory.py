"""Milo 的长期记忆。每次更正都新增版本，只检索当前有效的内容。"""
import re
import sqlite3
import unicodedata
from datetime import datetime

SPACES = ("demo", "personal")
STATES = {"memory": ("active", "archived"), "task": ("open", "done")}
CATEGORIES = ("学习习惯", "长期目标", "个人偏好", "技术背景", "其他")


def category_for(label):
    return {"学习时间": "学习习惯", "学习习惯": "学习习惯", "学习目标": "长期目标",
            "项目方向": "长期目标", "求职方向": "长期目标", "个人偏好": "个人偏好",
            "桌宠穿搭": "个人偏好", "称呼": "个人偏好", "开发经验": "技术背景",
            "技术背景": "技术背景"}.get(label, "其他")


def clean(value, limit=500):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise ValueError(f"请填写 1～{limit} 个字符。")
    return value.strip()


def normalized(text):
    return re.sub(r"\W+", "", unicodedata.normalize("NFKC", text).casefold())


def connect(path):
    db = sqlite3.connect(path, timeout=4)
    db.row_factory = sqlite3.Row
    return db


def initialize(path, *, seed_demo=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = connect(path)
    try:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS entries (
            id INTEGER PRIMARY KEY,
            space TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL,
            label TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL, created TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS lookup ON entries(space,kind,key,id);
        CREATE TABLE IF NOT EXISTS focus (space TEXT PRIMARY KEY, key TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS memory_meta (
            space TEXT NOT NULL, key TEXT NOT NULL, uid TEXT UNIQUE NOT NULL,
            locked INTEGER NOT NULL DEFAULT 0, last_used TEXT,
            PRIMARY KEY(space, key)
        );
        CREATE TABLE IF NOT EXISTS memory_settings (
            space TEXT PRIMARY KEY, private INTEGER NOT NULL DEFAULT 0,
            suggestions INTEGER NOT NULL DEFAULT 1
        );
        """)
        with db:
            db.execute("BEGIN IMMEDIATE")
            # 旧库的主键是版本号。为每组版本分配不随改名变化、删除后不复用的标识。
            columns = {row["name"] for row in db.execute("PRAGMA table_info(entries)")}
            if "category" not in columns:
                db.execute("ALTER TABLE entries ADD COLUMN category TEXT")
            if "source" not in columns:
                db.execute("ALTER TABLE entries ADD COLUMN source TEXT")
            db.execute("""INSERT INTO memory_meta(space,key,uid)
                          SELECT space,key,lower(hex(randomblob(16))) FROM entries AS e
                          WHERE kind='memory' AND NOT EXISTS (
                              SELECT 1 FROM memory_meta m WHERE m.space=e.space AND m.key=e.key)
                          GROUP BY space,key""")
            if seed_demo and not db.execute("SELECT 1 FROM entries WHERE space='demo'").fetchone():
                for kind, label, body in [
                    ("memory", "项目方向", "论文实验结果核查助手"),
                    ("memory", "学习时间", "每周 12～15 小时，持续两个月。"),
                    ("memory", "技术背景", "有 Python、NLP 或大模型微调经验。"),
                    ("memory", "学习目标", "以 Agent 算法为主，兼顾工程开发，完成一个能写进简历的作品。"),
                    ("memory", "项目方向", "个人智能体 Milo。把长期记忆、主动协助和工具执行结合起来。"),
                    ("task", "准备项目演示", "录制一次任务中断、记忆更正和跨天恢复的完整过程。"),
                    ("task", "验证长期记忆", "先把「项目方向」更正一次，再问我「我的项目方向是什么」。检查回答有没有混入旧版本。"),
                ]:
                    save(db, "demo", kind, label, body)
    finally:
        db.close()


def settings(db, space):
    row = db.execute("SELECT private,suggestions FROM memory_settings WHERE space=?", (space,)).fetchone()
    return dict(private=bool(row and row["private"]), suggestions=not row or bool(row["suggestions"]))


def save(db, space, kind, label, body, status=None, expected=None, *,
         category=None, source="手动添加", manual=False):
    if space not in SPACES or kind not in STATES or (status and status not in STATES[kind]):
        raise ValueError("不支持的记录类型或状态。")
    label, body = clean(label, 42), clean(body)
    key = normalized(label)
    if not key:
        raise ValueError("标题要包含文字或数字。")
    last = db.execute("SELECT * FROM entries WHERE space=? AND kind=? AND key=? ORDER BY id DESC LIMIT 1",
                      (space, kind, key)).fetchone()
    if expected is not None and (last["id"] if last else 0) != expected:
        raise ValueError("已有同名记录或记录已更新，请刷新后在原记录中更正。")
    if kind == "memory":
        meta = db.execute("SELECT locked FROM memory_meta WHERE space=? AND key=?", (space, key)).fetchone()
        if meta and meta["locked"] and not manual:
            raise ValueError("这条记忆已锁定。请在记忆库中手动编辑。")
        if not meta:
            db.execute("INSERT INTO memory_meta(space,key,uid) VALUES(?,?,lower(hex(randomblob(16))))",
                       (space, key))
        if category is None:
            category = (last and last["category"]) or category_for(label)
        if category not in CATEGORIES:
            raise ValueError("请选择有效的记忆分类。")
        if last and status is None:
            status = last["status"]
    status = status or STATES[kind][0]
    if (last and last["body"] == body and last["status"] == status
            and (kind == "task" or (last["label"] == label and
                 (last["category"] or category_for(last["label"])) == category))):
        return last["id"]
    cursor = db.execute("""INSERT INTO entries(space,kind,key,label,body,status,created,category,source)
                         VALUES(?,?,?,?,?,?,?,?,?)""",
                        (space, kind, key, label, body, status, datetime.now().isoformat(timespec="seconds"),
                         category, source))
    if kind == "task" and status == "open":
        db.execute("INSERT OR REPLACE INTO focus VALUES(?,?)", (space, key))
    return cursor.lastrowid


def read_items(db, space, *, tasks_only=False, current_only=False):
    if space not in SPACES:
        raise ValueError("未知空间。")
    sql = """SELECT e.*,m.uid,m.locked,m.last_used FROM entries e
             LEFT JOIN memory_meta m ON e.kind='memory' AND e.space=m.space AND e.key=m.key
             WHERE e.space=?"""
    if tasks_only:
        sql += " AND e.kind='task'"
    if current_only:
        sql += """ AND e.id=(SELECT MAX(v.id) FROM entries v
                              WHERE v.space=e.space AND v.kind=e.kind AND v.key=e.key)"""
    rows = db.execute(sql + " ORDER BY e.id DESC", (space,))
    focus = db.execute("SELECT key FROM focus WHERE space=?", (space,)).fetchone()
    current = {}
    for row in rows:
        item = dict(row)
        k = (row["kind"], row["key"])
        if k in current:
            current[k]["history"].append(item)
        else:
            current[k] = dict(item, history=[])
    items = list(current.values())
    todo = [i for i in items if i["status"] == "open"]
    if todo:
        selected = next((i for i in todo if focus and i["key"] == focus[0]), todo[0])
        selected["focused"] = True
    return items


def select_task(db, space, item_id):
    row = next((i for i in read_items(db, space) if i["id"] == item_id and i["status"] == "open"), None)
    if not row:
        raise ValueError("任务已更新或已完成，请刷新。")
    db.execute("INSERT OR REPLACE INTO focus VALUES(?,?)", (space, row["key"]))


def search(items, query, k=3):
    """保守的词面匹配基线。后续可以直接替换为向量检索或学习排序。"""
    q = normalized(query)
    for alias, word in (("偏好", "偏好"), ("选题", "项目方向"), ("做什么项目", "项目方向"),
                        ("投入", "学习时间"), ("多久", "时间"), ("每周", "学习时间"),
                        ("擅长", "技术背景"), ("想学什么", "学习目标")):
        if alias in q:
            q += word
    def grams(s):
        return {s[i:i+2] for i in range(len(s)-1)}
    tokens = grams(q)
    matches = []
    for item in items:
        if item["status"] != "active":
            continue
        key, value = item["key"], normalized(item["body"])
        score = (30 if key in q else 0) + 4 * len(tokens & grams(key)) + len(tokens & grams(value))
        if score or not q:
            matches.append((score, item["id"], item))
    return [i for _, _, i in sorted(matches, reverse=True)[:k]]
