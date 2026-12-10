using System.Collections.ObjectModel;
using System.Diagnostics;
using System.IO;
using System.Windows;
using MusicSplit.Desktop.Models;
using MusicSplit.Desktop.Services;

namespace MusicSplit.Desktop.ViewModels;

/// <summary>主窗口视图模型：连接管理、上传分离、进度轮询、试听与下载。</summary>
public sealed class MainViewModel : ObservableObject, IDisposable
{
    private readonly SplitApiClient _api = new();
    private readonly SettingsStore _settingsStore = new();
    private readonly AudioPlayer _player = new();
    private readonly CancellationTokenSource _lifetime = new();

    private AppSettings _settings;
    private JobDto? _currentJob;
    private CancellationTokenSource? _jobWatch;
    private bool _isDisposed;
    private bool _isBusy;
    private bool _isConnected;
    private string _engineStatus = "未连接";
    private string _statusDetail = "请输入服务地址并点击「连接」。";
    private string _serverUrl;
    private string _selectedFilePath = string.Empty;
    private double _uploadProgress;
    private double _jobProgress;
    private string _progressStage = "等待开始";
    private string _errorMessage = string.Empty;
    private bool _hasError;
    private bool _isRunningJob;
    private bool _isUploading;
    private string _deviceLabel = "—";
    private double _playbackPosition;
    private bool _isPlaying;
    private bool _suppressSeek;
    private string _activeStemKey = string.Empty;
    private string _volumeText = "90%";

    public MainViewModel()
    {
        _settings = _settingsStore.Load();
        _serverUrl = _settings.ServerUrl;
        _authToken = _settings.AuthToken;
        _player.Volume = _settings.Volume;
        _volumeText = $"{_settings.Volume * 100:F0}%";
        _player.MediaOpened += OnMediaOpened;
        _player.MediaEnded += OnMediaEnded;
        _player.MediaFailed += OnMediaFailed;
        Stems.CollectionChanged += (_, _) =>
        {
            OnPropertyChanged(nameof(HasStems));
            OnPropertyChanged(nameof(SummaryText));
            OnPropertyChanged(nameof(ShowIdleState));
        };

        ConnectCommand = new AsyncRelayCommand(ConnectAsync, () => !IsBusy);
        BrowseFileCommand = new RelayCommand(BrowseFile, () => !IsRunningJob);
        ClearFileCommand = new RelayCommand(ClearFile, () => !IsRunningJob && HasFile);
        StartCommand = new AsyncRelayCommand(StartAsync, () => HasFile && IsConnected && !IsRunningJob);
        CancelCommand = new AsyncRelayCommand(CancelAsync, () => IsRunningJob);
        PlayPauseCommand = new RelayCommand(PlayPause, () => HasActiveStem);
        StopCommand = new RelayCommand(StopPlayback, () => HasActiveStem);
        OpenDownloadFolderCommand = new RelayCommand(OpenDownloadFolder);
        RefreshHistoryCommand = new AsyncRelayCommand(() => LoadHistoryAsync(_lifetime.Token));
        ClearErrorCommand = new RelayCommand(() => HasError = false);

        _ = RefreshConnectionAsync();
    }

    // ---------------- 集合 ----------------

    public RangeObservableCollection<StemItemViewModel> Stems { get; } = new();
    public ObservableCollection<HistoryItemViewModel> History { get; } = new();

    // ---------------- 命令 ----------------

    public AsyncRelayCommand ConnectCommand { get; }
    public RelayCommand BrowseFileCommand { get; }
    public RelayCommand ClearFileCommand { get; }
    public AsyncRelayCommand StartCommand { get; }
    public AsyncRelayCommand CancelCommand { get; }
    public RelayCommand PlayPauseCommand { get; }
    public RelayCommand StopCommand { get; }
    public RelayCommand OpenDownloadFolderCommand { get; }
    public AsyncRelayCommand RefreshHistoryCommand { get; }
    public RelayCommand ClearErrorCommand { get; }

    // ---------------- 属性 ----------------

