using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Windows;
using System.Windows.Threading;

namespace LocalCodexTheme {
    internal static class Program {
        internal static readonly string Folder=AppDomain.CurrentDomain.BaseDirectory;
        const string CodexApp=@"shell:AppsFolder\OpenAI.Codex_2p2nqsd0c76g0!App";

        static IntPtr FindCodexWindow() {
            foreach(var process in Process.GetProcessesByName("ChatGPT")) using(process) {
                try {
                    IntPtr window=process.MainWindowHandle;
                    if(window!=IntPtr.Zero &&
                        process.MainModule.FileName.IndexOf(@"\WindowsApps\OpenAI.Codex_",StringComparison.OrdinalIgnoreCase)>=0)
                        return window;
                } catch(Win32Exception){} catch(InvalidOperationException){}
            }
            return IntPtr.Zero;
        }

        [STAThread]
        internal static void Main(string[] args) {
            foreach(var name in new[]{"Codex.mp4","poster.jpg","tail.jpg"}) {
                if(!File.Exists(Path.Combine(Folder,name))) {
                    MessageBox.Show("请完整解压 ZIP，再打开启动器。缺少文件 "+name,"Codex 启动动画");
                    return;
                }
            }
            var log=args.Length==2 && args[0]=="--verify-log"?args[1]:null;
            Action<string> report=message=> {
                if(log!=null) File.AppendAllText(log,message+Environment.NewLine);
            };
            try {
                using(Process.Start("explorer.exe",CodexApp)){}
            } catch(Win32Exception) {
                MessageBox.Show("无法打开 Codex。请检查 Windows 桌面版是否已安装。","Codex 启动动画");
                return;
            }
            var app=new Application {ShutdownMode=ShutdownMode.OnExplicitShutdown};
            var clock=new DispatcherTimer {Interval=TimeSpan.FromMilliseconds(180)};
            var elapsed=Stopwatch.StartNew();
            clock.Tick+=(sender,e)=>{
                IntPtr host=FindCodexWindow();
                if(host!=IntPtr.Zero && !Native.IsIconic(host) && Native.GetForegroundWindow()==host) {
                    Rect area=Native.Client(host);
                    if(area.IsEmpty)return;
                    clock.Stop();
                    var film=new Film(host,area,report);
                    film.Closed+=(window,eventArgs)=>app.Shutdown();
                    film.Show();
                } else if(elapsed.Elapsed.TotalSeconds>25) {
                    clock.Stop();
                    report("window-not-found");
                    app.Shutdown();
                }
            };
            clock.Start();
            app.Run();
        }
    }
}
