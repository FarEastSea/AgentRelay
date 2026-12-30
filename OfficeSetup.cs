// Per-user installer. The embedded payload owns verification, upgrades and removal.
using System;
using System.IO;
using System.Diagnostics;
using System.Reflection;
using System.Drawing;
using System.Windows.Forms;
using System.Threading.Tasks;

class OfficeSetup : Form {
    static readonly string Target=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs","AgentRelayOffice");
    static readonly string App=Path.Combine(Target,"AgentRelayOffice.exe");
    Label status;
    FlowLayoutPanel actions;
    Button launch;
    bool working;

    static int Run(string action,string target){
        if(action!="install" && action!="rollback" && action!="uninstall")return 2;
        target=Path.GetFullPath(target);
        if(target.Contains("\"") || target.EndsWith("\\"))return 2;
        string temp=Path.Combine(Path.GetTempPath(),"AgentRelay-"+Guid.NewGuid().ToString("N")+".exe");
        using(Stream input=Assembly.GetExecutingAssembly().GetManifestResourceStream("OfficePayload")){
            using(var output=new FileStream(temp,FileMode.CreateNew,FileAccess.Write,FileShare.None)){
                try{input.CopyTo(output);}catch{output.Close();File.Delete(temp);throw;}
            }
        }
        try{
            var info=new ProcessStartInfo(temp,action+" --target \""+target+"\""){
                UseShellExecute=false,CreateNoWindow=true,WorkingDirectory=Path.GetDirectoryName(temp)};
            using(var child=Process.Start(info)){
                child.WaitForExit();
                return child.ExitCode;
            }
        }finally{File.Delete(temp);}
    }

    Button Add(string text,Action action){
        var b=new Button{Text=text,AutoSize=true,Padding=new Padding(10,5,10,5),FlatStyle=FlatStyle.Flat,
                         BackColor=Color.White,ForeColor=Color.FromArgb(20,72,65),Margin=new Padding(0,0,10,0)};
        b.Click+=delegate{action();};
        actions.Controls.Add(b);
        return b;
    }

    async void Change(string action){
        if(working)return;
        if(action!="install" && MessageBox.Show(action=="rollback"?"切换到上一版应用？世界数据不会回退。":"卸载应用并保留世界数据？",
            "AgentRelay",MessageBoxButtons.YesNo,MessageBoxIcon.Question)!=DialogResult.Yes)return;
        working=true;
        actions.Enabled=false;
        status.Text="正在核验和更新应用文件，请稍候…";
        try{
            int rc=await Task.Run(()=>Run(action,Target));
            status.Text=rc==0?(action=="uninstall"?"应用已卸载，世界数据已保留。":action=="rollback"?"已切换到上一版。":"已完成安装，可以启动工作室。"):
                "操作未完成。请关闭应用，检查安装目录是否被修改或缺少上一版。";
        }catch(Exception e){status.Text="操作未完成。"+e.Message;}
        finally{launch.Enabled=File.Exists(App);actions.Enabled=true;working=false;}
    }

    OfficeSetup(){
        Text="AgentRelay  ·  安装与维护";
        Font=new Font("Microsoft YaHei UI",10);
        ForeColor=Color.FromArgb(21,65,59);
        BackColor=Color.FromArgb(244,248,245);
        AutoScaleMode=AutoScaleMode.Font;
        StartPosition=FormStartPosition.CenterScreen;
        ClientSize=new Size(660,330);
        MinimumSize=Size;
        var body=new TableLayoutPanel{Dock=DockStyle.Fill,Padding=new Padding(28,20,28,16),ColumnCount=1,RowCount=5};
        Controls.Add(body);
        body.Controls.Add(new Label{AutoSize=true,Text="AgentRelay Office",Font=new Font("Segoe UI",21,FontStyle.Bold)});
        body.Controls.Add(new Label{AutoSize=true,Text="仅为当前用户安装。升级保留上一版，卸载保留世界、项目和成员记录。"});
        body.Controls.Add(new TextBox{Dock=DockStyle.Top,ReadOnly=true,Text=Target});
        status=new Label{AutoSize=true,Text="维护前请退出工作室。此预览版未签名，不会添加开机启动项。"};
        body.Controls.Add(status);
        actions=new FlowLayoutPanel{Dock=DockStyle.Fill,AutoSize=true};
        body.Controls.Add(actions);
        var install=Add("安装或升级",()=>Change("install"));
        install.BackColor=Color.FromArgb(20,97,83);install.ForeColor=Color.White;
        Add("回退版本",()=>Change("rollback"));
        Add("卸载",()=>Change("uninstall"));
        launch=Add("启动工作室",()=>{if(File.Exists(App))Process.Start(new ProcessStartInfo(App){UseShellExecute=false,WorkingDirectory=Target});});
        launch.Enabled=false;
        FormClosing+=delegate(object sender,FormClosingEventArgs e){if(working)e.Cancel=true;};
    }

    [STAThread]
    static int Main(string[] args){
        if(args.Length!=0){
            if(args.Length!=3 || args[1]!="--target" || !Path.IsPathRooted(args[2]))return 2;
            try{return Run(args[0],args[2]);}catch{return 1;}
        }
        Application.EnableVisualStyles();
        Application.Run(new OfficeSetup());
        return 0;
    }
}