    public string ServerUrl
    {
        get => _serverUrl;
        set
        {
            if (SetProperty(ref _serverUrl, value))
            {
                IsConnected = false;
                EngineStatus = "未连接";
                StatusDetail = "地址已修改，请重新连接。";
                StartCommand.RaiseCanExecuteChanged();
            }
        }
    }

    private string _authToken;

    public string AuthToken
    {
        get => _authToken;
        set
        {
            if (SetProperty(ref _authToken, value))
            {
                _api.SetAuthToken(value);
                IsConnected = false;
                EngineStatus = "未连接";
                StatusDetail = "令牌已修改，请重新连接。";
            }
        }
    }

    public bool IsConnected
    {
        get => _isConnected;
        private set
        {
            if (SetProperty(ref _isConnected, value))
            {
                OnPropertyChanged(nameof(ConnectionBadge));
                OnPropertyChanged(nameof(ConnectionBrushKey));
                StartCommand.RaiseCanExecuteChanged();
            }
        }
    }

    public string ConnectionBadge => IsConnected ? $"已连接 · {DeviceLabel}" : "未连接";

    public string ConnectionBrushKey => IsConnected ? "OkBrush" : "DangerBrush";

    public string EngineStatus
    {
        get => _engineStatus;
        private set => SetProperty(ref _engineStatus, value);
    }

    public string StatusDetail
    {
        get => _statusDetail;
        private set => SetProperty(ref _statusDetail, value);
    }

    public string DeviceLabel
    {
        get => _deviceLabel;
        private set
        {
            if (SetProperty(ref _deviceLabel, value))
            {
                OnPropertyChanged(nameof(ConnectionBadge));
            }
        }
    }

    public bool IsBusy
    {
        get => _isBusy;
        private set
        {
            if (SetProperty(ref _isBusy, value))
            {
                ConnectCommand.RaiseCanExecuteChanged();
            }
        }
    }

    public string SelectedFilePath
    {
        get => _selectedFilePath;
        private set
        {
            if (SetProperty(ref _selectedFilePath, value))
            {
                OnPropertyChanged(nameof(HasFile));
                OnPropertyChanged(nameof(SelectedFileName));
                OnPropertyChanged(nameof(SelectedFileDetail));
                ClearFileCommand.RaiseCanExecuteChanged();
                StartCommand.RaiseCanExecuteChanged();
            }
        }
    }

    public bool HasFile => !string.IsNullOrWhiteSpace(SelectedFilePath) && File.Exists(SelectedFilePath);

    public string SelectedFileName => HasFile ? Path.GetFileName(SelectedFilePath) : "尚未选择文件";

    public string SelectedFileDetail
    {
        get
        {
            if (!HasFile)
            {
                return "支持 MP3 / WAV / FLAC / M4A / MP4 等";
            }
            var info = new FileInfo(SelectedFilePath);
            return $"{info.Extension.TrimStart('.').ToUpperInvariant()} · {FormatBytes(info.Length)}";
        }
    }

    public string StemMode
    {
        get => _settings.LastStemMode;
        set
        {
            if (_settings.LastStemMode == value)
            {
                return;
            }
            _settings.LastStemMode = value;
            OnPropertyChanged();
            OnPropertyChanged(nameof(IsVocalsMode));
            OnPropertyChanged(nameof(IsFourStemMode));
            PersistSettings();
        }
    }

    public bool IsVocalsMode
    {
        get => StemMode == "vocals";
        set
        {
            if (value)
            {
                StemMode = "vocals";
            }
        }
    }

    public bool IsFourStemMode
    {
        get => StemMode == "four";
        set
        {
            if (value)
            {
                StemMode = "four";
            }
        }
    }

    public bool IsSixStemMode
    {
        get => StemMode == "six";
        set
        {
            if (value)
            {
                StemMode = "six";
            }
        }
    }

    public string OutputFormat
    {
        get => _settings.LastOutputFormat;
        set
        {
            if (_settings.LastOutputFormat == value)
            {
                return;
            }
            _settings.LastOutputFormat = value;
            OnPropertyChanged();
            OnPropertyChanged(nameof(IsWav));
            OnPropertyChanged(nameof(IsFlac));
            OnPropertyChanged(nameof(IsMp3));
            PersistSettings();
        }
    }

