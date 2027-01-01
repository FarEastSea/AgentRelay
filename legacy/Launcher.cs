using System;
using System.IO;
using System.IO.Compression;
using System.Diagnostics;
using System.Reflection;
using System.Windows.Forms;
using System.Security.Cryptography;

internal static class AgentRelayLauncher {
    static string Digest(string path) {
        using(var hash = SHA256.Create())
        using(var stream = File.OpenRead(path))
            return BitConverter.ToString(hash.ComputeHash(stream)).Replace("-","").ToLowerInvariant();
    }
    static int Run(string exe, string args) {
        var start = new ProcessStartInfo(exe, args);
        start.UseShellExecute=false;
        start.CreateNoWindow=true;
        start.RedirectStandardError=true;
        using(var process=Process.Start(start)){
            string error=process.StandardError.ReadToEnd();
            process.WaitForExit();
            if(process.ExitCode!=0) throw new Exception(error);
            return process.ExitCode;
        }
    }
    [STAThread]
    static int Main(string[] argv) {
        var mode=argv.Length==0 ? "open" : argv[0];
        bool quiet=mode=="--test-open";
        if(argv.Length==0 && (Control.ModifierKeys & Keys.Shift)!=0) mode="--uninstall";
        try {
            string target=Path.Combine(Environment.GetEnvironmentVariable("LOCALAPPDATA"),"Programs","AgentRelay");
            string gui=Path.Combine(target,"AgentRelay.exe");
            bool remove=mode=="--uninstall" || mode=="--keep";
            if(remove){
                string warning=mode=="--keep" ? "保留协作历史并卸载？" : "卸载并清除本安装的任务历史和设置？";
                if(MessageBox.Show("请先退出 AgentRelay 和已连接的客户端。\n"+warning,"AgentRelay",
                     MessageBoxButtons.YesNo,MessageBoxIcon.Warning,MessageBoxDefaultButton.Button2)!=DialogResult.Yes) return 0;
            }
            if(!File.Exists(gui) || remove || mode=="--verify"){
                var scratch=Path.Combine(Path.GetTempPath(),"AgentRelay-"+Guid.NewGuid().ToString("N"));
                Directory.CreateDirectory(scratch);
                try {
                    using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("payload"))
                    using(var zip=new ZipArchive(stream,ZipArchiveMode.Read)){
                        zip.ExtractToDirectory(scratch);
                    }
                    string action=remove ? (mode=="--keep" ? "uninstall --keep" : "uninstall") :
                        mode=="--verify" ? "verify" : "install";
                    Run(Path.Combine(scratch,"AgentRelayHost.exe"),action);
                } finally { Directory.Delete(scratch,true); }
            }
            if(remove || mode=="--verify"){
                if(!quiet) MessageBox.Show(remove ? "卸载完成。" : "文件校验通过。","AgentRelay");
                return 0;
            }
            if(Digest(gui)!=Build.Gui || Digest(Path.Combine(target,"AgentRelayHost.exe"))!=Build.Host)
                throw new Exception("已安装版本不同或文件被修改。请使用原版卸载后重试。");
            if(quiet) return Run(gui,"--smoke");
            Process.Start(new ProcessStartInfo(gui){UseShellExecute=false,WorkingDirectory=target});
            return 0;
        } catch(Exception e) {
            if(!quiet) MessageBox.Show(e.Message,"AgentRelay",MessageBoxButtons.OK,MessageBoxIcon.Error);
            return 1;
        }
    }
}
