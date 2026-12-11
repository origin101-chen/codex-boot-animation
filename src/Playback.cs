using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

namespace LocalCodexTheme {
    internal static class Native {
        [StructLayout(LayoutKind.Sequential)] internal struct Box { public int L,T,R,B; }
        [StructLayout(LayoutKind.Sequential)] internal struct Point { public int X,Y; }
        [DllImport("user32")] internal static extern IntPtr GetForegroundWindow();
        [DllImport("user32")] internal static extern bool IsWindowVisible(IntPtr h);
        [DllImport("user32")] internal static extern bool IsIconic(IntPtr h);
        [DllImport("user32")] internal static extern bool IsWindow(IntPtr h);
        [DllImport("user32")] internal static extern bool GetClientRect(IntPtr h,out Box b);
        [DllImport("user32")] internal static extern bool ClientToScreen(IntPtr h,ref Point p);
        [DllImport("user32")] internal static extern int GetWindowLong(IntPtr h,int index);
        [DllImport("user32")] internal static extern int SetWindowLong(IntPtr h,int index,int value);
        [DllImport("user32")] internal static extern bool SetWindowPos(IntPtr h,IntPtr after,int x,int y,int w,int height,uint flags);
        internal static Rect Client(IntPtr h) {
            Box b; Point p=new Point();
            if(!GetClientRect(h,out b)||!ClientToScreen(h,ref p)||b.R<=0||b.B<=0) return Rect.Empty;
            return new Rect(p.X,p.Y,b.R,b.B);
        }
        internal static void Place(Window w,Rect box) {
            SetWindowPos(new WindowInteropHelper(w).Handle,IntPtr.Zero,(int)box.X,(int)box.Y,
                (int)Math.Ceiling(box.Width),(int)Math.Ceiling(box.Height),0x0014);
        }
    }
    internal sealed class ClosingFrame : Window {
        readonly Grid surface;
        readonly Action<string> report;
        readonly Stopwatch time=new Stopwatch();
        EventHandler painted;
        bool midpoint;
        internal ClosingFrame(IntPtr host,Rect area,Action<string> report) {
            this.report=report;
            Title="CodexIntroFade";
            WindowStyle=WindowStyle.None; ResizeMode=ResizeMode.NoResize; AllowsTransparency=true;
            ShowInTaskbar=false; ShowActivated=false; Focusable=false; Background=Brushes.Transparent;
            Width=1;Height=1;new WindowInteropHelper(this).Owner=host;
            surface=new Grid {Background=new SolidColorBrush(Color.FromRgb(24,24,43)),Opacity=0};
            var bmp=new BitmapImage();
            bmp.BeginInit();bmp.CacheOption=BitmapCacheOption.OnLoad;
            bmp.UriSource=new Uri(System.IO.Path.Combine(Program.Folder,"tail.jpg"));bmp.EndInit();bmp.Freeze();
            surface.Children.Add(new Image {Source=bmp,Stretch=Stretch.Uniform});
            Content=surface;
            SourceInitialized+=delegate {
                var h=new WindowInteropHelper(this).Handle;
                Native.SetWindowLong(h,-20,Native.GetWindowLong(h,-20)|0x20|0x08000000|0x80);
                Native.Place(this,area);
            };
            Closed+=delegate {
                CompositionTarget.Rendering-=Step;
                if(painted!=null)CompositionTarget.Rendering-=painted;
            };
        }
        internal void Begin(Action swap) {
            surface.Opacity=1;
            // Let the compositor receive the opaque closing frame before taking away the movie.
            painted=delegate {
                CompositionTarget.Rendering-=painted;
                painted=null;
                Dispatcher.BeginInvoke(DispatcherPriority.Background,new Action(delegate {
                    if(!IsVisible)return;
                    swap();
                    report("fade-start");
                    time.Start();
                    CompositionTarget.Rendering+=Step;
                }));
            };
            CompositionTarget.Rendering+=painted;
        }
        void Step(object sender,EventArgs e) {
            double p=Math.Min(1,time.Elapsed.TotalSeconds/.72);
            surface.Opacity=1-p*p*(3-2*p);
            if(!midpoint&&p>=.5){midpoint=true;report("fade-mid");}
            if(p>=1){report("fade-done");Close();}
        }
    }
    internal sealed class Film : Window {
        readonly MediaElement video=new MediaElement();
        readonly DispatcherTimer limit=new DispatcherTimer();
        ClosingFrame cover;
        bool fading;
        public Film(IntPtr host,Rect area,Action<string> report) {
            WindowStyle=WindowStyle.None; ResizeMode=ResizeMode.NoResize; ShowInTaskbar=false;
            Background=new SolidColorBrush(Color.FromRgb(24,24,43)); ShowActivated=true;
            Width=1;Height=1;new WindowInteropHelper(this).Owner=host;
            video.Stretch=Stretch.Uniform; video.LoadedBehavior=MediaState.Manual;
            var stack=new Grid(); var still=new Image {Source=new BitmapImage(new Uri(System.IO.Path.Combine(Program.Folder,"poster.jpg"))),Stretch=Stretch.Uniform};
            stack.Children.Add(still);stack.Children.Add(video);Content=stack;
            SourceInitialized+=delegate {Native.Place(this,area);};
            Loaded+=delegate {Native.Place(this,area); video.Source=new Uri(System.IO.Path.Combine(Program.Folder,"Codex.mp4"));video.Play();limit.Start();};
            video.MediaOpened+=delegate {report("media-opened");};
            video.MediaEnded+=delegate {
                if(fading)return;
                fading=true;report("media-ended");
                var box=Native.Client(host);
                if(box.IsEmpty){Close();return;}
                try {cover=new ClosingFrame(host,box,report);}
                catch(IOException){report("fade-unavailable");Close();return;}
                cover.Closed+=delegate {if(cover!=null){cover=null;Close();}};
                cover.Show();
                cover.Begin(delegate {video.Close();Hide();});
            };
            video.MediaFailed+=delegate {report("media-failed");Close();};
            limit.Interval=TimeSpan.FromSeconds(10);limit.Tick+=delegate {Close();};
            PreviewMouseDown+=delegate {Close();};
            PreviewKeyDown+=delegate(object sender,KeyEventArgs e){if(e.Key==Key.Escape) Close();};
            Closed+=delegate {limit.Stop();video.Close();if(cover!=null){var old=cover;cover=null;old.Close();}};
        }
        internal void MoveWithHost(Rect area) {
            if(cover!=null)Native.Place(cover,area);
            if(IsVisible)Native.Place(this,area);
        }
    }
}
