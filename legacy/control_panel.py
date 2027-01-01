from __future__ import annotations
from typing import Any
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QAction, QCloseEvent, QColor, QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QMainWindow, QMenu, QPlainTextEdit, QPushButton,
    QScrollArea, QSizePolicy, QSpinBox, QSystemTrayIcon, QTabWidget, QVBoxLayout, QWidget,
)
from connections_view import ConnectionsView
MAX_LIMIT = 2_147_483_647
def _build_tray_icon() -> QIcon:
    px = QPixmap(64, 64)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#0f766e"))
    p.drawRoundedRect(4, 4, 56, 56, 14, 14)
    p.setPen(QPen(QColor("#ccfbf1"), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(22, 24, 42, 24)
    p.drawLine(22, 24, 32, 42)
    p.drawLine(42, 24, 32, 42)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#5eead4"))
    p.drawEllipse(16, 18, 12, 12)
    p.drawEllipse(36, 18, 12, 12)
    p.drawEllipse(26, 36, 12, 12)
    p.end()
    return QIcon(px)
STYLE = (
    "QTabWidget#mainTabs::pane{border:1px solid palette(mid);border-radius:6px;}"
    "QFrame#card{border:1px solid palette(mid);border-radius:8px;background:palette(alternate-base);}"
    "QWidget#settingsPage QPushButton{padding:6px 14px;border:1px solid palette(mid);border-radius:6px;}"
    "QWidget#settingsPage QPushButton#primary{background:palette(highlight);color:palette(highlighted-text);border-color:palette(highlight);}"
    "QWidget#settingsPage QPushButton:disabled,QWidget#settingsPage QPushButton#primary:disabled{background:palette(window);color:palette(mid);border-color:palette(mid);}"
    "QWidget#settingsPage QCheckBox{border:1px solid transparent;border-radius:4px;padding:2px;}"
    "QWidget#settingsPage QListWidget,QWidget#settingsPage QSpinBox,QWidget#settingsPage QPlainTextEdit{border:1px solid palette(mid);border-radius:6px;padding:4px;}"
    "QWidget#settingsPage QPushButton:focus,QWidget#settingsPage QListWidget:focus,QWidget#settingsPage QSpinBox:focus,QWidget#settingsPage QPlainTextEdit:focus,QWidget#settingsPage QCheckBox:focus{border:2px solid palette(highlight);}"
)
class ControlPanel(QMainWindow):
    def __init__(self, dashboard: QMainWindow, backend: Any) -> None:
        super().__init__()
        self._dashboard, self._backend = dashboard, backend
        self._is_error = self._approved_is_error = self._limit_clamped = self._snap_ok = False
        self._quitting = self._tray_hint_shown = False
        self.setWindowTitle("AgentRelay 控制台"); self.resize(960, 680); self.setMinimumSize(420, 360)
        self.setStyleSheet(STYLE)
        self.tabs = QTabWidget(self, objectName="mainTabs", documentMode=True); self.setCentralWidget(self.tabs)
        dashboard.setWindowFlags(Qt.WindowType.Widget)
        dashboard.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._tasks_tab, self._settings_tab = self._scroll(dashboard), self._build_settings()
        self.connections_view = ConnectionsView(backend, self.refresh, lambda: self.tabs.setCurrentWidget(self._tasks_tab), lambda: self.tabs.setCurrentWidget(self._settings_tab))
        self.tabs.addTab(self._scroll(self.connections_view, no_h=True), "快速接入")
        self.tabs.addTab(self._tasks_tab, "任务")
        self.tabs.addTab(self._settings_tab, "项目与接入")
        self._setup_tray()
        self._sync_narrow(); self._theme(); self.refresh()
    def _setup_tray(self) -> None:
        icon = _build_tray_icon()
        self.setWindowIcon(icon)
        self.tray_menu = QMenu(self)
        self.show_action = QAction("显示/激活控制台", self)
        self.show_action.triggered.connect(lambda _=False: self._show_panel())
        self.quit_action = QAction("退出 AgentRelay", self)
        self.quit_action.triggered.connect(lambda _=False: self.quit_app())
        self.tray_menu.addAction(self.show_action)
        self.tray_menu.addSeparator()
        self.tray_menu.addAction(self.quit_action)
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip("AgentRelay 控制台")
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self._on_tray_activated)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
    def _has_tray(self) -> bool:
        return hasattr(self, "tray") and QSystemTrayIcon.isSystemTrayAvailable()
    def _show_panel(self) -> None:
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show(); self.raise_(); self.activateWindow()
    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self._show_panel()
    def _refuse_quit(self, msg: str, reveal: bool = True) -> None:
        self._status(msg, True)
        if hasattr(self, "tray") and self.tray.isVisible():
            self.tray.showMessage("AgentRelay", msg, QSystemTrayIcon.MessageIcon.Warning, 4000)
        if reveal: self._show_panel()
    def _check_can_quit(self, reveal: bool = True) -> bool:
        can_quit = getattr(self._backend, "can_quit", None)
        if not callable(can_quit): return True
        try: allowed = bool(can_quit())
        except Exception as exc:
            self._refuse_quit(f"退出检查失败，暂不退出：{exc}", reveal); return False
        if not allowed:
            self._refuse_quit("当前有进行中的任务，暂不可退出。", reveal); return False
        return True
    def quit_app(self) -> bool:
        if not self._check_can_quit(reveal=True): return False
        self._quitting = True
        if hasattr(self, "tray"): self.tray.hide()
        self._dashboard.close()
        self.close()
        app = QApplication.instance()
        if app is not None: app.quit()
        return True
    def _scroll(self, w: QWidget, no_h: bool = False) -> QScrollArea:
        s = QScrollArea(widgetResizable=True); s.setFrameShape(QFrame.Shape.NoFrame); s.setWidget(w)
        if no_h: s.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        return s
    def _card(self, title: str, *items: Any) -> QFrame:
        f = QFrame(objectName="card"); lay = QVBoxLayout(f); lay.setContentsMargins(14, 12, 14, 12); lay.setSpacing(8)
        lay.addWidget(QLabel(f"<b>{title}</b>", wordWrap=True, accessibleName=title))
        for it in items: lay.addWidget(it) if isinstance(it, QWidget) else lay.addLayout(it)
        return f
    def _row(self, *widgets: QWidget) -> QHBoxLayout:
        r = QHBoxLayout(); r.addStretch(1)
        for w in widgets: r.addWidget(w)
        return r
    def _build_settings(self) -> QScrollArea:
        body = QWidget(objectName="settingsPage"); self._root = QVBoxLayout(body)
        self._root.setContentsMargins(12, 12, 12, 12); self._root.setSpacing(12)
        self.resident_lbl = QLabel("后台常驻：关闭窗口后隐藏至系统托盘继续运行；右键托盘图标可重新打开或退出。存在进行中任务时将拒绝退出；无托盘环境关闭窗口也会先检查任务状态。", wordWrap=True)
        self.codex_lbl = QLabel("启用方式：Codex 用户可勾选下方“为已信任 Codex 项目自动启用”并点击“应用”；无 Codex 信任记录时，可在“手动授权工作区”中添加目录。Codex 已信任路径仍会单独保留在项目列表中。", wordWrap=True)
        self.enabled_cb = QCheckBox("为已信任 Codex 项目自动启用", accessibleName="为已信任的 Codex 项目自动启用全局接入")
        self.warning_lbl = QLabel("提示：启用将写入可撤销的全局 MCP 配置，仅对已信任项目生效；点击“应用”后写入。", wordWrap=True)
        self.limit_form = QFormLayout(spacing=6, fieldGrowthPolicy=QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self.limit_spin = QSpinBox(minimum=0, maximum=MAX_LIMIT, value=8, accessibleName="每次任务授权的源码文件数", accessibleDescription="默认 8，0 为不限制，仅授权指定路径")
        self.limit_spin.setSpecialValueText("0（不限制）")
        lim_lbl = QLabel("每次任务授权的源码文件数：", wordWrap=True); lim_lbl.setBuddy(self.limit_spin)
        self.limit_hint = QLabel("默认 8；0 为不限制；仅授权指定路径。", wordWrap=True)
        self.limit_form.addRow(lim_lbl, self.limit_spin)
        self.refresh_btn = QPushButton("刷新(&R)", clicked=self.refresh); self.refresh_btn.setShortcut("F5")
        self.apply_btn = QPushButton("应用(&A)", objectName="primary", default=True, enabled=False, clicked=self._apply)
        self.status_lbl = QLabel("", wordWrap=True, textFormat=Qt.TextFormat.PlainText, accessibleName="操作状态与错误提示")
        conn_lbl = QLabel("将以下 JSON 配置片段添加到支持 stdio 的 MCP 客户端配置文件：", wordWrap=True)
        self.connection_edit = QPlainTextEdit(readOnly=True, accessibleName="手动 stdio MCP JSON 配置片段")
        min_conn_h = max(96, self.connection_edit.fontMetrics().lineSpacing() * 4 + 16)
        self.connection_edit.setMinimumHeight(min_conn_h)
        self.connection_edit.setMaximumHeight(max(200, min_conn_h * 2))
        self.connection_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.connection_edit.setPlaceholderText("暂未提供手动接入 JSON 配置片段。")
        conn_lbl.setBuddy(self.connection_edit)
        self.connection_warning_lbl = QLabel("安全提示：请将工作区限制在已批准的项目目录内。", wordWrap=True)
        self.copy_conn_btn = QPushButton("复制配置(&C)", enabled=False, clicked=self._copy_connection)
        approved_hint = QLabel("无 Codex 信任记录时，可在此显式添加或移除手动授权目录。移除授权仅撤回手动授权，不会撤销 Codex 信任；Codex 已信任路径仍单独保留并可继续使用。", wordWrap=True)
        self.approved_empty_lbl = QLabel("暂无手动授权的工作区。", wordWrap=True)
        self.approved_list = QListWidget(minimumHeight=100, accessibleName="手动授权工作区列表")
        self.approved_list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.approved_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.approved_list.currentItemChanged.connect(lambda *_: self._sync_approved_buttons())
        self.add_workspace_btn = QPushButton("添加工作区(&W)", enabled=False, clicked=self._add_workspace)
        self.remove_workspace_btn = QPushButton("移除授权(&D)", enabled=False, clicked=self._remove_workspace)
        self.approved_status_lbl = QLabel("", wordWrap=True, textFormat=Qt.TextFormat.PlainText, accessibleName="手动授权操作结果")
        proj_lbl = QLabel("选择项目后点击“打开项目”（或双击/回车）在任务页筛选：", wordWrap=True)
        self.projects_list = QListWidget(minimumHeight=140, accessibleName="项目列表")
        self.projects_list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.projects_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.projects_list.itemActivated.connect(lambda _: self._open_selected()); proj_lbl.setBuddy(self.projects_list)
        self.all_btn = QPushButton("全部项目(&L)", clicked=lambda: self._select(""))
        self.open_btn = QPushButton("打开项目(&O)", clicked=self._open_selected)
        self.clients_form = QFormLayout(spacing=6, fieldGrowthPolicy=QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._root.addWidget(self._card("使用说明与快速启用", self.resident_lbl, self.codex_lbl))
        self._root.addWidget(self._card("全局接入设置", self.enabled_cb, self.warning_lbl, self.limit_form, self.limit_hint, self._row(self.refresh_btn, self.apply_btn)))
        self._root.addWidget(self.status_lbl)
        self._root.addWidget(self._card("手动授权工作区", approved_hint, self.approved_empty_lbl, self.approved_list, self.approved_status_lbl, self._row(self.add_workspace_btn, self.remove_workspace_btn)))
        self._root.addWidget(self._card("手动 stdio MCP 配置（JSON）", conn_lbl, self.connection_edit, self.connection_warning_lbl, self._row(self.copy_conn_btn)))
        self._root.addWidget(self._card("项目筛选与打开", proj_lbl, self.projects_list, self._row(self.all_btn, self.open_btn)))
        self._root.addWidget(self._card("客户端检测", self.clients_form)); self._root.addStretch(1)
        return self._scroll(body, no_h=True)
    def _sync_narrow(self) -> None:
        narrow = self.width() <= 680
        policy = QFormLayout.RowWrapPolicy.WrapAllRows if narrow else QFormLayout.RowWrapPolicy.WrapLongRows
        self.limit_form.setRowWrapPolicy(policy); self.clients_form.setRowWrapPolicy(policy)
        m = 10 if narrow else 16
        self._root.setContentsMargins(m, m, m, m)
    def _theme(self) -> None:
        dark = self.palette().color(QPalette.ColorRole.Window).lightness() < 128
        self._err = "#ff99a4" if dark else "#c42b1c"
        warn_style = f"color:{'#fce100' if dark else '#9d5d00'};"
        self.warning_lbl.setStyleSheet(warn_style)
        self.connection_warning_lbl.setStyleSheet(warn_style)
        self.status_lbl.setStyleSheet(f"color:{self._err};" if self._is_error else "")
        self.approved_status_lbl.setStyleSheet(f"color:{self._err};" if self._approved_is_error else "")
    def _status(self, text: str, error: bool = False) -> None:
        self._is_error = error; self.status_lbl.setText(text); self._theme()
    def _approved_status(self, text: str, error: bool = False, update_main: bool = True) -> None:
        self._approved_is_error = error; self.approved_status_lbl.setText(text)
        if update_main: self._status(text, error)
        else: self._theme()
    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        if hasattr(self, "limit_form"): self._sync_narrow()
    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if hasattr(self, "warning_lbl") and event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange): self._theme()
    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._quitting and self._has_tray():
            event.ignore(); self.hide()
            if self.tray.isVisible() and not self._tray_hint_shown:
                self._tray_hint_shown = True
                self.tray.showMessage("AgentRelay", "已最小化到系统托盘，右键托盘图标可退出。", QSystemTrayIcon.MessageIcon.Information, 3000)
            return
        if not self._quitting:
            if not self._check_can_quit(reveal=False):
                event.ignore(); return
            self._dashboard.close()
        if hasattr(self, "tray"): self.tray.hide()
        super().closeEvent(event)
    def _sync_approved_buttons(self) -> None:
        has_approve = callable(getattr(self._backend, "approve", None))
        self.add_workspace_btn.setEnabled(has_approve)
        item = self.approved_list.currentItem()
        path = str(item.data(Qt.ItemDataRole.UserRole) or "") if item else ""
        self.remove_workspace_btn.setEnabled(has_approve and bool(path))
    def _add_workspace(self) -> None:
        fn = getattr(self._backend, "approve", None)
        if not callable(fn): return self._approved_status("当前后端不支持手动授权工作区。", True)
        folder = QFileDialog.getExistingDirectory(self, "选择要授权的工作区目录")
        if not folder: return
        try: fn(folder, True)
        except Exception as exc: return self._approved_status(f"添加工作区授权失败：{exc}", True)
        ok = self.refresh()
        self._approved_status(f"已添加工作区授权：{folder}" if ok else f"已添加工作区授权：{folder}（刷新状态时出现提示）", update_main=ok)
    def _remove_workspace(self) -> None:
        fn = getattr(self._backend, "approve", None)
        if not callable(fn): return self._approved_status("当前后端不支持移除工作区授权。", True)
        item = self.approved_list.currentItem()
        path = str(item.data(Qt.ItemDataRole.UserRole) or "") if item else ""
        if not path: return self._approved_status("请先选择要移除授权的手动授权工作区。", True)
        try: fn(path, False)
        except Exception as exc: return self._approved_status(f"移除工作区授权失败：{exc}", True)
        ok = self.refresh()
        self._approved_status(f"已移除手动授权：{path}（不影响 Codex 已信任路径）" if ok else f"已移除手动授权：{path}（不影响 Codex 已信任路径；刷新状态时出现提示）", update_main=ok)
    def _refresh_connection(self) -> bool:
        fn = getattr(self._backend, "connection_text", None)
        text = ""
        if callable(fn):
            try:
                raw = fn()
                text = "" if raw is None else str(raw).strip()
            except Exception as exc:
                self.connection_edit.setPlainText("")
                self.copy_conn_btn.setEnabled(False)
                self._status(f"读取接入配置失败：{exc}", True); return False
        self.connection_edit.setPlainText(text)
        self.copy_conn_btn.setEnabled(bool(text))
        return True
    def _copy_connection(self) -> None:
        text = self.connection_edit.toPlainText().strip()
        if not text: return self._status("暂无可复制的接入配置。", True)
        app = QApplication.instance()
        if app is None or app.clipboard() is None: return self._status("当前环境不支持剪贴板复制。", True)
        app.clipboard().setText(text)
        self._status("已复制手动接入配置。")
    def refresh(self) -> bool:
        try:
            snap = self._backend.snapshot()
            if not isinstance(snap, dict): raise ValueError("快照数据格式无效")
        except Exception as exc:
            self._snap_ok = False; self.apply_btn.setEnabled(False); self._sync_approved_buttons()
            self.connections_view.update_snapshot(None, f"读取配置失败：{exc}")
            self._status(f"读取配置失败：{exc}", True); return False
        cur = self.projects_list.currentItem(); prev = cur.data(Qt.ItemDataRole.UserRole) if cur else ""
        cur_a = self.approved_list.currentItem(); prev_a = str(cur_a.data(Qt.ItemDataRole.UserRole) or "") if cur_a else ""
        self.enabled_cb.setChecked(bool(snap.get("enabled", False)))
        lim = snap.get("limit", 8)
        valid_lim = isinstance(lim, int) and not isinstance(lim, bool) and 0 <= lim <= MAX_LIMIT
        self._limit_clamped = not valid_lim
        self.limit_spin.setValue(lim if valid_lim else (MAX_LIMIT if isinstance(lim, int) and not isinstance(lim, bool) and lim > MAX_LIMIT else 0))
        self.projects_list.clear()
        for label, path in [("全部项目", "")] + [(str(p), str(p)) for p in snap.get("projects") or []]:
            item = QListWidgetItem(label); item.setData(Qt.ItemDataRole.UserRole, path)
            if path: item.setToolTip(path)
            self.projects_list.addItem(item)
            if path == prev: self.projects_list.setCurrentRow(self.projects_list.count() - 1)
        if self.projects_list.currentRow() < 0: self.projects_list.setCurrentRow(0)
        self.approved_list.clear()
        raw_a = snap.get("approved")
        approved = [p for p in raw_a if isinstance(p, str) and p] if isinstance(raw_a, list) else []
        for path in approved:
            item = QListWidgetItem(path); item.setData(Qt.ItemDataRole.UserRole, path)
            item.setToolTip(path)
            self.approved_list.addItem(item)
            if path == prev_a: self.approved_list.setCurrentRow(self.approved_list.count() - 1)
        self.approved_empty_lbl.setVisible(not approved)
        self._sync_approved_buttons()
        while self.clients_form.rowCount(): self.clients_form.removeRow(0)
        raw_c = snap.get("clients"); clients = raw_c if isinstance(raw_c, dict) else {}
        flags = Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard
        for k, v in clients.items():
            self.clients_form.addRow(QLabel(f"{k}：", wordWrap=True, textFormat=Qt.TextFormat.PlainText), QLabel(str(v), wordWrap=True, textFormat=Qt.TextFormat.PlainText, textInteractionFlags=flags))
        if not clients: self.clients_form.addRow(QLabel("暂未检测到客户端"))
        self._snap_ok = True; self.apply_btn.setEnabled(not self._limit_clamped)
        self.connections_view.update_snapshot(snap)
        conn_ok = self._refresh_connection()
        if self._limit_clamped:
            self._status(f"已保存的文件数上限（{lim!r}）超出可编辑范围（0–{MAX_LIMIT}），为避免截断已拒绝应用。", True); return False
        if conn_ok: self._status("状态已刷新。")
        return conn_ok
    def _apply(self) -> None:
        if not self._snap_ok: return self._status("请先成功刷新后再应用设置。", True)
        if self._limit_clamped: return self._status(f"已保存的文件数上限超出 0–{MAX_LIMIT}，为避免截断已拒绝应用。", True)
        try: self._backend.configure(self.enabled_cb.isChecked(), self.limit_spin.value())
        except Exception as exc: return self._status(f"应用设置失败：{exc}", True)
        if self.refresh(): self._status("已应用设置。")
    def _open_selected(self) -> None:
        item = self.projects_list.currentItem()
        self._select(str(item.data(Qt.ItemDataRole.UserRole) or "") if item else "")
    def _select(self, project: str) -> None:
        try: self._backend.select(project)
        except Exception as exc: return self._status(f"打开项目失败：{exc}", True)
        self.tabs.setCurrentWidget(self._tasks_tab)
        self._status(f"已打开项目：{project}" if project else "已切换为全部项目。")
