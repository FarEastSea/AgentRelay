// One disposable, read-only project tree. Temporary profile, no network capabilities.
using System;
using System.IO;
using System.Text;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Principal;

class IsolatedRun {
    [StructLayout(LayoutKind.Sequential)]
    struct Startup {
        public int cb;
        public IntPtr reserved, desktop, title;
        public int x,y,w,h,cols,rows,fill,flags;
        public short show,pad;
        public IntPtr data,input,output,error,attributes;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct Process {public IntPtr handle,thread; public int pid,tid;}
    [StructLayout(LayoutKind.Sequential)]
    struct Caps {public IntPtr sid, caps; public int count, reserved;}
    [StructLayout(LayoutKind.Sequential)]
    struct Limits {
        public long processTime,jobTime;
        public uint flags;
        public UIntPtr min,max;
        public uint active;
        public UIntPtr affinity;
        public uint priority,schedule;
        public ulong read,write,other,readBytes,writeBytes,otherBytes;
        public UIntPtr processMemory,jobMemory,peakProcess,peakJob;
    }
    const string K="kernel32.dll";
    [DllImport("userenv.dll",CharSet=CharSet.Unicode)]
    static extern int CreateAppContainerProfile(string name,string display,string description,IntPtr caps,int count,out IntPtr sid);
    [DllImport("userenv.dll",CharSet=CharSet.Unicode)]
    static extern int DeleteAppContainerProfile(string name);
    [DllImport(K,SetLastError=true)] static extern IntPtr GetStdHandle(int id);
    [DllImport(K,SetLastError=true)] static extern bool SetHandleInformation(IntPtr h,int mask,int flags);
    [DllImport(K,SetLastError=true)] static extern bool InitializeProcThreadAttributeList(IntPtr a,int count,int flags,ref IntPtr size);
    [DllImport(K,SetLastError=true)] static extern bool UpdateProcThreadAttribute(IntPtr a,int flags,IntPtr attr,ref Caps caps,IntPtr size,IntPtr prev,IntPtr ret);
    [DllImport(K,SetLastError=true,CharSet=CharSet.Unicode)]
    static extern bool CreateProcess(string app,StringBuilder cmd,IntPtr p,IntPtr t,bool inherit,uint flags,IntPtr env,string cwd,ref Startup s,out Process info);
    [DllImport(K,SetLastError=true)] static extern IntPtr CreateJobObject(IntPtr a,IntPtr n);
    [DllImport(K,SetLastError=true)] static extern bool SetInformationJobObject(IntPtr j,int type,ref Limits limits,int size);
    [DllImport(K,SetLastError=true)] static extern bool AssignProcessToJobObject(IntPtr job,IntPtr process);
    [DllImport(K,SetLastError=true)] static extern uint ResumeThread(IntPtr t);
    [DllImport(K,SetLastError=true)] static extern uint WaitForSingleObject(IntPtr h,uint ms);
    [DllImport(K,SetLastError=true)] static extern bool GetExitCodeProcess(IntPtr p,out int code);
    [DllImport(K)] static extern bool TerminateProcess(IntPtr p,uint code);
    static void Require(bool ok) {if(!ok)throw new Win32Exception(Marshal.GetLastWin32Error());}
    [DllImport(K,SetLastError=true)] static extern bool TerminateJobObject(IntPtr job,uint code);
    [DllImport(K,SetLastError=true)] static extern bool CloseHandle(IntPtr handle);

