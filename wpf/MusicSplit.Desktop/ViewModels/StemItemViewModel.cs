using System.IO;
using System.Windows;
using MusicSplit.Desktop.Models;
using MusicSplit.Desktop.Services;

namespace MusicSplit.Desktop.ViewModels;

/// <summary>单条分离音轨的展示与操作。</summary>
public sealed class StemItemViewModel : ObservableObject
{
    private readonly MainViewModel _owner;
    private bool _isPlaying;
    private bool _isActive;

    public StemItemViewModel(MainViewModel owner, JobDto job, OutputFileDto output)
    {
        _owner = owner;
        JobId = job.JobId;
        Stem = output.Stem;
        Label = output.Label;
        Format = output.Format;
        SizeBytes = output.SizeBytes;
        DurationSec = output.DurationSec;
        FileName = output.FileName;

        TogglePlayCommand = new AsyncRelayCommand(TogglePlayAsync);
        DownloadCommand = new AsyncRelayCommand(DownloadAsync);
    }

    public string JobId { get; }
    public string Stem { get; }
    public string Label { get; }
    public string Format { get; }
    public long SizeBytes { get; }
    public double DurationSec { get; }
    public string FileName { get; }

    public string Badge => Stem switch
    {
        "vocals" => "VOX",
        "no_vocals" => "伴",
        "drums" => "鼓",
        "bass" => "贝",
        "other" => "他",
        _ => "音",
    };

    public string AccentKind => Stem == "no_vocals" ? "secondary" : "primary";

    public string MetaText =>
        $"{Format.ToUpperInvariant()} · {FormatSize(SizeBytes)} · {FormatDuration(DurationSec)}";

    public bool IsActive
    {
        get => _isActive;
        set => SetProperty(ref _isActive, value);
    }

    public bool IsPlaying
    {
        get => _isPlaying;
        set
        {
            if (SetProperty(ref _isPlaying, value))
            {
                OnPropertyChanged(nameof(PlayGlyph));
                OnPropertyChanged(nameof(PlayText));
            }
        }
    }

    public string PlayGlyph => IsPlaying ? "⏸" : "▶";

    public string PlayText => IsPlaying ? "暂停" : "试听";

    public AsyncRelayCommand TogglePlayCommand { get; }
    public AsyncRelayCommand DownloadCommand { get; }

    private async Task TogglePlayAsync()
    {
        await _owner.TogglePlayAsync(this).ConfigureAwait(true);
    }

    private async Task DownloadAsync()
    {
        await _owner.DownloadStemAsync(this).ConfigureAwait(true);
    }

    private static string FormatSize(long bytes)
    {
        const double kb = 1024d;
        if (bytes < kb)
        {
            return $"{bytes} B";
        }
        if (bytes < kb * kb)
        {
            return $"{bytes / kb:F0} KB";
        }
        return $"{bytes / (kb * kb):F1} MB";
    }

    private static string FormatDuration(double seconds)
    {
        if (seconds <= 0)
        {
            return "—";
        }
        var total = (int)Math.Round(seconds);
        return $"{total / 60}:{total % 60:00}";
    }
}

/// <summary>历史任务条目。</summary>
public sealed class HistoryItemViewModel
{
    public HistoryItemViewModel(JobDto job)
    {
        Job = job;
    }

    public JobDto Job { get; }
    public string Title => Job.SourceName;

    public string Subtitle =>
        $"{StatusLabel} · {DateTimeOffset.FromUnixTimeSeconds((long)Job.CreatedAt):HH:mm:ss}";

    public string StatusLabel => Job.Status switch
    {
        "queued" => "排队中",
        "running" => "分离中",
        "done" => "已完成",
        "failed" => "失败",
        "canceled" => "已取消",
        _ => Job.Status,
    };

    public bool IsDone => Job.Status == "done";
}

/// <summary>UI 线程调度辅助。</summary>
internal static class UiThread
{
    public static void Run(Action action)
    {
        var dispatcher = Application.Current?.Dispatcher;
        if (dispatcher is null || dispatcher.CheckAccess())
        {
            action();
            return;
        }
        dispatcher.Invoke(action);
    }
}