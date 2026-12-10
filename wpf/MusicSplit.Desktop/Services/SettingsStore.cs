using System.IO;
using System.Text;
using System.Text.Json;

namespace MusicSplit.Desktop.Services;

/// <summary>本地设置的持久化（%AppData%\MusicSplit\settings.json）。</summary>
public sealed class AppSettings
{
    public string ServerUrl { get; set; } = "http://127.0.0.1:8711";
    public string AuthToken { get; set; } = string.Empty;
    public string LastStemMode { get; set; } = "vocals";
    public string LastOutputFormat { get; set; } = "wav";
    public string DownloadFolder { get; set; } = string.Empty;
    public string LastBrowseFolder { get; set; } = string.Empty;
    public double Volume { get; set; } = 0.9;
}

public sealed class SettingsStore
{
    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        WriteIndented = true,
        PropertyNameCaseInsensitive = true,
    };

    private readonly string _path;

    public SettingsStore()
    {
        var folder = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
            "MusicSplit");
        Directory.CreateDirectory(folder);
        _path = Path.Combine(folder, "settings.json");
    }

    public string FilePath => _path;

    public AppSettings Load()
    {
        if (!File.Exists(_path))
        {
            return CreateDefault();
        }
        try
        {
            var text = File.ReadAllText(_path, Encoding.UTF8);
            var settings = JsonSerializer.Deserialize<AppSettings>(text, JsonOptions) ?? CreateDefault();
            Normalize(settings);
            return settings;
        }
        catch (Exception ex) when (ex is IOException or JsonException or UnauthorizedAccessException)
        {
            // 配置损坏时不应阻塞启动，回退到默认值并备份原文件
            TryBackupCorruptFile();
            return CreateDefault();
        }
    }

    public void Save(AppSettings settings)
    {
        ArgumentNullException.ThrowIfNull(settings);
        Normalize(settings);
        var temp = _path + ".tmp";
        var json = JsonSerializer.Serialize(settings, JsonOptions);
        File.WriteAllText(temp, json, new UTF8Encoding(false));
        File.Move(temp, _path, overwrite: true);
    }

    private static AppSettings CreateDefault()
    {
        var settings = new AppSettings();
        settings.DownloadFolder = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.MyMusic),
            "MusicSplit");
        return settings;
    }

    private static void Normalize(AppSettings settings)
    {
        if (string.IsNullOrWhiteSpace(settings.ServerUrl))
        {
            settings.ServerUrl = "http://127.0.0.1:8711";
        }
        if (settings.LastStemMode is not ("vocals" or "four" or "six"))
        {
            settings.LastStemMode = "vocals";
        }
        if (settings.LastOutputFormat is not ("wav" or "flac" or "mp3"))
        {
            settings.LastOutputFormat = "wav";
        }
        if (string.IsNullOrWhiteSpace(settings.DownloadFolder))
        {
            settings.DownloadFolder = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.MyMusic),
                "MusicSplit");
        }
        settings.Volume = Math.Clamp(settings.Volume, 0.0, 1.0);
    }

    private void TryBackupCorruptFile()
    {
        try
        {
            var backup = _path + $".corrupt-{DateTime.Now:yyyyMMddHHmmss}";
            File.Copy(_path, backup, overwrite: true);
        }
        catch (IOException)
        {
            // 备份失败不影响主流程
        }
        catch (UnauthorizedAccessException)
        {
            // 同上
        }
    }
}