// Modern frameless rounded WPF Setup Wizard for AgentRelay Office.
// Compiled with built-in .NET Framework 4.x csc.exe (C# 5 compatible, zero external dependencies).
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Effects;
using System.Windows.Shapes;
using Microsoft.Win32;
using WpfPath = System.Windows.Shapes.Path;
using WinForms = System.Windows.Forms;
using IOPath = System.IO.Path;

class OfficeSetup : Window {
    const string AppVersion = "0.1.0-alpha.11";
    static readonly string DefaultTarget = IOPath.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "Programs", "AgentRelayOffice");
    static readonly string DefaultData = IOPath.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
        ".agentrelay-office");

    // Theme brushes
    readonly bool isDark;
    readonly Brush surfaceBrush;
    readonly Brush cardBrush;
    readonly Brush cardSelectedBrush;
    readonly Brush borderBrush;
    readonly Brush accentBrush;
    readonly Brush accentGrad;
    readonly Brush textPrimary;
    readonly Brush textSecondary;
    readonly Brush textMuted;
    readonly Brush inputBrush;
    readonly Brush trackBrush;
    readonly Brush dangerBrush = BrushFrom("#C44D3D");
    readonly Brush successBrush = BrushFrom("#5B8C67");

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

    // Layout elements
    StackPanel stepperHost;
    TextBlock headerTitle;
    TextBlock headerSub;
    ScrollViewer contentScroll;
    StackPanel contentHost;
    Button backBtn;
    Button nextBtn;
    Button cancelBtn;
    TextBox logTextBox;

    static Brush BrushFrom(string hex) {
        var b = (SolidColorBrush)new BrushConverter().ConvertFromString(hex);
        b.Freeze();
        return b;
    }

    static Color ColorFrom(string hex) {
        return (Color)ColorConverter.ConvertFromString(hex);
    }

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
            string tempRoot = IOPath.GetTempPath();
            DateTime cutoff = DateTime.UtcNow.AddHours(-1);
            foreach (string file in Directory.GetFiles(tempRoot, "AgentRelay-*.exe")) {
                try {
                    if (File.GetLastWriteTimeUtc(file) < cutoff) File.Delete(file);
                } catch { }
            }
        } catch { }
    }

    static string ExtractPayload() {
        string temp = IOPath.Combine(IOPath.GetTempPath(), "AgentRelay-" + Guid.NewGuid().ToString("N") + ".exe");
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
                WorkingDirectory = IOPath.GetDirectoryName(temp)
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
        target = IOPath.GetFullPath(target);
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
                          File.Exists(IOPath.Combine(targetDir, "AgentRelayOffice.exe"));
        hasPrevious = maintenanceMode && File.Exists(IOPath.Combine(targetDir, "previous.exe"));
        switchingExists = Directory.Exists(targetDir + ".switching");

        string t = IOPath.GetFullPath(targetDir).TrimEnd('\\');
        string d = IOPath.GetFullPath(DefaultData).TrimEnd('\\');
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

    // Crisp vector icon helper
    static WpfPath VectorIcon(string data, Brush stroke, double size, double thickness) {
        return new WpfPath {
            Data = Geometry.Parse(data),
            Stroke = stroke,
            StrokeThickness = thickness,
            StrokeStartLineCap = PenLineCap.Round,
            StrokeEndLineCap = PenLineCap.Round,
            StrokeLineJoin = PenLineJoin.Round,
            Width = size,
            Height = size,
            Stretch = Stretch.Uniform,
            VerticalAlignment = VerticalAlignment.Center,
            HorizontalAlignment = HorizontalAlignment.Center
        };
    }

    Button MakePillButton(string text, bool primary, bool isDanger, Action onClick) {
        var btn = new Button {
            Content = text,
            MinWidth = 96,
            Height = 36,
            Padding = new Thickness(18, 0, 18, 0),
            Margin = new Thickness(8, 0, 0, 0),
            FontSize = 13,
            FontWeight = primary ? FontWeights.SemiBold : FontWeights.Medium,
            Foreground = (primary || isDanger) ? Brushes.White : textPrimary,
            Cursor = Cursors.Hand,
            BorderThickness = new Thickness(primary || isDanger ? 0 : 1),
            BorderBrush = borderBrush,
            Background = isDanger ? dangerBrush : (primary ? accentGrad : cardBrush)
        };
        var template = new ControlTemplate(typeof(Button));
        var borderFactory = new FrameworkElementFactory(typeof(Border));
        borderFactory.Name = "bd";
        borderFactory.SetValue(Border.CornerRadiusProperty, new CornerRadius(10));
        borderFactory.SetValue(Border.BackgroundProperty, new TemplateBindingExtension(Button.BackgroundProperty));
        borderFactory.SetValue(Border.BorderBrushProperty, new TemplateBindingExtension(Button.BorderBrushProperty));
        borderFactory.SetValue(Border.BorderThicknessProperty, new TemplateBindingExtension(Button.BorderThicknessProperty));
        borderFactory.SetValue(Border.PaddingProperty, new TemplateBindingExtension(Button.PaddingProperty));

        var cp = new FrameworkElementFactory(typeof(ContentPresenter));
        cp.SetValue(ContentPresenter.HorizontalAlignmentProperty, HorizontalAlignment.Center);
        cp.SetValue(ContentPresenter.VerticalAlignmentProperty, VerticalAlignment.Center);
        borderFactory.AppendChild(cp);
        template.VisualTree = borderFactory;

        var hover = new Trigger { Property = UIElement.IsMouseOverProperty, Value = true };
        hover.Setters.Add(new Setter(UIElement.OpacityProperty, 0.90, "bd"));
        template.Triggers.Add(hover);

        var pressed = new Trigger { Property = Button.IsPressedProperty, Value = true };
        pressed.Setters.Add(new Setter(UIElement.OpacityProperty, 0.78, "bd"));
        template.Triggers.Add(pressed);

        var disabled = new Trigger { Property = UIElement.IsEnabledProperty, Value = false };
        disabled.Setters.Add(new Setter(UIElement.OpacityProperty, 0.42, "bd"));
        template.Triggers.Add(disabled);

        btn.Template = template;
        if (primary || isDanger) {
            btn.Effect = new DropShadowEffect {
                Color = isDanger ? ColorFrom("#C44D3D") : ColorFrom("#C96442"),
                BlurRadius = 14,
                ShadowDepth = 2,
                Opacity = 0.28
            };
        }
        btn.Click += delegate { onClick(); };
        return btn;
    }

    Button MakeChromeButton(string pathData, Action onClick) {
        var b = new Button {
            Width = 30,
            Height = 30,
            Background = Brushes.Transparent,
            BorderThickness = new Thickness(0),
            Cursor = Cursors.Hand,
            Margin = new Thickness(4, 0, 0, 0),
            Content = VectorIcon(pathData, textMuted, 11, 1.8)
        };
        var tpl = new ControlTemplate(typeof(Button));
        var bd = new FrameworkElementFactory(typeof(Border));
        bd.Name = "bd";
        bd.SetValue(Border.CornerRadiusProperty, new CornerRadius(15));
        bd.SetValue(Border.BackgroundProperty, Brushes.Transparent);
        var cp = new FrameworkElementFactory(typeof(ContentPresenter));
        cp.SetValue(ContentPresenter.HorizontalAlignmentProperty, HorizontalAlignment.Center);
        cp.SetValue(ContentPresenter.VerticalAlignmentProperty, VerticalAlignment.Center);
        bd.AppendChild(cp);
        tpl.VisualTree = bd;
        var hover = new Trigger { Property = UIElement.IsMouseOverProperty, Value = true };
        hover.Setters.Add(new Setter(Border.BackgroundProperty,
            isDark ? BrushFrom("#22FFFFFF") : BrushFrom("#120F172A"), "bd"));
        tpl.Triggers.Add(hover);
        b.Template = tpl;
        b.Click += delegate { onClick(); };
        return b;
    }

    Border MakeFeatureCard(string iconData, string iconTint, string title, string subtitle) {
        var grid = new Grid();
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(40) });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

        var iconBox = new Border {
            Width = 34,
            Height = 34,
            CornerRadius = new CornerRadius(9),
            Background = BrushFrom(isDark ? "#26D97757" : "#18C96442"),
            HorizontalAlignment = HorizontalAlignment.Left,
            VerticalAlignment = VerticalAlignment.Center,
            Child = VectorIcon(iconData, BrushFrom(iconTint), 16, 1.8)
        };
        Grid.SetColumn(iconBox, 0);
        grid.Children.Add(iconBox);

        var texts = new StackPanel { VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(6, 0, 0, 0) };
        texts.Children.Add(new TextBlock {
            Text = title, FontSize = 13.2, FontWeight = FontWeights.SemiBold, Foreground = textPrimary
        });
        texts.Children.Add(new TextBlock {
            Text = subtitle, FontSize = 11.8, Foreground = textMuted, TextWrapping = TextWrapping.Wrap,
            Margin = new Thickness(0, 2, 0, 0)
        });
        Grid.SetColumn(texts, 1);
        grid.Children.Add(texts);

        return new Border {
            CornerRadius = new CornerRadius(13),
            Background = cardBrush,
            BorderBrush = borderBrush,
            BorderThickness = new Thickness(1),
            Padding = new Thickness(14, 12, 14, 12),
            Margin = new Thickness(0, 0, 0, 10),
            Child = grid
        };
    }

    Border MakeOptionCard(string title, string desc, bool selected, bool enabled, bool isDanger, bool isRadio, Action onSelect) {
        var grid = new Grid();
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(30) });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

        var indicator = new Border {
            Width = 18,
            Height = 18,
            CornerRadius = new CornerRadius(isRadio ? 9 : 5),
            BorderThickness = new Thickness(selected ? 0 : 1.5),
            BorderBrush = enabled ? borderBrush : BrushFrom("#4094A3B8"),
            Background = selected ? (isDanger ? dangerBrush : accentBrush) : Brushes.Transparent,
            VerticalAlignment = VerticalAlignment.Center,
            HorizontalAlignment = HorizontalAlignment.Left
        };
        if (selected) {
            if (isRadio) {
                indicator.Child = new Ellipse { Width = 6, Height = 6, Fill = Brushes.White };
            } else {
                indicator.Child = VectorIcon("M5 13l4 4L19 7", Brushes.White, 11, 2.4);
            }
        }
        Grid.SetColumn(indicator, 0);
        grid.Children.Add(indicator);

        var texts = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
        texts.Children.Add(new TextBlock {
            Text = title,
            FontSize = 13.2,
            FontWeight = FontWeights.SemiBold,
            Foreground = enabled ? (isDanger && selected ? dangerBrush : textPrimary) : textMuted
        });
        texts.Children.Add(new TextBlock {
            Text = desc,
            FontSize = 11.7,
            Foreground = textMuted,
            TextWrapping = TextWrapping.Wrap,
            Margin = new Thickness(0, 2, 0, 0)
        });
        Grid.SetColumn(texts, 1);
        grid.Children.Add(texts);

        var card = new Border {
            CornerRadius = new CornerRadius(13),
            Background = selected ? cardSelectedBrush : cardBrush,
            BorderBrush = selected ? (isDanger ? dangerBrush : accentBrush) : borderBrush,
            BorderThickness = new Thickness(selected ? 1.5 : 1),
            Padding = new Thickness(14, 11, 14, 11),
            Margin = new Thickness(0, 0, 0, 9),
            Cursor = enabled ? Cursors.Hand : Cursors.Arrow,
            Opacity = enabled ? 1.0 : 0.55,
            Child = grid
        };
        if (enabled) {
            card.MouseLeftButtonUp += delegate { onSelect(); };
        }
        return card;
    }

    void BuildStepTitles() {
        stepTitles = maintenanceMode
            ? new string[] { "选择操作", "确认与空间", "正在执行", "完成" }
            : new string[] { "欢迎使用", "安装位置", "运行须知", "正在安装", "完成" };
    }

    void RebuildStepper() {
        stepperHost.Children.Clear();
        for (int i = 0; i < stepTitles.Length; i++) {
            bool active = (i == stepIndex);
            bool done = (i < stepIndex);

            var row = new Grid { Margin = new Thickness(0, 0, 0, 4) };
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(32) });
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            var pill = new Border {
                Width = 24,
                Height = 24,
                CornerRadius = new CornerRadius(12),
                Background = done ? successBrush : (active ? accentGrad : BrushFrom("#1AFFFFFF")),
                BorderBrush = (!done && !active) ? BrushFrom("#30FFFFFF") : Brushes.Transparent,
                BorderThickness = new Thickness(1),
                HorizontalAlignment = HorizontalAlignment.Left,
                VerticalAlignment = VerticalAlignment.Center
            };
            if (done) {
                pill.Child = VectorIcon("M5 13l4 4L19 7", Brushes.White, 12, 2.3);
            } else {
                pill.Child = new TextBlock {
                    Text = (i + 1).ToString(),
                    FontSize = 11.5,
                    FontWeight = FontWeights.Bold,
                    Foreground = active ? Brushes.White : BrushFrom("#94A3B8"),
                    HorizontalAlignment = HorizontalAlignment.Center,
                    VerticalAlignment = VerticalAlignment.Center
                };
            }
            if (active) {
                pill.Effect = new DropShadowEffect {
                    Color = ColorFrom("#D97757"), BlurRadius = 12, ShadowDepth = 0, Opacity = 0.55
                };
            }
            Grid.SetColumn(pill, 0);
            row.Children.Add(pill);

            var lbl = new TextBlock {
                Text = stepTitles[i],
                FontSize = 13,
                FontWeight = active ? FontWeights.SemiBold : FontWeights.Normal,
                Foreground = active ? Brushes.White : (done ? BrushFrom("#CBD5E1") : BrushFrom("#64748B")),
                VerticalAlignment = VerticalAlignment.Center
            };
            Grid.SetColumn(lbl, 1);
            row.Children.Add(lbl);
            stepperHost.Children.Add(row);

            if (i < stepTitles.Length - 1) {
                stepperHost.Children.Add(new Rectangle {
                    Width = 2,
                    Height = 16,
                    Fill = done ? successBrush : BrushFrom("#22FFFFFF"),
                    HorizontalAlignment = HorizontalAlignment.Left,
                    Margin = new Thickness(11, 0, 0, 4)
                });
            }
        }
    }

    void AppendLog(string line) {
        if (!Dispatcher.CheckAccess()) {
            Dispatcher.BeginInvoke(new Action<string>(AppendLog), line);
            return;
        }
        logBuffer += line + Environment.NewLine;
        if (logTextBox != null) {
            logTextBox.AppendText(line + Environment.NewLine);
            logTextBox.ScrollToEnd();
        }
    }

    void AnimateContentIn() {
        contentHost.Opacity = 0;
        var anim = new DoubleAnimation(0, 1, TimeSpan.FromMilliseconds(220)) {
            EasingFunction = new QuadraticEase { EasingMode = EasingMode.EaseOut }
        };
        contentHost.BeginAnimation(UIElement.OpacityProperty, anim);
    }

    void RenderStep() {
        BuildStepTitles();
        RebuildStepper();
        contentHost.Children.Clear();
        contentScroll.ScrollToTop();

        int maxIdx = stepTitles.Length - 1;
        bool isProgress = (stepIndex == maxIdx - 1);
        bool isFinish = (stepIndex == maxIdx);

        backBtn.Visibility = (!isProgress && !isFinish) ? Visibility.Visible : Visibility.Collapsed;
        backBtn.IsEnabled = stepIndex > 0 && !working;
        cancelBtn.Visibility = !isFinish ? Visibility.Visible : Visibility.Collapsed;
        cancelBtn.IsEnabled = !working;
        nextBtn.Visibility = !isProgress ? Visibility.Visible : Visibility.Collapsed;
        nextBtn.IsEnabled = !working;

        if (isFinish) {
            nextBtn.Content = "完成";
            nextBtn.Background = accentGrad;
        } else if (stepIndex == maxIdx - 2) {
            if (maintenanceMode && selectedAction == "uninstall") {
                nextBtn.Content = "开始卸载";
                nextBtn.Background = dangerBrush;
            } else if (maintenanceMode && selectedAction == "cleanup") {
                nextBtn.Content = "开始清理";
                nextBtn.Background = accentGrad;
            } else if (maintenanceMode && selectedAction == "rollback") {
                nextBtn.Content = "开始回退";
                nextBtn.Background = accentGrad;
            } else {
                nextBtn.Content = maintenanceMode ? "开始升级" : "开始安装";
                nextBtn.Background = accentGrad;
            }
        } else {
            nextBtn.Content = "下一步";
            nextBtn.Background = accentGrad;
        }

        if (maintenanceMode) RenderMaintenanceStep();
        else RenderFreshStep();

        AnimateContentIn();
    }

    void RenderFreshStep() {
        if (stepIndex == 0) {
            headerTitle.Text = "欢迎安装 AgentRelay Office";
            headerSub.Text = "多 Agent 协作工作室与 3D 电子社区";
            contentHost.Children.Add(new TextBlock {
                Text = "本向导仅在当前用户目录下安装程序，不写入注册表、系统服务或开机自启。",
                FontSize = 12.8, Foreground = textSecondary, TextWrapping = TextWrapping.Wrap,
                Margin = new Thickness(0, 0, 0, 14)
            });
            contentHost.Children.Add(MakeFeatureCard(
                "M12 2L2 7l10 5 10-5-10-5zM2 17l10 5 10-5M2 12l10 5 10-5", "#D97757",
                "内置完整运行环境", "开箱即用，自带隔离运行时与全新的 3D 悬浮毛玻璃工作台。"));
            contentHost.Children.Add(MakeFeatureCard(
                "M4 4v5h5M20 20v-5h-5M5.6 15a8 8 0 0 0 13.8-1M18.4 9A8 8 0 0 0 4.6 10", "#B08968",
                "可控升级与回退", "升级仅保留 1 份上一版备份，自动清理陈旧临时残余。"));
            contentHost.Children.Add(MakeFeatureCard(
                "M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14", "#5B8C67",
                "透明卸载选项", "可自由选择保留数据、仅清缓存或彻底移除本地目录。"));
            contentHost.Children.Add(new TextBlock {
                Text = "当前为测试版（" + AppVersion + "，未签名），请仅在可信本地环境使用。",
                FontSize = 11.4, Foreground = textMuted, Margin = new Thickness(2, 6, 0, 0)
            });
        } else if (stepIndex == 1) {
            headerTitle.Text = "选择安装位置";
            headerSub.Text = "建议使用默认目录，升级与卸载会自动校验完整性";

            contentHost.Children.Add(new TextBlock {
                Text = "目标安装目录", FontSize = 12.5, FontWeight = FontWeights.SemiBold,
                Foreground = textPrimary, Margin = new Thickness(0, 0, 0, 6)
            });

            var pathRow = new Grid { Margin = new Thickness(0, 0, 0, 8) };
            pathRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            pathRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var boxBorder = new Border {
                CornerRadius = new CornerRadius(10), Background = inputBrush,
                BorderBrush = borderBrush, BorderThickness = new Thickness(1),
                Padding = new Thickness(10, 0, 10, 0), Height = 38
            };
            var pathBox = new TextBox {
                Text = targetDir, Background = Brushes.Transparent, BorderThickness = new Thickness(0),
                Foreground = textPrimary, FontSize = 12.6, VerticalContentAlignment = VerticalAlignment.Center
            };
            pathBox.TextChanged += delegate { targetDir = pathBox.Text.Trim(); };
            boxBorder.Child = pathBox;
            Grid.SetColumn(boxBorder, 0);
            pathRow.Children.Add(boxBorder);

            var browse = MakePillButton("浏览…", false, false, delegate {
                using (var dlg = new WinForms.FolderBrowserDialog()) {
                    dlg.Description = "选择 AgentRelay Office 安装目录";
                    dlg.SelectedPath = Directory.Exists(targetDir) ? targetDir : Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                    if (dlg.ShowDialog() == WinForms.DialogResult.OK) {
                        targetDir = dlg.SelectedPath;
                        if (!targetDir.EndsWith("AgentRelayOffice", StringComparison.OrdinalIgnoreCase)) {
                            targetDir = IOPath.Combine(targetDir, "AgentRelayOffice");
                        }
                        pathBox.Text = targetDir;
                    }
                }
            });
            browse.Height = 38;
            Grid.SetColumn(browse, 1);
            pathRow.Children.Add(browse);
            contentHost.Children.Add(pathRow);

            string spaceNote = "请输入有效的本地绝对路径";
            try {
                string root = IOPath.GetPathRoot(IOPath.GetFullPath(targetDir));
                var drive = new DriveInfo(root);
                spaceNote = "目标磁盘 (" + root + ") 可用空间：" + FormatBytes(drive.AvailableFreeSpace);
            } catch { }
            contentHost.Children.Add(new TextBlock {
                Text = spaceNote, FontSize = 11.6, Foreground = textMuted, Margin = new Thickness(2, 0, 0, 16)
            });

            contentHost.Children.Add(MakeOptionCard(
                "创建桌面快捷方式",
                "仅创建指向本程序的快捷方式，卸载时自动清理；不写入注册表或开机自启。",
                createShortcut, true, false, false,
                delegate { createShortcut = !createShortcut; RenderStep(); }));
        } else if (stepIndex == 2) {
            headerTitle.Text = "运行与接入须知";
            headerSub.Text = "无需在安装器中输入账号密码或 API Key";
            contentHost.Children.Add(MakeFeatureCard(
                "M12 15v2m-6 4h12a2 2 0 0 0 2-2v-6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2zm10-10V7a4 4 0 0 0-8 0v4", "#D97757",
                "本地访问令牌", "首次启动后会在控制台显示并保存 owner.json，用于浏览器登录工作台。"));
            contentHost.Children.Add(MakeFeatureCard(
                "M8 9l3 3-3 3m5 0h3M5 20h14a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2z", "#B08968",
                "官方 CLI 接入", "直接调用本机已登录的 Codex / Antigravity / WorkBuddy，不保存云端密钥。"));
            contentHost.Children.Add(MakeFeatureCard(
                "M3 7v10a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-6l-2-2H5a2 2 0 0 0-2 2z", "#5B8C67",
                "数据存放位置", "默认目录：" + DefaultData));
        } else if (stepIndex == 3) {
            RenderProgressView("正在核验并安装 AgentRelay Office…");
        } else {
            RenderFinishView();
        }
    }

    void RenderMaintenanceStep() {
        if (stepIndex == 0) {
            headerTitle.Text = "检测到已安装版本";
            headerSub.Text = targetDir;
            contentHost.Children.Add(new TextBlock {
                Text = string.Format("程序 {0}  ·  上一版 {1}  ·  数据 {2}（可清缓存/临时 {3}）",
                    FormatBytes(appBytes), hasPrevious ? FormatBytes(prevBytes) : "无",
                    FormatBytes(dataBytes), FormatBytes(cacheBytes + updateBytes + tempBytes)),
                FontSize = 11.7, Foreground = textMuted, Margin = new Thickness(0, 0, 0, 12)
            });
            contentHost.Children.Add(MakeOptionCard("升级 / 修复到当前版本", "原子替换程序并保留 1 份回退备份，世界数据完整保留。", selectedAction == "install", true, false, true, delegate { selectedAction = "install"; RenderStep(); }));
            contentHost.Children.Add(MakeOptionCard("回退到上一版", hasPrevious ? "切换回上次升级前保存的 previous.exe。" : "暂无可用备份。", selectedAction == "rollback", hasPrevious, false, true, delegate { selectedAction = "rollback"; RenderStep(); }));
            contentHost.Children.Add(MakeOptionCard("空间清理与残留维护", "释放上一版备份、传输缓存、旧更新包与陈旧临时文件。", selectedAction == "cleanup", true, false, true, delegate { selectedAction = "cleanup"; RenderStep(); }));
            contentHost.Children.Add(MakeOptionCard("卸载 AgentRelay Office", "可选保留数据、仅清缓存或彻底删除本地全部数据。", selectedAction == "uninstall", true, true, true, delegate { selectedAction = "uninstall"; RenderStep(); }));
        } else if (stepIndex == 1) {
            if (selectedAction == "cleanup") {
                headerTitle.Text = "选择要清理的项目";
                headerSub.Text = "不会删除世界记录、成员配置或项目源码";
                contentHost.Children.Add(MakeOptionCard("删除上一版备份 previous.exe（" + FormatBytes(prevBytes) + "）", "释放回退空间，建议稳定运行后再删除。", hasPrevious && cleanPrev, hasPrevious, false, false, delegate { cleanPrev = !cleanPrev; RenderStep(); }));
                contentHost.Children.Add(MakeOptionCard("清理传输块缓存与旧更新包（" + FormatBytes(cacheBytes + updateBytes) + "）", "不影响任何历史记录或项目文件。", cleanCache, true, false, false, delegate { cleanCache = !cleanCache; RenderStep(); }));
                contentHost.Children.Add(MakeOptionCard("清理陈旧安装/运行临时文件（" + FormatBytes(tempBytes) + "）", "清理异常退出后滞留的临时文件。", cleanTemp, true, false, false, delegate { cleanTemp = !cleanTemp; RenderStep(); }));
            } else if (selectedAction == "uninstall") {
                headerTitle.Text = "确认卸载选项";
                headerSub.Text = "请选择卸载时如何处理本地数据目录";
                contentHost.Children.Add(MakeOptionCard("仅卸载程序（推荐）", "保留世界、项目与历史记录（" + FormatBytes(dataBytes) + "）。", uninstallMode == 0, true, false, true, delegate { uninstallMode = 0; RenderStep(); }));
                contentHost.Children.Add(MakeOptionCard("卸载并清理缓存与临时残余", "释放缓存/旧更新包（" + FormatBytes(cacheBytes + updateBytes + tempBytes) + "），保留项目数据。", uninstallMode == 1, true, false, true, delegate { uninstallMode = 1; RenderStep(); }));
                contentHost.Children.Add(MakeOptionCard("彻底卸载并删除全部数据（不可恢复）", "永久删除 " + DefaultData + " 及全部本地数据。", uninstallMode == 2, true, true, true, delegate { uninstallMode = 2; RenderStep(); }));
            } else if (selectedAction == "rollback") {
                headerTitle.Text = "确认回退版本";
                headerSub.Text = "仅交换程序文件，世界与项目数据不会回退";
                contentHost.Children.Add(MakeFeatureCard(
                    "M4 4v5h5M20 20v-5h-5", "#D97757",
                    "切换回 previous.exe", "备份大小 " + FormatBytes(prevBytes) + "。执行前请先关闭正在运行的工作室。"));
            } else {
                headerTitle.Text = "确认升级 / 修复";
                headerSub.Text = "请确保工作室已完全退出";
                contentHost.Children.Add(MakeFeatureCard(
                    "M4 16v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2M7 10l5-5 5 5M12 5v12", "#D97757",
                    "原子升级到 " + AppVersion, "目标目录：" + targetDir + "。升级自动保留 1 份备份并清理陈旧临时文件。"));
                if (switchingExists) {
                    contentHost.Children.Add(new TextBlock {
                        Text = "检测到上次中断留下的 .switching 目录，执行时将尝试校验恢复。",
                        FontSize = 12, FontWeight = FontWeights.SemiBold, Foreground = dangerBrush, Margin = new Thickness(2, 4, 0, 0)
                    });
                }
            }
        } else if (stepIndex == 2) {
            RenderProgressView(selectedAction == "uninstall" ? "正在卸载并清理…" : selectedAction == "cleanup" ? "正在清理冗余文件…" : selectedAction == "rollback" ? "正在回退版本…" : "正在升级 AgentRelay Office…");
        } else {
            RenderFinishView();
        }
    }

    void RenderProgressView(string caption) {
        headerTitle.Text = caption;
        headerSub.Text = "完成前请勿关闭此窗口";

        contentHost.Children.Add(new TextBlock {
            Text = "正在校验并执行操作，请稍候…",
            FontSize = 13, Foreground = textSecondary, Margin = new Thickness(0, 6, 0, 14)
        });

        var track = new Border {
            Height = 8, CornerRadius = new CornerRadius(4), Background = trackBrush,
            ClipToBounds = true, Margin = new Thickness(0, 0, 0, 20)
        };
        var bar = new Border {
            Width = 170, Height = 8, CornerRadius = new CornerRadius(4),
            Background = accentGrad, HorizontalAlignment = HorizontalAlignment.Left
        };
        var trans = new TranslateTransform(-170, 0);
        bar.RenderTransform = trans;
        track.Child = bar;
        var slide = new DoubleAnimation(-170, 520, TimeSpan.FromMilliseconds(1250)) {
            RepeatBehavior = RepeatBehavior.Forever,
            EasingFunction = new SineEase { EasingMode = EasingMode.EaseInOut }
        };
        trans.BeginAnimation(TranslateTransform.XProperty, slide);
        contentHost.Children.Add(track);

        var logContainer = new Border {
            CornerRadius = new CornerRadius(12),
            Background = BrushFrom(isDark ? "#0A0E17" : "#0F172A"),
            Padding = new Thickness(12),
            Visibility = Visibility.Collapsed
        };
        logTextBox = new TextBox {
            Height = 140, IsReadOnly = true, TextWrapping = TextWrapping.Wrap,
            VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
            Background = Brushes.Transparent, BorderThickness = new Thickness(0),
            Foreground = BrushFrom("#CBD5E1"), FontFamily = new FontFamily("Consolas"), FontSize = 11.5,
            Text = logBuffer
        };
        logContainer.Child = logTextBox;

        bool expanded = false;
        var toggle = new TextBlock {
            Text = "▸ 查看详细日志", FontSize = 12, Foreground = accentBrush,
            Cursor = Cursors.Hand, Margin = new Thickness(2, 0, 0, 8)
        };
        toggle.MouseLeftButtonUp += delegate {
            expanded = !expanded;
            toggle.Text = expanded ? "▾ 隐藏详细日志" : "▸ 查看详细日志";
            logContainer.Visibility = expanded ? Visibility.Visible : Visibility.Collapsed;
        };
        contentHost.Children.Add(toggle);
        contentHost.Children.Add(logContainer);
    }

    void RenderFinishView() {
        string appExe = IOPath.Combine(targetDir, "AgentRelayOffice.exe");
        bool canLaunch = completedOk && File.Exists(appExe) && selectedAction != "uninstall";

        headerTitle.Text = completedOk ? "操作已完成" : "操作未完成";
        headerSub.Text = completedOk ? "所有步骤已自动核验" : "请确认工作室已关闭后重试";

        var statusCard = new Border {
            CornerRadius = new CornerRadius(14),
            Background = cardBrush,
            BorderBrush = completedOk ? successBrush : dangerBrush,
            BorderThickness = new Thickness(1.2),
            Padding = new Thickness(16, 14, 16, 14),
            Margin = new Thickness(0, 0, 0, 14)
        };
        var row = new Grid();
        row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(36) });
        row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        var icon = new Border {
            Width = 28, Height = 28, CornerRadius = new CornerRadius(14),
            Background = completedOk ? successBrush : dangerBrush,
            VerticalAlignment = VerticalAlignment.Top, HorizontalAlignment = HorizontalAlignment.Left,
            Child = VectorIcon(completedOk ? "M5 13l4 4L19 7" : "M12 8v4m0 4h.01", Brushes.White, 14, 2.3)
        };
        Grid.SetColumn(icon, 0);
        row.Children.Add(icon);
        var msg = new TextBlock {
            Text = finalMessage, FontSize = 12.8, TextWrapping = TextWrapping.Wrap,
            Foreground = completedOk ? textPrimary : dangerBrush,
            VerticalAlignment = VerticalAlignment.Center
        };
        Grid.SetColumn(msg, 1);
        row.Children.Add(msg);
        statusCard.Child = row;
        contentHost.Children.Add(statusCard);

        if (canLaunch) {
            contentHost.Children.Add(MakeOptionCard(
                "完成后立即启动 AgentRelay Office",
                "将在默认浏览器打开全新 3D 工作台，请在控制台查看本地令牌。",
                launchAfter, true, false, false,
                delegate { launchAfter = !launchAfter; RenderStep(); }));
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
            target = IOPath.GetFullPath(targetDir).TrimEnd('\\');
            data = IOPath.GetFullPath(DefaultData).TrimEnd('\\');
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
                    finalMessage = "安装完成！点击“完成”即可启动工作室，并在控制台查看本地 owner.json 令牌。";
                }
            } else {
                string tail = string.IsNullOrWhiteSpace(logBuffer) ? "" : "\n详情：" + logBuffer.Trim();
                if (tail.Length > 260) tail = "\n详情：" + tail.Substring(tail.Length - 240);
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
            string appExe = IOPath.Combine(targetDir, "AgentRelayOffice.exe");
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
                if (MessageBox.Show("确定要永久删除全部世界、项目与历史记录吗？\n目录：" + DefaultData,
                    "二次确认", MessageBoxButton.YesNo, MessageBoxImage.Warning) != MessageBoxResult.Yes) return;
            }
            ExecuteCurrentAction();
            return;
        }
        stepIndex++;
        RenderStep();
    }

    OfficeSetup() {
        isDark = DetectDarkTheme();
        surfaceBrush = BrushFrom(isDark ? "#1F1E1D" : "#FAF9F5");
        cardBrush = BrushFrom(isDark ? "#2A2927" : "#FFFFFF");
        cardSelectedBrush = BrushFrom(isDark ? "#382C26" : "#F9EEE8");
        borderBrush = BrushFrom(isDark ? "#3E3C39" : "#E5E2D9");
        accentBrush = BrushFrom(isDark ? "#D97757" : "#C96442");
        accentGrad = new LinearGradientBrush(ColorFrom("#C96442"), ColorFrom("#DF8462"), new Point(0, 0), new Point(1, 1));
        accentGrad.Freeze();
        textPrimary = BrushFrom(isDark ? "#F4F3EE" : "#141413");
        textSecondary = BrushFrom(isDark ? "#D6D3C8" : "#3E3C37");
        textMuted = BrushFrom(isDark ? "#9E9B91" : "#6D6B63");
        inputBrush = BrushFrom(isDark ? "#232220" : "#F4F2EC");
        trackBrush = BrushFrom(isDark ? "#3A3835" : "#E5E2D9");

        Title = "AgentRelay Office · 安装向导";
        FontFamily = new FontFamily("Microsoft YaHei UI");
        Width = 840;
        Height = 560;
        WindowStartupLocation = WindowStartupLocation.CenterScreen;
        WindowStyle = WindowStyle.None;
        AllowsTransparency = true;
        Background = Brushes.Transparent;
        ResizeMode = ResizeMode.NoResize;

        // Outer shadow frame padding
        var outerPadding = new Grid { Margin = new Thickness(20) };
        var windowBorder = new Border {
            CornerRadius = new CornerRadius(20),
            Background = surfaceBrush,
            BorderBrush = borderBrush,
            BorderThickness = new Thickness(1),
            ClipToBounds = false,
            Effect = new DropShadowEffect {
                Color = ColorFrom("#020617"),
                BlurRadius = 28,
                ShadowDepth = 8,
                Opacity = isDark ? 0.65 : 0.22
            }
        };

        var mainGrid = new Grid();
        mainGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(240) });
        mainGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

        // Left warm charcoal branding sidebar (Claude aesthetic)
        var sidebarGrad = new LinearGradientBrush(ColorFrom("#1B1A18"), ColorFrom("#262421"), new Point(0, 0), new Point(0.6, 1));
        sidebarGrad.Freeze();
        var sidebar = new Border {
            CornerRadius = new CornerRadius(20, 0, 0, 20),
            Background = sidebarGrad,
            Padding = new Thickness(24, 28, 22, 24)
        };
        sidebar.MouseLeftButtonDown += delegate(object s, MouseButtonEventArgs e) {
            if (e.ButtonState == MouseButtonState.Pressed) DragMove();
        };

        var sideDock = new DockPanel { LastChildFill = true };

        var brandRow = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 24) };
        var logoBadge = new Border {
            Width = 40, Height = 40, CornerRadius = new CornerRadius(12),
            Background = new LinearGradientBrush(ColorFrom("#C96442"), ColorFrom("#E2936C"), new Point(0, 0), new Point(1, 1)),
            Effect = new DropShadowEffect { Color = ColorFrom("#D97757"), BlurRadius = 14, ShadowDepth = 2, Opacity = 0.45 },
            Child = VectorIcon("M12 3l8 9-8 9-8-9 8-9z", Brushes.White, 18, 2.0)
        };
        var brandTexts = new StackPanel { Margin = new Thickness(12, 0, 0, 0), VerticalAlignment = VerticalAlignment.Center };
        brandTexts.Children.Add(new TextBlock {
            Text = "AgentRelay", FontSize = 16, FontWeight = FontWeights.Bold, Foreground = Brushes.White
        });
        var verPill = new Border {
            CornerRadius = new CornerRadius(8),
            Background = BrushFrom("#1EFFFFFF"),
            Padding = new Thickness(8, 2, 8, 2),
            HorizontalAlignment = HorizontalAlignment.Left,
            Margin = new Thickness(0, 3, 0, 0),
            Child = new TextBlock { Text = "v" + AppVersion, FontSize = 10.5, Foreground = BrushFrom("#CBD5E1") }
        };
        brandTexts.Children.Add(verPill);
        brandRow.Children.Add(logoBadge);
        brandRow.Children.Add(brandTexts);
        DockPanel.SetDock(brandRow, Dock.Top);
        sideDock.Children.Add(brandRow);

        var sideFoot = new StackPanel { Margin = new Thickness(0, 12, 0, 0) };
        sideFoot.Children.Add(new TextBlock {
            Text = "仅限当前用户安装", FontSize = 11.2, Foreground = BrushFrom("#94A3B8")
        });
        sideFoot.Children.Add(new TextBlock {
            Text = "干净升级 · 零系统残留", FontSize = 11.2, Foreground = BrushFrom("#64748B"),
            Margin = new Thickness(0, 2, 0, 0)
        });
        DockPanel.SetDock(sideFoot, Dock.Bottom);
        sideDock.Children.Add(sideFoot);

        stepperHost = new StackPanel { Margin = new Thickness(2, 6, 0, 0) };
        sideDock.Children.Add(stepperHost);

        sidebar.Child = sideDock;
        Grid.SetColumn(sidebar, 0);
        mainGrid.Children.Add(sidebar);

        // Right content shell
        var rightDock = new DockPanel { LastChildFill = true };

        // Draggable custom top bar with chrome controls
        var chromeBar = new Grid { Height = 40, Background = Brushes.Transparent, Margin = new Thickness(16, 8, 12, 0) };
        chromeBar.MouseLeftButtonDown += delegate(object s, MouseButtonEventArgs e) {
            if (e.ButtonState == MouseButtonState.Pressed) DragMove();
        };
        var chromeBtns = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, VerticalAlignment = VerticalAlignment.Center };
        chromeBtns.Children.Add(MakeChromeButton("M5 12h14", delegate { WindowState = WindowState.Minimized; }));
        chromeBtns.Children.Add(MakeChromeButton("M6 6l12 12M18 6L6 18", delegate { if (!working) Close(); }));
        chromeBar.Children.Add(chromeBtns);
        DockPanel.SetDock(chromeBar, Dock.Top);
        rightDock.Children.Add(chromeBar);

        var header = new StackPanel { Margin = new Thickness(32, 0, 32, 14) };
        headerTitle = new TextBlock { FontSize = 21, FontWeight = FontWeights.Bold, Foreground = textPrimary };
        headerSub = new TextBlock { FontSize = 12.6, Foreground = textMuted, Margin = new Thickness(0, 4, 0, 0) };
        header.Children.Add(headerTitle);
        header.Children.Add(headerSub);
        DockPanel.SetDock(header, Dock.Top);
        rightDock.Children.Add(header);

        var footerBorder = new Border {
            BorderBrush = borderBrush,
            BorderThickness = new Thickness(0, 1, 0, 0),
            Padding = new Thickness(32, 14, 32, 18)
        };
        var footerRow = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
        backBtn = MakePillButton("上一步", false, false, delegate { if (!working && stepIndex > 0) { stepIndex--; RenderStep(); } });
        nextBtn = MakePillButton("下一步", true, false, delegate { OnNext(); });
        cancelBtn = MakePillButton("取消", false, false, delegate { if (!working) Close(); });
        footerRow.Children.Add(backBtn);
        footerRow.Children.Add(nextBtn);
        footerRow.Children.Add(cancelBtn);
        footerBorder.Child = footerRow;
        DockPanel.SetDock(footerBorder, Dock.Bottom);
        rightDock.Children.Add(footerBorder);

        contentHost = new StackPanel { Margin = new Thickness(32, 2, 32, 14) };
        contentScroll = new ScrollViewer {
            VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
            HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled,
            Content = contentHost
        };
        rightDock.Children.Add(contentScroll);

        Grid.SetColumn(rightDock, 1);
        mainGrid.Children.Add(rightDock);

        windowBorder.Child = mainGrid;
        outerPadding.Children.Add(windowBorder);
        Content = outerPadding;

        Closing += delegate(object s, System.ComponentModel.CancelEventArgs e) { if (working) e.Cancel = true; };

        RefreshStorageSnapshot();
        selectedAction = "install";
        stepIndex = 0;
        RenderStep();
    }

    [STAThread]
    static int Main(string[] args) {
        if (args.Length != 0) {
            if (args.Length == 3 && args[1] == "--target" && IOPath.IsPathRooted(args[2])) {
                try { return Run(args[0], args[2]); } catch { return 1; }
            }
            string cmd = string.Join(" ", args);
            string ignored;
            try { return RunPayload(cmd, null, out ignored); } catch { return 1; }
        }
        var app = new Application();
        app.Run(new OfficeSetup());
        return 0;
    }
}