    public bool IsWav
    {
        get => OutputFormat == "wav";
        set
        {
            if (value)
            {
                OutputFormat = "wav";
            }
        }
    }

    public bool IsFlac
    {
        get => OutputFormat == "flac";
        set
        {
            if (value)
            {
                OutputFormat = "flac";
            }
        }
    }

    public bool IsMp3
    {
        get => OutputFormat == "mp3";
        set
        {
            if (value)
            {
                OutputFormat = "mp3";
            }
        }
    }

    public double UploadProgress
    {
        get => _uploadProgress;
        private set => SetProperty(ref _uploadProgress, value);
    }

    public double JobProgress
    {
        get => _jobProgress;
        private set
        {
            if (SetProperty(ref _jobProgress, value))
            {
                OnPropertyChanged(nameof(JobProgressText));
            }
        }
    }

    public string JobProgressText => $"{JobProgress * 100:F0}%";

    public string ProgressStage
    {
        get => _progressStage;
        private set => SetProperty(ref _progressStage, value);
    }

    public bool IsUploading
    {
        get => _isUploading;
        private set
        {
            if (SetProperty(ref _isUploading, value))
            {
                OnPropertyChanged(nameof(ShowJobProgress));
            }
        }
    }

    public bool IsRunningJob
    {
        get => _isRunningJob;
        private set
        {
            if (SetProperty(ref _isRunningJob, value))
            {
                OnPropertyChanged(nameof(ShowJobProgress));
                OnPropertyChanged(nameof(ShowIdleState));
                BrowseFileCommand.RaiseCanExecuteChanged();
                ClearFileCommand.RaiseCanExecuteChanged();
                StartCommand.RaiseCanExecuteChanged();
                CancelCommand.RaiseCanExecuteChanged();
            }        }
    }

    public bool ShowJobProgress => IsRunningJob || IsUploading;

    public bool ShowIdleState => !ShowJobProgress && Stems.Count == 0 && !HasError;

    public bool HasStems => Stems.Count > 0;

    public bool HasError
    {
        get => _hasError;
        private set
        {
            if (SetProperty(ref _hasError, value))
            {
                OnPropertyChanged(nameof(ShowIdleState));
            }
        }
    }

    public string ErrorMessage
    {
        get => _errorMessage;
        private set => SetProperty(ref _errorMessage, value);
    }

    public string SummaryText
    {
        get
        {
            if (Stems.Count == 0)
            {
                return string.Empty;
            }
            var job = _currentJob;
            if (job is null)
            {
                return $"{Stems.Count} 条音轨";
            }
            var parts = new List<string> { $"{Stems.Count} 条音轨" };
            if (job.DurationSec > 0)
            {
                parts.Add($"时长 {TimeSpan.FromSeconds(job.DurationSec):m\\:ss}");
            }
            if (job.ElapsedSec > 0)
            {
                parts.Add($"耗时 {job.ElapsedSec:F1}s");
            }
            if (!string.IsNullOrWhiteSpace(job.Device))
            {
                parts.Add(job.Device.ToUpperInvariant());
            }
            return string.Join(" · ", parts);
        }
    }

    public double PlaybackPosition
    {
        get => _playbackPosition;
        set
        {
            if (_suppressSeek)
            {
                return;
            }
            if (SetProperty(ref _playbackPosition, value))
            {
                _player.Position = TimeSpan.FromSeconds(value);
            }
        }
    }

    public double PlaybackDuration => Math.Max(1.0, _player.Duration.TotalSeconds);

    public string PlaybackPositionText => TimeSpan.FromSeconds(PlaybackPosition).ToString(@"m\:ss");

    public string PlaybackDurationText => _player.Duration > TimeSpan.Zero
        ? _player.Duration.ToString(@"m\:ss")
        : "--:--";

    public bool IsPlaying
    {
        get => _isPlaying;
        private set
        {
            if (SetProperty(ref _isPlaying, value))
            {
                OnPropertyChanged(nameof(PlayPauseGlyph));
                foreach (var stem in Stems)
                {
                    stem.IsPlaying = value && stem.Stem == _activeStemKey;
                }
            }
        }
    }

    public string PlayPauseGlyph => IsPlaying ? "⏸" : "▶";

