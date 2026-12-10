using System.Text.Json.Serialization;

namespace MusicSplit.Desktop.Models;

/// <summary>与分离服务 /api/* 对应的数据契约。</summary>
public sealed class JobDto
{
    [JsonPropertyName("job_id")]
    public string JobId { get; set; } = string.Empty;

    [JsonPropertyName("source_name")]
    public string SourceName { get; set; } = string.Empty;

    [JsonPropertyName("status")]
    public string Status { get; set; } = "queued";

    [JsonPropertyName("progress")]
    public double Progress { get; set; }

    [JsonPropertyName("stage")]
    public string Stage { get; set; } = string.Empty;

    [JsonPropertyName("message")]
    public string Message { get; set; } = string.Empty;

    [JsonPropertyName("stem_mode")]
    public string StemMode { get; set; } = "vocals";

    [JsonPropertyName("output_format")]
    public string OutputFormat { get; set; } = "wav";

    [JsonPropertyName("device")]
    public string Device { get; set; } = string.Empty;

    [JsonPropertyName("model")]
    public string Model { get; set; } = string.Empty;

    [JsonPropertyName("duration_sec")]
    public double DurationSec { get; set; }

    [JsonPropertyName("sample_rate")]
    public int SampleRate { get; set; }

    [JsonPropertyName("channels")]
    public int Channels { get; set; }

    [JsonPropertyName("elapsed_sec")]
    public double ElapsedSec { get; set; }

    [JsonPropertyName("created_at")]
    public double CreatedAt { get; set; }

    [JsonPropertyName("finished_at")]
    public double? FinishedAt { get; set; }

    [JsonPropertyName("outputs")]
    public List<OutputFileDto> Outputs { get; set; } = new();

    [JsonIgnore]
    public bool IsFinished => Status is "done" or "failed" or "canceled";

    [JsonIgnore]
    public bool IsRunning => Status is "queued" or "running";
}

public sealed class OutputFileDto
{
    [JsonPropertyName("stem")]
    public string Stem { get; set; } = string.Empty;

    [JsonPropertyName("label")]
    public string Label { get; set; } = string.Empty;

    [JsonPropertyName("file_name")]
    public string FileName { get; set; } = string.Empty;

    [JsonPropertyName("size_bytes")]
    public long SizeBytes { get; set; }

    [JsonPropertyName("duration_sec")]
    public double DurationSec { get; set; }

    [JsonPropertyName("format")]
    public string Format { get; set; } = "wav";
}

public sealed class JobResponse
{
    [JsonPropertyName("job")]
    public JobDto? Job { get; set; }
}

public sealed class JobListResponse
{
    [JsonPropertyName("jobs")]
    public List<JobDto> Jobs { get; set; } = new();

    [JsonPropertyName("count")]
    public int Count { get; set; }
}

public sealed class HealthResponse
{
    [JsonPropertyName("service")]
    public string Service { get; set; } = string.Empty;

    [JsonPropertyName("version")]
    public string Version { get; set; } = string.Empty;

    [JsonPropertyName("status")]
    public string Status { get; set; } = string.Empty;

    [JsonPropertyName("engine")]
    public EngineInfo Engine { get; set; } = new();

    [JsonPropertyName("limits")]
    public LimitsInfo Limits { get; set; } = new();
}

public sealed class EngineInfo
{
    [JsonPropertyName("running")]
    public bool Running { get; set; }

    [JsonPropertyName("ready")]
    public bool Ready { get; set; }

    [JsonPropertyName("current_job")]
    public string? CurrentJob { get; set; }

    [JsonPropertyName("device")]
    public string Device { get; set; } = string.Empty;

    [JsonPropertyName("model")]
    public string Model { get; set; } = string.Empty;

    [JsonPropertyName("sample_rate")]
    public int SampleRate { get; set; }

    [JsonPropertyName("torch")]
    public string Torch { get; set; } = string.Empty;

    [JsonPropertyName("cuda")]
    public bool Cuda { get; set; }

    [JsonPropertyName("fatal")]
    public string Fatal { get; set; } = string.Empty;
}

public sealed class LimitsInfo
{
    [JsonPropertyName("max_upload_mb")]
    public int MaxUploadMb { get; set; } = 300;

    [JsonPropertyName("formats")]
    public List<string> Formats { get; set; } = new();

    [JsonPropertyName("stem_modes")]
    public List<string> StemModes { get; set; } = new();
}

public sealed class ApiErrorResponse
{
    [JsonPropertyName("detail")]
    public string Detail { get; set; } = string.Empty;
}