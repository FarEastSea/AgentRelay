from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow,
    QPushButton, QScrollArea, QSizePolicy, QSplitter, QVBoxLayout, QWidget,
)
from review_search import matches

STATUS = {
    "review": ("待审核", "#0F766E", "#CCFBF1"), "accepted": ("已通过", "#047857", "#D1FAE5"),
    "pending": ("等待中", "#475569", "#E2E8F0"), "uncertain": ("待确认", "#B45309", "#FEF3C7"),
    "retired": ("已关闭", "#57534E", "#E7E5E4"),
}
FILTERS = [("all", "全部任务")] + [(key, meta[0]) for key, meta in STATUS.items()]
QSS = """
QMainWindow, #Main { background: #FAF9F6; color: #0F172A; font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif; font-size: 13px; }
#Sidebar { background: #0F172A; } #Brand { color: #FFF; font-size: 20px; font-weight: 700; } #Sub { color: #94A3B8; font-size: 12px; }
#Nav { text-align: left; padding: 9px 12px; border: none; border-radius: 8px; color: #CBD5E1; background: transparent; }
#Nav:hover { background: #1E293B; color: #FFF; } #Nav:checked { background: #0D9488; color: #FFF; font-weight: 600; }
#StatusBox { background: #1E293B; border: 1px solid #334155; border-radius: 10px; }
#StatusTitle { color: #94A3B8; font-size: 11px; font-weight: 600; } #StatusBody { color: #5EEAD4; font-size: 12px; }
#Refresh { background: #14B8A6; color: #0F172A; border: none; border-radius: 8px; padding: 8px; font-weight: 600; } #Refresh:hover { background: #2DD4BF; }
#Title { font-size: 17px; font-weight: 700; color: #0F172A; } #Muted { color: #64748B; font-size: 12px; background: transparent; }
#TaskSearch { background: #FFF; border: 1px solid #E7E5E4; border-radius: 8px; padding: 6px 10px; color: #0F172A; font-size: 13px; }
#TaskSearch:hover { border-color: #CBD5E1; } #TaskSearch:focus { border-color: #0D9488; }
#TaskList { background: #FFF; border: 1px solid #E7E5E4; border-radius: 10px; padding: 4px; outline: 0; }
#TaskList::item { border-radius: 8px; margin: 2px 0; border: 1px solid transparent; }
#TaskList::item:selected { background: #F0FDFA; border: 1px solid #99F6E4; } #TaskList::item:hover:!selected { background: #F5F5F4; }
#Card, #Round { background: #FFF; border: 1px solid #E7E5E4; border-radius: 10px; }
#Audit { background: #F5F5F4; border: 1px solid #D6D3D1; border-left: 4px solid #0D9488; border-radius: 8px; }
#ReqTag { color: #0F766E; font-size: 11px; font-weight: 700; } #RepTag { color: #334155; font-size: 11px; font-weight: 700; }
#Body { color: #1E293B; font-size: 13px; } #Row, #RowTitle, #Host { background: transparent; }
#RowTitle { color: #0F172A; font-weight: 700; font-size: 13px; } #DetailTitle { color: #0F172A; font-weight: 700; font-size: 16px; }
#Div { background: #E7E5E4; border: none; max-height: 1px; } #Scroll { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 8px; } QScrollBar::handle:vertical { background: #CBD5E1; border-radius: 4px; min-height: 28px; }
"""
def _lbl(text="", name="", wrap=False, sel=False):
    w = QLabel(objectName=name)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setText("" if text is None else str(text))
    w.setWordWrap(wrap)
    if sel: w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return w
def _chip(status):
    text, fg, bg = STATUS.get(status, (str(status or "未知"), "#475569", "#E2E8F0"))
    w = _lbl(text); w.setAlignment(Qt.AlignmentFlag.AlignCenter)
    w.setStyleSheet(f"background:{bg};color:{fg};border-radius:10px;padding:2px 9px;font-size:11px;font-weight:600;")
    return w
def _box(cls, parent=None, margins=(0, 0, 0, 0), spacing=8):
    lay = cls(parent) if parent is not None else cls()
    lay.setContentsMargins(*margins); lay.setSpacing(spacing)
    return lay
def _card(name, margins, spacing):
    w = QFrame(objectName=name); return w, _box(QVBoxLayout, w, margins, spacing)
def first_line(t):
    cands = [t.get("request")] + [h.get("request") for h in (t.get("history") or []) if isinstance(h, dict)]
    for raw in cands:
        if raw is None: continue
        for line in str(raw).splitlines():
            s = line.strip()
            if s: return s
    return str(t.get("task_id") or "(无任务ID)")


