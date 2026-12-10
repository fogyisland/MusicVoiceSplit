using System.IO;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

namespace MusicSplit.Desktop
{
    /// <summary>应用入口。负责全局异常兜底与主窗口装配。</summary>
    public partial class App : Application
    {
        protected override void OnStartup(StartupEventArgs e)
        {
            base.OnStartup(e);

            DispatcherUnhandledException += OnDispatcherUnhandledException;
            AppDomain.CurrentDomain.UnhandledException += OnDomainUnhandledException;
            TaskScheduler.UnobservedTaskException += OnUnobservedTaskException;

            // 开发/自动化参数默认不生效，避免正式版被误用或拖慢启动
            var devToolsEnabled = string.Equals(
                Environment.GetEnvironmentVariable("MUSICSPLIT_DEV_TOOLS"),
                "1",
                StringComparison.OrdinalIgnoreCase);
            var devArgsRequested = e.Args.Any(
                arg => arg.StartsWith("--capture", StringComparison.OrdinalIgnoreCase) ||
                       arg.StartsWith("--selftest", StringComparison.OrdinalIgnoreCase));
            if (!devToolsEnabled && devArgsRequested)
            {
                Console.Error.WriteLine("[app] --capture / --selftest 需要先设置环境变量 MUSICSPLIT_DEV_TOOLS=1");
            }

            var capturePath = devToolsEnabled ? ReadCaptureArgument(e.Args, "--capture") : null;
            var selfTestFile = devToolsEnabled ? ReadCaptureArgument(e.Args, "--selftest") : null;

            if (selfTestFile is not null)
            {
                ScheduleSelfTest(selfTestFile);
                return;
            }
            if (capturePath is not null)
            {
                ScheduleCapture(capturePath);
            }
        }

        /// <summary>
        /// 自检模式：连接服务、上传指定文件、等待完成、导出结果截图，最后以退出码表示成败。
        /// 用于自动化端到端验证。
        /// </summary>
        private void ScheduleSelfTest(string audioPath)
        {
            Dispatcher.BeginInvoke(
                new Action(async () =>
                {
                    try
                    {
                        if (MainWindow?.DataContext is not ViewModels.MainViewModel vm)
                        {
                            Console.Error.WriteLine("[selftest] 主窗口未就绪");
                            Shutdown(2);
                            return;
                        }
                        var result = await vm.RunSelfTestAsync(audioPath);
                        Console.WriteLine($"[selftest] {(result.Ok ? "PASS" : "FAIL")} {result.Message}");
                        Shutdown(result.Ok ? 0 : 1);
                    }
                    catch (Exception ex)
                    {
                        Console.Error.WriteLine($"[selftest] 异常: {ex}");
                        Shutdown(3);
                    }
                }),
                DispatcherPriority.ApplicationIdle);
        }

        /// <summary>
        /// 支持 --capture &lt;输出路径&gt; 参数：启动后把窗口可视树渲染成 PNG 并退出。
        /// 用于自动化视觉检查（不依赖 DWM 抓屏）。
        /// </summary>
        private static string? ReadCaptureArgument(string[] args, string name)
        {
            for (var index = 0; index < args.Length; index++)
            {
                var arg = args[index];
                var prefix = name + "=";
                if (arg.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                {
                    return arg[prefix.Length..];
                }
                if (string.Equals(arg, name, StringComparison.OrdinalIgnoreCase) && index + 1 < args.Length)
                {
                    return args[index + 1];
                }
            }
            return null;
        }

        private void ScheduleCapture(string outputPath)
        {
            Dispatcher.BeginInvoke(
                new Action(async () =>
                {
                    try
                    {
                        var window = MainWindow;
                        if (window is null)
                        {
                            Shutdown(2);
                            return;
                        }
                        // 等待首次布局与异步连接完成
                        await Task.Delay(TimeSpan.FromSeconds(4));
                        window.UpdateLayout();
                        await Dispatcher.Yield(DispatcherPriority.ApplicationIdle);

                        var width = (int)Math.Max(1, window.ActualWidth);
                        var height = (int)Math.Max(1, window.ActualHeight);
                        var content = (FrameworkElement)window.Content;
                        content.UpdateLayout();

                        // 先铺不透明背景，再叠加可视树；否则半透明元素在抓图里会丢 alpha 变成纯白
                        var bitmap = new RenderTargetBitmap(width, height, 96, 96, PixelFormats.Pbgra32);
                        var backdrop = new DrawingVisual();
                        using (var context = backdrop.RenderOpen())
                        {
                            var background = Application.Current.Resources["WindowBackground"] as Brush
                                             ?? new SolidColorBrush(Color.FromRgb(0x0A, 0x0B, 0x14));
                            context.DrawRectangle(background, null, new Rect(0, 0, width, height));
                        }
                        bitmap.Render(backdrop);
                        bitmap.Render(content);

                        var directory = Path.GetDirectoryName(outputPath);
                        if (!string.IsNullOrEmpty(directory))
                        {
                            Directory.CreateDirectory(directory);
                        }
                        var encoder = new PngBitmapEncoder();
                        encoder.Frames.Add(BitmapFrame.Create(bitmap));
                        await using (var stream = File.Create(outputPath))
                        {
                            encoder.Save(stream);
                        }
                        Console.WriteLine($"[capture] saved {outputPath} ({width}x{height})");
                        Shutdown(0);
                    }
                    catch (Exception ex)
                    {
                        Console.Error.WriteLine($"[capture] 失败: {ex}");
                        Shutdown(1);
                    }
                }),
                DispatcherPriority.ApplicationIdle);
        }

        private void OnDispatcherUnhandledException(object sender, DispatcherUnhandledExceptionEventArgs e)
        {
            // UI 线程异常不能静默：提示用户并记录，避免应用无响应退出
            Console.Error.WriteLine($"[ui] 未处理的界面异常: {e.Exception}");
            MessageBox.Show(
                $"发生未处理的界面异常：\n\n{e.Exception.Message}",
                "MusicSplit",
                MessageBoxButton.OK,
                MessageBoxImage.Error);
            e.Handled = true;
        }

        private void OnDomainUnhandledException(object sender, UnhandledExceptionEventArgs e)
        {
            var error = e.ExceptionObject as Exception;
            Console.Error.WriteLine($"[app] 未处理的严重异常: {error}");
            MessageBox.Show(
                $"发生未处理的严重异常：\n\n{error?.Message ?? "未知错误"}",
                "MusicSplit",
                MessageBoxButton.OK,
                MessageBoxImage.Error);
        }

        private void OnUnobservedTaskException(object? sender, UnobservedTaskExceptionEventArgs e)
        {
            // 标记为已观察，防止进程被 CLR 终止
            e.SetObserved();
            System.Diagnostics.Debug.WriteLine($"[MusicSplit] 未观察的异步异常: {e.Exception}");
        }
    }
}