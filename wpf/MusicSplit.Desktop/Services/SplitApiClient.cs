using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text.Json;
using MusicSplit.Desktop.Models;

namespace MusicSplit.Desktop.Services;

/// <summary>与服务端通信的异常，携带用户可读信息。</summary>
public sealed class ApiException : Exception
{
    public ApiException(string message) : base(message) { }
    public ApiException(string message, Exception inner) : base(message, inner) { }
}

/// <summary>
/// 分离服务的 HTTP 客户端。
/// 只依赖 System.Net.Http，不引入第三方包，方便离线部署。
/// </summary>
public sealed class SplitApiClient : IDisposable
{
    private readonly HttpClient _http;
    private readonly JsonSerializerOptions _json;

    public SplitApiClient()
    {
        _http = new HttpClient
        {
            Timeout = TimeSpan.FromMinutes(30),
        };
        _http.DefaultRequestHeaders.UserAgent.ParseAdd("MusicSplit.Desktop/1.0");
        _json = new JsonSerializerOptions
        {
            PropertyNameCaseInsensitive = true,
        };
    }

    public Uri? BaseUri { get; private set; }

    public void SetBaseAddress(Uri baseUri)
    {
        if (baseUri is null)
        {
            throw new ArgumentNullException(nameof(baseUri));
        }
        if (!baseUri.IsAbsoluteUri)
        {
            throw new ArgumentException("服务地址必须是绝对地址。", nameof(baseUri));
        }
        BaseUri = baseUri;
        _http.BaseAddress = baseUri;
    }

    public bool HasBaseAddress => BaseUri is not null;

    /// <summary>设置访问令牌；传空字符串清除（服务未开启鉴权时无需设置）。</summary>
    public void SetAuthToken(string token)
    {
        _http.DefaultRequestHeaders.Authorization = string.IsNullOrWhiteSpace(token)
            ? null
            : new System.Net.Http.Headers.AuthenticationHeaderValue("Bearer", token.Trim());
    }

    // ---------------- 健康检查 ----------------

    public async Task<T> GetJsonAsync<T>(string path, CancellationToken cancellationToken = default) where T : class
    {
        EnsureBaseAddress();
        try
        {
            using var response = await _http.GetAsync(path, HttpCompletionOption.ResponseHeadersRead, cancellationToken)
                .ConfigureAwait(false);
            return await ReadAsync<T>(response, cancellationToken).ConfigureAwait(false);
        }
        catch (HttpRequestException ex)
        {
            throw new ApiException($"无法连接服务 {BaseUri}：{Describe(ex)}", ex);
        }
        catch (TaskCanceledException ex) when (!cancellationToken.IsCancellationRequested)
        {
            throw new ApiException("请求超时，请检查服务是否运行。", ex);
        }
    }

    public Task<HealthResponse> GetHealthAsync(CancellationToken cancellationToken = default)
        => GetJsonAsync<HealthResponse>("/api/health", cancellationToken);

    // ---------------- 任务 ----------------

    public async Task<JobDto> UploadAsync(
        string filePath,
        string stemMode,
        string outputFormat,
        IProgress<double>? uploadProgress,
        CancellationToken cancellationToken)
    {
        EnsureBaseAddress();
        if (!File.Exists(filePath))
        {
            throw new ApiException($"文件不存在：{filePath}");
        }

        var info = new FileInfo(filePath);
        if (info.Length == 0)
        {
            throw new ApiException("所选文件为空。");
        }

        try
        {
            await using var stream = info.OpenRead();
            using var content = new MultipartFormDataContent();
            var fileContent = new ProgressStreamContent(stream, uploadProgress, cancellationToken);
            fileContent.Headers.ContentType = new MediaTypeHeaderValue(GuessContentType(info.Extension));
            content.Add(fileContent, "file", info.Name);
            content.Add(new StringContent(stemMode), "stem_mode");
            content.Add(new StringContent(outputFormat), "output_format");

            using var request = new HttpRequestMessage(HttpMethod.Post, "/api/jobs") { Content = content };
            using var response = await _http.SendAsync(request, HttpCompletionOption.ResponseHeadersRead, cancellationToken)
                .ConfigureAwait(false);
            var result = await ReadAsync<JobResponse>(response, cancellationToken).ConfigureAwait(false);
            return result.Job ?? throw new ApiException("服务未返回任务信息。");
        }
        catch (HttpRequestException ex)
        {
            throw new ApiException($"上传失败：{Describe(ex)}", ex);
        }
        catch (IOException ex)
        {
            throw new ApiException($"读取文件失败：{ex.Message}", ex);
        }
    }