    public bool HasActiveStem => !string.IsNullOrEmpty(_activeStemKey);

    public double Volume
    {
        get => _settings.Volume;
        set
        {
            var clamped = Math.Clamp(value, 0.0, 1.0);
            if (Math.Abs(_settings.Volume - clamped) < 0.001)
            {
                return;
            }
            _settings.Volume = clamped;
            _player.Volume = clamped;
            _volumeText = $"{clamped * 100:F0}%";
            OnPropertyChanged();
            OnPropertyChanged(nameof(VolumeText));
            PersistSettings();
        }
    }

    public string VolumeText => _volumeText;

    public string DownloadFolder
    {
        get => _settings.DownloadFolder;
        set
        {
            if (_settings.DownloadFolder == value)
            {
                return;
            }
            _settings.DownloadFolder = value;
            OnPropertyChanged();
            PersistSettings();
        }
    }

    // ---------------- 连接 ----------------

    public async Task RefreshConnectionAsync()
    {
        await ConnectAsync(showErrors: false).ConfigureAwait(true);
    }

    private async Task ConnectAsync() => await ConnectAsync(showErrors: true).ConfigureAwait(true);

    private async Task ConnectAsync(bool showErrors)
    {
        if (IsBusy)
        {
            return;
        }
        IsBusy = true;
        HasError = false;
        try
        {
            if (!Uri.TryCreate(ServerUrl?.Trim(), UriKind.Absolute, out var uri) ||
                (uri.Scheme != Uri.UriSchemeHttp && uri.Scheme != Uri.UriSchemeHttps))
            {
                throw new ApiException("服务地址格式不正确，示例：http://192.168.1.10:8711");
            }

            _api.SetBaseAddress(uri);
            _api.SetAuthToken(AuthToken);
            var health = await _api.GetHealthAsync(_lifetime.Token).ConfigureAwait(true);
            IsConnected = true;
            DeviceLabel = string.IsNullOrWhiteSpace(health.Engine.Device)
                ? "CPU"
                : health.Engine.Device.ToUpperInvariant();
            EngineStatus = health.Engine.Ready ? "引擎就绪" : "引擎加载中";
            StatusDetail = $"模型 {health.Engine.Model} · {health.Engine.SampleRate} Hz · 上限 {health.Limits.MaxUploadMb} MB";
            _settings.ServerUrl = ServerUrl!.Trim();
            _settings.AuthToken = AuthToken?.Trim() ?? string.Empty;
            PersistSettings();
            await LoadHistoryAsync(_lifetime.Token).ConfigureAwait(true);
        }
        catch (ApiException ex)
        {
            IsConnected = false;
            EngineStatus = "连接失败";
            StatusDetail = ex.Message;
            if (showErrors)
            {
                ShowError(ex.Message);
            }
        }
        catch (OperationCanceledException)
        {
            // 应用正在退出，无需处理
        }
        finally
        {
            IsBusy = false;
        }
    }

    // ---------------- 文件 ----------------

    private void BrowseFile()
    {
        var dialog = new Microsoft.Win32.OpenFileDialog
        {
            Title = "选择要分离的音频",
            Filter = "音频/视频|*.mp3;*.wav;*.flac;*.m4a;*.aac;*.ogg;*.opus;*.wma;*.aiff;*.aif;*.mp4;*.mkv;*.mov;*.webm;*.amr|所有文件|*.*",
            CheckFileExists = true,
        };
        if (!string.IsNullOrWhiteSpace(_settings.LastBrowseFolder) && Directory.Exists(_settings.LastBrowseFolder))
        {
            dialog.InitialDirectory = _settings.LastBrowseFolder;
        }
        if (dialog.ShowDialog() == true)
        {
            SelectedFilePath = dialog.FileName;
            _settings.LastBrowseFolder = Path.GetDirectoryName(dialog.FileName) ?? string.Empty;
            PersistSettings();
            HasError = false;
            OnPropertyChanged(nameof(ShowIdleState));
        }
    }

    private void ClearFile()
    {
        SelectedFilePath = string.Empty;
        OnPropertyChanged(nameof(ShowIdleState));
    }

