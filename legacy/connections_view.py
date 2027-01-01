from __future__ import annotations
from typing import Any, Callable
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget
CLIENTS = (("Codex", "Cx", "#0f766e", "终端编程代理"), ("Antigravity", "Ag", "#4f46e5", "多智能体 IDE"), ("WorkBuddy", "Wb", "#b45309", "协作工作台"))
STATUS = {
    "enabled": ("已启用", "已写入可撤销 MCP 配置，请重新加载客户端（如提示请接受 MCP）并在客户端内提问", "停用接入", False, ("#ccfbf1", "#115e59"), ("#064e3b", "#6ee7b7")),
    "disabled": ("未启用", "点击下方按钮写入可撤销 MCP 配置并按需启用", "启用接入", True, ("#e2e8f0", "#334155"), ("#334155", "#e2e8f0")),
    "conflict": ("配置冲突", "检测到冲突配置，请手动排查", "需手动处理", None, ("#fef3c7", "#92400e"), ("#451a03", "#fcd34d")),
    "unavailable": ("不可用", "当前环境未就绪或不支持", "暂不可用", None, ("#e4e4e7", "#52525b"), ("#27272a", "#a1a1aa")),
}
UNKNOWN = ("待检测", "后端未提供 MCP 接入状态", "暂不可用", None, ("#e2e8f0", "#475569"), ("#27272a", "#a1a1aa"))
STYLE = (
    "QWidget#connectionsPage QFrame#connCard,QWidget#connectionsPage QFrame#guideCard{border:1px solid palette(mid);border-radius:12px;background:palette(alternate-base);}"
    "QWidget#connectionsPage QPushButton{padding:6px 14px;border:1px solid palette(mid);border-radius:8px;}"
    "QWidget#connectionsPage QPushButton:hover{border-color:palette(highlight);}"
    "QWidget#connectionsPage QPushButton#navPrimary{background:palette(highlight);color:palette(highlighted-text);border-color:palette(highlight);font-weight:600;}"
    "QWidget#connectionsPage QPushButton:disabled{background:palette(window);color:palette(mid);border-color:palette(mid);}"
    "QWidget#connectionsPage QPushButton:focus{border:2px solid palette(highlight);}"
)
class ConnectionsView(QWidget):
    def __init__(self, backend: Any, on_refresh: Callable[[], bool], open_tasks: Callable[[], None], open_settings: Callable[[], None], parent: QWidget | None = None) -> None:
        super().__init__(parent, objectName="connectionsPage")
        self._backend, self._on_refresh = backend, on_refresh
        self._cols, self._nav_mode, self._states, self._err = 0, 0, {}, False
        self._cards: dict[str, dict[str, Any]] = {}; self._card_frames: list[QFrame] = []
        self.setStyleSheet(STYLE)
        self._root = QVBoxLayout(self); self._root.setContentsMargins(24, 24, 24, 20); self._root.setSpacing(16)
        eyebrow = QLabel("AGENTRELAY · 本地多代理协作中枢", wordWrap=True)
        hero = QLabel("连接你的本地编程客户端", wordWrap=True); hero.setStyleSheet("font-size:24px;font-weight:700;")
        sub = QLabel("一键接入 Codex、Antigravity 与 WorkBuddy。仅写入可撤销的 MCP 配置，不会自动启用。", wordWrap=True)
        self._muted: list[tuple[QLabel, str]] = [(eyebrow, "font-size:11px;font-weight:700;letter-spacing:1.2px;"), (sub, "font-size:13px;")]
        self._nav = QGridLayout(); self._nav.setSpacing(8)
        self.tasks_btn = QPushButton("进入任务面板(&T)", objectName="navPrimary", clicked=open_tasks)
        self.settings_btn = QPushButton("项目与接入设置(&S)", clicked=open_settings)
        self.refresh_btn = QPushButton("刷新状态(&R)", clicked=self._manual_refresh)
        self._nav_btns = (self.tasks_btn, self.settings_btn, self.refresh_btn)
        for w in (eyebrow, hero, sub): self._root.addWidget(w)
        self._root.addLayout(self._nav)
        self.feedback_lbl = QLabel("", wordWrap=True, textFormat=Qt.TextFormat.PlainText, accessibleName="接入操作提示")
        self.feedback_lbl.setVisible(False); self._root.addWidget(self.feedback_lbl)
        self._grid = QGridLayout(); self._grid.setSpacing(14)
        for spec in CLIENTS: self._build_card(*spec)
        self._root.addLayout(self._grid)
        guide = QFrame(objectName="guideCard"); glay = QVBoxLayout(guide); glay.setContentsMargins(16, 12, 16, 12); glay.setSpacing(4)
        gt = QLabel("首次使用指引"); gt.setStyleSheet("font-size:13px;font-weight:700;")
        gl = QLabel("1. 确认 CLI 检测结果（如未检测到，请先启动一次对应客户端）  ·  2. 点击卡片“启用接入”写入可撤销 MCP 配置，并在“项目与接入”页按需授权目录  ·  3. 重新加载客户端（如弹窗提示接受 MCP 或请求权限，请先核对后再确认），然后在客户端内直接提问；“任务”页仅用于查看进度与记录。", wordWrap=True)
        glay.addWidget(gt); glay.addWidget(gl); self._muted.append((gl, "font-size:12px;"))
        self._root.addWidget(guide); self._root.addStretch(1); self._reflow(); self._apply_theme()
    def _build_card(self, name: str, mono: str, accent: str, role: str) -> None:
        flags = Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard
        card = QFrame(objectName="connCard"); lay = QVBoxLayout(card); lay.setContentsMargins(16, 16, 16, 16); lay.setSpacing(8)
        hdr = QHBoxLayout(); hdr.setSpacing(10)
        badge = QLabel(mono, alignment=Qt.AlignmentFlag.AlignCenter); badge.setFixedSize(40, 40)
        badge.setStyleSheet(f"background:{accent};color:#fff;border-radius:10px;font-size:15px;font-weight:700;")
        tbox = QVBoxLayout(); tbox.setSpacing(1)
        title = QLabel(name); title.setStyleSheet("font-size:15px;font-weight:700;")
        role_lbl = QLabel(role); tbox.addWidget(title); tbox.addWidget(role_lbl)
        pill = QLabel("待检测", alignment=Qt.AlignmentFlag.AlignCenter); pill.setAccessibleName(f"{name} MCP 接入状态")
        hdr.addWidget(badge); hdr.addLayout(tbox, 1); hdr.addWidget(pill, 0, Qt.AlignmentFlag.AlignTop)
        cli_cap = QLabel("CLI 检测")
        cli_val = QLabel("待检测", wordWrap=True, textFormat=Qt.TextFormat.PlainText, textInteractionFlags=flags, accessibleName=f"{name} CLI 检测结果")
        hint = QLabel("", wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        btn = QPushButton("暂不可用", enabled=False, minimumHeight=34, accessibleName=f"{name} 一键接入操作")
        btn.clicked.connect(lambda _=False, n=name: self._toggle(n))
        lay.addLayout(hdr)
        for w in (cli_cap, cli_val, hint): lay.addWidget(w)
        lay.addStretch(1); lay.addWidget(btn)
        self._muted.extend(((role_lbl, "font-size:11px;"), (cli_cap, "font-size:11px;font-weight:600;"), (hint, "font-size:12px;")))
        self._cards[name] = {"card": card, "pill": pill, "cli": cli_val, "hint": hint, "btn": btn, "accent": accent}; self._card_frames.append(card)
    def _reflow(self) -> None:
        pv = self.parentWidget()
        avail = pv.width() if (pv is not None and pv.width() > 0) else self.width()
        c_gap = max(0, self._grid.horizontalSpacing())
        gm = self._grid.contentsMargins()
        n = len(self._card_frames)
        max_card = max((card.minimumSizeHint().width() for card in self._card_frames), default=0)
        cards_need = max_card * n + c_gap * max(0, n - 1) + gm.left() + gm.right() + 24 * 2
        cols = 3 if avail >= max(760, cards_need) else 1
        m = 12 if cols == 1 else 24; self._root.setContentsMargins(m, m, m, 18)
        gap = max(0, self._nav.horizontalSpacing())
        w_t, w_s, w_r = (b.sizeHint().width() for b in self._nav_btns)
        wide_need = w_t + w_s + w_r + gap * 2 + m * 2 + 100
        two_need = w_s + w_r + gap + m * 2 + 72
        nav_mode = 3 if avail >= max(560, wide_need) else (2 if avail >= two_need else 1)
        if nav_mode != self._nav_mode:
            self._nav_mode = nav_mode
            while self._nav.count(): self._nav.takeAt(0)
            for i in range(4): self._nav.setColumnStretch(i, 0)
            if nav_mode == 3:
                for i, b in enumerate(self._nav_btns): self._nav.addWidget(b, 0, i)
                self._nav.setColumnStretch(3, 1)
            elif nav_mode == 2:
                self._nav.addWidget(self.tasks_btn, 0, 0, 1, 2)
                self._nav.addWidget(self.settings_btn, 1, 0); self._nav.addWidget(self.refresh_btn, 1, 1)
                self._nav.setColumnStretch(0, 1); self._nav.setColumnStretch(1, 1)
            else:
                for i, b in enumerate(self._nav_btns): self._nav.addWidget(b, i, 0)
                self._nav.setColumnStretch(0, 1)
        if cols == self._cols: return
        self._cols = cols
        while self._grid.count(): self._grid.takeAt(0)
        for i in range(3): self._grid.setColumnStretch(i, 1 if i < cols else 0)
        for i, card in enumerate(self._card_frames): self._grid.addWidget(card, i // cols, i % cols)
    def _apply_theme(self) -> None:
        dark = self.palette().color(QPalette.ColorRole.Window).lightness() < 128
        muted, err = ("#94a3b8", "#ff99a4") if dark else ("#475569", "#c42b1c")
        for lbl, extra in self._muted: lbl.setStyleSheet(f"color:{muted};{extra}")
        fb_bg = ("#451a1f" if self._err else "#064e3b") if dark else ("#fde7e9" if self._err else "#ecfdf5")
        fb_fg = err if self._err else ("#6ee7b7" if dark else "#0f766e")
        self.feedback_lbl.setStyleSheet(f"background:{fb_bg};color:{fb_fg};border:1px solid {fb_fg};border-radius:8px;padding:8px 12px;font-weight:600;")
        for name, c in self._cards.items():
            st = self._states.get(name, "")
            bg, fg = STATUS.get(st, UNKNOWN)[5 if dark else 4]
            c["pill"].setStyleSheet(f"background:{bg};color:{fg};border-radius:9px;padding:3px 9px;font-size:11px;font-weight:600;")
            c["card"].setStyleSheet(f"QFrame#connCard{{border:2px solid {c['accent']};border-radius:12px;background:palette(alternate-base);}}" if st == "enabled" else "")
    def _set_feedback(self, text: str, error: bool = False) -> None:
        self._err = error; self.feedback_lbl.setText(text); self.feedback_lbl.setVisible(bool(text)); self._apply_theme()
    def _manual_refresh(self) -> None: self._set_feedback(""); self._on_refresh()
    def update_snapshot(self, snap: dict[str, Any] | None, error: str = "") -> None:
        valid = isinstance(snap, dict) and not error
        clients = snap.get("clients") if valid and isinstance(snap.get("clients"), dict) else {}
        links = snap.get("links") if valid and isinstance(snap.get("links"), dict) else {}
        can_conn = callable(getattr(self._backend, "connect_client", None))
        for name, _, _, _ in CLIENTS:
            st = str(links.get(name, "")) if name in links else ""
            meta = STATUS.get(st, UNKNOWN); self._states[name] = st if st in STATUS else ""
            c, raw_cli = self._cards[name], clients.get(name)
            cli_txt = ((str(raw_cli).strip() if raw_cli is not None else "") or "未检测到 CLI") if valid else "读取失败"
            c["pill"].setText(meta[0]); c["cli"].setText(cli_txt)
            c["hint"].setText(meta[1] if can_conn or meta[3] is None else "当前后端不支持一键接入")
            target = meta[3] if (valid and can_conn) else None; btn: QPushButton = c["btn"]
            btn.setEnabled(target is not None); btn.setText(meta[2] if can_conn or meta[3] is None else "暂不支持接入")
            btn.setToolTip(c["hint"].text())
            btn.setStyleSheet(f"QPushButton{{background:{c['accent']};color:#fff;border:1px solid {c['accent']};border-radius:8px;padding:6px 14px;font-weight:600;}}QPushButton:focus{{border:2px solid palette(text);}}" if target is True else "")
        self._set_feedback(error, True) if error else self._apply_theme()
        self._reflow()
    def _toggle(self, name: str) -> None:
        fn, meta = getattr(self._backend, "connect_client", None), STATUS.get(self._states.get(name, ""), UNKNOWN)
        if not callable(fn) or meta[3] is None: return
        target = bool(meta[3])
        try: fn(name, target)
        except Exception as exc: self._on_refresh(); self._set_feedback(f"{name} 接入操作失败：{exc}", True); return
        ok = self._on_refresh()
        msg = f"已启用 {name} 接入。请重新加载 {name}（如弹窗提示请接受 MCP），然后在客户端内提问。" if target else f"已停用 {name} 接入，已撤销 MCP 配置（如客户端仍保留连接，请重新加载）。"
        self._set_feedback(msg if ok else f"{msg[:-1]}，但刷新状态失败。", not ok)
    def resizeEvent(self, event: Any) -> None: super().resizeEvent(event); self._reflow()
    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if hasattr(self, "_muted") and event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange): self._apply_theme()
        if hasattr(self, "_grid") and event.type() in (QEvent.Type.FontChange, QEvent.Type.ApplicationFontChange, QEvent.Type.StyleChange): self._reflow()