class Dashboard(QMainWindow):
    def __init__(self, load_tasks, integration_status):
        super().__init__()
        self._load_tasks, self._integration_status = load_tasks, integration_status
        self._tasks, self._filter, self._selected_id = [], "all", None
        self.setWindowTitle("AgentRelay 协作审核台"); self.resize(1160, 740); self.setStyleSheet(QSS)
        root = QWidget(); rlay = _box(QHBoxLayout, root, spacing=0)
        rlay.addWidget(self._build_sidebar()); rlay.addWidget(self._build_main(), 1)
        self.setCentralWidget(root)
        self._timer = QTimer(self); self._timer.setInterval(5000)
        self._timer.timeout.connect(self.refresh); self._timer.start()
        self.refresh()
    def closeEvent(self, event):
        self._timer.stop(); super().closeEvent(event)
    def _build_sidebar(self):
        bar, lay = _card("Sidebar", (18, 22, 18, 18), 8); bar.setFixedWidth(236)
        lay.addWidget(_lbl("AgentRelay", "Brand")); lay.addWidget(_lbl("桌面协作审核看板", "Sub")); lay.addSpacing(14)
        self._nav = {}
        for key, title in FILTERS:
            btn = QPushButton(title, objectName="Nav", checkable=True, checked=(key == self._filter))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key: self._set_filter(k))
            self._nav[key] = btn; lay.addWidget(btn)
        lay.addStretch(1)
        sbox, slay = _card("StatusBox", (12, 10, 12, 10), 4)
        slay.addWidget(_lbl("集成状态", "StatusTitle"))
        self._status = _lbl("检测中...", "StatusBody", True, True)
        slay.addWidget(self._status); lay.addWidget(sbox)
        btn = QPushButton("立即刷新", objectName="Refresh")
        btn.setCursor(Qt.CursorShape.PointingHandCursor); btn.clicked.connect(self.refresh)
        lay.addWidget(btn); self._hint = _lbl("每 5 秒自动刷新", "Sub"); lay.addWidget(self._hint)
        return bar
    def _build_main(self):
        main, lay = _card("Main", (24, 20, 24, 20), 14)
        head = _box(QHBoxLayout, spacing=12); head.addWidget(_lbl("任务审核记录", "Title")); head.addStretch(1)
        self._search = QLineEdit(objectName="TaskSearch")
        self._search.setPlaceholderText("搜索项目、会话、ID、请求或文件")
        self._search.setClearButtonEnabled(True)
        self._search.setFixedWidth(260)
        self._search.textChanged.connect(lambda _text: self._render_list())
        head.addWidget(self._search)
        self._count = _lbl("0 项任务", "Muted"); head.addWidget(self._count); lay.addLayout(head)
        split = QSplitter(Qt.Orientation.Horizontal, handleWidth=14)
        self._list = QListWidget(objectName="TaskList", minimumWidth=310)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.currentItemChanged.connect(lambda c, _p: self._render_detail(c.data(Qt.ItemDataRole.UserRole) if c else None))
        split.addWidget(self._list)
        scroll = QScrollArea(objectName="Scroll", widgetResizable=True)
        host = QWidget(objectName="Host")
        self._detail = _box(QVBoxLayout, host, (4, 0, 6, 0), 12)
        scroll.setWidget(host); split.addWidget(scroll); split.setSizes([350, 540]); lay.addWidget(split, 1)
        return main
    def _set_filter(self, key):
        self._filter = key
        for k, btn in self._nav.items(): btn.setChecked(k == key)
        self._render_list()
    def refresh(self):
        try: status = str(self._integration_status() or "未连接")
        except Exception as exc: status = f"状态读取失败: {exc}"
        if self._status.text() != status: self._status.setText(status)
        initialized = getattr(self, "_initialized", False)
        try:
            tasks = [t for t in (self._load_tasks() or []) if isinstance(t, dict)]
            hint = "每 5 秒自动刷新"
            loaded = True
        except Exception as exc:
            hint = f"任务读取失败: {exc}"
            tasks, loaded = self._tasks, False
        if self._hint.text() != hint: self._hint.setText(hint)
        if loaded:
            sig = tasks
            if initialized and sig == getattr(self, "_tasks_sig", ("__init__",)):
                return
            self._tasks, self._tasks_sig = tasks, sig
        elif initialized:
            return
        self._initialized = True
        counts = {"all": len(self._tasks)}
        for t in self._tasks:
            st = t.get("status")
            counts[st] = counts.get(st, 0) + 1
        for key, title in FILTERS:
            text = f"{title}  ({counts.get(key, 0)})"
            if self._nav[key].text() != text: self._nav[key].setText(text)
        self._render_list()

    def _render_list(self):
        query = self._search.text()
        query_key = query.strip().casefold().replace("\\", "/")
        items = [
            t for t in self._tasks
            if (self._filter == "all" or t.get("status") == self._filter) and matches(t, query)
        ]
        list_sig = (self._filter, query_key, items)
        count_text = f"显示 {len(items)} / {len(self._tasks)} 项"
        if self._count.text() != count_text: self._count.setText(count_text)
        if list_sig == getattr(self, "_list_sig", ("__init__",)):
            return
        self._list_sig = list_sig
        vbar = self._list.verticalScrollBar()
        scroll_pos = vbar.value()
        prev_id = self._selected_id
        self._list.blockSignals(True)
        self._list.clear()
        target = 0 if items else -1
        for i, task in enumerate(items):
            tid = str(task.get("task_id", ""))
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, task)
            row = QWidget(objectName="Row")
            row.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            rlay = _box(QVBoxLayout, row, (10, 8, 10, 8), 4)
            top = _box(QHBoxLayout, spacing=6)
            title = _lbl(first_line(task), "RowTitle")
            title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            top.addWidget(title, 1)
            top.addWidget(_chip(task.get("status")))
            meta = _lbl(f"{task.get('project', '-')}  ·  {task.get('session', '-')}", "Muted")
            meta.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            rlay.addLayout(top)
            rlay.addWidget(meta)
            item.setSizeHint(row.sizeHint())
            self._list.addItem(item)
            self._list.setItemWidget(item, row)
            if prev_id is not None and tid == prev_id: target = i
        self._list.setCurrentRow(target)
        vbar.setValue(scroll_pos)
        self._list.blockSignals(False)
        cur = self._list.currentItem()
        self._render_detail(cur.data(Qt.ItemDataRole.UserRole) if cur else None)

    def _render_detail(self, task):
        empty_msg = (
            "未找到匹配的任务，请调整或清空搜索词"
            if not task and self._list.count() == 0 and self._search.text().strip()
            else "请选择左侧任务查看详情"
        )
        sig = ("__empty__", empty_msg) if not task else task
        if sig == getattr(self, "_detail_sig", ("__init__",)) and self._detail.count() > 0:
            return
        self._detail_sig = sig
        while self._detail.count():
            w = self._detail.takeAt(0).widget()
            if w: w.deleteLater()
        if not task:
            self._selected_id = None
            self._detail.addWidget(_lbl(empty_msg, "Muted", True))
            self._detail.addStretch(1)
            return
        self._selected_id = str(task.get("task_id", ""))
        card, clay = _card("Card", (18, 16, 18, 16), 8)
        top = _box(QHBoxLayout, spacing=8)
        top.addWidget(_lbl(first_line(task), "DetailTitle", True, True), 1)
        top.addWidget(_chip(task.get("status")))
        clay.addLayout(top)
        clay.addWidget(_lbl(f"ID: {self._selected_id or '-'}    ·    项目: {task.get('project', '-')}    ·    会话: {task.get('session', '-')}", "Muted", True, True))
        if task.get("audit"):
            audit, alay = _card("Audit", (12, 10, 12, 10), 4)
            alay.addWidget(_lbl("审计记录", "ReqTag"))
            alay.addWidget(_lbl(task["audit"], "Body", True, True))
            clay.addWidget(audit)
        self._detail.addWidget(card)
        history = [h for h in (task.get("history") or []) if isinstance(h, dict)]
        req = task.get("request")
        req_str = "" if req is None else str(req).strip()
        show_req = bool(req_str) and (
            task.get("status") == "pending"
            or not history
            or all(str(h.get("request") or "").strip() != req_str for h in history)
        )
        if show_req:
            rc, rl = _card("Round", (16, 12, 16, 12), 6)
            rl.addWidget(_lbl("待处理请求" if task.get("status") == "pending" else "请求内容", "ReqTag"))
            rl.addWidget(_lbl(req, "Body", True, True))
            self._detail.addWidget(rc)
        self._detail.addWidget(_lbl(f"交互记录 ({len(history)} 条)", "Muted"))
        if not history:
            self._detail.addWidget(_lbl("暂无回复记录" if show_req else "暂无审核记录", "Muted"))
        for idx, entry in enumerate(history, 1):
            rc, rl = _card("Round", (16, 12, 16, 12), 6)
            rl.addWidget(_lbl(f"第 {idx} 轮 · 请求", "ReqTag"))
            raw_changes = entry.get("changes")
            change_rows = []
            for group in (raw_changes if isinstance(raw_changes, list) else [], [entry.get("change")]):
                for change in group:
                    if not isinstance(change, dict):
                        continue
                    fname, edits = change.get("file"), change.get("edits")
                    if not (isinstance(fname, str) and fname.strip() and isinstance(edits, int) and not isinstance(edits, bool) and edits >= 0):
                        continue
                    status = "新建" if change.get("created") is True else ("无修改" if edits == 0 else "已修改")
                    change_rows.append((edits, f"直接编辑 · {fname} · {status} ({edits} 次编辑)"))
                if change_rows:
                    break
            if len(change_rows) > 1:
                touched = sum(1 for edits, _ in change_rows if edits > 0)
                rl.addWidget(_lbl(f"共变更 {touched} 个文件", "Muted", True, True))
            for _edits, change_text in change_rows:
                rl.addWidget(_lbl(change_text, "Muted", True, True))
            rl.addWidget(_lbl(entry.get("request"), "Body", True, True))
            div = QFrame(objectName="Div")
            div.setFrameShape(QFrame.Shape.HLine)
            rl.addWidget(div)
            rl.addWidget(_lbl("回复", "RepTag"))
            rl.addWidget(_lbl(entry.get("reply"), "Body", True, True))
            self._detail.addWidget(rc)
        self._detail.addStretch(1)
