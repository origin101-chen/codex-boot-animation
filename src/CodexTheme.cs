using System.Collections.Generic;
using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;
using System.Windows.Threading;

namespace LocalCodexTheme {
    internal static class Native {
        [StructLayout(LayoutKind.Sequential)] internal struct Box { public int L,T,R,B; }
        [StructLayout(LayoutKind.Sequential)] internal struct Point { public int X,Y; }
        [DllImport("user32")] internal static extern IntPtr GetForegroundWindow();
        [DllImport("user32")] internal static extern bool IsWindowVisible(IntPtr h);
        [DllImport("user32")] internal static extern bool IsIconic(IntPtr h);
        [DllImport("dwmapi")] static extern int DwmGetWindowAttribute(IntPtr h,int attr,out int value,int size);
        internal static bool Visible(IntPtr h) {
            int cloak;
            return IsWindow(h)&&IsWindowVisible(h)&&!IsIconic(h)&&DwmGetWindowAttribute(h,14,out cloak,4)==0&&cloak==0;
        }
        [DllImport("user32")] internal static extern bool IsWindow(IntPtr h);
        [DllImport("user32")] internal static extern bool GetClientRect(IntPtr h,out Box b);
        [DllImport("user32")] internal static extern bool ClientToScreen(IntPtr h,ref Point p);
        [DllImport("user32")] internal static extern int GetWindowLong(IntPtr h,int index);
        [DllImport("user32")] internal static extern int SetWindowLong(IntPtr h,int index,int value);
        [DllImport("user32")] internal static extern bool SetWindowPos(IntPtr h,IntPtr after,int x,int y,int w,int height,uint flags);
        [DllImport("user32")] static extern IntPtr GetAncestor(IntPtr h,uint flag);
        [DllImport("user32")] internal static extern IntPtr GetWindow(IntPtr h,uint cmd);
        // 保持从属背景层紧贴 Codex 窗口正上方，并位于其他软件窗口下方。
        internal static void FollowOwner(IntPtr h,IntPtr layer) {
            var above=GetWindow(h,3); // GW_HWNDPREV
            if(above==layer || above==IntPtr.Zero || (GetWindowLong(above,-20)&8)!=0)return;
            SetWindowPos(layer,above,0,0,0,0,0x0213); // SWP_NOSIZE|SWP_NOMOVE|SWP_NOACTIVATE|SWP_NOOWNERZORDER
        }
        [DllImport("user32")] static extern IntPtr MonitorFromWindow(IntPtr h,uint flags);
        [StructLayout(LayoutKind.Sequential)] struct MonitorInfo {public int size; public Box screen,work; public int flags;}
        [DllImport("user32")] static extern bool GetMonitorInfo(IntPtr mon,ref MonitorInfo info);
        internal static bool Fullscreen(IntPtr h,Rect r) {
            MonitorInfo m=new MonitorInfo();m.size=Marshal.SizeOf(m);
            return GetMonitorInfo(MonitorFromWindow(h,2),ref m) && r.Left==m.screen.L && r.Top==m.screen.T && r.Right==m.screen.R && r.Bottom==m.screen.B;
        }
        internal static bool Active(IntPtr h) {
            var fg=GetForegroundWindow();
            return fg==h || (fg!=IntPtr.Zero && GetAncestor(fg,3)==h);
        }
        internal static Rect Client(IntPtr h) {
            Box b; Point p=new Point();
            if(!GetClientRect(h,out b)||!ClientToScreen(h,ref p)||b.R<=0||b.B<=0) return Rect.Empty;
            return new Rect(p.X,p.Y,b.R,b.B);
        }
        internal static void Place(Window w,Rect box) {
            SetWindowPos(new WindowInteropHelper(w).Handle,IntPtr.Zero,(int)box.X,(int)box.Y,
                (int)Math.Ceiling(box.Width),(int)Math.Ceiling(box.Height),0x0214);
        }
    }
    internal sealed class Layout {
        public Rect Panel=Rect.Empty, Avatar=Rect.Empty, Client=Rect.Empty;
        static PropertyCondition TypeIs(ControlType type) {return new PropertyCondition(AutomationElement.ControlTypeProperty,type);}
        static readonly OrCondition Targets=new OrCondition(TypeIs(ControlType.Group),TypeIs(ControlType.Pane),
            TypeIs(ControlType.Document),TypeIs(ControlType.Window),TypeIs(ControlType.Slider),TypeIs(ControlType.Custom),
            TypeIs(ControlType.Image));
        internal readonly List<Rect> Cuts=new List<Rect>();
        internal void Protect(Rect r) {
            if(r.IsEmpty || r.Width<1 || r.Height<1)return;
            r.Inflate(2,2);r.Intersect(Client);
            if(r.IsEmpty||r.Width<=0||r.Height<=0)return;
            r.Offset(-Client.Left,-Client.Top);
            foreach(var old in Cuts)if(old.Contains(r))return;
            Cuts.RemoveAll(delegate(Rect old){return r.Contains(old);});
            Cuts.Add(r);
        }
        internal static bool Video(string n,string role) {
            return n.Contains("attachment-video") || n.Contains("cursor-interaction object-contain") ||
                n.Contains("size-full object-contain") || n.Contains("bg-media-background") ||
                n.Contains("aspect-video rounded-md") || n.Contains("player-") && n.Contains("flex-col overflow-hidden") ||
                role=="视频" || role=="视频播放器" || role=="video" || role=="audio" || role=="音频";
        }
        // A menu or dialog alone never cuts the wallpaper. Its media children can.
        internal static bool Preview(string name,string role) {
            return name.Contains("@container/preview") || Video(name,role);
        }
        internal static Rect Card(AutomationElement slider,Rect box,bool audio) {
            var node=slider;
            for(int i=0;i<9;i++) {
                node=TreeWalker.RawViewWalker.GetParent(node);
                if(node==null)break;
                var c=node.Current;var r=c.BoundingRectangle;var n=c.ClassName??"";
                if(c.ControlType==ControlType.Document || n.Contains("thread-scroll-container"))break;
                if(r.IsEmpty||r.Width<box.Width)continue;
                if(Video(n,"") || n.Contains("player-") || audio && r.Height>=box.Height*2.8 && r.Height<270 && r.Width>=box.Width+40)return r;
            }
            return audio?new Rect(box.X-32,box.Y-130,box.Width+260,box.Height+165):Rect.Empty;
        }
        private static readonly OrCondition Popups=new OrCondition(
            new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Window),
            new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Menu),
            new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.List),
            new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.ToolTip));
        internal static Layout Read(IntPtr h) {
            var result=new Layout {Client=Native.Client(h)};
            if(result.Client.IsEmpty)return result;
            var root=AutomationElement.FromHandle(h);
            AutomationElementCollection items;
            var cache=new CacheRequest();
            cache.Add(AutomationElement.ClassNameProperty);
            cache.Add(AutomationElement.ControlTypeProperty);
            cache.Add(AutomationElement.LocalizedControlTypeProperty);
            cache.Add(AutomationElement.BoundingRectangleProperty);
            cache.Add(AutomationElement.IsOffscreenProperty);
            using(cache.Activate()) items=root.FindAll(TreeScope.Descendants,Targets);
            AutomationElement home=null;
            Rect thread=Rect.Empty,side=Rect.Empty;
            bool summary=false;
            var panes=new List<Rect>();var docs=new List<Rect>();
            foreach(AutomationElement g in items) {
                var c=g.Cached;var b=c.BoundingRectangle;
                if(b.IsEmpty || b.Width<1 || b.Height<1 || !b.IntersectsWith(result.Client) || c.IsOffscreen)continue;
                var name=c.ClassName??"";var role=c.LocalizedControlType??"";var type=c.ControlType;
                if(name.Contains("--app-shell-main-content-border-width") || name.Contains("--app-shell-sidebar-divider")) {
                    if(b.Width>160 && b.Height>130)result.Panel=b;
                }
                if(name.Contains("container-name:home-main-content"))home=g;
                if(name.Contains("thread-scroll-container") || name.Contains("group/thread-scroll-layout"))thread=b;
                if(name.Contains("summary-panel"))summary=true;
                if(name.Contains("app-shell-main-content-frame-top-offset") && name.Contains("ms-auto") && name.Contains("shrink-0"))side=b;
                if(type==ControlType.Pane)panes.Add(b);
                if(type==ControlType.Document && b.Width>=90 && b.Height>=60 && (b.Width<result.Client.Width-5 || b.Height<result.Client.Height-5))docs.Add(b);
                if(Preview(name,role))result.Protect(b);
                if(type==ControlType.Slider) {
                    try {
                        var label=(g.Current.Name??"").ToLowerInvariant();
                        bool seek=label.Contains("seek") || label.Contains("进度") || label.Contains("跳转") ||
                                  label.Contains("播放位置") || label.Contains("视频") || label.Contains("音频");
                        bool audio=name.Contains("appearance-auto") && name.Contains("cursor-interaction") &&
                                   (seek || label.Contains("定位") || name.Contains("h-5 min-w-0 flex-1 cursor-interaction appearance-auto disabled:cursor-default disabled:opacity-40"));
                        var card=Card(g,b,audio);
                        if(!card.IsEmpty)result.Protect(card);
                        else if(seek && name.Contains("touch-none") && b.Width>80)result.Protect(new Rect(b.Left-96,b.Top-b.Width*1.1,b.Width+420,b.Width*1.1+92));
                    }catch(ElementNotAvailableException){}
                }
            }
            foreach(var doc in docs) {
                var b=doc;
                foreach(var r in panes)if(Math.Abs(r.Left-doc.Left)<6 && Math.Abs(r.Width-doc.Width)<8 && r.Top<=doc.Top && r.Top>=doc.Top-210 && Math.Abs(r.Bottom-doc.Bottom)<6)b=r;
                result.Protect(b);
            }
            if(!thread.IsEmpty && !result.Panel.IsEmpty && result.Client.Right-thread.Right>125 && thread.Height>result.Panel.Height*.55) {
                var right=new Rect(thread.Right,result.Panel.Top,result.Client.Right-thread.Right,result.Panel.Height);
                if(!summary || (!side.IsEmpty && side.Left-thread.Right>110)) {
                    if(summary && side.Left>thread.Right)right.Width=side.Left-thread.Right;
                    result.Protect(right);
                }
            }
            if(result.Panel.IsEmpty && home!=null) result.Panel=home.Cached.BoundingRectangle;
            if(!result.Panel.IsEmpty) result.Panel.Intersect(result.Client);
            if(home!=null) {
                
                var title=home.FindFirst(TreeScope.Descendants,new OrCondition(
                    new PropertyCondition(AutomationElement.NameProperty,"我们要构建什么？"),
                    new PropertyCondition(AutomationElement.NameProperty,"我们要构建什么?"),
                    new PropertyCondition(AutomationElement.NameProperty,"What should we build?")));
                if(title==null || title.Current.IsOffscreen) return result;
                var row=TreeWalker.RawViewWalker.GetParent(title);
                if(row==null) return result;
                var heading=title.Current.BoundingRectangle;
                var bounds=row.Current.BoundingRectangle;
                if(heading.IsEmpty || heading.Height<=0 || bounds.IsEmpty || result.Panel.IsEmpty) return result;
                double diameter=heading.Height*1.50;
                double slot=heading.Top-bounds.Top;
                if(slot<diameter || slot>diameter*1.9) return result;
                var avatar=new Rect(heading.X+(heading.Width-diameter)/2,bounds.Top,diameter,diameter);
                if(!bounds.Contains(avatar) || !result.Panel.Contains(avatar)) return result;
                foreach(AutomationElement popup in root.FindAll(TreeScope.Descendants,Popups)) {
                    var p=popup.Current;
                    if(p.IsOffscreen || p.BoundingRectangle.IsEmpty) continue;
                    if(p.ControlType==ControlType.Window) {
                        var kind=p.LocalizedControlType??"";
                        if((p.ClassName??"").Contains("codex-dialog") || p.ClassName=="#32770" ||
                            kind=="对话框" || kind.IndexOf("dialog",StringComparison.OrdinalIgnoreCase)>=0) return result;
                    } else if(p.BoundingRectangle.IntersectsWith(avatar)) return result;
                }
                var local=avatar;local.Offset(-result.Client.Left,-result.Client.Top);
                foreach(var hole in result.Cuts)if(hole.IntersectsWith(local))return result;
                result.Avatar=avatar;
            }
            return result;
        }
        internal Rect ProjectAvatar(Rect area) {
            if(Avatar.IsEmpty || Client.Size!=area.Size)return Rect.Empty;
            var avatar=Avatar;
            avatar.Offset(area.X-Client.X,area.Y-Client.Y);
            return avatar;
        }
        internal Rect Surface(Rect area) {
            return Client.IsEmpty || Client.Size!=area.Size ? Rect.Empty : area;
        }
    }
    internal sealed class Decor : Window {
        readonly Canvas canvas=new Canvas {IsHitTestVisible=false,ClipToBounds=true};
        const double Bleed=12;
        readonly Rectangle wallpaper;
        Rect[] cuts=new Rect[0];
        static bool Same(Rect[] old,List<Rect> list) {
            if(old.Length!=list.Count)return false;
            for(int i=0;i<old.Length;i++)if(old[i]!=list[i])return false;
            return true;
        }
        internal static Geometry Mask(double w,double h,double sx,double sy,List<Rect> list) {
            if(list.Count==0)return null;
            var holes=new GeometryGroup{FillRule=FillRule.Nonzero};
            foreach(var r in list)holes.Children.Add(new RectangleGeometry(new Rect(r.X*sx,r.Y*sy,r.Width*sx,r.Height*sy)));
            var mask=new CombinedGeometry(GeometryCombineMode.Exclude,new RectangleGeometry(new Rect(0,0,w,h)),holes);
            mask.Freeze();return mask;
        }
        readonly Ellipse badge;
        readonly DispatcherTimer motion=new DispatcherTimer(DispatcherPriority.Background);
        readonly Stopwatch motionTime=new Stopwatch();
        readonly TranslateTransform drift=new TranslateTransform();
        Rect placed=Rect.Empty, title=Rect.Empty;
        static ImageBrush ImageFile(string name) {
            var bmp=new BitmapImage();
            bmp.BeginInit(); bmp.CacheOption=BitmapCacheOption.OnLoad;
            bmp.UriSource=new Uri(System.IO.Path.Combine(Program.Folder,name)); bmp.EndInit(); bmp.Freeze();
            var brush=new ImageBrush(bmp){Stretch=Stretch.UniformToFill,AlignmentY=AlignmentY.Top};
            brush.Freeze(); return brush;
        }
        public Decor(IntPtr host) {
            WindowStyle=WindowStyle.None; ResizeMode=ResizeMode.NoResize; AllowsTransparency=true;
            ShowInTaskbar=false; ShowActivated=false; Focusable=false; Background=Brushes.Transparent;
            Width=1; Height=1; Content=canvas; new WindowInteropHelper(this).Owner=host;
            var fade=new LinearGradientBrush {StartPoint=new System.Windows.Point(0,0),EndPoint=new System.Windows.Point(1,0)};
            fade.GradientStops.Add(new GradientStop(Color.FromArgb(163,255,255,255),0));
            fade.GradientStops.Add(new GradientStop(Color.FromArgb(189,255,255,255),.24));
            fade.GradientStops.Add(new GradientStop(Color.FromArgb(222,255,255,255),.57));
            fade.GradientStops.Add(new GradientStop(Colors.White,1)); fade.Freeze();
            wallpaper=new Rectangle {Fill=ImageFile("panorama.png"),Opacity=.28,OpacityMask=fade,
                RenderTransform=drift,CacheMode=new BitmapCache()};
            Canvas.SetLeft(wallpaper,-Bleed);Canvas.SetTop(wallpaper,-Bleed);
            motion.Interval=TimeSpan.FromMilliseconds(50);
            motion.Tick+=delegate {
                double angle=2*Math.PI*(motionTime.Elapsed.TotalSeconds%16)/16;
                drift.X=8*Math.Sin(angle);
                drift.Y=4*(1-Math.Cos(angle));
            };
            Closed+=delegate {SetMotion(false);};
            badge=new Ellipse {Fill=ImageFile("avatar.jpg"),Stroke=new SolidColorBrush(Color.FromRgb(190,177,216)),StrokeThickness=1};
            canvas.Children.Add(wallpaper); canvas.Children.Add(badge);
            SourceInitialized+=delegate {
                var h=new WindowInteropHelper(this).Handle;
                Native.SetWindowLong(h,-20,Native.GetWindowLong(h,-20)|0x20|0x08000000|0x80);
            };
        }
        public void Paint(Rect box,Rect avatar,List<Rect> holes) {
            Paint(box,avatar,holes,false);
        }
        public void Paint(Rect box,Rect avatar,List<Rect> holes,bool fadeIn) {
            if(!IsVisible||placed!=box||title!=avatar||!Same(cuts,holes)) {
                bool opening=!IsVisible;
                canvas.BeginAnimation(UIElement.OpacityProperty,null);
                if(opening){canvas.Opacity=0;Show();}
                if(opening||placed!=box)Native.Place(this,box);
                var source=PresentationSource.FromVisual(this);
                if(source==null || source.CompositionTarget==null){Hide();return;}
                var m=source.CompositionTarget.TransformFromDevice;
                double w=box.Width*m.M11, h=box.Height*m.M22;
                cuts=holes.ToArray();
                canvas.Clip=Mask(w,h,m.M11,m.M22,holes);
                wallpaper.Width=w+2*Bleed;wallpaper.Height=h+2*Bleed;
                badge.Visibility=avatar.IsEmpty?Visibility.Hidden:Visibility.Visible;
                if(!avatar.IsEmpty) {
                    badge.Width=avatar.Width*m.M11; badge.Height=avatar.Height*m.M22;
                    Canvas.SetLeft(badge,(avatar.X-box.X)*m.M11);
                    Canvas.SetTop(badge,(avatar.Y-box.Y)*m.M22);
                }
                placed=box; title=avatar;
                canvas.Opacity=1;
                if(opening&&fadeIn) {
                    // 先设基值为 1 并使用 FillBehavior.Stop，避免动画结束后 HoldEnd 锁死 Opacity。
                    var anim=new DoubleAnimation(0,1,TimeSpan.FromMilliseconds(240)){FillBehavior=FillBehavior.Stop};
                    canvas.BeginAnimation(UIElement.OpacityProperty,anim);
                }
            } else if(fadeIn) {
                canvas.BeginAnimation(UIElement.OpacityProperty,null);
                canvas.Opacity=1;
            }
        }
        internal void StopFade() {
            canvas.BeginAnimation(UIElement.OpacityProperty,null);
        }
        internal void SetMotion(bool moving) {
            if(moving && !motion.IsEnabled){motionTime.Start();motion.Start();}
            if(!moving && motion.IsEnabled){motion.Stop();motionTime.Stop();}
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
            surface=new Grid {Background=new SolidColorBrush(Color.FromRgb(24,24,43)),Opacity=0,ClipToBounds=true};
            var bmp=new BitmapImage();
            bmp.BeginInit();bmp.CacheOption=BitmapCacheOption.OnLoad;
            bmp.UriSource=new Uri(System.IO.Path.Combine(Program.Folder,"tail.jpg"));bmp.EndInit();bmp.Freeze();
            surface.Children.Add(new Image {Source=bmp,Stretch=Stretch.UniformToFill});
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
            video.Stretch=Stretch.UniformToFill; video.LoadedBehavior=MediaState.Manual;
            var stack=new Grid {ClipToBounds=true}; var still=new Image {Source=new BitmapImage(new Uri(System.IO.Path.Combine(Program.Folder,"poster.jpg"))),Stretch=Stretch.UniformToFill};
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
    internal sealed class Watcher {
        readonly DispatcherTimer clock=new DispatcherTimer();
        readonly Stopwatch time=Stopwatch.StartNew();
        readonly bool startQuiet;
        readonly string log;
        IntPtr host; Decor decor; Film film; Layout last;
        long nextFind,nextQuery,filmClosed=-10000; bool reading,first=true,pending,wasActive,fadeInNext;
        Rect recentArea=Rect.Empty;
        public Watcher(bool quiet,bool force,string reportPath) {
            startQuiet=quiet;pending=force;log=reportPath;
            clock.Interval=TimeSpan.FromMilliseconds(60);
            clock.Tick+=delegate {Tick();};clock.Start();
        }
        void Report(string s) {
            if(log!=null) try {File.AppendAllText(log,time.ElapsedMilliseconds+" "+s+Environment.NewLine);} catch(IOException){}
        }
        static IntPtr Host() {
            foreach(var p in Process.GetProcessesByName("ChatGPT")) using(p) try {
                if(p.MainWindowHandle!=IntPtr.Zero && p.MainModule.FileName.IndexOf(@"\WindowsApps\OpenAI.Codex_",StringComparison.OrdinalIgnoreCase)>=0) return p.MainWindowHandle;
            } catch(System.ComponentModel.Win32Exception){} catch(InvalidOperationException){}
            return IntPtr.Zero;
        }
        int generation;
        long validUntil; int emptyReads;
        void Conceal() {
            if(decor!=null){decor.StopFade();decor.SetMotion(false);if(decor.IsVisible)decor.Hide();}
        }
        void ResetSurface() {
            Conceal();last=null;generation++;nextQuery=0;emptyReads=0;fadeInNext=false;
        }
        void Query() {
            reading=true; var current=host; int ticket=generation;
            ThreadPool.QueueUserWorkItem(delegate {
                Layout found=null;
                try {found=Layout.Read(current);} catch(ElementNotAvailableException){} catch(COMException){} catch(InvalidOperationException){} catch(UnauthorizedAccessException){} catch(ArgumentException){} catch(System.TimeoutException){}
                var app=Application.Current;
                if(app==null || app.Dispatcher.HasShutdownStarted)return;
                app.Dispatcher.BeginInvoke(new Action(delegate {
                    reading=false;
                    if(host==current && ticket==generation) {
                        if(found==null || found.Client.IsEmpty){nextQuery=0;return;}
                        if(last!=null && last.Client==found.Client && last.Cuts.Count>0 && found.Cuts.Count==0 && ++emptyReads<2) {
                            nextQuery=0;return;
                        }
                        emptyReads=0;
                        if(last==null || found.Cuts.Count!=last.Cuts.Count)Report("protected="+found.Cuts.Count);
                        last=found;validUntil=time.ElapsedMilliseconds+5000;
                    }
                }));
            });
        }
        void Tick() {
            if(Program.Stop.WaitOne(0)) {Application.Current.Shutdown();return;}
            long now=time.ElapsedMilliseconds;
            if(Program.Play.WaitOne(0) && film==null && now-filmClosed>1200) {pending=true;Report("play-request");}
            if(host!=IntPtr.Zero&&!Native.IsWindow(host)) {
                ResetSurface();if(film!=null)film.Close();
                if(decor!=null){decor.Close();decor=null;} host=IntPtr.Zero;last=null;
            }
            if(host==IntPtr.Zero) {
                if(now<nextFind) return;
                nextFind=now+250; host=Host();
                if(host==IntPtr.Zero){first=false;return;}
                pending=pending||!first||!startQuiet;first=false;Report("attached");
            }
            var area=Native.Client(host);
            if(!Native.Visible(host)||area.IsEmpty) {
                ResetSurface();if(film!=null)film.Close();
                return;
            }
            bool active=Native.Active(host);
            if(active!=wasActive){wasActive=active;nextQuery=0;}
            // 首次创建或重新显示 owned WPF 窗口可能抬升其 owner；
            // 仅保留当前已显示的背景，首次显示或隐藏后重显延后到窗口激活时执行。
            if(!active && film==null && !pending && (decor==null || !decor.IsVisible))return;
            if(recentArea.IsEmpty || area.Size!=recentArea.Size)nextQuery=Math.Min(nextQuery,now+100);
            if(film!=null && recentArea!=area)film.MoveWithHost(area);
            recentArea=area;
            bool keepStale=!active && film==null && decor!=null && decor.IsVisible;
            Rect surface=last!=null && (now<validUntil || keepStale) ? last.Surface(area):Rect.Empty;
            // 开机动画待播、播放中及片尾淡出期间全程隐藏背景与圆形头像，避免盖在动画上方。
            if(film!=null || pending || surface.IsEmpty || Native.Fullscreen(host,area)) Conceal();
            else {
                if(decor==null){decor=new Decor(host);Report("wallpaper-ready");}
                bool doFade=fadeInNext;
                fadeInNext=false;
                decor.Paint(surface,last.ProjectAvatar(area),last.Cuts,doFade);
                if(!active && film==null && decor.IsVisible)
                    Native.FollowOwner(host,new WindowInteropHelper(decor).Handle);
                decor.SetMotion(true);
            }
            if(!reading&&now>=nextQuery) {
                nextQuery=now+(active||film!=null?240:1200);Query();
            }
            if(film==null && pending && active) {
                pending=false;
                film=new Film(host,area,Report);
                film.Closed+=delegate {film=null;filmClosed=time.ElapsedMilliseconds;fadeInNext=true;nextQuery=0;};
                Report("film-window");
                film.Show();
            }
        }
    }
    internal static class Program {
        internal static readonly string Folder=AppDomain.CurrentDomain.BaseDirectory;
        internal static EventWaitHandle Play,Stop;
        [STAThread] public static void Main(string[] args) {
            bool launch=Array.IndexOf(args,"--launch")>=0, quiet=Array.IndexOf(args,"--attach")>=0;
            string key=@"Local\CodexPortraitTheme-"+Process.GetCurrentProcess().SessionId;
            using(Play=new EventWaitHandle(false,EventResetMode.AutoReset,key+"-play"))
            using(Stop=new EventWaitHandle(false,EventResetMode.AutoReset,key+"-stop")){
                if(Array.IndexOf(args,"--stop")>=0){Stop.Set();return;}
                if(launch)Process.Start("explorer.exe",@"shell:AppsFolder\OpenAI.Codex_2p2nqsd0c76g0!App");
                bool owner;
                using(var mutex=new Mutex(true,key,out owner)) {
                    if(!owner){if(launch)Play.Set();return;}
                    var app=new Application {ShutdownMode=ShutdownMode.OnExplicitShutdown};
                    var watcher=new Watcher(quiet,launch,Array.Find(args,a=>a.EndsWith(".log",StringComparison.OrdinalIgnoreCase)));
                    app.Run(); GC.KeepAlive(watcher);
                }
            }
        }
    }
}

