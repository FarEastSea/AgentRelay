// Modern from-scratch Setup Wizard for AgentRelay Office.
// Compiled with .NET Framework 4.x csc.exe (C# 5 compatible).
// Uses TableLayoutPanel for guaranteed non-overlapping layout at any DPI.
using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Win32;

class ModernProgressBar : Control {
    int pos;
    Timer timer;
    Color trackColor = Color.FromArgb(226, 232, 240);
    Color fillColor = Color.FromArgb(79, 70, 229);

    public ModernProgressBar(Color track, Color fill) {
        SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint, true);
        trackColor = track;
        fillColor = fill;
        Height = 8;
        timer = new Timer { Interval = 24 };
        timer.Tick += delegate {
            pos = (pos + 4) % 140;
            Invalidate();
        };
    }

    public void Start() { if (!timer.Enabled) timer.Start(); }
    public void Stop() { if (timer.Enabled) timer.Stop(); Invalidate(); }

    protected override void OnPaint(PaintEventArgs e) {
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        using (var path = RoundRect(new Rectangle(0, 0, Width - 1, Height - 1), Height / 2))
        using (var tb = new SolidBrush(trackColor)) {
            g.FillPath(tb, path);
        }
        int barW = Math.Max(60, Width / 3);
        int x = (int)((Width + barW) * (pos / 140.0)) - barW;
        int left = Math.Max(0, x);
        int right = Math.Min(Width, x + barW);
        if (right > left) {
            using (var bp = RoundRect(new Rectangle(left, 0, right - left, Height - 1), Height / 2))
            using (var fb = new SolidBrush(fillColor)) {
                g.FillPath(fb, bp);
            }
        }
    }

    static GraphicsPath RoundRect(Rectangle r, int radius) {
        var p = new GraphicsPath();
        int d = Math.Max(1, radius * 2);
        p.AddArc(r.X, r.Y, d, d, 180, 90);
        p.AddArc(r.Right - d, r.Y, d, d, 270, 90);
        p.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
        p.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
        p.CloseFigure();
        return p;
    }

    protected override void Dispose(bool disposing) {
        if (disposing && timer != null) timer.Dispose();
        base.Dispose(disposing);
    }
}