    public async Task<JobDto> GetJobAsync(string jobId, CancellationToken cancellationToken = default)
    {
        var response = await GetJsonAsync<JobResponse>($"/api/jobs/{Uri.EscapeDataString(jobId)}", cancellationToken)
            .ConfigureAwait(false);
        return response.Job ?? throw new ApiException("服务返回的任务为空。");
    }

    public async Task<List<JobDto>> GetJobsAsync(int limit, CancellationToken cancellationToken = default)
    {
        var response = await GetJsonAsync<JobListResponse>($"/api/jobs?limit={limit}", cancellationToken)
            .ConfigureAwait(false);
        return response.Jobs;
    }

    public async Task CancelAsync(string jobId, CancellationToken cancellationToken = default)
    {
        EnsureBaseAddress();
        using var response = await _http.PostAsync(
                $"/api/jobs/{Uri.EscapeDataString(jobId)}/cancel",
                content: null,
                cancellationToken)
            .ConfigureAwait(false);
        if (!response.IsSuccessStatusCode)
        {
            throw new ApiException(await DescribeFailureAsync(response, cancellationToken).ConfigureAwait(false));
        }
    }

    public async Task DeleteAsync(string jobId, CancellationToken cancellationToken = default)
    {
        EnsureBaseAddress();
        using var response = await _http.DeleteAsync($"/api/jobs/{Uri.EscapeDataString(jobId)}", cancellationToken)
            .ConfigureAwait(false);
        if (!response.IsSuccessStatusCode)
        {
            throw new ApiException(await DescribeFailureAsync(response, cancellationToken).ConfigureAwait(false));
        }
    }

    // ---------------- 下载 ----------------

    public Uri BuildAudioUri(string jobId, string stem)
        => BuildUri($"/api/jobs/{Uri.EscapeDataString(jobId)}/audio/{Uri.EscapeDataString(stem)}");

    public Uri BuildDownloadUri(string jobId, string stem)
        => BuildUri($"/api/jobs/{Uri.EscapeDataString(jobId)}/files/{Uri.EscapeDataString(stem)}");

    public async Task DownloadToFileAsync(
        string jobId,
        string stem,
        string targetPath,
        IProgress<double>? progress,
        CancellationToken cancellationToken)
    {
        EnsureBaseAddress();
        var directory = Path.GetDirectoryName(targetPath);
        if (!string.IsNullOrEmpty(directory))
        {
            Directory.CreateDirectory(directory);
        }

        using var response = await _http.GetAsync(
                BuildDownloadUri(jobId, stem),
                HttpCompletionOption.ResponseHeadersRead,
                cancellationToken)
            .ConfigureAwait(false);
        if (!response.IsSuccessStatusCode)
        {
            throw new ApiException(await DescribeFailureAsync(response, cancellationToken).ConfigureAwait(false));
        }

        var total = response.Content.Headers.ContentLength ?? -1L;
        await using var source = await response.Content.ReadAsStreamAsync(cancellationToken).ConfigureAwait(false);
        await using var target = new FileStream(targetPath, FileMode.Create, FileAccess.Write, FileShare.None, 81920, true);

        var buffer = new byte[81920];
        long received = 0;
        while (true)
        {
            var read = await source.ReadAsync(buffer, cancellationToken).ConfigureAwait(false);
            if (read <= 0)
            {
                break;
            }
            await target.WriteAsync(buffer.AsMemory(0, read), cancellationToken).ConfigureAwait(false);
            received += read;
            if (total > 0 && progress is not null)
            {
                progress.Report((double)received / total);
            }
        }

        if (total > 0 && received != total)
        {
            target.Close();
            File.Delete(targetPath);
            throw new ApiException($"下载不完整（{received}/{total} 字节），请重试。");
        }
    }

    /// <summary>下载到内存，供音频播放器直接解码。</summary>
    public async Task<byte[]> DownloadBytesAsync(string jobId, string stem, CancellationToken cancellationToken = default)
    {
        EnsureBaseAddress();
        using var response = await _http.GetAsync(
                BuildAudioUri(jobId, stem),
                HttpCompletionOption.ResponseHeadersRead,
                cancellationToken)
            .ConfigureAwait(false);
        if (!response.IsSuccessStatusCode)
        {
            throw new ApiException(await DescribeFailureAsync(response, cancellationToken).ConfigureAwait(false));
        }
        return await response.Content.ReadAsByteArrayAsync(cancellationToken).ConfigureAwait(false);
    }