    /// <summary>
    /// 自动化自检：连接服务 → 选择文件 → 开始分离 → 等待完成 → 校验输出。
    /// 供 --selftest 参数调用，也可用于回归测试。
    /// </summary>
    public async Task<(bool Ok, string Message)> RunSelfTestAsync(string audioPath, string? stemMode = null, string? format = null)
    {
        if (!File.Exists(audioPath))
        {
            return (false, $"文件不存在: {audioPath}");
        }

        if (!IsConnected)
        {
            await ConnectAsync(showErrors: false).ConfigureAwait(true);
        }
        if (!IsConnected)
        {
            return (false, $"无法连接服务 {ServerUrl}（{StatusDetail}）");
        }

        if (!string.IsNullOrWhiteSpace(stemMode))
        {
            StemMode = stemMode;
        }
        if (!string.IsNullOrWhiteSpace(format))
        {
            OutputFormat = format;
        }

        SelectedFilePath = Path.GetFullPath(audioPath);
        if (!HasFile)
        {
            return (false, "未能选中文件");
        }

        await StartAsync().ConfigureAwait(true);
        if (!IsRunningJob && !HasStems)
        {
            return (false, $"提交失败: {ErrorMessage}");
        }

        var deadline = DateTime.UtcNow.AddMinutes(10);
        while (IsRunningJob && DateTime.UtcNow < deadline)
        {
            await Task.Delay(300).ConfigureAwait(true);
        }

        if (IsRunningJob)
        {
            return (false, "等待超时");
        }
        if (HasError)
        {
            return (false, $"任务失败: {ErrorMessage}");
        }
        if (Stems.Count == 0)
        {
            return (false, "任务完成但没有音轨");
        }

        var details = string.Join("; ", Stems.Select(item => $"{item.Stem}={item.SizeBytes}B"));
        return (true, $"{Stems.Count} 条音轨 [{details}] 摘要={SummaryText}");
    }

    // ---------------- 分离 ----------------

    private async Task StartAsync()
    {
        if (!HasFile)
        {
            ShowError("请先选择文件。");
            return;
        }
        if (!_api.HasBaseAddress)
        {
            ShowError("请先连接服务。");
            return;
        }
        if (IsRunningJob)
        {
            return;
        }

        HasError = false;
        Stems.ReplaceAll(Array.Empty<StemItemViewModel>());
        OnPropertyChanged(nameof(SummaryText));
        OnPropertyChanged(nameof(ShowIdleState));
        IsRunningJob = true;
        IsUploading = true;
        UploadProgress = 0;
        JobProgress = 0;
        ProgressStage = "上传文件";
        _currentJob = null;
        OnPropertyChanged(nameof(ShowJobProgress));

        _jobWatch?.Cancel();
        _jobWatch?.Dispose();
        _jobWatch = CancellationTokenSource.CreateLinkedTokenSource(_lifetime.Token);

        try
        {
            var uploadProgress = new Progress<double>(value =>
            {
                UploadProgress = value;
                JobProgress = value * 0.15;
                ProgressStage = $"上传中 {value * 100:F0}%";
            });

            var job = await _api.UploadAsync(
                    SelectedFilePath,
                    StemMode,
                    OutputFormat,
                    uploadProgress,
                    _jobWatch.Token)
                .ConfigureAwait(true);

            _currentJob = job;
            IsUploading = false;
            ProgressStage = string.IsNullOrWhiteSpace(job.Stage) ? "排队中" : job.Stage;
            JobProgress = Math.Max(job.Progress * 0.15, JobProgress);
            _ = WatchJobAsync(job.JobId, _jobWatch.Token);
        }
        catch (OperationCanceledException)
        {
            IsRunningJob = false;
            IsUploading = false;
            ProgressStage = "已取消";
            OnPropertyChanged(nameof(ShowIdleState));
        }
        catch (ApiException ex)
        {
            IsRunningJob = false;
            IsUploading = false;
            ShowError(ex.Message);
        }
        catch (IOException ex)
        {
            IsRunningJob = false;
            IsUploading = false;
            ShowError($"读取文件失败：{ex.Message}");
        }
    }

