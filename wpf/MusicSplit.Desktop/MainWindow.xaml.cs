using System.Windows;
using System.Windows.Controls;
using MusicSplit.Desktop.ViewModels;

namespace MusicSplit.Desktop;

/// <summary>主窗口。负责装配 ViewModel 并处理少量纯视图交互。</summary>
public partial class MainWindow : Window
{
    private readonly MainViewModel _viewModel;

    public MainWindow()
    {
        InitializeComponent();
        _viewModel = new MainViewModel();
        DataContext = _viewModel;

        // 让底部播放条只在有音轨且正在试听时展示
        _viewModel.PropertyChanged += (_, args) =>
        {
            if (args.PropertyName == nameof(MainViewModel.HasActiveStem) ||
                args.PropertyName == nameof(MainViewModel.Stems))
            {
                UpdatePlaybackBar();
            }
        };
    }

    private void UpdatePlaybackBar()
    {
        // 播放条可见性完全由绑定控制，这里只保证窗口关闭时能停止播放
        if (DataContext is MainViewModel vm)
        {
            _ = vm;
        }
    }

    private async void OnHistoryItemClick(object sender, RoutedEventArgs e)
    {
        if (sender is not Button { Tag: HistoryItemViewModel item })
        {
            return;
        }
        await _viewModel.LoadHistoryJobAsync(item);
    }

    private async void OnHistoryDeleteClick(object sender, RoutedEventArgs e)
    {
        // 内层按钮位于外层“打开任务”按钮中，必须阻止 Click 继续冒泡
        e.Handled = true;
        if (sender is not Button { Tag: HistoryItemViewModel item })
        {
            return;
        }
        var confirm = MessageBox.Show(
            this,
            $"确定删除「{item.Title}」及其输出文件？",
            "MusicSplit",
            MessageBoxButton.OKCancel,
            MessageBoxImage.Question);
        if (confirm != MessageBoxResult.OK)
        {
            return;
        }
        await _viewModel.DeleteHistoryJobAsync(item);
    }

    protected override void OnClosed(EventArgs e)
    {
        _viewModel.Dispose();
        base.OnClosed(e);
    }
}