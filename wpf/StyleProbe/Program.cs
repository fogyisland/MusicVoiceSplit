using System;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;

internal static class Program
{
    [STAThread]
    private static int Main()
    {
        var app = new Application();
        app.Resources.MergedDictionaries.Add(new ResourceDictionary
        {
            Source = new Uri("pack://application:,,,/MusicSplit.Desktop;component/Themes/Dark.xaml"),
        });

        var panel = new StackPanel { Background = new SolidColorBrush(Color.FromRgb(0x0A, 0x0B, 0x14)) };
        panel.Children.Add(new TextBlock
        {
            Text = "TextBox with InputBox style:",
            Foreground = Brushes.White,
            Margin = new Thickness(8),
        });
        var box = new TextBox
        {
            Style = (Style)app.Resources["InputBox"],
            Text = "http://127.0.0.1:8711",
            Width = 270,
            Height = 32,
            Margin = new Thickness(8),
            VerticalContentAlignment = VerticalAlignment.Center,
        };
        panel.Children.Add(box);
        panel.Children.Add(new TextBlock
        {
            Text = "Default TextBox for comparison:",
            Foreground = Brushes.White,
            Margin = new Thickness(8),
        });
        panel.Children.Add(new TextBox
        {
            Text = "http://127.0.0.1:8711",
            Width = 270,
            Height = 32,
            Margin = new Thickness(8),
            Foreground = Brushes.White,
            Background = new SolidColorBrush(Color.FromRgb(0x1B, 0x1E, 0x32)),
            BorderBrush = Brushes.DimGray,
        });

        var window = new Window
        {
            Content = panel,
            Width = 340,
            Height = 220,
            Background = new SolidColorBrush(Color.FromRgb(0x0A, 0x0B, 0x14)),
            WindowStartupLocation = WindowStartupLocation.Manual,
            Left = -4000,
            Top = -4000,
        };
        window.Show();
        window.UpdateLayout();
        panel.UpdateLayout();

        Console.WriteLine($"textbox text='{box.Text}' actual={box.ActualWidth}x{box.ActualHeight} template={box.Template?.GetType().Name}");
        Console.WriteLine($"foreground={box.Foreground}");

        var bitmap = new RenderTargetBitmap(340, 220, 96, 96, PixelFormats.Pbgra32);
        bitmap.Render(panel);
        var encoder = new PngBitmapEncoder();
        encoder.Frames.Add(BitmapFrame.Create(bitmap));
        Directory.CreateDirectory(@"D:\Temp\opencode\shots");
        using (var stream = File.Create(@"D:\Temp\opencode\shots\textbox.png"))
        {
            encoder.Save(stream);
        }
        Console.WriteLine("saved textbox.png");
        window.Close();
        return 0;
    }
}