    private async Task WatchJobAsync(string jobId, CancellationToken cancellationToken)
    {
        var delay = TimeSpan.FromMilliseconds(700);
        while (!cancellationToken.IsCancellationRequested)
        {
            try
            {
                var job = await _api.GetJobAsync(jobId, cancellationToken).ConfigureAwait(true);
                _currentJob = job;
                JobProgress = Math.Max(0.15, job.Progress);
                ProgressStage = string.IsNullOrWhiteSpace(job.Stage) ? "处理中" : job.Stage;

                if (job.IsFinished)
                {
                    IsRunningJob = false;
                    IsUploading = false;
                    ApplyFinishedJob(job);
                    await LoadHistoryAsync(cancellationToken).ConfigureAwait(true);
                    return;
                }
            }
            catch (OperationCanceledException)
            {
                return;
            }
            catch (ApiException ex)
            {
                IsRunningJob = false;
                IsUploading = false;
                ShowError($"获取进度失败：{ex.Message}");
                return;
            }

            try
            {
                await Task.Delay(delay, cancellationToken).ConfigureAwait(true);
            }
            catch (OperationCanceledException)
            {
                return;
            }
        }
    }

    private void ApplyFinishedJob(JobDto job)
    {
        switch (job.Status)
        {
            case "done":
                JobProgress = 1.0;
                ProgressStage = "完成";
                var items = job.Outputs
                    .Select(output => new StemItemViewModel(this, job, output))
                    .ToList();
                Stems.ReplaceAll(items);
                _activeStemKey = string.Empty;
                IsPlaying = false;
                PlayPauseCommand.RaiseCanExecuteChanged();
                StopCommand.RaiseCanExecuteChanged();
                OnPropertyChanged(nameof(SummaryText));
                OnPropertyChanged(nameof(ShowIdleState));
                EngineStatus = "引擎就绪";
                break;

            case "failed":
                ShowError(string.IsNullOrWhiteSpace(job.Message) ? "分离失败。" : job.Message);
                break;

            case "canceled":
                ProgressStage = "已取消";
                OnPropertyChanged(nameof(ShowIdleState));
                break;
        }
    }

    private async Task CancelAsync()
    {
        var job = _currentJob;
        if (job is null || !job.IsRunning)
        {
            _jobWatch?.Cancel();
            IsRunningJob = false;
            IsUploading = false;
            ProgressStage = "已取消";
            OnPropertyChanged(nameof(ShowIdleState));
            return;
        }

        try
        {
            await _api.CancelAsync(job.JobId, _lifetime.Token).ConfigureAwait(true);
            ProgressStage = "正在取消…";
        }
        catch (ApiException ex)
        {
            ShowError($"取消失败：{ex.Message}");
        }
    }

    // ---------------- 试听 ----------------

    internal async Task TogglePlayAsync(StemItemViewModel stem)
    {
        try
        {
            if (_activeStemKey == stem.Stem && _player.HasMedia)
            {
                _player.TogglePlayPause();
                IsPlaying = _player.IsPlaying;
                OnPropertyChanged(nameof(PlayPauseGlyph));
                foreach (var item in Stems)
                {
                    item.IsPlaying = IsPlaying && item.Stem == stem.Stem;
                }
                return;
            }

            var cachePath = _player.BuildCachePath(stem.JobId, stem.Stem, stem.Format);
            if (!File.Exists(cachePath))
            {
                ProgressStage = $"下载 {stem.Label}…";
                IsUploading = true;
                var progress = new Progress<double>(value => JobProgress = value);
                await _api.DownloadToFileAsync(stem.JobId, stem.Stem, cachePath, progress, _lifetime.Token)
                    .ConfigureAwait(true);
            }

            IsUploading = false;
            foreach (var item in Stems)
            {
                item.IsActive = item == stem;
            }
            _activeStemKey = stem.Stem;
            _player.Load(cachePath);
            _player.Play();
            IsPlaying = true;
            foreach (var item in Stems)
            {
                item.IsPlaying = item == stem;
            }
            PlayPauseCommand.RaiseCanExecuteChanged();
            StopCommand.RaiseCanExecuteChanged();
            OnPropertyChanged(nameof(HasActiveStem));
            StartPositionTimer();
        }
        catch (ApiException ex)
        {
            IsUploading = false;
            ShowError($"试听失败：{ex.Message}");
        }
        catch (IOException ex)
        {
            IsUploading = false;
            ShowError($"音频文件不可用：{ex.Message}");
        }
    }

