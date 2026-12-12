"""SQLite 记忆：对话目录和消息。图片存成文件，数据库里只记文件名。

删除对话是"软删除"（标记 已删除=1），数据还在，删错了可以找回。"""
import json
import sqlite3
import threading
import time

from .配置 import 数据目录, 图片目录


class 记忆库:
    def __init__(self):
        数据目录.mkdir(parents=True, exist_ok=True)
        图片目录.mkdir(parents=True, exist_ok=True)
        self._锁 = threading.Lock()
        self.db = sqlite3.connect(数据目录 / "记忆.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        新建用量表 = not self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='用量'").fetchone()
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS 对话 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                标题 TEXT DEFAULT '',
                创建时间 REAL
            );
            CREATE TABLE IF NOT EXISTS 消息 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                对话id INTEGER,
                角色 TEXT,
                内容 TEXT,
                图片 TEXT DEFAULT '[]',
                统计 TEXT DEFAULT '{}',
                时间 REAL
            );
            CREATE INDEX IF NOT EXISTS 消息_对话 ON 消息(对话id, id);
            CREATE TABLE IF NOT EXISTS 记事 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                内容 TEXT,
                标签 TEXT DEFAULT '',
                时间 REAL,
                已删除 INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS 人格 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                名字 TEXT,
                颜色 TEXT DEFAULT '#1D9E75',
                简介 TEXT DEFAULT '',
                人设 TEXT DEFAULT '',
                积木 TEXT DEFAULT '["*"]',
                深度思考 INTEGER DEFAULT 0,
                温度 REAL DEFAULT 0.7,
                内置 INTEGER DEFAULT 0,
                排序 INTEGER DEFAULT 100,
                已删除 INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS 规则 (
                键 TEXT PRIMARY KEY,
                名字 TEXT,
                内容 TEXT,
                改过 INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS 轨迹 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                人格id INTEGER,
                对话id INTEGER,
                时间 REAL,
                用时 REAL,
                问题 TEXT,
                步骤 TEXT,
                催促 INTEGER DEFAULT 0,
                上下文 INTEGER,
                成功 INTEGER DEFAULT 1
            );
            CREATE INDEX IF NOT EXISTS 轨迹_人格 ON 轨迹(人格id, id);
            CREATE TABLE IF NOT EXISTS 摘要 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                对话id INTEGER,
                截至消息id INTEGER,
                内容 TEXT,
                时间 REAL
            );
            CREATE TABLE IF NOT EXISTS 会议 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                议题 TEXT,
                参与 TEXT DEFAULT '[]',
                主持 INTEGER,
                总结 TEXT DEFAULT '',
                创建时间 REAL,
                已删除 INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS 会议发言 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                会议id INTEGER,
                人格id INTEGER,
                轮 INTEGER DEFAULT 0,
                内容 TEXT,
                时间 REAL
            );
            CREATE TABLE IF NOT EXISTS 任务 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                名字 TEXT,
                文件夹 TEXT,
                对话id INTEGER,
                创建时间 REAL
            );
            CREATE TABLE IF NOT EXISTS 用量 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                时间 REAL,
                来源 TEXT,
                人格id INTEGER,
                对话id INTEGER,
                模型 TEXT,
                输入 INTEGER DEFAULT 0,
                输出 INTEGER DEFAULT 0,
                用时 REAL DEFAULT 0   -- 生成用时（秒），输出 ÷ 用时 = 速度
            );
            CREATE INDEX IF NOT EXISTS 用量_时间 ON 用量(时间);
            CREATE TABLE IF NOT EXISTS 提醒 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                内容 TEXT,
                时间 REAL,
                重复 TEXT DEFAULT '',
                状态 TEXT DEFAULT '待提醒',
                创建时间 REAL,
                对话id INTEGER
            );
        """)
        # 升级旧数据库：补上新加的列
        for 表, 新列 in {
            "对话": [("置顶", "INTEGER DEFAULT 0"), ("已删除", "INTEGER DEFAULT 0"), ("更新时间", "REAL"),
                   ("人格id", "INTEGER")],
            "消息": [("工具", "TEXT DEFAULT '[]'"), ("思考", "TEXT DEFAULT ''"), ("人格id", "INTEGER"),
                   ("固定", "INTEGER DEFAULT 0"), ("排除", "INTEGER DEFAULT 0")],
            "记事": [("人格id", "INTEGER")],  # 空 = 所有人格共享
            "人格": [("结构", "TEXT DEFAULT '{}'")],  # 人格的结构（规则开关、记忆来源、步数……），见 管家/结构.py
        }.items():
            已有列 = {行["name"] for 行 in self.db.execute(f"PRAGMA table_info({表})")}
            for 列, 定义 in 新列:
                if 列 not in 已有列:
                    self.db.execute(f"ALTER TABLE {表} ADD COLUMN {列} {定义}")
        self.db.execute("UPDATE 对话 SET 更新时间 = 创建时间 WHERE 更新时间 IS NULL")
        if 新建用量表:
            self._补旧用量()
        self.db.commit()

    def _补旧用量(self):
        """用量表是后加的：第一次建表时，把以前每条回答统计里的 token 数搬进来（来源记作「对话·旧记录」）。
        旧记录的输入数只算了第一步，用过积木的回答会偏少。"""
        行们 = self.db.execute("SELECT 时间, 对话id, 人格id, 统计 FROM 消息 WHERE 角色='assistant'").fetchall()
        for 行 in 行们:
            统计 = json.loads(行["统计"] or "{}")
            if not 统计.get("token") and not 统计.get("输入token"):
                continue
            用时 = 统计["token"] / 统计["速度"] if 统计.get("速度") else 0
            self.db.execute("INSERT INTO 用量 (时间, 来源, 人格id, 对话id, 模型, 输入, 输出, 用时) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (行["时间"], "对话·旧记录", 行["人格id"], 行["对话id"], 统计.get("模型", ""),
                             统计.get("输入token") or 0, 统计.get("token") or 0, round(用时, 2)))

    def _执行(self, sql, 参数=()):
        with self._锁:
            游标 = self.db.execute(sql, 参数)
            self.db.commit()
            return 游标

    # ---------- 对话 ----------
    def 新对话(self) -> int:
        现在 = time.time()
        return self._执行("INSERT INTO 对话 (创建时间, 更新时间) VALUES (?, ?)", (现在, 现在)).lastrowid

    def 对话(self, 对话id: int) -> dict | None:
        行 = self._执行("SELECT * FROM 对话 WHERE id=? AND 已删除=0", (对话id,)).fetchone()
        return dict(行) if 行 else None

    def 按标题找对话(self, 标题: str) -> int | None:
        行 = self._执行("SELECT id FROM 对话 WHERE 标题=? AND 已删除=0 ORDER BY id DESC LIMIT 1", (标题,)).fetchone()
        return 行["id"] if 行 else None

    def _备用标题(self, 对话id: int) -> str:
        """没起过标题的老对话：用第一句话的开头当标题显示（不写回数据库）。"""
        行 = self._执行("SELECT 内容 FROM 消息 WHERE 对话id=? AND 角色='user' ORDER BY id LIMIT 1",
                       (对话id,)).fetchone()
        return (行["内容"].replace("\n", " ").strip()[:12] if 行 else "") or "新对话"

    def 最近对话(self) -> int | None:
        行 = self._执行(
            "SELECT id FROM 对话 WHERE 已删除=0 AND EXISTS (SELECT 1 FROM 消息 WHERE 消息.对话id = 对话.id)"
            " ORDER BY 更新时间 DESC LIMIT 1").fetchone()
        return 行["id"] if 行 else None

    def 对话列表(self, 搜索: str = "") -> list[dict]:
        """置顶的在前，其余按最后活跃时间倒序。搜索时同时匹配标题和聊天内容。"""
        sql = ("SELECT id, 标题, 置顶, 创建时间, 更新时间, 人格id FROM 对话 WHERE 已删除=0"
               " AND EXISTS (SELECT 1 FROM 消息 WHERE 消息.对话id = 对话.id)")
        参数: tuple = ()
        if 搜索:
            关键词 = f"%{搜索}%"
            sql += " AND (标题 LIKE ? OR id IN (SELECT 对话id FROM 消息 WHERE 内容 LIKE ?))"
            参数 = (关键词, 关键词)
        sql += " ORDER BY 置顶 DESC, 更新时间 DESC LIMIT 300"
        结果 = [dict(行) for 行 in self._执行(sql, 参数).fetchall()]
        for 项 in 结果:
            if not 项["标题"]:
                项["标题"] = self._备用标题(项["id"])
        if 搜索:
            for 项 in 结果:
                命中 = self._执行(
                    "SELECT 内容 FROM 消息 WHERE 对话id=? AND 内容 LIKE ? ORDER BY id DESC LIMIT 1",
                    (项["id"], f"%{搜索}%")).fetchone()
                项["片段"] = _片段(命中["内容"], 搜索) if 命中 else ""
        return 结果

    def 改对话(self, 对话id: int, 标题: str | None = None, 置顶: bool | None = None, 人格id: int | None = None):
        if 人格id is not None:
            self._执行("UPDATE 对话 SET 人格id=? WHERE id=?", (人格id, 对话id))
        if 标题 is not None:
            self._执行("UPDATE 对话 SET 标题=? WHERE id=?", (标题.strip()[:60], 对话id))
        if 置顶 is not None:
            self._执行("UPDATE 对话 SET 置顶=? WHERE id=?", (1 if 置顶 else 0, 对话id))

    def 删对话(self, 对话id: int):
        self._执行("UPDATE 对话 SET 已删除=1 WHERE id=?", (对话id,))

    # ---------- 消息 ----------
    def 加消息(self, 对话id, 角色, 内容, 图片=None, 统计=None, 工具=None, 思考="", 人格id=None) -> int:
        现在 = time.time()
        消息id = self._执行(
            "INSERT INTO 消息 (对话id, 角色, 内容, 图片, 统计, 工具, 思考, 人格id, 时间) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (对话id, 角色, 内容, json.dumps(图片 or [], ensure_ascii=False),
             json.dumps(统计 or {}, ensure_ascii=False), json.dumps(工具 or [], ensure_ascii=False),
             思考 or "", 人格id, 现在),
        ).lastrowid
        self._执行("UPDATE 对话 SET 更新时间=? WHERE id=?", (现在, 对话id))
        return 消息id

    def 消息列表(self, 对话id, 条数=None) -> list[dict]:
        if 条数:
            行们 = self._执行(
                "SELECT * FROM (SELECT * FROM 消息 WHERE 对话id=? ORDER BY id DESC LIMIT ?) ORDER BY id",
                (对话id, 条数)).fetchall()
        else:
            行们 = self._执行("SELECT * FROM 消息 WHERE 对话id=? ORDER BY id", (对话id,)).fetchall()
        return [
            {**dict(行), "图片": json.loads(行["图片"] or "[]"), "统计": json.loads(行["统计"] or "{}"),
             "工具": json.loads(行["工具"] or "[]")}
            for 行 in 行们
        ]

    def 消息(self, 消息id: int) -> dict | None:
        行 = self._执行("SELECT * FROM 消息 WHERE id=?", (消息id,)).fetchone()
        return dict(行) if 行 else None

    def 改消息(self, 消息id: int, 固定: bool | None = None, 排除: bool | None = None):
        """固定 = 永远留在上下文里；排除 = 从上下文里拿掉（聊天记录里还在）。"""
        if 固定 is not None:
            self._执行("UPDATE 消息 SET 固定=? WHERE id=?", (1 if 固定 else 0, 消息id))
        if 排除 is not None:
            self._执行("UPDATE 消息 SET 排除=? WHERE id=?", (1 if 排除 else 0, 消息id))

    # ---------- 规则库（所有人格共用的规则段落，可以在「大脑」里改） ----------
    def 规则(self, 键: str) -> dict | None:
        行 = self._执行("SELECT * FROM 规则 WHERE 键=?", (键,)).fetchone()
        return dict(行) if 行 else None

    def 设规则(self, 键: str, 名字: str, 内容: str, 改过: bool = True):
        self._执行("INSERT INTO 规则 (键, 名字, 内容, 改过) VALUES (?, ?, ?, ?) "
                  "ON CONFLICT(键) DO UPDATE SET 名字=excluded.名字, 内容=excluded.内容, 改过=excluded.改过",
                  (键, 名字, 内容, 1 if 改过 else 0))

    # ---------- 思考轨迹 ----------
    def 加轨迹(self, 人格id, 对话id, 用时, 问题, 步骤, 催促, 上下文, 成功) -> int:
        轨迹id = self._执行(
            "INSERT INTO 轨迹 (人格id, 对话id, 时间, 用时, 问题, 步骤, 催促, 上下文, 成功) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (人格id, 对话id, time.time(), 用时, 问题[:300], json.dumps(步骤, ensure_ascii=False), 催促, 上下文,
             1 if 成功 else 0)).lastrowid
        # 每个人格只留最近 300 条
        self._执行("DELETE FROM 轨迹 WHERE 人格id=? AND id NOT IN "
                  "(SELECT id FROM 轨迹 WHERE 人格id=? ORDER BY id DESC LIMIT 300)", (人格id, 人格id))
        return 轨迹id

    def 轨迹列表(self, 人格id: int, 条数: int = 50) -> list[dict]:
        return [{**dict(r), "步骤": json.loads(r["步骤"] or "[]")} for r in self._执行(
            "SELECT * FROM 轨迹 WHERE 人格id=? ORDER BY id DESC LIMIT ?", (人格id, 条数)).fetchall()]

    # ---------- 对话摘要（上下文压缩） ----------
    def 对话摘要(self, 对话id: int | None) -> dict | None:
        if not 对话id:
            return None
        行 = self._执行("SELECT * FROM 摘要 WHERE 对话id=? ORDER BY id DESC LIMIT 1", (对话id,)).fetchone()
        return dict(行) if 行 else None

    def 加摘要(self, 对话id: int, 截至消息id: int, 内容: str) -> int:
        return self._执行("INSERT INTO 摘要 (对话id, 截至消息id, 内容, 时间) VALUES (?, ?, ?, ?)",
                         (对话id, 截至消息id, 内容.strip(), time.time())).lastrowid

    def 删摘要(self, 对话id: int):
        """撤销压缩：删掉这个对话的所有摘要，原文重新进上下文。"""
        self._执行("DELETE FROM 摘要 WHERE 对话id=?", (对话id,))

    # ---------- 记事（全局共享，所有对话都能看到） ----------
    def 加记事(self, 内容: str, 标签: str = "", 人格id: int | None = None) -> int:
        return self._执行("INSERT INTO 记事 (内容, 标签, 时间, 人格id) VALUES (?, ?, ?, ?)",
                         (内容.strip(), 标签.strip(), time.time(), 人格id)).lastrowid

    def 改记事(self, 记事id: int, 内容: str | None = None, 标签: str | None = None, 人格id: int | None | str = "不改"):
        if 内容 is not None:
            self._执行("UPDATE 记事 SET 内容=? WHERE id=?", (内容.strip(), 记事id))
        if 标签 is not None:
            self._执行("UPDATE 记事 SET 标签=? WHERE id=?", (标签.strip(), 记事id))
        if 人格id != "不改":
            self._执行("UPDATE 记事 SET 人格id=? WHERE id=?", (人格id, 记事id))

    def 查记事(self, 关键词: str = "", 条数: int = 20, 人格id: int | None = None, 范围: str = "可见") -> list[dict]:
        """范围：可见 = 共享 + 这个人格自己的；共享 = 只看共享；自己 = 只看这个人格的；全部 = 所有。"""
        条件, 参数 = ["已删除=0"], []
        if 范围 == "可见" and 人格id is not None:
            条件.append("(人格id IS NULL OR 人格id=?)")
            参数.append(人格id)
        elif 范围 == "共享" or (范围 == "可见" and 人格id is None):
            条件.append("人格id IS NULL")
        elif 范围 == "自己":
            条件.append("人格id=?")
            参数.append(人格id)
        if 关键词:
            条件.append("(内容 LIKE ? OR 标签 LIKE ?)")
            参数 += [f"%{关键词}%"] * 2
        行们 = self._执行(f"SELECT * FROM 记事 WHERE {' AND '.join(条件)} ORDER BY id DESC LIMIT ?",
                        (*参数, 条数)).fetchall()
        return [dict(行) for 行 in 行们]

    def 记事(self, 记事id: int) -> dict | None:
        行 = self._执行("SELECT * FROM 记事 WHERE id=? AND 已删除=0", (记事id,)).fetchone()
        return dict(行) if 行 else None

    def 删记事(self, 记事id: int) -> bool:
        return self._执行("UPDATE 记事 SET 已删除=1 WHERE id=? AND 已删除=0", (记事id,)).rowcount > 0

    # ---------- 人格 ----------
    def _人格行(self, 行) -> dict:
        d = dict(行)
        d["积木"] = json.loads(d.get("积木") or '["*"]')
        d["结构"] = json.loads(d.get("结构") or "{}")
        d["深度思考"] = bool(d.get("深度思考"))
        d["内置"] = bool(d.get("内置"))
        return d

    def 人格列表(self) -> list[dict]:
        return [self._人格行(行) for 行 in self._执行(
            "SELECT * FROM 人格 WHERE 已删除=0 ORDER BY 排序, id").fetchall()]

    def 人格(self, 人格id: int | None) -> dict | None:
        if 人格id is None:
            return None
        行 = self._执行("SELECT * FROM 人格 WHERE id=? AND 已删除=0", (人格id,)).fetchone()
        return self._人格行(行) if 行 else None

    def 默认人格(self) -> dict:
        行 = self._执行("SELECT * FROM 人格 WHERE 已删除=0 ORDER BY 排序, id LIMIT 1").fetchone()
        return self._人格行(行)

    def 加人格(self, **字段) -> int:
        字段 = {k: v for k, v in 字段.items() if k in _人格可改}
        if "积木" in 字段:
            字段["积木"] = json.dumps(字段["积木"], ensure_ascii=False)
        列 = ", ".join(字段)
        return self._执行(f"INSERT INTO 人格 ({列}) VALUES ({', '.join('?' * len(字段))})",
                         tuple(字段.values())).lastrowid

    def 改人格(self, 人格id: int, **字段):
        字段 = {k: v for k, v in 字段.items() if k in _人格可改 and v is not None}
        for 键 in ("积木", "结构"):
            if 键 in 字段:
                字段[键] = json.dumps(字段[键], ensure_ascii=False)
        if 字段:
            设置 = ", ".join(f"{k}=?" for k in 字段)
            self._执行(f"UPDATE 人格 SET {设置} WHERE id=?", (*字段.values(), 人格id))

    def 删人格(self, 人格id: int):
        self._执行("UPDATE 人格 SET 已删除=1 WHERE id=? AND 内置=0", (人格id,))

    def 人格数(self) -> int:
        return self._执行("SELECT COUNT(*) FROM 人格").fetchone()[0]

    # ---------- 圆桌会议 ----------
    def 新会议(self, 议题: str, 参与: list[int], 主持: int) -> int:
        return self._执行("INSERT INTO 会议 (议题, 参与, 主持, 创建时间) VALUES (?, ?, ?, ?)",
                         (议题.strip(), json.dumps(参与), 主持, time.time())).lastrowid

    def 会议(self, 会议id: int) -> dict | None:
        行 = self._执行("SELECT * FROM 会议 WHERE id=? AND 已删除=0", (会议id,)).fetchone()
        if not 行:
            return None
        d = dict(行)
        d["参与"] = json.loads(d["参与"] or "[]")
        d["发言"] = [dict(r) for r in self._执行(
            "SELECT * FROM 会议发言 WHERE 会议id=? ORDER BY id", (会议id,)).fetchall()]
        return d

    def 会议列表(self) -> list[dict]:
        return [dict(r) for r in self._执行(
            "SELECT id, 议题, 创建时间, (SELECT COUNT(*) FROM 会议发言 WHERE 会议id=会议.id) AS 发言数 "
            "FROM 会议 WHERE 已删除=0 ORDER BY id DESC LIMIT 100").fetchall()]

    def 加发言(self, 会议id: int, 人格id: int | None, 内容: str, 轮: int) -> int:
        return self._执行("INSERT INTO 会议发言 (会议id, 人格id, 轮, 内容, 时间) VALUES (?, ?, ?, ?, ?)",
                         (会议id, 人格id, 轮, 内容, time.time())).lastrowid

    def 改会议总结(self, 会议id: int, 总结: str):
        self._执行("UPDATE 会议 SET 总结=? WHERE id=?", (总结, 会议id))

    def 删会议(self, 会议id: int):
        self._执行("UPDATE 会议 SET 已删除=1 WHERE id=?", (会议id,))

    # ---------- 工作区任务 ----------
    def 加任务(self, 名字: str, 文件夹: str, 对话id: int | None) -> int:
        return self._执行("INSERT INTO 任务 (名字, 文件夹, 对话id, 创建时间) VALUES (?, ?, ?, ?)",
                         (名字, 文件夹, 对话id, time.time())).lastrowid

    def 对话任务(self, 对话id: int | None) -> dict | None:
        """对话的当前任务；对话id 为空（外部 agent 直接调积木）时，用最近一个"外部任务"。"""
        if 对话id is None:
            行 = self._执行("SELECT * FROM 任务 WHERE 对话id IS NULL ORDER BY id DESC LIMIT 1").fetchone()
        else:
            行 = self._执行("SELECT * FROM 任务 WHERE 对话id=? ORDER BY id DESC LIMIT 1", (对话id,)).fetchone()
        return dict(行) if 行 else None

    def 任务(self, 任务id: int) -> dict | None:
        行 = self._执行("SELECT * FROM 任务 WHERE id=?", (任务id,)).fetchone()
        return dict(行) if 行 else None

    def 最近任务(self, 条数: int = 10) -> list[dict]:
        return [dict(行) for 行 in self._执行("SELECT * FROM 任务 ORDER BY id DESC LIMIT ?", (条数,)).fetchall()]

    # ---------- 提醒 ----------
    def 加提醒(self, 内容: str, 时间: float, 重复: str = "", 对话id: int | None = None) -> int:
        return self._执行("INSERT INTO 提醒 (内容, 时间, 重复, 创建时间, 对话id) VALUES (?, ?, ?, ?, ?)",
                         (内容.strip(), 时间, 重复, time.time(), 对话id)).lastrowid

    def 提醒(self, 提醒id: int) -> dict | None:
        行 = self._执行("SELECT * FROM 提醒 WHERE id=?", (提醒id,)).fetchone()
        return dict(行) if 行 else None

    def 待提醒列表(self) -> list[dict]:
        return [dict(行) for 行 in self._执行(
            "SELECT * FROM 提醒 WHERE 状态='待提醒' ORDER BY 时间").fetchall()]

    def 到期提醒(self, 现在: float) -> list[dict]:
        return [dict(行) for 行 in self._执行(
            "SELECT * FROM 提醒 WHERE 状态='待提醒' AND 时间<=? ORDER BY 时间", (现在,)).fetchall()]

    def 改提醒(self, 提醒id: int, 状态: str | None = None, 时间: float | None = None) -> bool:
        if 时间 is not None:
            self._执行("UPDATE 提醒 SET 时间=? WHERE id=?", (时间, 提醒id))
        if 状态 is not None:
            return self._执行("UPDATE 提醒 SET 状态=? WHERE id=?", (状态, 提醒id)).rowcount > 0
        return True


    # ---------- 用量 ----------
    def 记用量(self, 笔: dict):
        self._执行("INSERT INTO 用量 (时间, 来源, 人格id, 对话id, 模型, 输入, 输出, 用时) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   (time.time(), 笔.get("来源", "其他"), 笔.get("人格id"), 笔.get("对话id"), 笔.get("模型", ""),
                    int(笔.get("输入") or 0), int(笔.get("输出") or 0), float(笔.get("用时") or 0)))

    def 每天用量(self, 开始: float, 结束: float) -> dict[str, dict]:
        """[开始, 结束) 之间每天（本地时间）的合计：{"2026-12-01": {输入, 输出, 次数}}"""
        行们 = self._执行(
            "SELECT date(时间, 'unixepoch', 'localtime') 日, SUM(输入) 输入, SUM(输出) 输出, COUNT(*) 次数"
            " FROM 用量 WHERE 时间>=? AND 时间<? GROUP BY 日", (开始, 结束)).fetchall()
        return {行["日"]: {"输入": 行["输入"], "输出": 行["输出"], "次数": 行["次数"]} for 行 in 行们}

    def 用量合计(self, 开始: float, 结束: float) -> dict:
        行 = self._执行("SELECT COALESCE(SUM(输入),0) 输入, COALESCE(SUM(输出),0) 输出, COUNT(*) 次数"
                       " FROM 用量 WHERE 时间>=? AND 时间<?", (开始, 结束)).fetchone()
        return dict(行)

    def 用量年份(self) -> list[int]:
        行 = self._执行("SELECT MIN(时间) 最早 FROM 用量").fetchone()
        今年 = time.localtime().tm_year
        最早 = time.localtime(行["最早"]).tm_year if 行["最早"] else 今年
        return list(range(今年, 最早 - 1, -1))

    def 分段用量(self, 开始: float, 结束: float, 格式: str) -> dict[str, dict]:
        """按 strftime 格式分段合计（本地时间）：'%H' 按小时、'%Y-%m-%d' 按天、'%Y-%m' 按月、'%Y' 按年。"""
        行们 = self._执行(
            f"SELECT strftime('{格式}', 时间, 'unixepoch', 'localtime') 段, SUM(输入) 输入, SUM(输出) 输出, COUNT(*) 次数"
            " FROM 用量 WHERE 时间>=? AND 时间<? GROUP BY 段", (开始, 结束)).fetchall()
        return {行["段"]: {"输入": 行["输入"], "输出": 行["输出"], "次数": 行["次数"]} for 行 in 行们}

    def 区间用量(self, 开始: float, 结束: float, 格式: str = "%H", 要调用: bool = True) -> dict:
        """一段时间的明细：合计、分段（日看小时、月看天、年看月）、按来源、按人格、每次调用（只有看一天时才要）。"""
        条件 = ("FROM 用量 WHERE 时间>=? AND 时间<?", (开始, 结束))
        分组 = lambda 列: [dict(行) for 行 in self._执行(  # noqa: E731
            f"SELECT {列} 键, SUM(输入) 输入, SUM(输出) 输出, COUNT(*) 次数 " + 条件[0]
            + f" GROUP BY {列} ORDER BY SUM(输入)+SUM(输出) DESC", 条件[1]).fetchall()]
        调用 = [dict(行) for 行 in self._执行(
            "SELECT 用量.*, 对话.标题 对话标题 FROM 用量 LEFT JOIN 对话 ON 对话.id = 用量.对话id"
            " WHERE 用量.时间>=? AND 用量.时间<? ORDER BY 用量.时间 DESC LIMIT 500", (开始, 结束)).fetchall()] if 要调用 else []
        for 项 in 调用:
            if 项["对话id"] and not 项["对话标题"]:
                项["对话标题"] = self._备用标题(项["对话id"])
        合计 = self.用量合计(开始, 结束)
        生成 = self._执行("SELECT COALESCE(SUM(输出),0) 出, COALESCE(SUM(用时),0) 秒 " + 条件[0] + " AND 输出>0 AND 用时>0",
                         条件[1]).fetchone()
        合计["速度"] = round(生成["出"] / 生成["秒"], 1) if 生成["秒"] else None
        合计["天数"] = self._执行("SELECT COUNT(DISTINCT date(时间, 'unixepoch', 'localtime')) 天 " + 条件[0],
                                 条件[1]).fetchone()["天"]
        return {"合计": 合计, "分段": self.分段用量(开始, 结束, 格式), "按来源": 分组("来源"), "按人格": 分组("人格id"),
                "调用": 调用}


_人格可改 = {"名字", "颜色", "简介", "人设", "积木", "深度思考", "温度", "内置", "排序", "结构"}


def _片段(内容: str, 关键词: str, 半径: int = 18) -> str:
    位置 = 内容.lower().find(关键词.lower())
    if 位置 < 0:
        return 内容[:半径 * 2]
    开头, 结尾 = max(0, 位置 - 半径), 位置 + len(关键词) + 半径
    return ("…" if 开头 else "") + 内容[开头:结尾].replace("\n", " ") + ("…" if 结尾 < len(内容) else "")
