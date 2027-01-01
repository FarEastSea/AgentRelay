// Modern per-user Setup Wizard for AgentRelay Office.
// Compiled with .NET Framework 4.x csc.exe (C# 5 compatible).
// The embedded OfficePayload owns verification, atomic upgrades, rollback, cleanup and removal.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Win32;

class OfficeSetup : Form {
    const string AppVersion = "0.2.0-preview";
    static readonly string DefaultTarget = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "Programs", "AgentRelayOffice");
    static readonly string DefaultData = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
        ".agentrelay-office");

    // Theme palette (adapts automatically to Windows Light / Dark mode)
    readonly bool isDark;
    readonly Color sidebarBg = Color.FromArgb(22, 59, 54);
    readonly Color sidebarText = Color.FromArgb(237, 255, 242);
    readonly Color sidebarMuted = Color.FromArgb(156, 198, 187);
    readonly Color accent = Color.FromArgb(33, 132, 120);
    readonly Color accentHover = Color.FromArgb(20, 100, 83);
    readonly Color danger = Color.FromArgb(196, 75, 55);
    readonly Color surfaceBg;
    readonly Color cardBg;
    readonly Color borderCol;
    readonly Color textPrimary;
    readonly Color textMuted;
    readonly Color inputBg;

    // Wizard state
    string targetDir = DefaultTarget;
    bool maintenanceMode;
    bool hasPrevious;
    bool switchingExists;
    long appBytes, prevBytes, dataBytes, cacheBytes, updateBytes, tempBytes;

    // Chosen action: "install", "rollback", "cleanup", "uninstall"
    string selectedAction = "install";
    bool createShortcut;
    bool cleanPrev = true;
    bool cleanCache = true;
    bool cleanTemp = true;
    int uninstallMode; // 0 keep data, 1 clean cache, 2 wipe all
    bool launchAfter = true;

    int stepIndex;
    string[] stepTitles;
    bool working;
    bool completedOk;
    string finalMessage = "";
    string logBuffer = "";

    // Shell controls
    Panel sidebarPanel;
    Panel headerPanel;
    Panel contentPanel;
    Panel footerPanel;
    Label stepTitleLabel;
    Label stepSubLabel;
    Button backBtn;
    Button nextBtn;
    Button cancelBtn;
    ProgressBar progressBar;
    Label progressStatusLabel;
    TextBox logTextBox;
    CheckBox showLogCheck;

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
            AutoSize = false,
            Size = new Size(104, 34),
            FlatStyle = FlatStyle.Flat,
            Font = new Font("Microsoft YaHei UI", 9.5f, primary ? FontStyle.Bold : FontStyle.Regular),
            Cursor = Cursors.Hand
        };
        b.FlatAppearance.BorderSize = primary ? 0 : 1;
        if (isDanger) {
            b.BackColor = danger;
            b.ForeColor = Color.White;
            b.FlatAppearance.BorderColor = danger;
        } else if (primary) {
            b.BackColor = accent;
            b.ForeColor = Color.White;
            b.FlatAppearance.MouseOverBackColor = accentHover;
        } else {
            b.BackColor = cardBg;
            b.ForeColor = textPrimary;
            b.FlatAppearance.BorderColor = borderCol;
        }
        return b;
    }

    Label MakeText(string text, float size, bool bold, Color color, int width) {
        return new Label {
            Text = text,
            Font = new Font("Microsoft YaHei UI", size, bold ? FontStyle.Bold : FontStyle.Regular),
            ForeColor = color,
            AutoSize = true,
            MaximumSize = new Size(width, 0)
        };
    }

    Panel MakeCard(int x, int y, int w, int h) {
        var p = new Panel {
            Location = new Point(x, y),
            Size = new Size(w, h),
            BackColor = cardBg
        };
        p.Paint += delegate(object s, PaintEventArgs e) {
            using (var pen = new Pen(borderCol, 1)) {
                e.Graphics.DrawRectangle(pen, 0, 0, p.Width - 1, p.Height - 1);
            }
        };
        return p;
    }

    void BuildStepTitles() {
        if (maintenanceMode) {
            stepTitles = new string[] { "选择维护操作", "确认与空间", "正在执行", "完成" };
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
        contentPanel.SuspendLayout();
        contentPanel.Controls.Clear();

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

        if (maintenanceMode) RenderMaintenanceStep();
        else RenderFreshStep();

        contentPanel.ResumeLayout();
    }

    void RenderFreshStep() {
        int cw = contentPanel.ClientSize.Width - 48;
        if (stepIndex == 0) {
            stepTitleLabel.Text = "欢迎安装 AgentRelay Office";
            stepSubLabel.Text = "本地优先的 AI 团队协作工作室与 3D 电子社区";
            var intro = MakeText(
                "本向导将仅在当前用户目录下安装 AgentRelay Office，不写入系统服务、开机启动项或注册表。\r\n\r\n" +
                "• 内置隔离运行环境与 Web 3D 工作台\r\n" +
                "• 升级仅保留 1 份上一版以便回退，自动清理陈旧临时文件\r\n" +
                "• 卸载可自由选择保留数据、仅清缓存或彻底移除\r\n\r\n" +
                "注意：当前为开发预览版（未代码签名），仅用于可信本地环境。",
                9.5f, false, textPrimary, cw);
            intro.Location = new Point(24, 18);
            contentPanel.Controls.Add(intro);
        } else if (stepIndex == 1) {
            stepTitleLabel.Text = "选择安装位置";
            stepSubLabel.Text = "建议使用默认路径，升级与卸载会自动校验目录完整性";

            var pathLabel = MakeText("安装目录", 9.5f, true, textPrimary, cw);
            pathLabel.Location = new Point(24, 18);
            contentPanel.Controls.Add(pathLabel);

            var pathBox = new TextBox {
                Location = new Point(24, 44),
                Size = new Size(cw - 94, 28),
                Text = targetDir,
                BackColor = inputBg,
                ForeColor = textPrimary,
                BorderStyle = BorderStyle.FixedSingle
            };
            pathBox.TextChanged += delegate { targetDir = pathBox.Text.Trim(); };
            contentPanel.Controls.Add(pathBox);

            var browseBtn = MakeButton("浏览…", false, false);
            browseBtn.Size = new Size(84, 28);
            browseBtn.Location = new Point(24 + cw - 84, 43);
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
            contentPanel.Controls.Add(browseBtn);

            string spaceNote = "目标盘空间充足检测";
            try {
                string root = Path.GetPathRoot(Path.GetFullPath(targetDir));
                var drive = new DriveInfo(root);
                spaceNote = "目标磁盘 (" + root + ") 可用空间：" + FormatBytes(drive.AvailableFreeSpace);
            } catch { }
            var spaceLabel = MakeText(spaceNote, 8.8f, false, textMuted, cw);
            spaceLabel.Location = new Point(24, 80);
            contentPanel.Controls.Add(spaceLabel);

            var card = MakeCard(24, 118, cw, 74);
            var shortcutCheck = new CheckBox {
                Location = new Point(16, 16),
                Size = new Size(cw - 32, 24),
                Text = "在桌面创建 AgentRelay Office 快捷方式（卸载时会自动清理）",
                Checked = createShortcut,
                ForeColor = textPrimary,
                Font = new Font("Microsoft YaHei UI", 9.2f)
            };
            shortcutCheck.CheckedChanged += delegate { createShortcut = shortcutCheck.Checked; };
            card.Controls.Add(shortcutCheck);

            var tip = MakeText("不会创建开始菜单项、后台服务或开机自启。", 8.5f, false, textMuted, cw - 32);
            tip.Location = new Point(36, 44);
            card.Controls.Add(tip);
            contentPanel.Controls.Add(card);
        } else if (stepIndex == 2) {
            stepTitleLabel.Text = "运行与登录须知";
            stepSubLabel.Text = "无需在安装器中输入账号密码或 API Key";

            var card = MakeCard(24, 18, cw, 198);
            var t1 = MakeText("1. 本地访问令牌", 9.5f, true, textPrimary, cw - 32);
            t1.Location = new Point(16, 16);
            card.Controls.Add(t1);
            var d1 = MakeText("首次启动工作室后，程序会在控制台显示并保存本地 owner.json 令牌，用于浏览器登录工作台。", 8.8f, false, textMuted, cw - 32);
            d1.Location = new Point(16, 38);
            card.Controls.Add(d1);

            var t2 = MakeText("2. 接入 AI 成员", 9.5f, true, textPrimary, cw - 32);
            t2.Location = new Point(16, 82);
            card.Controls.Add(t2);
            var d2 = MakeText("平台直接调用本机已登录的官方 CLI（Codex / Antigravity / WorkBuddy），不存储你的云端凭据。", 8.8f, false, textMuted, cw - 32);
            d2.Location = new Point(16, 104);
            card.Controls.Add(d2);

            var t3 = MakeText("3. 数据目录与控制", 9.5f, true, textPrimary, cw - 32);
            t3.Location = new Point(16, 148);
            card.Controls.Add(t3);
            var d3 = MakeText("世界与项目数据默认存放在：" + DefaultData, 8.8f, false, textMuted, cw - 32);
            d3.Location = new Point(16, 170);
            card.Controls.Add(d3);

            contentPanel.Controls.Add(card);
        } else if (stepIndex == 3) {
            RenderProgressView("正在核验并安装 AgentRelay Office…");
        } else {
            RenderFinishView();
        }
    }

    void RenderMaintenanceStep() {
        int cw = contentPanel.ClientSize.Width - 48;
        if (stepIndex == 0) {
            stepTitleLabel.Text = "检测到已安装版本";
            stepSubLabel.Text = "目录：" + targetDir;

            var summaryCard = MakeCard(24, 14, cw, 54);
            string summary = string.Format(
                "程序：{0}   ·   上一版备份：{1}   ·   数据目录：{2}（可清缓存/更新包：{3}）",
                FormatBytes(appBytes),
                hasPrevious ? FormatBytes(prevBytes) : "无",
                FormatBytes(dataBytes),
                FormatBytes(cacheBytes + updateBytes + tempBytes));
            var sumLabel = MakeText(summary, 8.7f, false, textMuted, cw - 24);
            sumLabel.Location = new Point(12, 18);
            summaryCard.Controls.Add(sumLabel);
            contentPanel.Controls.Add(summaryCard);

            int y = 80;
            Action<string, string, string, bool> addOption = delegate(string key, string title, string desc, bool enabled) {
                var card = MakeCard(24, y, cw, 50);
                var rb = new RadioButton {
                    Location = new Point(14, 7),
                    Size = new Size(cw - 28, 20),
                    Text = title,
                    Checked = (selectedAction == key),
                    Enabled = enabled,
                    ForeColor = enabled ? textPrimary : textMuted,
                    Font = new Font("Microsoft YaHei UI", 9.3f, FontStyle.Bold)
                };
                rb.CheckedChanged += delegate { if (rb.Checked) selectedAction = key; };
                var sub = MakeText(desc, 8.2f, false, textMuted, cw - 40);
                sub.Location = new Point(32, 27);
                card.Controls.Add(rb);
                card.Controls.Add(sub);
                contentPanel.Controls.Add(card);
                y += 58;
            };

            addOption("install", "升级 / 修复到当前安装包", "原子替换程序文件并保留 1 份上一版，世界数据完整保留。", true);
            addOption("rollback", "回退到上一版", hasPrevious ? "切换回上次升级前保存的 previous.exe。" : "当前没有可用的上一版备份。", hasPrevious);
            addOption("cleanup", "空间清理与残留维护", "释放上一版备份、传输缓存、过期更新包与陈旧临时文件。", true);
            addOption("uninstall", "卸载 AgentRelay Office", "可选择保留世界数据、仅清缓存或彻底删除所有本地数据。", true);
        } else if (stepIndex == 1) {
            if (selectedAction == "install") {
                stepTitleLabel.Text = "确认升级 / 修复";
                stepSubLabel.Text = "请确保 AgentRelay Office 已完全退出后再继续";
                var info = MakeText(
                    "目标目录：" + targetDir + "\r\n\r\n" +
                    "• 升级前会将当前程序保存为唯一的 previous.exe，不会无限堆积备份\r\n" +
                    "• 自动清理超过 1 小时的安装器临时残余文件\r\n" +
                    "• 世界数据目录（" + DefaultData + "）不会被改动",
                    9.3f, false, textPrimary, cw);
                info.Location = new Point(24, 22);
                contentPanel.Controls.Add(info);
                if (switchingExists) {
                    var warn = MakeText("提示：检测到上次中断留下的 .switching 目录，执行时会尝试校验恢复。", 9f, true, danger, cw);
                    warn.Location = new Point(24, 150);
                    contentPanel.Controls.Add(warn);
                }
            } else if (selectedAction == "rollback") {
                stepTitleLabel.Text = "确认回退版本";
                stepSubLabel.Text = "仅交换程序文件，世界与项目数据不会回退";
                var info = MakeText(
                    "将把 " + targetDir + " 切换回 previous.exe（大小 " + FormatBytes(prevBytes) + "）。\r\n\r\n请先关闭正在运行的工作室窗口。",
                    9.3f, false, textPrimary, cw);
                info.Location = new Point(24, 22);
                contentPanel.Controls.Add(info);
            } else if (selectedAction == "cleanup") {
                stepTitleLabel.Text = "选择要清理的项目";
                stepSubLabel.Text = "不会删除世界记录、成员配置或项目源码";
                var card = MakeCard(24, 18, cw, 160);

                var cPrev = new CheckBox {
                    Location = new Point(16, 18), Size = new Size(cw - 32, 24),
                    Text = "删除上一版回退备份 previous.exe（" + FormatBytes(prevBytes) + "）",
                    Enabled = hasPrevious, Checked = hasPrevious && cleanPrev, ForeColor = textPrimary
                };
                cPrev.CheckedChanged += delegate { cleanPrev = cPrev.Checked; };

                var cCache = new CheckBox {
                    Location = new Point(16, 56), Size = new Size(cw - 32, 24),
                    Text = "清理传输块缓存与已下载更新包（" + FormatBytes(cacheBytes + updateBytes) + "）",
                    Checked = cleanCache, ForeColor = textPrimary
                };
                cCache.CheckedChanged += delegate { cleanCache = cCache.Checked; };

                var cTemp = new CheckBox {
                    Location = new Point(16, 94), Size = new Size(cw - 32, 24),
                    Text = "清理陈旧安装/运行临时文件（" + FormatBytes(tempBytes) + "）",
                    Checked = cleanTemp, ForeColor = textPrimary
                };
                cTemp.CheckedChanged += delegate { cleanTemp = cTemp.Checked; };

                var hint = MakeText("建议保留至少 1 天回退机会后再删除 previous.exe。", 8.4f, false, textMuted, cw - 32);
                hint.Location = new Point(16, 128);

                card.Controls.Add(cPrev); card.Controls.Add(cCache); card.Controls.Add(cTemp); card.Controls.Add(hint);
                contentPanel.Controls.Add(card);
            } else {
                stepTitleLabel.Text = "卸载选项";
                stepSubLabel.Text = "请确认卸载时对本地数据的处理方式";
                int y = 20;
                Action<int, string, string, Color> addUn = delegate(int mode, string title, string desc, Color col) {
                    var card = MakeCard(24, y, cw, 58);
                    var rb = new RadioButton {
                        Location = new Point(14, 8), Size = new Size(cw - 28, 22),
                        Text = title, Checked = (uninstallMode == mode),
                        ForeColor = col, Font = new Font("Microsoft YaHei UI", 9.3f, FontStyle.Bold)
                    };
                    rb.CheckedChanged += delegate { if (rb.Checked) uninstallMode = mode; };
                    var sub = MakeText(desc, 8.3f, false, textMuted, cw - 40);
                    sub.Location = new Point(32, 30);
                    card.Controls.Add(rb); card.Controls.Add(sub);
                    contentPanel.Controls.Add(card);
                    y += 68;
                };
                addUn(0, "仅卸载程序（推荐）", "移除应用与快捷方式，保留所有世界、项目与历史记录（" + FormatBytes(dataBytes) + "）。", textPrimary);
                addUn(1, "卸载程序并清理缓存/临时文件", "额外释放缓存与旧更新包（" + FormatBytes(cacheBytes + updateBytes + tempBytes) + "），保留项目数据。", textPrimary);
                addUn(2, "完全卸载并删除全部本地数据（不可恢复）", "彻底删除 " + DefaultData + " 及全部临时残余。", danger);
            }
        } else if (stepIndex == 2) {
            string msg = selectedAction == "uninstall" ? "正在卸载并清理选定残留…" :
                         selectedAction == "cleanup" ? "正在执行空间清理…" :
                         selectedAction == "rollback" ? "正在回退到上一版…" : "正在升级 AgentRelay Office…";
            RenderProgressView(msg);
        } else {
            RenderFinishView();
        }
    }

    void RenderProgressView(string caption) {
        int cw = contentPanel.ClientSize.Width - 48;
        stepTitleLabel.Text = caption;
        stepSubLabel.Text = "操作完成前请勿强行关闭此窗口";

        progressStatusLabel = MakeText("正在准备执行…", 9.5f, false, textPrimary, cw);
        progressStatusLabel.Location = new Point(24, 24);
        contentPanel.Controls.Add(progressStatusLabel);

        progressBar = new ProgressBar {
            Location = new Point(24, 52),
            Size = new Size(cw, 18),
            Style = ProgressBarStyle.Marquee,
            MarqueeAnimationSpeed = 28
        };
        contentPanel.Controls.Add(progressBar);

        showLogCheck = new CheckBox {
            Location = new Point(24, 86),
            Size = new Size(180, 22),
            Text = "查看详细日志",
            Checked = false,
            ForeColor = textMuted
        };
        logTextBox = new TextBox {
            Location = new Point(24, 114),
            Size = new Size(cw, 150),
            Multiline = true,
            ReadOnly = true,
            ScrollBars = ScrollBars.Vertical,
            Visible = false,
            BackColor = inputBg,
            ForeColor = textPrimary,
            Font = new Font("Consolas", 8.5f),
            Text = logBuffer
        };
        showLogCheck.CheckedChanged += delegate { logTextBox.Visible = showLogCheck.Checked; };
        contentPanel.Controls.Add(showLogCheck);
        contentPanel.Controls.Add(logTextBox);
    }

    void RenderFinishView() {
        int cw = contentPanel.ClientSize.Width - 48;
        string appExe = Path.Combine(targetDir, "AgentRelayOffice.exe");
        bool canLaunch = completedOk && File.Exists(appExe) && selectedAction != "uninstall";

        stepTitleLabel.Text = completedOk ? "操作已完成" : "操作未完成";
        stepSubLabel.Text = completedOk ? "所有步骤已结束并自动核验" : "请查看日志或确认程序已关闭后重试";

        var card = MakeCard(24, 18, cw, 110);
        var msgLabel = MakeText(finalMessage, 9.5f, false, completedOk ? textPrimary : danger, cw - 32);
        msgLabel.Location = new Point(16, 18);
        card.Controls.Add(msgLabel);
        contentPanel.Controls.Add(card);

        if (canLaunch) {
            var launchCheck = new CheckBox {
                Location = new Point(24, 146),
                Size = new Size(cw, 24),
                Text = "完成后立即启动 AgentRelay Office",
                Checked = launchAfter,
                ForeColor = textPrimary,
                Font = new Font("Microsoft YaHei UI", 9.5f, FontStyle.Bold)
            };
            launchCheck.CheckedChanged += delegate { launchAfter = launchCheck.Checked; };
            contentPanel.Controls.Add(launchCheck);
        }
    }

    async void ExecuteCurrentAction() {
        if (working) return;
        working = true;
        logBuffer = "";
        completedOk = false;
        stepIndex = stepTitles.Length - 2;
        RenderStep();

        string target = "";
        string data = "";
        try {
            target = Path.GetFullPath(targetDir).TrimEnd('\\');
            data = Path.GetFullPath(DefaultData).TrimEnd('\\');
        } catch (Exception ex) {
            finalMessage = "路径无效：" + ex.Message;
            working = false;
            stepIndex = stepTitles.Length - 1;
            RenderStep();
            return;
        }

        if (target.Contains("\"") || data.Contains("\"")) {
            finalMessage = "路径不能包含双引号。";
            working = false;
            stepIndex = stepTitles.Length - 1;
            RenderStep();
            return;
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
                        ? "应用与全部本地数据已彻底清除。"
                        : uninstallMode == 1
                            ? "应用已卸载，缓存与临时残余已清理，项目数据已保留。"
                            : "应用已卸载，世界与项目数据已保留在：" + DefaultData;
                } else if (selectedAction == "cleanup") {
                    finalMessage = "选定的备份、缓存与陈旧临时文件已清理完成。";
                } else if (selectedAction == "rollback") {
                    finalMessage = "已成功回退到上一版应用，世界数据未受影响。";
                } else {
                    finalMessage = "安装已完成！点击“完成”即可启动工作室，并在控制台获取 owner.json 本地令牌。";
                }
            } else {
                finalMessage = "操作未完成。请先退出正在运行的 AgentRelay Office，确认目录未被外部修改后重试。";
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
                    "确定要彻底删除所有世界、项目源码与历史记录吗？\n目录：" + DefaultData + "\n此操作不可恢复。",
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
        Graphics g = e.Graphics;
        g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
        using (var bg = new SolidBrush(sidebarBg)) {
            g.FillRectangle(bg, sidebarPanel.ClientRectangle);
        }
        using (var accentBrush = new SolidBrush(Color.FromArgb(69, 156, 130))) {
            g.FillEllipse(accentBrush, 22, 24, 30, 30);
        }
        using (var inner = new Font("Segoe UI", 12f, FontStyle.Bold))
        using (var whiteBrush = new SolidBrush(Color.White)) {
            g.DrawString("◈", inner, whiteBrush, 28, 26);
        }
        using (var titleFont = new Font("Segoe UI", 13f, FontStyle.Bold))
        using (var textBrush = new SolidBrush(sidebarText)) {
            g.DrawString("AgentRelay", titleFont, textBrush, 60, 22);
        }
        using (var verFont = new Font("Segoe UI", 8.2f))
        using (var mutBrush = new SolidBrush(sidebarMuted)) {
            g.DrawString("Office  ·  " + AppVersion, verFont, mutBrush, 62, 44);
        }
        using (var linePen = new Pen(Color.FromArgb(52, 92, 85), 1)) {
            g.DrawLine(linePen, 22, 74, sidebarPanel.Width - 22, 74);
        }

        if (stepTitles == null) return;
        int y = 98;
        for (int i = 0; i < stepTitles.Length; i++) {
            bool active = (i == stepIndex);
            bool done = (i < stepIndex);
            Color circleCol = done ? Color.FromArgb(69, 156, 130) : (active ? Color.FromArgb(255, 212, 94) : Color.FromArgb(52, 92, 85));
            using (var cb = new SolidBrush(circleCol)) {
                g.FillEllipse(cb, 24, y + 2, 20, 20);
            }
            string mark = done ? "✓" : (i + 1).ToString();
            using (var mf = new Font("Microsoft YaHei UI", 8f, FontStyle.Bold))
            using (var mb = new SolidBrush(active ? Color.FromArgb(22, 59, 54) : Color.White)) {
                g.DrawString(mark, mf, mb, done ? 29 : 30, y + 4);
            }
            using (var sf = new Font("Microsoft YaHei UI", 9.2f, active ? FontStyle.Bold : FontStyle.Regular))
            using (var sb = new SolidBrush(active ? sidebarText : (done ? Color.FromArgb(202, 232, 222) : sidebarMuted))) {
                g.DrawString(stepTitles[i], sf, sb, 54, y + 2);
            }
            y += 42;
        }

        using (var footFont = new Font("Microsoft YaHei UI", 7.8f))
        using (var mutBrush = new SolidBrush(sidebarMuted)) {
            g.DrawString("仅限当前用户安装\r\n干净升级 · 无后台服务", footFont, mutBrush, 24, sidebarPanel.Height - 54);
        }
    }

    OfficeSetup() {
        isDark = DetectDarkTheme();
        surfaceBg = isDark ? Color.FromArgb(18, 29, 27) : Color.FromArgb(244, 247, 244);
        cardBg = isDark ? Color.FromArgb(26, 40, 38) : Color.White;
        borderCol = isDark ? Color.FromArgb(48, 74, 69) : Color.FromArgb(215, 227, 220);
        textPrimary = isDark ? Color.FromArgb(232, 244, 239) : Color.FromArgb(22, 59, 54);
        textMuted = isDark ? Color.FromArgb(151, 181, 173) : Color.FromArgb(88, 114, 108);
        inputBg = isDark ? Color.FromArgb(16, 26, 24) : Color.FromArgb(246, 249, 247);

        Text = "AgentRelay Office · 安装向导";
        Font = new Font("Microsoft YaHei UI", 9.5f);
        ForeColor = textPrimary;
        BackColor = surfaceBg;
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        ClientSize = new Size(760, 480);

        sidebarPanel = new Panel { Dock = DockStyle.Left, Width = 212 };
        sidebarPanel.Paint += DrawSidebar;
        Controls.Add(sidebarPanel);

        var rightShell = new Panel { Dock = DockStyle.Fill, BackColor = surfaceBg };
        Controls.Add(rightShell);

        headerPanel = new Panel { Dock = DockStyle.Top, Height = 82, BackColor = surfaceBg };
        stepTitleLabel = new Label {
            Location = new Point(24, 22), AutoSize = true,
            Font = new Font("Microsoft YaHei UI", 14.5f, FontStyle.Bold), ForeColor = textPrimary
        };
        stepSubLabel = new Label {
            Location = new Point(25, 53), AutoSize = true,
            Font = new Font("Microsoft YaHei UI", 8.8f), ForeColor = textMuted
        };
        headerPanel.Controls.Add(stepTitleLabel);
        headerPanel.Controls.Add(stepSubLabel);
        headerPanel.Paint += delegate(object s, PaintEventArgs e) {
            using (var pen = new Pen(borderCol, 1)) {
                e.Graphics.DrawLine(pen, 24, headerPanel.Height - 1, headerPanel.Width - 24, headerPanel.Height - 1);
            }
        };

        footerPanel = new Panel { Dock = DockStyle.Bottom, Height = 64, BackColor = surfaceBg };
        footerPanel.Paint += delegate(object s, PaintEventArgs e) {
            using (var pen = new Pen(borderCol, 1)) {
                e.Graphics.DrawLine(pen, 0, 0, footerPanel.Width, 0);
            }
        };
        backBtn = MakeButton("上一步", false, false);
        backBtn.Location = new Point(208, 15);
        backBtn.Click += delegate { if (!working && stepIndex > 0) { stepIndex--; RenderStep(); } };
        nextBtn = MakeButton("下一步", true, false);
        nextBtn.Location = new Point(320, 15);
        nextBtn.Click += delegate { OnNext(); };
        cancelBtn = MakeButton("取消", false, false);
        cancelBtn.Location = new Point(432, 15);
        cancelBtn.Click += delegate { if (!working) Close(); };
        footerPanel.Controls.Add(backBtn);
        footerPanel.Controls.Add(nextBtn);
        footerPanel.Controls.Add(cancelBtn);

        contentPanel = new Panel { Dock = DockStyle.Fill, BackColor = surfaceBg, AutoScroll = true };
        rightShell.Controls.Add(contentPanel);
        rightShell.Controls.Add(headerPanel);
        rightShell.Controls.Add(footerPanel);

        FormClosing += delegate(object s, FormClosingEventArgs e) { if (working) e.Cancel = true; };

        RefreshStorageSnapshot();
        selectedAction = "install";
        stepIndex = 0;
        RenderStep();
    }

    [STAThread]
    static int Main(string[] args) {
        if (args.Length != 0) {
            // Preserve exact CLI contract for scripts & automated tests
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