class OfficeSetup : Form {
    const string AppVersion = "0.1.0-alpha.1";
    static readonly string DefaultTarget = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "Programs", "AgentRelayOffice");
    static readonly string DefaultData = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
        ".agentrelay-office");

    // Brand-new Midnight Slate + Electric Indigo / Crisp Porcelain palette
    readonly bool isDark;
    readonly Color sidebarBg = Color.FromArgb(15, 23, 42);       // #0F172A
    readonly Color sidebarLine = Color.FromArgb(30, 41, 59);     // #1E293B
    readonly Color sidebarText = Color.FromArgb(241, 245, 249);  // #F1F5F9
    readonly Color sidebarMuted = Color.FromArgb(148, 163, 184); // #94A3B8
    readonly Color accent = Color.FromArgb(79, 70, 229);         // #4F46E5
    readonly Color accentHover = Color.FromArgb(67, 56, 202);    // #4338CA
    readonly Color success = Color.FromArgb(16, 185, 129);       // #10B981
    readonly Color danger = Color.FromArgb(220, 38, 38);         // #DC2626
    readonly Color surfaceBg;
    readonly Color cardBg;
    readonly Color borderCol;
    readonly Color textPrimary;
    readonly Color textMuted;
    readonly Color inputBg;
    readonly Color trackBg;

    // Wizard state
    string targetDir = DefaultTarget;
    bool maintenanceMode;
    bool hasPrevious;
    bool switchingExists;
    long appBytes, prevBytes, dataBytes, cacheBytes, updateBytes, tempBytes;

    string selectedAction = "install";
    bool createShortcut;
    bool cleanPrev = true;
    bool cleanCache = true;
    bool cleanTemp = true;
    int uninstallMode;
    bool launchAfter = true;

    int stepIndex;
    string[] stepTitles;
    bool working;
    bool completedOk;
    string finalMessage = "";
    string logBuffer = "";

    // Layout controls
    Panel sidebarPanel;
    Label stepTitleLabel;
    Label stepSubLabel;
    Panel contentHost;
    Button backBtn;
    Button nextBtn;
    Button cancelBtn;
    ModernProgressBar progressBar;
    TextBox logTextBox;

    static bool DetectDarkTheme() {
        try {
            using (var key = Registry.CurrentUser.OpenSubKey(
                @"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")) {
                if (key != null) {
                    object val = key.GetValue("AppsUseLightTheme");
                    if (val is int && (int)val == 0) return true;
                }
            }
        } catch { }
        return false;
    }

    static string FormatBytes(long bytes) {
        if (bytes < 1024) return bytes + " B";
        if (bytes < 1024 * 1024) return (bytes / 1024.0).ToString("0.0") + " KB";
        if (bytes < 1024L * 1024L * 1024L) return (bytes / (1024.0 * 1024.0)).ToString("0.1") + " MB";
        return (bytes / (1024.0 * 1024.0 * 1024.0)).ToString("0.00") + " GB";
    }

    static void CleanupOldPayloads() {
        try {
            string tempRoot = Path.GetTempPath();
            DateTime cutoff = DateTime.UtcNow.AddHours(-1);
            foreach (string file in Directory.GetFiles(tempRoot, "AgentRelay-*.exe")) {
                try {
                    if (File.GetLastWriteTimeUtc(file) < cutoff) File.Delete(file);
                } catch { }
            }
        } catch { }
    }

    static string ExtractPayload() {
        string temp = Path.Combine(Path.GetTempPath(), "AgentRelay-" + Guid.NewGuid().ToString("N") + ".exe");
        using (Stream input = Assembly.GetExecutingAssembly().GetManifestResourceStream("OfficePayload")) {
            if (input == null) throw new InvalidOperationException("安装包内嵌载荷缺失。");
            using (var output = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None)) {
                try {
                    input.CopyTo(output);
                } catch {
                    output.Close();
                    File.Delete(temp);
                    throw;
                }
            }
        }
        return temp;
    }

    static int RunPayload(string extraArgs, Action<string> onLine, out string outputText) {
        string temp = ExtractPayload();
        var sb = new StringBuilder();
        try {
            var info = new ProcessStartInfo(temp, extraArgs) {
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8,
                StandardErrorEncoding = Encoding.UTF8,
                WorkingDirectory = Path.GetDirectoryName(temp)
            };
            using (var child = Process.Start(info)) {
                child.OutputDataReceived += delegate(object s, DataReceivedEventArgs e) {
                    if (e.Data != null) {
                        lock (sb) { sb.AppendLine(e.Data); }
                        if (onLine != null) onLine(e.Data);
                    }
                };
                child.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e) {
                    if (e.Data != null) {
                        lock (sb) { sb.AppendLine(e.Data); }
                        if (onLine != null) onLine(e.Data);
                    }
                };
                child.BeginOutputReadLine();
                child.BeginErrorReadLine();
                child.WaitForExit();
                outputText = sb.ToString();
                return child.ExitCode;
            }
        } finally {
            try { File.Delete(temp); } catch { }
            CleanupOldPayloads();
        }
    }

    static int Run(string action, string target) {
        if (action != "install" && action != "rollback" && action != "uninstall") return 2;
        target = Path.GetFullPath(target);
        if (target.Contains("\"") || target.EndsWith("\\")) return 2;
        string ignored;
        return RunPayload(action + " --target \"" + target + "\"", null, out ignored);
    }

    static long ExtractJsonLong(string json, string key) {
        var m = Regex.Match(json, "\"" + Regex.Escape(key) + "\"\\s*:\\s*(\\d+)");
        long val;
        if (m.Success && long.TryParse(m.Groups[1].Value, out val)) return val;
        return 0;
    }

    static bool ExtractJsonBool(string json, string key) {
        var m = Regex.Match(json, "\"" + Regex.Escape(key) + "\"\\s*:\\s*(true|false)");
        return m.Success && m.Groups[1].Value == "true";
    }

    void RefreshStorageSnapshot() {
        appBytes = 0; prevBytes = 0; dataBytes = 0; cacheBytes = 0; updateBytes = 0; tempBytes = 0;
        hasPrevious = false; switchingExists = false;
        maintenanceMode = Directory.Exists(targetDir) &&
                          File.Exists(Path.Combine(targetDir, "AgentRelayOffice.exe"));
        hasPrevious = maintenanceMode && File.Exists(Path.Combine(targetDir, "previous.exe"));
        switchingExists = Directory.Exists(targetDir + ".switching");

        string t = Path.GetFullPath(targetDir).TrimEnd('\\');
        string d = Path.GetFullPath(DefaultData).TrimEnd('\\');
        if (t.Contains("\"") || d.Contains("\"")) return;

        string json;
        try {
            int rc = RunPayload("status --target \"" + t + "\" --data \"" + d + "\"", null, out json);
            if (rc == 0 && json.Contains("{")) {
                maintenanceMode = ExtractJsonBool(json, "installed") || maintenanceMode;
                hasPrevious = ExtractJsonBool(json, "has_previous");
                switchingExists = ExtractJsonBool(json, "switching_exists");
                appBytes = ExtractJsonLong(json, "app_bytes");
                prevBytes = ExtractJsonLong(json, "previous_bytes");
                dataBytes = ExtractJsonLong(json, "data_bytes");
                cacheBytes = ExtractJsonLong(json, "cache_bytes");
                updateBytes = ExtractJsonLong(json, "update_bytes");
                tempBytes = ExtractJsonLong(json, "temp_bytes");
            }
        } catch { }
    }

    Button MakeButton(string text, bool primary, bool isDanger) {
        var b = new Button {
            Text = text,
            Size = new Size(106, 36),
            FlatStyle = FlatStyle.Flat,
            Font = new Font("Microsoft YaHei UI", 9.2f, primary ? FontStyle.Bold : FontStyle.Regular),
            Cursor = Cursors.Hand,
            Margin = new Padding(8, 0, 0, 0)
        };
        if (isDanger) {
            b.FlatAppearance.BorderSize = 0;
            b.BackColor = danger;
            b.ForeColor = Color.White;
        } else if (primary) {
            b.FlatAppearance.BorderSize = 0;
            b.BackColor = accent;
            b.ForeColor = Color.White;
            b.FlatAppearance.MouseOverBackColor = accentHover;
        } else {
            b.FlatAppearance.BorderSize = 1;
            b.FlatAppearance.BorderColor = borderCol;
            b.BackColor = cardBg;
            b.ForeColor = textPrimary;
        }
        return b;
    }

    Label MakeLabel(string text, float size, bool bold, Color color) {
        return new Label {
            Text = text,
            Font = new Font("Microsoft YaHei UI", size, bold ? FontStyle.Bold : FontStyle.Regular),
            ForeColor = color,
            AutoSize = true,
            Dock = DockStyle.Top,
            Margin = new Padding(0, 0, 0, 6)
        };
    }

    Panel MakeCard(Control inner, Padding pad, int width, int innerHeight) {
        var p = new Panel {
            Size = new Size(width, innerHeight + pad.Top + pad.Bottom),
            BackColor = cardBg,
            Padding = pad,
            Margin = new Padding(0, 0, 0, 10)
        };
        p.Paint += delegate(object s, PaintEventArgs e) {
            using (var pen = new Pen(borderCol, 1)) {
                e.Graphics.DrawRectangle(pen, 0, 0, p.Width - 1, p.Height - 1);
            }
        };
        inner.Location = new Point(pad.Left, pad.Top);
        inner.Size = new Size(Math.Max(100, width - pad.Left - pad.Right), innerHeight);
        p.Controls.Add(inner);
        return p;
    }

    FlowLayoutPanel MakeStack() {
        return new FlowLayoutPanel {
            Dock = DockStyle.Fill,
            FlowDirection = FlowDirection.TopDown,
            WrapContents = false,
            AutoScroll = true,
            Padding = new Padding(28, 18, 28, 12),
            BackColor = surfaceBg
        };
    }

    void BuildStepTitles() {
        if (maintenanceMode) {
            stepTitles = new string[] { "选择操作", "确认与空间", "正在执行", "完成" };
        } else {
            stepTitles = new string[] { "欢迎使用", "安装位置", "运行须知", "正在安装", "完成" };
        }
    }

    void AppendLog(string line) {
        if (IsDisposed) return;
        if (InvokeRequired) {
            try { BeginInvoke(new Action<string>(AppendLog), line); } catch { }
            return;
        }
        logBuffer += line + Environment.NewLine;
        if (logTextBox != null && !logTextBox.IsDisposed) {
            logTextBox.AppendText(line + Environment.NewLine);
        }
    }

    void RenderStep() {
        BuildStepTitles();
        sidebarPanel.Invalidate();
        contentHost.SuspendLayout();
        contentHost.Controls.Clear();

        int maxIdx = stepTitles.Length - 1;
        bool isProgress = (stepIndex == maxIdx - 1);
        bool isFinish = (stepIndex == maxIdx);

        backBtn.Visible = !isProgress && !isFinish;
        backBtn.Enabled = stepIndex > 0 && !working;
        cancelBtn.Visible = !isFinish;
        cancelBtn.Enabled = !working;
        nextBtn.Visible = !isProgress;
        nextBtn.Enabled = !working;

        if (isFinish) {
            nextBtn.Text = "完成";
            nextBtn.BackColor = accent;
        } else if (stepIndex == maxIdx - 2) {
            if (maintenanceMode && selectedAction == "uninstall") {
                nextBtn.Text = "开始卸载";
                nextBtn.BackColor = danger;
            } else if (maintenanceMode && selectedAction == "cleanup") {
                nextBtn.Text = "开始清理";
                nextBtn.BackColor = accent;
            } else if (maintenanceMode && selectedAction == "rollback") {
                nextBtn.Text = "开始回退";
                nextBtn.BackColor = accent;
            } else {
                nextBtn.Text = maintenanceMode ? "开始升级" : "开始安装";
                nextBtn.BackColor = accent;
            }
        } else {
            nextBtn.Text = "下一步";
            nextBtn.BackColor = accent;
        }

        int cw = Math.Max(360, contentHost.ClientSize.Width - 56);
        var stack = MakeStack();
        contentHost.Controls.Add(stack);

        if (maintenanceMode) RenderMaintenanceStep(stack, cw);
        else RenderFreshStep(stack, cw);

        contentHost.ResumeLayout(true);
    }

    void AddCardOption(FlowLayoutPanel stack, int cw, string title, string desc, bool selected, bool enabled, Color titleColor, bool isRadio, Action onToggle) {
        var box = new Panel {
            Size = new Size(cw, 58),
            BackColor = selected ? (isDark ? Color.FromArgb(30, 38, 62) : Color.FromArgb(238, 242, 255)) : cardBg,
            Margin = new Padding(0, 0, 0, 8),
            Cursor = enabled ? Cursors.Hand : Cursors.Default
        };
        Color bCol = selected ? accent : borderCol;
        box.Paint += delegate(object s, PaintEventArgs e) {
            using (var pen = new Pen(bCol, selected ? 1.5f : 1f)) {
                e.Graphics.DrawRectangle(pen, 0, 0, box.Width - 1, box.Height - 1);
            }
        };
        ButtonBase toggle;
        if (isRadio) {
            var rb = new RadioButton {
                Text = title,
                Checked = selected,
                Enabled = enabled,
                AutoSize = true,
                Location = new Point(14, 9),
                ForeColor = enabled ? titleColor : textMuted,
                Font = new Font("Microsoft YaHei UI", 9.4f, FontStyle.Bold)
            };
            rb.CheckedChanged += delegate { if (rb.Checked) onToggle(); };
            toggle = rb;
        } else {
            var cb = new CheckBox {
                Text = title,
                Checked = selected,
                Enabled = enabled,
                AutoSize = true,
                Location = new Point(14, 9),
                ForeColor = enabled ? titleColor : textMuted,
                Font = new Font("Microsoft YaHei UI", 9.4f, FontStyle.Bold)
            };
            cb.CheckedChanged += delegate { onToggle(); };
            toggle = cb;
        }
        var sub = new Label {
            Text = desc,
            Location = new Point(34, 33),
            Size = new Size(cw - 48, 18),
            ForeColor = textMuted,
            Font = new Font("Microsoft YaHei UI", 8.3f)
        };
        box.Controls.Add(toggle);
        box.Controls.Add(sub);
        stack.Controls.Add(box);
    }

    void RenderFreshStep(FlowLayoutPanel stack, int cw) {
        if (stepIndex == 0) {
            stepTitleLabel.Text = "欢迎安装 AgentRelay Office";
            stepSubLabel.Text = "多 Agent 协作工作室与 3D 电子社区（开发预览版）";

            var body = MakeLabel(
                "向导将仅在当前用户目录下安装 AgentRelay Office，不写入系统服务、开机启动项或注册表。",
                9.4f, false, textPrimary);
            body.MaximumSize = new Size(cw, 0);
            body.Margin = new Padding(0, 0, 0, 14);
            stack.Controls.Add(body);

            var items = new string[][] {
                new string[] { "内置完整运行环境", "开箱即用，自带隔离运行时与全新的 3D Web 工作台。" },
                new string[] { "可控升级与回退", "升级仅保留 1 份上一版备份，自动清理陈旧临时残余。" },
                new string[] { "透明卸载选项", "可自由选择保留数据、仅清缓存或彻底移除本地目录。" }
            };
            foreach (var it in items) {
                var inner = new Panel { BackColor = cardBg };
                var l1 = new Label { Text = it[0], Location = new Point(0, 0), AutoSize = true, ForeColor = textPrimary, Font = new Font("Microsoft YaHei UI", 9.2f, FontStyle.Bold) };
                var l2 = new Label { Text = it[1], Location = new Point(0, 22), Size = new Size(cw - 28, 20), ForeColor = textMuted, Font = new Font("Microsoft YaHei UI", 8.4f) };
                inner.Controls.Add(l1); inner.Controls.Add(l2);
                stack.Controls.Add(MakeCard(inner, new Padding(14, 10, 14, 10), cw, 44));
            }

            var note = MakeLabel("提示：此预览版未进行商业代码签名，请仅在可信本地环境使用。", 8.3f, false, textMuted);
            note.Margin = new Padding(0, 6, 0, 0);
            stack.Controls.Add(note);
        } else if (stepIndex == 1) {
            stepTitleLabel.Text = "选择安装位置";
            stepSubLabel.Text = "建议使用默认用户目录，升级与卸载会自动校验完整性";

            var lbl = MakeLabel("目标安装目录", 9.2f, true, textPrimary);
            lbl.Margin = new Padding(0, 2, 0, 6);
            stack.Controls.Add(lbl);

            var row = new TableLayoutPanel {
                ColumnCount = 2, RowCount = 1, Width = cw, Height = 36,
                Margin = new Padding(0, 0, 0, 8), BackColor = surfaceBg
            };
            row.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
            row.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 92f));

            var pathBox = new TextBox {
                Dock = DockStyle.Fill, Text = targetDir,
                BackColor = inputBg, ForeColor = textPrimary,
                BorderStyle = BorderStyle.FixedSingle,
                Margin = new Padding(0, 4, 8, 4),
                Font = new Font("Microsoft YaHei UI", 9.2f)
            };
            pathBox.TextChanged += delegate { targetDir = pathBox.Text.Trim(); };

            var browseBtn = MakeButton("浏览…", false, false);
            browseBtn.Dock = DockStyle.Fill;
            browseBtn.Margin = new Padding(0, 0, 0, 0);
            browseBtn.Click += delegate {
                using (var dlg = new FolderBrowserDialog()) {
                    dlg.Description = "选择 AgentRelay Office 安装目录";
                    dlg.SelectedPath = Directory.Exists(targetDir) ? targetDir : Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                    if (dlg.ShowDialog(this) == DialogResult.OK) {
                        targetDir = dlg.SelectedPath;
                        if (!targetDir.EndsWith("AgentRelayOffice", StringComparison.OrdinalIgnoreCase)) {
                            targetDir = Path.Combine(targetDir, "AgentRelayOffice");
                        }
                        pathBox.Text = targetDir;
                    }
                }
            };
            row.Controls.Add(pathBox, 0, 0);
            row.Controls.Add(browseBtn, 1, 0);
            stack.Controls.Add(row);

            string spaceNote = "";
            try {
                string root = Path.GetPathRoot(Path.GetFullPath(targetDir));
                var drive = new DriveInfo(root);
                spaceNote = "目标磁盘 (" + root + ") 可用空间：" + FormatBytes(drive.AvailableFreeSpace);
            } catch { spaceNote = "请输入有效的本地绝对路径"; }
            var spaceLbl = MakeLabel(spaceNote, 8.4f, false, textMuted);
            spaceLbl.Margin = new Padding(0, 0, 0, 14);
            stack.Controls.Add(spaceLbl);

            AddCardOption(stack, cw,
                "创建桌面快捷方式",
                "仅创建指向本程序的快捷方式，卸载时自动清理；不写入注册表或开机自启。",
                createShortcut, true, textPrimary, false,
                delegate { createShortcut = !createShortcut; RenderStep(); });
        } else if (stepIndex == 2) {
            stepTitleLabel.Text = "运行与接入须知";
            stepSubLabel.Text = "无需在安装器中填写账号密码或 API Key";

            var cards = new string[][] {
                new string[] { "1. 本地访问令牌", "首次启动后，控制台会显示并保存 ~/.agentrelay-office/owner.json 令牌，用于浏览器登录。" },
                new string[] { "2. 官方 CLI 接入", "直接调用本机已登录的 Codex / Antigravity / WorkBuddy 官方 CLI，不保存云端密钥。" },
                new string[] { "3. 数据存放位置", "默认目录：" + DefaultData }
            };
            foreach (var c in cards) {
                var inner = new Panel { BackColor = cardBg };
                var l1 = new Label { Text = c[0], Location = new Point(0, 0), AutoSize = true, ForeColor = textPrimary, Font = new Font("Microsoft YaHei UI", 9.3f, FontStyle.Bold) };
                var l2 = new Label { Text = c[1], Location = new Point(0, 22), Size = new Size(cw - 28, 28), ForeColor = textMuted, Font = new Font("Microsoft YaHei UI", 8.4f) };
                inner.Controls.Add(l1); inner.Controls.Add(l2);
                stack.Controls.Add(MakeCard(inner, new Padding(14, 12, 14, 12), cw, 50));
            }
        } else if (stepIndex == 3) {
            RenderProgressView(stack, cw, "正在核验并安装 AgentRelay Office…");
        } else {
            RenderFinishView(stack, cw);
        }
    }

    void RenderMaintenanceStep(FlowLayoutPanel stack, int cw) {
        if (stepIndex == 0) {
            stepTitleLabel.Text = "检测到已安装版本";
            stepSubLabel.Text = targetDir;

            var sumText = string.Format(
                "程序 {0}   ·   上一版备份 {1}   ·   数据 {2}（可清缓存/临时 {3}）",
                FormatBytes(appBytes),
                hasPrevious ? FormatBytes(prevBytes) : "无",
                FormatBytes(dataBytes),
                FormatBytes(cacheBytes + updateBytes + tempBytes));
            var sumLbl = MakeLabel(sumText, 8.4f, false, textMuted);
            sumLbl.Margin = new Padding(0, 0, 0, 12);
            stack.Controls.Add(sumLbl);

            AddCardOption(stack, cw, "升级 / 修复到当前版本", "原子替换程序并保留 1 份回退备份，世界数据完整保留。", selectedAction == "install", true, textPrimary, true, delegate { selectedAction = "install"; RenderStep(); });
            AddCardOption(stack, cw, "回退到上一版", hasPrevious ? "切换回上次升级前保存的 previous.exe。" : "暂无可用备份。", selectedAction == "rollback", hasPrevious, textPrimary, true, delegate { selectedAction = "rollback"; RenderStep(); });
            AddCardOption(stack, cw, "空间清理与残留维护", "释放上一版备份、传输缓存、旧更新包与陈旧临时文件。", selectedAction == "cleanup", true, textPrimary, true, delegate { selectedAction = "cleanup"; RenderStep(); });
            AddCardOption(stack, cw, "卸载 AgentRelay Office", "可选保留数据、仅清缓存或彻底删除本地全部数据。", selectedAction == "uninstall", true, danger, true, delegate { selectedAction = "uninstall"; RenderStep(); });
        } else if (stepIndex == 1) {
            if (selectedAction == "cleanup") {
                stepTitleLabel.Text = "选择要清理的项目";
                stepSubLabel.Text = "不会删除世界记录、成员配置或项目源码";
                AddCardOption(stack, cw, "删除上一版备份 previous.exe（" + FormatBytes(prevBytes) + "）", "释放回退空间，建议确认新版稳定运行后再删除。", hasPrevious && cleanPrev, hasPrevious, textPrimary, false, delegate { cleanPrev = !cleanPrev; RenderStep(); });
                AddCardOption(stack, cw, "清理传输块缓存与旧更新包（" + FormatBytes(cacheBytes + updateBytes) + "）", "不影响任何历史记录或项目文件。", cleanCache, true, textPrimary, false, delegate { cleanCache = !cleanCache; RenderStep(); });
                AddCardOption(stack, cw, "清理陈旧安装/运行临时文件（" + FormatBytes(tempBytes) + "）", "清理异常退出后滞留的临时文件。", cleanTemp, true, textPrimary, false, delegate { cleanTemp = !cleanTemp; RenderStep(); });
            } else if (selectedAction == "uninstall") {
                stepTitleLabel.Text = "确认卸载选项";
                stepSubLabel.Text = "请选择卸载时如何处理本地数据目录";
                AddCardOption(stack, cw, "仅卸载程序（推荐）", "保留世界、项目与历史记录（" + FormatBytes(dataBytes) + "）。", uninstallMode == 0, true, textPrimary, true, delegate { uninstallMode = 0; RenderStep(); });
                AddCardOption(stack, cw, "卸载并清理缓存与临时残余", "释放缓存/旧更新包（" + FormatBytes(cacheBytes + updateBytes + tempBytes) + "），保留项目数据。", uninstallMode == 1, true, textPrimary, true, delegate { uninstallMode = 1; RenderStep(); });
                AddCardOption(stack, cw, "彻底卸载并删除全部数据（不可恢复）", "永久删除 " + DefaultData + " 及全部本地数据。", uninstallMode == 2, true, danger, true, delegate { uninstallMode = 2; RenderStep(); });
            } else if (selectedAction == "rollback") {
                stepTitleLabel.Text = "确认回退版本";
                stepSubLabel.Text = "仅交换程序文件，世界与项目数据不会回退";
                var info = MakeLabel("即将切换到 previous.exe（" + FormatBytes(prevBytes) + "），请先退出正在运行的工作室。", 9.4f, false, textPrimary);
                info.MaximumSize = new Size(cw, 0);
                stack.Controls.Add(info);
            } else {
                stepTitleLabel.Text = "确认升级 / 修复";
                stepSubLabel.Text = "请确保工作室已完全退出";
                var info = MakeLabel("将原子更新程序目录：" + targetDir + "\r\n仅保留 1 份上一版备份，并自动清理过期临时残余。", 9.3f, false, textPrimary);
                info.MaximumSize = new Size(cw, 0);
                stack.Controls.Add(info);
                if (switchingExists) {
                    var warn = MakeLabel("检测到上次中断留下的 .switching 目录，执行时将尝试校验恢复。", 9f, true, danger);
                    warn.Margin = new Padding(0, 12, 0, 0);
                    stack.Controls.Add(warn);
                }
            }
        } else if (stepIndex == 2) {
            RenderProgressView(stack, cw, selectedAction == "uninstall" ? "正在卸载并清理…" : selectedAction == "cleanup" ? "正在清理冗余文件…" : selectedAction == "rollback" ? "正在回退版本…" : "正在升级 AgentRelay Office…");
        } else {
            RenderFinishView(stack, cw);
        }
    }

    void RenderProgressView(FlowLayoutPanel stack, int cw, string caption) {
        stepTitleLabel.Text = caption;
        stepSubLabel.Text = "完成前请勿关闭此窗口";

        var status = MakeLabel("正在校验并执行操作，请稍候…", 9.3f, false, textPrimary);
        status.Margin = new Padding(0, 8, 0, 12);
        stack.Controls.Add(status);

        progressBar = new ModernProgressBar(trackBg, accent) {
            Width = cw,
            Height = 8,
            Margin = new Padding(0, 0, 0, 16)
        };
        progressBar.Start();
        stack.Controls.Add(progressBar);

        var showLog = new CheckBox {
            Text = "显示详细日志",
            AutoSize = true,
            ForeColor = textMuted,
            Margin = new Padding(0, 0, 0, 8)
        };
        logTextBox = new TextBox {
            Width = cw,
            Height = 148,
            Multiline = true,
            ReadOnly = true,
            ScrollBars = ScrollBars.Vertical,
            Visible = false,
            BackColor = inputBg,
            ForeColor = textPrimary,
            BorderStyle = BorderStyle.FixedSingle,
            Font = new Font("Consolas", 8.5f),
            Text = logBuffer
        };
        showLog.CheckedChanged += delegate { logTextBox.Visible = showLog.Checked; };
        stack.Controls.Add(showLog);
        stack.Controls.Add(logTextBox);
    }

    void RenderFinishView(FlowLayoutPanel stack, int cw) {
        if (progressBar != null) progressBar.Stop();
        string appExe = Path.Combine(targetDir, "AgentRelayOffice.exe");
        bool canLaunch = completedOk && File.Exists(appExe) && selectedAction != "uninstall";

        stepTitleLabel.Text = completedOk ? "操作已完成" : "操作未完成";
        stepSubLabel.Text = completedOk ? "所有步骤已自动核验" : "请确认工作室已关闭后重试";

        var msg = MakeLabel(finalMessage, 9.4f, false, completedOk ? textPrimary : danger);
        msg.MaximumSize = new Size(cw - 32, 0);
        stack.Controls.Add(MakeCard(msg, new Padding(16, 14, 16, 14), cw, 56));

        if (canLaunch) {
            var launchCheck = new CheckBox {
                Text = "完成后立即启动 AgentRelay Office",
                Checked = launchAfter,
                AutoSize = true,
                ForeColor = textPrimary,
                Font = new Font("Microsoft YaHei UI", 9.5f, FontStyle.Bold),
                Margin = new Padding(0, 8, 0, 0)
            };
            launchCheck.CheckedChanged += delegate { launchAfter = launchCheck.Checked; };
            stack.Controls.Add(launchCheck);
        }
    }

    async void ExecuteCurrentAction() {
        if (working) return;
        working = true;
        logBuffer = "";
        completedOk = false;
        stepIndex = stepTitles.Length - 2;
        RenderStep();

        string target, data;
        try {
            target = Path.GetFullPath(targetDir).TrimEnd('\\');
            data = Path.GetFullPath(DefaultData).TrimEnd('\\');
        } catch (Exception ex) {
            finalMessage = "路径无效：" + ex.Message;
            working = false; stepIndex = stepTitles.Length - 1; RenderStep(); return;
        }
        if (target.Contains("\"") || data.Contains("\"")) {
            finalMessage = "路径不能包含双引号。";
            working = false; stepIndex = stepTitles.Length - 1; RenderStep(); return;
        }

        try {
            bool ok = await Task.Run(delegate {
                string outText;
                if (selectedAction == "cleanup") {
                    bool allOk = true;
                    if (cleanPrev && hasPrevious) {
                        AppendLog("> 清理上一版备份 previous.exe…");
                        allOk &= RunPayload("cleanup --mode previous --target \"" + target + "\"", AppendLog, out outText) == 0;
                    }
                    if (cleanCache) {
                        AppendLog("> 清理传输缓存与旧更新包…");
                        allOk &= RunPayload("cleanup --mode cache --data \"" + data + "\"", AppendLog, out outText) == 0;
                    }
                    if (cleanTemp) {
                        AppendLog("> 清理陈旧临时文件…");
                        allOk &= RunPayload("cleanup --mode temp --target \"" + target + "\"", AppendLog, out outText) == 0;
                    }
                    return allOk;
                }
                string args = selectedAction + " --target \"" + target + "\" --data \"" + data + "\"";
                if (selectedAction == "install" && createShortcut) args += " --shortcut";
                if (selectedAction == "uninstall") {
                    if (uninstallMode == 2) args += " --purge-data";
                    else if (uninstallMode == 1) args += " --purge-cache";
                }
                AppendLog("> 执行：" + selectedAction);
                int rc = RunPayload(args, AppendLog, out outText);
                AppendLog("> 退出码：" + rc);
                return rc == 0;
            });

            completedOk = ok;
            if (ok) {
                if (selectedAction == "uninstall") {
                    finalMessage = uninstallMode == 2
                        ? "应用与全部本地数据已彻底移除。"
                        : uninstallMode == 1
                            ? "应用已卸载，缓存与临时残余已清理，项目数据已保留。"
                            : "应用已卸载，世界与项目数据已保留在：" + DefaultData;
                } else if (selectedAction == "cleanup") {
                    finalMessage = "选定的备份、缓存与陈旧临时文件已清理完成。";
                } else if (selectedAction == "rollback") {
                    finalMessage = "已成功回退到上一版应用，世界数据未受影响。";
                } else {
                    finalMessage = "安装完成！启动后可在控制台获取本地 owner.json 令牌并进入全新的 3D 工作台。";
                }
            } else {
                string tail = string.IsNullOrWhiteSpace(logBuffer) ? "" : "\r\n详情：" + logBuffer.Trim();
                if (tail.Length > 260) tail = "\r\n详情：" + tail.Substring(tail.Length - 240);
                finalMessage = "操作未完成，请先退出运行中的工作室并确认目录未被外部修改。" + tail;
            }
        } catch (Exception ex) {
            completedOk = false;
            finalMessage = "操作异常：" + ex.Message;
            AppendLog("ERROR: " + ex.Message);
        } finally {
            working = false;
            stepIndex = stepTitles.Length - 1;
            RenderStep();
        }
    }

    void OnNext() {
        if (working) return;
        int maxIdx = stepTitles.Length - 1;
        if (stepIndex == maxIdx) {
            string appExe = Path.Combine(targetDir, "AgentRelayOffice.exe");
            if (completedOk && launchAfter && selectedAction != "uninstall" && File.Exists(appExe)) {
                try {
                    Process.Start(new ProcessStartInfo(appExe) {
                        UseShellExecute = false,
                        WorkingDirectory = targetDir
                    });
                } catch { }
            }
            Close();
            return;
        }
        if (stepIndex == maxIdx - 2) {
            if (maintenanceMode && selectedAction == "uninstall" && uninstallMode == 2) {
                var confirm = MessageBox.Show(
                    "确定要永久删除全部世界、项目与历史记录吗？\n目录：" + DefaultData,
                    "二次确认", MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2);
                if (confirm != DialogResult.Yes) return;
            }
            ExecuteCurrentAction();
            return;
        }
        stepIndex++;
        RenderStep();
    }

    void DrawSidebar(object sender, PaintEventArgs e) {
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        using (var bg = new SolidBrush(sidebarBg)) {
            g.FillRectangle(bg, sidebarPanel.ClientRectangle);
        }
        var centerFmt = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Center };
        // Electric indigo logo pill
        using (var badge = new SolidBrush(accent)) {
            g.FillEllipse(badge, 24, 24, 34, 34);
        }
        using (var f = new Font("Segoe UI", 12.5f, FontStyle.Bold))
        using (var wb = new SolidBrush(Color.White)) {
            g.DrawString("◈", f, wb, new RectangleF(24, 23, 34, 34), centerFmt);
        }
        using (var tf = new Font("Segoe UI", 13.5f, FontStyle.Bold))
        using (var tb = new SolidBrush(sidebarText)) {
            g.DrawString("AgentRelay", tf, tb, 68, 22);
        }
        using (var vf = new Font("Segoe UI", 8.2f))
        using (var vb = new SolidBrush(sidebarMuted)) {
            g.DrawString("Office · " + AppVersion, vf, vb, 69, 45);
        }
        using (var lp = new Pen(sidebarLine, 1)) {
            g.DrawLine(lp, 24, 78, sidebarPanel.Width - 24, 78);
        }

        if (stepTitles != null) {
            int y = 104;
            for (int i = 0; i < stepTitles.Length; i++) {
                bool active = (i == stepIndex);
                bool done = (i < stepIndex);
                Color dotColor = done ? success : (active ? accent : sidebarLine);
                using (var cb = new SolidBrush(dotColor)) {
                    g.FillEllipse(cb, 26, y + 2, 22, 22);
                }
                if (!done && !active) {
                    using (var pen = new Pen(Color.FromArgb(71, 85, 105), 1)) {
                        g.DrawEllipse(pen, 26, y + 2, 22, 22);
                    }
                }
                string mark = done ? "✓" : (i + 1).ToString();
                using (var mf = new Font("Microsoft YaHei UI", 8.0f, FontStyle.Bold))
                using (var mb = new SolidBrush(done || active ? Color.White : sidebarMuted)) {
                    g.DrawString(mark, mf, mb, new RectangleF(26, y + 2, 22, 22), centerFmt);
                }
                using (var sf = new Font("Microsoft YaHei UI", 9.3f, active ? FontStyle.Bold : FontStyle.Regular))
                using (var sb = new SolidBrush(active ? sidebarText : (done ? Color.FromArgb(203, 213, 225) : sidebarMuted))) {
                    g.DrawString(stepTitles[i], sf, sb, 58, y + 3);
                }
                y += 44;
            }
        }
        centerFmt.Dispose();

        using (var ff = new Font("Microsoft YaHei UI", 8f))
        using (var fb = new SolidBrush(sidebarMuted)) {
            g.DrawString("仅限当前用户安装\r\n干净升级 · 零系统残留", ff, fb, 24, sidebarPanel.Height - 54);
        }
    }

    OfficeSetup() {
        isDark = DetectDarkTheme();
        surfaceBg = isDark ? Color.FromArgb(11, 14, 20) : Color.FromArgb(243, 244, 248);
        cardBg = isDark ? Color.FromArgb(20, 26, 38) : Color.White;
        borderCol = isDark ? Color.FromArgb(42, 52, 72) : Color.FromArgb(226, 232, 240);
        textPrimary = isDark ? Color.FromArgb(241, 245, 249) : Color.FromArgb(15, 23, 42);
        textMuted = isDark ? Color.FromArgb(148, 163, 184) : Color.FromArgb(100, 116, 139);
        inputBg = isDark ? Color.FromArgb(15, 20, 30) : Color.FromArgb(248, 250, 252);
        trackBg = isDark ? Color.FromArgb(30, 41, 59) : Color.FromArgb(226, 232, 240);

        Text = "AgentRelay Office · 安装向导";
        Font = new Font("Microsoft YaHei UI", 9.5f);
        ForeColor = textPrimary;
        BackColor = surfaceBg;
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        AutoScaleMode = AutoScaleMode.Font;
        ClientSize = new Size(780, 500);

        // Two-column TableLayoutPanel guarantees ZERO overlap between sidebar and right shell!
        var rootGrid = new TableLayoutPanel {
            Dock = DockStyle.Fill,
            ColumnCount = 2,
            RowCount = 1,
            Margin = new Padding(0),
            Padding = new Padding(0),
            BackColor = surfaceBg
        };
        rootGrid.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 224f));
        rootGrid.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
        rootGrid.RowStyles.Add(new RowStyle(SizeType.Percent, 100f));
        Controls.Add(rootGrid);

        sidebarPanel = new Panel { Dock = DockStyle.Fill, Margin = new Padding(0) };
        sidebarPanel.Paint += DrawSidebar;
        rootGrid.Controls.Add(sidebarPanel, 0, 0);

        var rightGrid = new TableLayoutPanel {
            Dock = DockStyle.Fill,
            ColumnCount = 1,
            RowCount = 3,
            Margin = new Padding(0),
            Padding = new Padding(0),
            BackColor = surfaceBg
        };
        rightGrid.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
        rightGrid.RowStyles.Add(new RowStyle(SizeType.Absolute, 84f));
        rightGrid.RowStyles.Add(new RowStyle(SizeType.Percent, 100f));
        rightGrid.RowStyles.Add(new RowStyle(SizeType.Absolute, 68f));
        rootGrid.Controls.Add(rightGrid, 1, 0);

        var header = new Panel { Dock = DockStyle.Fill, Margin = new Padding(0), BackColor = surfaceBg };
        stepTitleLabel = new Label {
            Location = new Point(28, 22), AutoSize = true,
            Font = new Font("Microsoft YaHei UI", 14.5f, FontStyle.Bold), ForeColor = textPrimary
        };
        stepSubLabel = new Label {
            Location = new Point(29, 53), AutoSize = true,
            Font = new Font("Microsoft YaHei UI", 8.8f), ForeColor = textMuted
        };
        header.Controls.Add(stepTitleLabel);
        header.Controls.Add(stepSubLabel);
        header.Paint += delegate(object s, PaintEventArgs e) {
            using (var pen = new Pen(borderCol, 1)) {
                e.Graphics.DrawLine(pen, 28, header.Height - 1, header.Width - 28, header.Height - 1);
            }
        };
        rightGrid.Controls.Add(header, 0, 0);

        contentHost = new Panel { Dock = DockStyle.Fill, Margin = new Padding(0), BackColor = surfaceBg };
        rightGrid.Controls.Add(contentHost, 0, 1);

        var footer = new FlowLayoutPanel {
            Dock = DockStyle.Fill,
            FlowDirection = FlowDirection.RightToLeft,
            WrapContents = false,
            Padding = new Padding(28, 16, 28, 14),
            Margin = new Padding(0),
            BackColor = surfaceBg
        };
        footer.Paint += delegate(object s, PaintEventArgs e) {
            using (var pen = new Pen(borderCol, 1)) {
                e.Graphics.DrawLine(pen, 0, 0, footer.Width, 0);
            }
        };
        cancelBtn = MakeButton("取消", false, false);
        cancelBtn.Click += delegate { if (!working) Close(); };
        nextBtn = MakeButton("下一步", true, false);
        nextBtn.Click += delegate { OnNext(); };
        backBtn = MakeButton("上一步", false, false);
        backBtn.Click += delegate { if (!working && stepIndex > 0) { stepIndex--; RenderStep(); } };
        footer.Controls.Add(cancelBtn);
        footer.Controls.Add(nextBtn);
        footer.Controls.Add(backBtn);
        rightGrid.Controls.Add(footer, 0, 2);

        FormClosing += delegate(object s, FormClosingEventArgs e) { if (working) e.Cancel = true; };

        RefreshStorageSnapshot();
        selectedAction = "install";
        stepIndex = 0;
        RenderStep();
    }

    [STAThread]
    static int Main(string[] args) {
        if (args.Length != 0) {
            if (args.Length == 3 && args[1] == "--target" && Path.IsPathRooted(args[2])) {
                try { return Run(args[0], args[2]); } catch { return 1; }
            }
            string cmd = string.Join(" ", args);
            string ignored;
            try { return RunPayload(cmd, null, out ignored); } catch { return 1; }
        }
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new OfficeSetup());
        return 0;
    }
}
