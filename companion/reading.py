"""桌面阅读清单和专注倒计时。界面关掉时仍由桌宠主进程计时。"""
import json
import math
import re
from contextlib import closing
from datetime import datetime
from pathlib import Path
from time import monotonic

from agent import ask
from memory import connect, initialize, normalized, save, settings

PAPERS = ("Generative Agents", "MemGPT", "MemoryBank")
NOTES = (
    "先看小镇里的对话场景。读到记忆检索时，找找最近发生的事、重要的事和相关的事是怎么一起被选出来的。",
    "试着画出两层记忆。对话太长时，哪些内容留在上下文里，哪些可以等到需要时再取回？",
    "如果你已经换了研究方向，助手要怎么更新旧记忆，又能记住重要的偏好？",
)


def _suggestion(db, message, prefs):
    """仅为明确的自我介绍或偏好提供一次确认，不覆盖已有或休眠的记忆。"""
    if prefs["private"] or not prefs["suggestions"]:
        return None
    match = re.fullmatch(r"(我叫|我喜欢|我更喜欢)\s*([^？?。！!\n]{1,100})[。！!]?", message)
    if not match or not match[2].strip():
        return None
    label = "称呼" if match[1] == "我叫" else "个人偏好"
    if db.execute("SELECT 1 FROM memory_meta WHERE space='personal' AND key=?",
                  (normalized(label),)).fetchone():
        return None
    return dict(label=label, body=match[2].strip())


def chat_request(directory, message, *, confirm=None):
    """在工作线程里新建连接。事务提交之后，才把写入结果交给气泡。"""
    path = directory / "personal.sqlite3"
    initialize(path, seed_demo=False)
    if message == "查看任务" or re.match(r"^任务(?![\s:：])", message):
        message = "我的待办"
    with closing(connect(path)) as db, db:
        prefs = settings(db, "personal")
        if confirm:
            db.execute("BEGIN IMMEDIATE")
            prefs = settings(db, "personal")
            if prefs["private"] or not prefs["suggestions"]:
                return dict(text="记忆设置已变更，这次没有保存。", trace=[], prefs=prefs)
            save(db, "personal", "memory", confirm["label"], confirm["body"],
                 expected=0, source="聊天中确认")
            uid = db.execute("SELECT uid FROM memory_meta WHERE space='personal' AND key=?",
                             (normalized(confirm["label"]),)).fetchone()[0]
            result = dict(text="记住了。你可以在记忆库里编辑或遗忘它。",
                          trace=["保存长期记忆 · 已确认"], saved_uid=uid)
        elif proposal := _suggestion(db, message, prefs):
            result = dict(text=f"想让我记住这条「{proposal['label']}」吗？\n{proposal['body']}",
                          proposal=proposal, trace=[])
        else:
            result = ask(db, "personal", message)
        result["prefs"] = prefs
    if result.get("note"):
        result["text"] = result["note"]
    return result


def local_intent(message):
    """只截获明确的界面命令，带时长的记忆或待办仍然交给 Agent。"""
    text = message.strip().rstrip("。！？!?").strip()
    if text.startswith(("记住", "请记住", "添加任务", "新增任务", "新建任务")):
        return None
    if text in ("控制台", "任务控制台", "打开任务控制台", "打开控制台", "阅读清单", "阅读计划", "打开阅读清单", "读论文"):
        return "console", ""
    if text in ("执行记录", "查看执行记录"):
        return "log", ""
    if text in ("记忆库", "打开记忆库", "查看记忆库", "管理记忆", "管理长期记忆"):
        return "memory", ""
    if text in ("你好", "嗨", "在吗", "哈喽", "早上好", "晚上好", "Milo", "milo", "hi", "hello"):
        return "reply", "我在呀。想看看待办，还是一起读一篇论文？"
    if text in ("好累", "累了", "想休息", "休息一下", "随便聊聊"):
        return "reply", "好呀，先放下手上的事，喝口水，放松一下眼睛吧。"
    if text in ("晚安", "睡觉了", "我去睡了"):
        return "reply", "晚安。下次打开清单，还能接着上次的进度读。"
    if text in ("帮助", "使用帮助", "怎么用", "你能做什么"):
        return "reply", ("试试这些说法。\n\n只有 20 分钟\n打开第二篇\n开始专注\n记住 学习时间 = 每周 12 小时"
                         "\n我的学习时间是多少？\n记忆库\n执行记录\n添加任务 读论文 = 先看摘要\n我的待办\n生成便签"
                         "\n\n在「模型中心」选择聊天模型。本地聊天记录只保留到退出。")
    if text in ("开始专注", "继续专注", "暂停专注", "结束专注"):
        return "timer", text
    papers = re.fullmatch(r"(?:打开|展开|想看|看看|读)?\s*(?:第([一二三123])篇(?:论文)?|"
                          r"(Generative Agents|MemGPT|MemoryBank|AI 小镇))", text, re.I)
    if papers:
        if papers[1]:
            return "detail", "一二三123".index(papers[1]) % 3
        name = papers[2].lower()
        return "detail", next((i for i,p in enumerate(PAPERS) if p.lower() == name), 0)
    duration = re.fullmatch(
        r"(?:我|今天|今晚|现在|我今天|我今晚|我现在)?\s*(?:只有|还有|有|就|只剩|改成|改为|调整到|换成|帮我安排|帮我排|读|把阅读时间改成)?\s*"
        r"(?:(\d{1,4}|二十|三十|四十|六十)\s*(?:分钟|min|分)|([一两12半])\s*小时)"
        r"(?:读书|读论文|，帮我安排一下|，怎么读)?", text, re.I)
    if duration:
        if duration[2]:
            return "duration", {"半": 30, "一": 60, "1": 60, "两": 120, "2": 120}[duration[2]]
        number = duration[1]
        return "duration", int(number) if number.isdecimal() else {"二十": 20, "三十": 30, "四十": 40, "六十": 60}[number]
    return None