    static int Main(string[] args) {
        string profile="AgentRelay.Test."+Guid.NewGuid().ToString("N");
        bool created=false;
        try {
            string root=Directory.GetCurrentDirectory();
            Caps caps=new Caps();
            Marshal.ThrowExceptionForHR(CreateAppContainerProfile(profile,profile,profile,IntPtr.Zero,0,out caps.sid));
            created=true;
            DirectorySecurity acl=Directory.GetAccessControl(root);
            acl.AddAccessRule(new FileSystemAccessRule(new SecurityIdentifier(caps.sid),FileSystemRights.ReadAndExecute,
                InheritanceFlags.ContainerInherit|InheritanceFlags.ObjectInherit,PropagationFlags.None,AccessControlType.Allow));
            Directory.SetAccessControl(root,acl);
            // Only the disposable build output and per-step scratch directory are writable.
            foreach(string part in new string[]{"scratch",Path.Combine("work","dist")}) {
                string dir=Path.Combine(root,part);
                if(!Directory.Exists(dir) || (part!="scratch" && !File.Exists("build.flag")))continue;
                DirectorySecurity grant=Directory.GetAccessControl(dir);
                grant.AddAccessRule(new FileSystemAccessRule(new SecurityIdentifier(caps.sid),FileSystemRights.Modify,
                    InheritanceFlags.ContainerInherit|InheritanceFlags.ObjectInherit,PropagationFlags.None,AccessControlType.Allow));
                Directory.SetAccessControl(dir,grant);
            }
            Startup s=new Startup();
            s.cb=Marshal.SizeOf(s);
            s.flags=0x100;
            s.input=GetStdHandle(-10);s.output=GetStdHandle(-11);s.error=GetStdHandle(-12);
            foreach(IntPtr h in new IntPtr[]{s.input,s.output,s.error})Require(SetHandleInformation(h,1,1));
            IntPtr size=IntPtr.Zero;
            InitializeProcThreadAttributeList(IntPtr.Zero,1,0,ref size);
            s.attributes=Marshal.AllocHGlobal(size);
            Require(InitializeProcThreadAttributeList(s.attributes,1,0,ref size));
            Require(UpdateProcThreadAttribute(s.attributes,0,(IntPtr)0x20009,ref caps,(IntPtr)Marshal.SizeOf(caps),IntPtr.Zero,IntPtr.Zero));
            IntPtr job=CreateJobObject(IntPtr.Zero,IntPtr.Zero);
            Require(job!=IntPtr.Zero);
            Limits limits=new Limits();
            limits.flags=0x2000|0x100|0x8; // kill-on-close, per-process memory, one process
            limits.processMemory=(UIntPtr)(512*1024*1024);
            bool build=File.Exists(Path.Combine(root,"runtime","driver.cmake")) &&
                Path.GetFileName(args[0]).Equals("cmake.exe",StringComparison.OrdinalIgnoreCase);
            limits.active=build?12u:1u;
            if(build){
                limits.flags|=0x200;
                limits.jobMemory=(UIntPtr)(1536*1024*1024);
                limits.processMemory=(UIntPtr)(768*1024*1024);
            }
            Require(SetInformationJobObject(job,9,ref limits,Marshal.SizeOf(limits)));
            string exe=Path.Combine(root,"runtime",args[0]);
            StringBuilder command=new StringBuilder("\""+exe+"\"");
            for(int i=1;i<args.Length;i++){
                if(args[i].Contains("\"")||args[i].EndsWith("\\"))return 125;
                command.Append(" \""+args[i]+"\"");
            }
            Process info;
            Require(CreateProcess(exe,command,IntPtr.Zero,IntPtr.Zero,true,0x08080004,IntPtr.Zero,Path.Combine(root,"work"),ref s,out info));
            try {
                Require(AssignProcessToJobObject(job,info.handle));
                Require(ResumeThread(info.thread)!=uint.MaxValue);
                for(int i=0;WaitForSingleObject(info.handle,100)!=0;i++)
                    if(i>=(build?1800:300)||File.Exists(Path.Combine(root,"cancel")))return 124;
                int code;
                Require(GetExitCodeProcess(info.handle,out code));
                return code;
            } finally {
                TerminateJobObject(job,124);
                TerminateProcess(info.handle,124);
                WaitForSingleObject(info.handle,2000);
                CloseHandle(info.thread);
                CloseHandle(info.handle);
                CloseHandle(job);
            }
        } catch(Exception ex) {
            Console.Error.WriteLine("AppContainer unavailable: "+ex.GetType().Name+" "+ex.Message);
            return 125;
        } finally { if(created) Marshal.ThrowExceptionForHR(DeleteAppContainerProfile(profile)); }
    }
}