    private void PlayPause()
    {
        if (!_player.HasMedia)
        {
            return;
        }
        _player.TogglePlayPause();
        IsPlaying = _player.IsPlaying;
    }

    private void StopPlayback()
    {
        _player.Stop();
        IsPlaying = false;
        PlaybackPosition = 0;
    }

    private void OnMediaOpened(object? sender, EventArgs e)
    {
        OnPropertyChanged(nameof(PlaybackDuration));
        OnPropertyChanged(nameof(PlaybackDurationText));
        _suppressSeek = true;
        PlaybackPosition = 0;
        _suppressSeek = false;
        IsPlaying = true;
        PlayPauseCommand.RaiseCanExecuteChanged();
    }

    private void OnMediaEnded(object? sender, EventArgs e)
    {
        IsPlaying = false;
        _suppressSeek = true;
        PlaybackPosition = 0;
        _suppressSeek = false;
        OnPropertyChanged(nameof(PlayPauseGlyph));
        PlayPauseCommand.RaiseCanExecuteChanged();
    }

    private void OnMediaFailed(string message)
    {
        IsPlaying = false;
        ShowError($"音频播放失败：{message}");
    }

    private System.Windows.Threading.DispatcherTimer? _positionTimer;

    private void StartPositionTimer()
    {
        if (_positionTimer is null)
        {
            _positionTimer = new System.Windows.Threading.DispatcherTimer
            {
                Interval = TimeSpan.FromMilliseconds(250),
            };
            _positionTimer.Tick += (_, _) =>
            {
                if (!_player.HasMedia)
                {
                    return;
                }
                _suppressSeek = true;
                PlaybackPosition = _player.Position.TotalSeconds;
                _suppressSeek = false;
                OnPropertyChanged(nameof(PlaybackPositionText));
            };
        }
        if (!_positionTimer.IsEnabled)
        {
            _positionTimer.Start();
        }
    }

    // ---------------- 下载 ----------------

    public async Task DownloadStemAsync(StemItemViewModel stem)
    {
        try
        {
            var folder = DownloadFolder;
            Directory.CreateDirectory(folder);
            var baseName = Path.GetFileNameWithoutExtension(_currentJob?.SourceName ?? "track");
            if (string.IsNullOrWhiteSpace(baseName))
            {
                baseName = "track";
            }
            var fileName = $"{baseName}-{stem.Label}.{stem.Format}";
            var target = Path.Combine(folder, SanitizeFileName(fileName));
            if (File.Exists(target))
            {
                var suffix = DateTime.Now.ToString("HHmmss");
                target = Path.Combine(folder, SanitizeFileName($"{baseName}-{stem.Label}-{suffix}.{stem.Format}"));
            }

            ProgressStage = $"下载 {stem.Label}…";
            var progress = new Progress<double>(value => JobProgress = value);
            await _api.DownloadToFileAsync(stem.JobId, stem.Stem, target, progress, _lifetime.Token)
                .ConfigureAwait(true);
            ProgressStage = "完成";

            try
            {
                Process.Start(new ProcessStartInfo("explorer.exe", $"/select,\"{target}\"") { UseShellExecute = true });
            }
            catch (Exception ex) when (ex is System.ComponentModel.Win32Exception or InvalidOperationException)
            {
                System.Diagnostics.Debug.WriteLine($"[下载] 打开资源管理器失败: {ex.Message}");
            }
        }
        catch (ApiException ex)
        {
            ShowError($"下载失败：{ex.Message}");
        }
        catch (IOException ex)
        {
            ShowError($"写入文件失败：{ex.Message}");
        }
        catch (UnauthorizedAccessException ex)
        {
            ShowError($"没有写入权限：{ex.Message}");
        }
    }

