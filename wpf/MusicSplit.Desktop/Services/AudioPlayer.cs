using System.IO;
using System.Windows.Media;

namespace MusicSplit.Desktop.Services;

/// <summary>
/// 音频试听播放器。
/// 先把音频下载到临时文件再播放，避免依赖系统的 HTTP 流式支持差异。
/// </summary>
public sealed class AudioPlayer : IDisposable
{
    private readonly MediaPlayer _player = new();
    private readonly string _cacheFolder;
    private string? _currentFile;
    private bool _isDisposed;

    public AudioPlayer()
    {
        _cacheFolder = Path.Combine(Path.GetTempPath(), "MusicSplit", "preview");
        Directory.CreateDirectory(_cacheFolder);
        _player.MediaOpened += (_, _) => MediaOpened?.Invoke(this, EventArgs.Empty);
        _player.MediaEnded += (_, _) => MediaEnded?.Invoke(this, EventArgs.Empty);
        _player.MediaFailed += (_, args) => MediaFailed?.Invoke(args.ErrorException?.Message ?? "播放失败");
        _player.Volume = 0.9;
    }

    public event EventHandler? MediaOpened;
    public event EventHandler? MediaEnded;
    public event Action<string>? MediaFailed;

    public bool HasMedia => _currentFile is not null && File.Exists(_currentFile);

    public TimeSpan Duration => _player.NaturalDuration.HasTimeSpan ? _player.NaturalDuration.TimeSpan : TimeSpan.Zero;

    public TimeSpan Position
    {
        get => _player.Position;
        set
        {
            if (value < TimeSpan.Zero)
            {
                value = TimeSpan.Zero;
            }
            var duration = Duration;
            if (duration > TimeSpan.Zero && value > duration)
            {
                value = duration;
            }
            _player.Position = value;
        }
    }

    public bool IsPlaying => _player.IsBuffering || (_player.Position > TimeSpan.Zero && !_isPaused);

    private bool _isPaused = true;

    public double Volume
    {
        get => _player.Volume;
        set => _player.Volume = Math.Clamp(value, 0.0, 1.0);
    }

    public void Load(string filePath)
    {
        ObjectDisposedException.ThrowIf(_isDisposed, this);
        if (!File.Exists(filePath))
        {
            throw new FileNotFoundException("音频文件不存在。", filePath);
        }
        if (string.Equals(_currentFile, filePath, StringComparison.OrdinalIgnoreCase))
        {
            return;
        }
        _player.Stop();
        _currentFile = filePath;
        _isPaused = true;
        _player.Open(new Uri(filePath, UriKind.Absolute));
    }

    public void Play()
    {
        if (!HasMedia)
        {
            return;
        }
        _player.Play();
        _isPaused = false;
    }

    public void Pause()
    {
        if (!HasMedia)
        {
            return;
        }
        _player.Pause();
        _isPaused = true;
    }

    public void TogglePlayPause()
    {
        if (_isPaused)
        {
            Play();
        }
        else
        {
            Pause();
        }
    }

    public void Stop()
    {
        _player.Stop();
        _isPaused = true;
    }

    /// <summary>临时文件路径：同一任务同一音轨复用，避免重复下载。</summary>
    public string BuildCachePath(string jobId, string stem, string extension)
    {
        var safeJob = SafeSegment(jobId);
        var safeStem = SafeSegment(stem);
        var safeExt = SafeSegment(extension.TrimStart('.'));
        return Path.Combine(_cacheFolder, $"{safeJob}-{safeStem}.{safeExt}");
    }

    private static string SafeSegment(string value)
    {
        var invalid = Path.GetInvalidFileNameChars();
        var builder = new System.Text.StringBuilder(value.Length);
        foreach (var ch in value)
        {
            builder.Append(Array.IndexOf(invalid, ch) >= 0 ? '_' : ch);
        }
        return builder.Length == 0 ? "unknown" : builder.ToString();
    }

    public void Dispose()
    {
        if (_isDisposed)
        {
            return;
        }
        _isDisposed = true;
        _player.Close();
    }
}