    public Uri BuildUri(string relative)
    {
        EnsureBaseAddress();
        return new Uri(BaseUri!, relative);
    }

    // ---------------- 内部 ----------------

    private void EnsureBaseAddress()
    {
        if (_http.BaseAddress is null)
        {
            throw new ApiException("尚未设置服务地址。");
        }
    }

    private async Task<T> ReadAsync<T>(HttpResponseMessage response, CancellationToken cancellationToken) where T : class
    {
        var body = await response.Content.ReadAsStringAsync(cancellationToken).ConfigureAwait(false);
        if (!response.IsSuccessStatusCode)
        {
            throw new ApiException(ExtractDetail(body) ?? $"服务返回 {(int)response.StatusCode} {response.ReasonPhrase}");
        }
        if (string.IsNullOrWhiteSpace(body))
        {
            throw new ApiException("服务返回了空响应。");
        }
        try
        {
            var parsed = JsonSerializer.Deserialize<T>(body, _json);
            return parsed ?? throw new ApiException("服务返回的 JSON 无法解析。");
        }
        catch (JsonException ex)
        {
            throw new ApiException($"服务返回的 JSON 格式不正确：{ex.Message}", ex);
        }
    }

    private static string? ExtractDetail(string body)
    {
        if (string.IsNullOrWhiteSpace(body))
        {
            return null;
        }
        try
        {
            using var document = JsonDocument.Parse(body);
            if (document.RootElement.TryGetProperty("detail", out var detail))
            {
                return detail.ValueKind == JsonValueKind.String ? detail.GetString() : detail.ToString();
            }
        }
        catch (JsonException)
        {
            return body.Length > 400 ? body[..400] : body;
        }
        return null;
    }

    private async Task<string> DescribeFailureAsync(HttpResponseMessage response, CancellationToken cancellationToken)
    {
        var body = await response.Content.ReadAsStringAsync(cancellationToken).ConfigureAwait(false);
        return ExtractDetail(body) ?? $"服务返回 {(int)response.StatusCode} {response.ReasonPhrase}";
    }

    private static string Describe(Exception ex) => ex.InnerException?.Message ?? ex.Message;

    private static string GuessContentType(string extension) => extension.ToLowerInvariant() switch
    {
        ".mp3" => "audio/mpeg",
        ".wav" => "audio/wav",
        ".flac" => "audio/flac",
        ".m4a" or ".mp4" => "audio/mp4",
        ".aac" => "audio/aac",
        ".ogg" or ".opus" => "audio/ogg",
        ".wma" => "audio/x-ms-wma",
        ".aiff" or ".aif" => "audio/aiff",
        ".mkv" => "video/x-matroska",
        ".mov" => "video/quicktime",
        ".webm" => "video/webm",
        _ => "application/octet-stream",
    };

    public void Dispose() => _http.Dispose();

    /// <summary>带上传进度的流包装。</summary>
    private sealed class ProgressStreamContent : HttpContent
    {
        private readonly Stream _stream;
        private readonly IProgress<double>? _progress;
        private readonly CancellationToken _cancellationToken;

        public ProgressStreamContent(Stream stream, IProgress<double>? progress, CancellationToken cancellationToken)
        {
            _stream = stream;
            _progress = progress;
            _cancellationToken = cancellationToken;
        }

        protected override async Task SerializeToStreamAsync(Stream target, System.Net.TransportContext? context)
        {
            var buffer = new byte[81920];
            long total = _stream.CanSeek ? _stream.Length : -1;
            long sent = 0;
            while (true)
            {
                _cancellationToken.ThrowIfCancellationRequested();
                var read = await _stream.ReadAsync(buffer, _cancellationToken).ConfigureAwait(false);
                if (read <= 0)
                {
                    break;
                }
                await target.WriteAsync(buffer.AsMemory(0, read), _cancellationToken).ConfigureAwait(false);
                sent += read;
                if (total > 0 && _progress is not null)
                {
                    _progress.Report((double)sent / total);
                }
            }
        }

        protected override bool TryComputeLength(out long length)
        {
            if (_stream.CanSeek)
            {
                length = _stream.Length;
                return true;
            }
            length = 0;
            return false;
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                _stream.Dispose();
            }
            base.Dispose(disposing);
        }
    }
}