    private void OpenDownloadFolder()
    {
        try
        {
            Directory.CreateDirectory(DownloadFolder);
            Process.Start(new ProcessStartInfo("explorer.exe", DownloadFolder) { UseShellExecute = true });
        }
        catch (Exception ex) when (ex is System.ComponentModel.Win32Exception or InvalidOperationException or IOException)
        {
            ShowError($"无法打开目录：{ex.Message}");
        }
    }

    // ---------------- 历史 ----------------

    private async Task LoadHistoryAsync(CancellationToken cancellationToken)
    {
        if (!_api.HasBaseAddress || !IsConnected)
        {
            return;
        }
        try
        {
            var jobs = await _api.GetJobsAsync(12, cancellationToken).ConfigureAwait(true);
            var items = jobs.Select(job => new HistoryItemViewModel(job)).ToList();
            History.Clear();
            foreach (var item in items)
            {
                History.Add(item);
            }
        }
        catch (ApiException ex)
        {
            System.Diagnostics.Debug.WriteLine($"[历史] 读取失败: {ex.Message}");
        }
        catch (OperationCanceledException)
        {
            // 正常关闭
        }
    }

    public async Task LoadHistoryJobAsync(HistoryItemViewModel item)
    {
        try
        {
            var job = await _api.GetJobAsync(item.Job.JobId, _lifetime.Token).ConfigureAwait(true);
            _currentJob = job;
            if (job.Status == "done")
            {
                var items = job.Outputs
                    .Select(output => new StemItemViewModel(this, job, output))
                    .ToList();
                Stems.ReplaceAll(items);
                HasError = false;
                ProgressStage = "完成";
                OnPropertyChanged(nameof(SummaryText));
                OnPropertyChanged(nameof(ShowIdleState));
            }
            else if (job.Status == "failed")
            {
                ShowError(string.IsNullOrWhiteSpace(job.Message) ? "该任务失败。" : job.Message);
            }
            else
            {
                ShowError("该任务尚未完成或已被取消。");
            }
        }
        catch (ApiException ex)
        {
            ShowError($"读取任务失败：{ex.Message}");
        }
    }

    public async Task DeleteHistoryJobAsync(HistoryItemViewModel item)
    {
        if (!_api.HasBaseAddress || !IsConnected)
        {
            return;
        }
        if (item.Job.Status == "running")
        {
            ShowError("任务正在运行，请先取消后再删除。");
            return;
        }
        try
        {
            await _api.DeleteAsync(item.Job.JobId, _lifetime.Token).ConfigureAwait(true);
            History.Remove(item);
            if (_currentJob?.JobId == item.Job.JobId)
            {
                _currentJob = null;
                Stems.ReplaceAll(Array.Empty<StemItemViewModel>());
                JobProgress = 0;
                ProgressStage = string.Empty;
                IsRunningJob = false;
                OnPropertyChanged(nameof(SummaryText));
                OnPropertyChanged(nameof(ShowIdleState));
            }
        }
        catch (ApiException ex)
        {
            ShowError($"删除任务失败：{ex.Message}");
        }
        catch (OperationCanceledException)
        {
            // 窗口正在关闭，忽略
        }
    }

    // ---------------- 辅助 ----------------

    private void ShowError(string message)
    {
        ErrorMessage = message;
        HasError = true;
        OnPropertyChanged(nameof(ShowIdleState));
    }

    private void PersistSettings()
    {
        try
        {
            _settingsStore.Save(_settings);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            System.Diagnostics.Debug.WriteLine($"[设置] 保存失败: {ex.Message}");
        }
    }

    private static string FormatBytes(long bytes)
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

    private static string SanitizeFileName(string name)
    {
        var invalid = Path.GetInvalidFileNameChars();
        var builder = new System.Text.StringBuilder(name.Length);
        foreach (var ch in name)
        {
            builder.Append(Array.IndexOf(invalid, ch) >= 0 ? '_' : ch);
        }
        return builder.ToString();
    }

    public void Dispose()
    {
        if (_isDisposed)
        {
            return;
        }
        _isDisposed = true;
        _lifetime.Cancel();
        _jobWatch?.Cancel();
        _jobWatch?.Dispose();
        _positionTimer?.Stop();
        _player.Dispose();
        _api.Dispose();
        _lifetime.Dispose();
    }
}