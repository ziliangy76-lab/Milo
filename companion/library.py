"""桌宠个人空间的记忆管理。所有写操作在同一事务中校验目标和当前版本。"""
from contextlib import closing

from memory import (CATEGORIES, category_for, clean, connect, initialize, normalized,
                    read_items, save, settings)

SPACE = "personal"
STALE = "这条记忆已变化，请刷新记忆库再试。"


def _version(row):
    return dict(id=row["id"], name=row["label"], body=row["body"], when=row["created"],
                type=row["category"] or category_for(row["label"]),
                source=row["source"] or "早期版本")


def catalog(db):
    result = []
    for item in read_items(db, SPACE):
        if item["kind"] != "memory":
            continue
        versions = [_version(item), *map(_version, item["history"])]
        current, first = versions[0], versions[-1]
        result.append(dict(id=item["uid"], name=current["name"], type=current["type"],
                           locked=bool(item["locked"]), used=item["status"] == "active",
                           created=first["when"], source=first["source"], last=item["last_used"],
                           versions=versions))
    return result


def _fields(data):
    category = data.get("type")
    if category not in CATEGORIES:
        raise ValueError("请选择有效的记忆分类。")
    return clean(data.get("name"), 42), clean(data.get("body")), category


def _toggle(data):
    if type(data.get("value")) is not bool:
        raise ValueError("无效的开关状态。")
    return data["value"]


def _update(db, action, data):
    if action in ("private", "suggestions"):
        value = _toggle(data)
        prefs = settings(db, SPACE)
        prefs[action] = value
        db.execute("INSERT OR REPLACE INTO memory_settings(space,private,suggestions) VALUES(?,?,?)",
                   (SPACE, prefs["private"], prefs["suggestions"]))
        return dict(notice="记忆设置已更新")
    if action == "add":
        label, body, category = _fields(data)
        save(db, SPACE, "memory", label, body, expected=0, category=category)
        uid = db.execute("SELECT uid FROM memory_meta WHERE space=? AND key=?",
                         (SPACE, normalized(label))).fetchone()[0]
        return dict(selected=uid, notice="已添加记忆", changed="手动添加")

    uid, expected = data.get("id"), data.get("version")
    if not isinstance(uid, str) or type(expected) is not int:
        raise ValueError(STALE)
    row = db.execute("""SELECT e.* FROM entries e JOIN memory_meta m ON m.key=e.key AND m.space=e.space
                        WHERE e.space=? AND e.kind='memory' AND m.uid=? ORDER BY e.id DESC LIMIT 1""",
                     (SPACE, uid)).fetchone()
    if not row or row["id"] != expected:
        raise ValueError(STALE)
    key = row["key"]
    if action == "lock":
        locked = _toggle(data)
        db.execute("UPDATE memory_meta SET locked=? WHERE space=? AND uid=?", (locked, SPACE, uid))
        return dict(notice="已锁定 · 仅可手动修改" if locked else "已解除锁定")
    if action == "use":
        enabled = _toggle(data)
        db.execute("UPDATE entries SET status=? WHERE id=?", ("active" if enabled else "archived", expected))
        msg = "退出无痕后恢复使用" if settings(db, SPACE)["private"] else "已恢复使用"
        return dict(notice=msg if enabled else "已休眠 · 保留内容")
    if action == "forget":
        if data.get("confirmed") is not True:
            raise ValueError("请先确认彻底遗忘。")
        db.execute("DELETE FROM entries WHERE space=? AND kind='memory' AND key=?", (SPACE, key))
        db.execute("DELETE FROM memory_meta WHERE space=? AND uid=?", (SPACE, uid))
        return dict(forgot=uid, notice="已遗忘全部版本")

    if action == "restore":
        target = data.get("target")
        if type(target) is not int or target == expected:
            raise ValueError("请选择一个历史版本。")
        prior = db.execute("SELECT * FROM entries WHERE space=? AND kind='memory' AND key=? AND id=?",
                           (SPACE, key, target)).fetchone()
        if not prior:
            raise ValueError(STALE)
        label, body = prior["label"], prior["body"]
        category = prior["category"] or category_for(label)
    elif action == "edit":
        label, body, category = _fields(data)
    else:
        raise ValueError("未知记忆操作。")

    new_key = normalized(label)
    if not new_key:
        raise ValueError("名称要包含文字或数字。")
    if new_key != key:
        if db.execute("SELECT 1 FROM memory_meta WHERE space=? AND key=?", (SPACE, new_key)).fetchone():
            raise ValueError("已有同名记忆，请先选择其他名称。")
        # 同一组版本用新键检索。保留历史标题，禁止与另一条记忆合并。
        db.execute("UPDATE entries SET key=? WHERE space=? AND kind='memory' AND key=?", (new_key, SPACE, key))
        db.execute("UPDATE memory_meta SET key=? WHERE space=? AND uid=?", (new_key, SPACE, uid))
    new_id = save(db, SPACE, "memory", label, body, expected=expected, category=category,
                  source="版本恢复" if action == "restore" else "手动编辑", manual=True)
    notice = "已恢复历史版本" if action == "restore" else "已保存 · 旧版可恢复"
    if new_id == expected:
        return dict(selected=uid, notice="内容未变化")
    return dict(selected=uid, notice=notice, changed="恢复历史版本" if action == "restore" else "手动编辑")


def manage(directory, action="load", data=None):
    """工作线程独占连接。只查看空库时不创建数据库，不播种演示数据。"""
    path = directory / "personal.sqlite3"
    if action == "load" and not path.exists():
        return dict(memories=[], prefs=dict(private=False, suggestions=True))
    initialize(path, seed_demo=False)
    with closing(connect(path)) as db, db:
        if action == "forget":
            db.execute("PRAGMA secure_delete=ON")
        db.execute("BEGIN" if action == "load" else "BEGIN IMMEDIATE")
        result = {} if action == "load" else _update(db, action, data or {})
        return dict(**result, memories=catalog(db), prefs=settings(db, SPACE))