class Reading:
    def __init__(self, directory: Path, clock=monotonic):
        self.path = directory / "reading.json"
        self.clock = clock
        self.minutes = 40
        self.read = set()
        self.saved = False
        self.phase = "off"
        self.deadline = 0
        self.left = 0
        self.events = []
        self._event_id = 0
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if isinstance(data, dict):
            value = data.get("minutes")
            if type(value) is int and 5 <= value <= 120:
                self.minutes = value
            if isinstance(data.get("read"), list):
                self.read = {n for n in data["read"] if type(n) is int and 0 <= n < len(PAPERS)}
            self.saved = data.get("saved") is True
        self.record("载入内置阅读清单", "3 篇论文")
        self.record("分配阅读时间", self.schedule())

    def allocation(self):
        first = (self.minutes + 2) // 4
        second = (self.minutes - first) // 2
        return [first, second, self.minutes - first - second]

    def schedule(self):
        return "、".join(map(str, self.allocation())) + " 分钟"

    def record(self, title, detail="", refs=(), *, used_at=None, saved_uid=None):
        self._event_id += 1
        self.events.insert(0, dict(id=self._event_id, name=title, sub=detail,
                                   time=datetime.now().strftime("%H:%M"),
                                   refs=[saved_uid] if saved_uid else list(refs),
                                   written=bool(saved_uid), usedAt=used_at if refs else None))
        del self.events[24:]

    def remove_events(self, ids):
        # 只删确认框中见过的记录。计时结束或工具返回时可能正好出现新记录。
        if (not isinstance(ids, list) or not ids or not all(type(i) is int for i in ids)
                or not set(ids).issubset({item["id"] for item in self.events})):
            raise ValueError("执行记录已变化，请重新选择。")
        self.events[:] = [event for event in self.events if event["id"] not in ids]

    def unlink(self, uid):
        for event in self.events:
            if uid in event["refs"]:
                event["refs"].remove(uid)
                if not event["refs"]:
                    event["usedAt"] = None
                event["redacted"] = True
                event["sub"] = "相关详情已移除"

    def persist(self):
        self.path.parent.mkdir(exist_ok=True, parents=True)
        tmp = self.path.with_suffix(".tmp")
        data = dict(minutes=self.minutes, read=sorted(self.read), saved=self.saved)
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(self.path)

    def change(self, action, value=None):
        if action == "duration":
            if self.phase != "off":
                return "先结束这一轮专注，再调整清单时长吧。"
            if type(value) is not int or not 5 <= value <= 120:
                return "这份清单可以排 5 到 120 分钟。想读多久？"
            self.minutes = value
            self.record("调整阅读时间", self.schedule())
            reply = (f"那就用 {value} 分钟看重点。先看小镇里的例子，公式留到下次再读。"
                     if value <= 20 else f"排好啦，合计 {value} 分钟。先读例子，再比较两种记忆方案。")
        elif action == "read" and type(value) is int and value in range(len(PAPERS)):
            self.read.symmetric_difference_update({value})
            self.record("标记已读" if value in self.read else "标回未读", PAPERS[value])
            reply = "三篇都读完啦！哪种记忆机制最适合我呢？" if len(self.read) == 3 else f"进度已更新，读完了 {len(self.read)} 篇。"
        elif action == "save":
            self.saved = not self.saved
            self.record("收藏清单" if self.saved else "取消收藏", "Agent 记忆阅读计划")
            reply = "收藏好啦。下次输入「阅读清单」就能继续。" if self.saved else "已经取消收藏，阅读进度仍然保留。"
        else:
            raise ValueError("未识别的清单操作。")
        try:
            self.persist()
        except OSError:
            return "这次的调整仅在本次运行中生效。请检查 .milo 目录的写入权限。"
        return reply

    def remaining(self):
        if self.phase == "go":
            return max(0, math.ceil(self.deadline - self.clock()))
        return self.left

    def timer(self, command):
        if command == "结束专注":
            if self.phase == "off":
                return "当前没有在计时。"
            self.phase, self.left = "off", 0
            reply = "这一轮结束了。有什么想让我记住的吗？"
        elif command == "暂停专注":
            if self.phase != "go":
                return "当前没有正在运行的计时。"
            self.left = self.remaining()
            self.phase = "pause"
            reply = "暂停了，去喝口水吧。回来再继续。"
        elif command in ("开始专注", "继续专注"):
            if self.phase == "go":
                return "正在计时，不会重新开始。"
            if self.phase == "off":
                self.left = self.minutes * 60
            self.deadline = self.clock() + self.left
            self.phase = "go"
            reply = "我来计时。收起控制台也没关系，时间到了我会提醒你。"
        else:
            raise ValueError("未知的计时指令。")
        self.record(command, f"本轮计划 {self.minutes} 分钟")
        return reply

    def finish_if_due(self):
        if self.phase == "go" and self.remaining() == 0:
            self.phase, self.left = "off", 0
            self.record("完成专注", f"{self.minutes} 分钟")
            return True
        return False
