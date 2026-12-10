package com.vectortide.musicsplit.ui

import android.app.Application
import android.Manifest
import android.content.ContentResolver
import android.content.Context
import android.content.pm.PackageManager
import android.media.MediaPlayer
import android.net.Uri
import android.os.Build
import android.provider.OpenableColumns
import android.util.Log
import android.widget.Toast
import androidx.core.content.ContextCompat
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.vectortide.musicsplit.data.ApiException
import com.vectortide.musicsplit.data.DiscoveryService
import com.vectortide.musicsplit.data.JobDto
import com.vectortide.musicsplit.data.MusicLibrarySaver
import com.vectortide.musicsplit.data.OutputFileDto
import com.vectortide.musicsplit.data.SettingsStore
import com.vectortide.musicsplit.data.SplitApiClient
import com.vectortide.musicsplit.data.Stem
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.util.UUID

/** 页面 UI 状态。 */
data class UiState(
    val serverUrl: String = "",
    val isConnected: Boolean = false,
    val isConnecting: Boolean = false,
    val engineLabel: String = "未连接",
    val statusDetail: String = "输入电脑端地址，或点击自动发现。",
    val deviceLabel: String = "—",
    val maxUploadMb: Int = 300,
    val authToken: String = "",
    val stemMode: String = "vocals",
    val outputFormat: String = "wav",
    val pickedName: String = "",
    val pickedDetail: String = "",
    val pickedUri: String = "",
    val pickedSizeBytes: Long = 0,
    val isBusy: Boolean = false,
    val isUploading: Boolean = false,
    val uploadProgress: Float = 0f,
    val jobProgress: Float = 0f,
    val stage: String = "等待开始",
    val errorMessage: String = "",
    val stems: List<Stem> = emptyList(),
    val summary: String = "",
    val discoveries: List<DiscoveryService.Discovered> = emptyList(),
    val isDiscovering: Boolean = false,
    val history: List<JobDto> = emptyList(),
    val playingStem: String = "",
    val isPlaying: Boolean = false,
    val playbackPositionMs: Long = 0,
    val playbackDurationMs: Long = 0,
    val currentJobId: String = "",
) {
    val hasPickedFile: Boolean get() = pickedUri.isNotBlank()
    val isRunningJob: Boolean get() = isBusy
    val showProgress: Boolean get() = isBusy || isUploading
}

class MainViewModel(application: Application) : AndroidViewModel(application) {

    private companion object {
        const val TAG = "MainViewModel"
        const val MAX_ELAPSED_POLLS = 2400 // 约 20 分钟
        val SUPPORTED_EXTENSIONS = setOf(
            "mp3", "wav", "flac", "m4a", "aac", "ogg", "opus", "wma",
            "aiff", "aif", "mp4", "mkv", "mov", "webm", "amr",
        )
    }

    private val api = SplitApiClient()
    private val settingsStore = SettingsStore(application)
    private val discovery = DiscoveryService(application)
    private var player: MediaPlayer? = null
    private var jobWatch: Job? = null
    private var positionTimer: Job? = null

    private val _state = MutableStateFlow(UiState())
    val state: StateFlow<UiState> = _state.asStateFlow()

    init {
        viewModelScope.launch {
            val snapshot = runCatching { settingsStore.load() }.getOrElse {
                // 存储异常不应阻塞启动
                SettingsStore.Snapshot(
                    serverUrl = "",
                    stemMode = "vocals",
                    outputFormat = "wav",
                    autoConnect = true,
                    volume = 0.9f,
                )
            }
            _state.update {
                it.copy(
                    serverUrl = snapshot.serverUrl,
                    authToken = snapshot.authToken,
                    stemMode = snapshot.stemMode,
                    outputFormat = snapshot.outputFormat,
                )
            }
            if (snapshot.serverUrl.isNotBlank()) {
                api.setBaseUrl(snapshot.serverUrl)
                api.setAuthToken(snapshot.authToken)
                connect(showErrors = false)
            } else if (snapshot.autoConnect) {
                // 没有保存地址时自动发现一次，降低上手成本
                discover()
            }
        }
    }

    // ---------------- 连接 ----------------

    fun updateServerUrl(value: String) {
        _state.update { it.copy(serverUrl = value, isConnected = false, engineLabel = "未连接") }
    }

    fun updateAuthToken(value: String) {
        val token = value.trim()
        api.setAuthToken(token)
        _state.update { it.copy(authToken = token, isConnected = false, engineLabel = "未连接") }
    }

    /** 保存令牌到本地（点击输入框旁的「保存」或连接成功时调用）。 */
    fun saveAuthToken() {
        viewModelScope.launch { settingsStore.saveAuthToken(_state.value.authToken) }
    }

    fun connect(showErrors: Boolean = true, url: String? = null) {
        val target = (url ?: _state.value.serverUrl).trim().trimEnd('/')
        if (target.isBlank()) {
            if (showErrors) setError("请输入服务地址，例如 http://192.168.1.10:8711")
            return
        }
        val normalized = normalizeUrl(target) ?: run {
            if (showErrors) setError("地址格式不正确，请包含 http:// 与端口")
            return
        }

        viewModelScope.launch {
            _state.update { it.copy(isConnecting = true, errorMessage = "") }
            api.setBaseUrl(normalized)
            api.setAuthToken(_state.value.authToken)
            try {
                val health = api.getHealth()
                val device = health.engine.device.ifBlank { "cpu" }.uppercase()
                _state.update {
                    it.copy(
                        serverUrl = normalized,
                        isConnected = true,
                        isConnecting = false,
                        engineLabel = if (health.engine.ready) "引擎就绪" else "引擎加载中",
                        deviceLabel = device,
                        statusDetail = "模型 ${health.engine.model} · ${health.engine.sampleRate} Hz · 上限 ${health.limits.maxUploadMb} MB",
                        maxUploadMb = health.limits.maxUploadMb,
                    )
                }
                settingsStore.saveServerUrl(normalized)
                settingsStore.saveAuthToken(_state.value.authToken)
                loadHistory()
                restoreLastJob()
            } catch (error: ApiException) {
                _state.update {
                    it.copy(
                        isConnected = false,
                        isConnecting = false,
                        engineLabel = "连接失败",
                        statusDetail = error.message ?: "连接失败",
                    )
                }
                if (showErrors) setError(error.message ?: "连接失败")
            }
        }
    }

    private fun normalizeUrl(raw: String): String? {
        var text = raw.trim()
        if (text.isEmpty()) return null
        if (!text.startsWith("http://") && !text.startsWith("https://")) {
            text = "http://$text"
        }
        text = text.trimEnd('/')
        val uri = runCatching { Uri.parse(text) }.getOrNull() ?: return null
        val host = uri.host ?: return null
        val port = if (uri.port > 0) uri.port else 8711
        return "http://$host:$port"
    }

    /** 重新连接后恢复上次的任务：运行中继续轮询，已完成则回填结果。 */
    private suspend fun restoreLastJob() {
        val current = _state.value
        if (current.isBusy || current.isUploading || current.stems.isNotEmpty()) {
            return
        }
        val jobId = runCatching { settingsStore.lastJobId() }.getOrNull().orEmpty()
        if (jobId.isBlank()) {
            return
        }
        val job = runCatching { api.getJob(jobId) }.getOrNull() ?: return
        if (job.isFinished) {
            if (job.status == "done") {
                applyFinished(job)
            } else {
                runCatching { settingsStore.clearLastJobId() }
            }
            return
        }
        _state.update {
            it.copy(
                currentJobId = job.jobId,
                isBusy = true,
                stage = job.stage.ifBlank { "处理中" },
                jobProgress = maxOf(0.15f, job.progress),
            )
        }
        watchJob(job.jobId)
    }

    // ---------------- 自动发现 ----------------

    fun discover() {
        if (_state.value.isDiscovering) return
        viewModelScope.launch {
            _state.update { it.copy(isDiscovering = true, discoveries = emptyList()) }
            try {
                val found = discovery.discover()
                _state.update { it.copy(discoveries = found, isDiscovering = false) }
                if (found.isEmpty()) {
                    setError("未发现服务。请确认手机与电脑在同一 Wi-Fi，并在电脑上启动网关。")
                } else {
                    // 自动连接第一个结果
                    connect(showErrors = false, url = found.first().url)
                }
            } catch (error: Exception) {
                _state.update { it.copy(isDiscovering = false) }
                setError("自动发现失败：${error.message}")
            }
        }
    }

    // ---------------- 选择文件 ----------------

    fun onFilePicked(uri: Uri?) {
        if (uri == null) return
        val context = getApplication<Application>()
        viewModelScope.launch {
            val meta = queryMeta(context.contentResolver, uri)
            if (meta == null) {
                setError("无法读取所选文件信息")
                return@launch
            }
            val extension = meta.name.substringAfterLast('.', "").lowercase()
            // 某些来源（如 MediaStore）只返回通用名，此时扩展名为空，应交给 MIME 判定而非直接放行
            if (extension.isNotEmpty() && extension !in SUPPORTED_EXTENSIONS) {
                setError("不支持的文件类型 .$extension")
                return@launch
            }
            if (extension.isEmpty() && !meta.mime.startsWith("audio/") && !meta.mime.startsWith("video/")) {
                setError("无法识别该文件的音频类型（${meta.mime}）")
                return@launch
            }
            val limit = _state.value.maxUploadMb.toLong() * 1024 * 1024
            if (meta.size > 0 && meta.size > limit) {
                setError("文件超过 ${_state.value.maxUploadMb} MB 上限")
                return@launch
            }
            _state.update {
                it.copy(
                    pickedUri = uri.toString(),
                    pickedName = meta.name,
                    pickedDetail = "${extension.uppercase().ifBlank { meta.mime }} · ${formatBytes(meta.size)}",
                    pickedSizeBytes = meta.size,
                    errorMessage = "",
                    stems = emptyList(),
                    summary = "",
                )
            }
        }
    }

    fun clearPickedFile() {
        _state.update {
            it.copy(pickedUri = "", pickedName = "", pickedDetail = "", pickedSizeBytes = 0)
        }
    }

    private data class FileMeta(val name: String, val size: Long, val mime: String)

    /**
     * 读取文件元数据。
     *
     * 不同来源返回的列名不一致：
     *  · DocumentsUI 提供 OpenableColumns 别名（display_name / size）
     *  · MediaStore 返回原始列（_display_name / _size），某些版本只有 title
     * 因此这里按优先级逐个尝试，都不行再用 URI 末段兜底。
     */
    private fun queryMeta(resolver: ContentResolver, uri: Uri): FileMeta? {
        var name: String? = null
        var size = 0L
        try {
            resolver.query(uri, null, null, null, null)?.use { cursor ->
                if (cursor.moveToFirst()) {
                    name = firstString(cursor, OpenableColumns.DISPLAY_NAME, "_display_name", "title")
                    val sizeIndex = firstIndex(cursor, OpenableColumns.SIZE, "_size", "size")
                    if (sizeIndex >= 0 && !cursor.isNull(sizeIndex)) {
                        size = cursor.getLong(sizeIndex)
                    }
                }
            }
        } catch (error: Exception) {
            Log.w(TAG, "查询文件元数据失败，改用 URI 兜底", error)
        }

        val resolvedName = name?.takeIf { it.isNotBlank() }
            ?: uri.lastPathSegment?.takeIf { it.isNotBlank() }
            ?: "audio"

        // 大小缺失时尝试用文件流测量
        if (size <= 0L) {
            size = measureSize(resolver, uri)
        }

        val mime = resolver.getType(uri)
            ?: guessMime(resolvedName).takeIf { it != "application/octet-stream" }
            ?: "application/octet-stream"

        return FileMeta(resolvedName, size, mime)
    }

    private fun firstString(cursor: android.database.Cursor, vararg candidates: String): String? {
        for (column in candidates) {
            val index = cursor.getColumnIndex(column)
            if (index >= 0 && !cursor.isNull(index)) {
                val value = cursor.getString(index)
                if (!value.isNullOrBlank()) {
                    return value
                }
            }
        }
        return null
    }

    private fun firstIndex(cursor: android.database.Cursor, vararg candidates: String): Int {
        for (column in candidates) {
            val index = cursor.getColumnIndex(column)
            if (index >= 0) {
                return index
            }
        }
        return -1
    }

    /** 通过临时拷贝或可用性估算文件大小。 */
    private fun measureSize(resolver: ContentResolver, uri: Uri): Long {
        return try {
            resolver.openAssetFileDescriptor(uri, "r")?.use { descriptor ->
                val length = descriptor.length
                if (length > 0) length else 0L
            } ?: 0L
        } catch (error: Exception) {
            Log.d(TAG, "无法测量文件大小: ${error.message}")
            0L
        }
    }

    // ---------------- 设置 ----------------

    fun setStemMode(value: String) {
        _state.update { it.copy(stemMode = value) }
        viewModelScope.launch { settingsStore.saveStemMode(value) }
    }

    fun setOutputFormat(value: String) {
        _state.update { it.copy(outputFormat = value) }
        viewModelScope.launch { settingsStore.saveOutputFormat(value) }
    }

    // ---------------- 分离 ----------------

    fun startSeparation() {
        val current = _state.value
        if (current.isBusy) return
        if (!current.isConnected) {
            setError("请先连接电脑端服务")
            return
        }
        if (!current.hasPickedFile) {
            setError("请先选择音频文件")
            return
        }

        viewModelScope.launch {
            _state.update {
                it.copy(
                    isBusy = true,
                    isUploading = true,
                    uploadProgress = 0f,
                    jobProgress = 0f,
                    stage = "上传文件",
                    errorMessage = "",
                    stems = emptyList(),
                    summary = "",
                    currentJobId = "",
                )
            }

            val context = getApplication<Application>()
            val tempFile = try {
                copyToCache(context, Uri.parse(current.pickedUri))
            } catch (error: Exception) {
                _state.update { it.copy(isBusy = false, isUploading = false) }
                setError("读取文件失败：${error.message}")
                return@launch
            }

            try {
                val job = api.createJob(
                    file = tempFile,
                    displayName = current.pickedName.ifBlank { "audio" },
                    mimeType = guessMime(current.pickedName),
                    stemMode = current.stemMode,
                    outputFormat = current.outputFormat,
                ) { progress ->
                    _state.update {
                        it.copy(
                            uploadProgress = progress,
                            jobProgress = progress * 0.15f,
                            stage = "上传中 ${(progress * 100).toInt()}%",
                        )
                    }
                }
                _state.update { it.copy(isUploading = false, jobProgress = 0.15f, currentJobId = job.jobId) }
                settingsStore.saveLastJobId(job.jobId)
                watchJob(job.jobId)
            } catch (error: ApiException) {
                _state.update { it.copy(isBusy = false, isUploading = false) }
                setError(error.message ?: "提交失败")
            } finally {
                tempFile.delete()
            }
        }
    }

    private fun watchJob(jobId: String) {
        jobWatch?.cancel()
        jobWatch = viewModelScope.launch {
            var polls = 0
            while (polls < MAX_ELAPSED_POLLS) {
                polls++
                try {
                    val job = api.getJob(jobId)
                    _state.update {
                        it.copy(
                            jobProgress = maxOf(0.15f, job.progress),
                            stage = job.stage.ifBlank { "处理中" },
                            isBusy = job.isRunning,
                        )
                    }
                    if (job.isFinished) {
                        applyFinished(job)
                        return@launch
                    }
                } catch (error: ApiException) {
                    _state.update { it.copy(isBusy = false) }
                    setError("读取进度失败：${error.message}")
                    return@launch
                }
                delay(800)
            }
            _state.update { it.copy(isBusy = false) }
            setError("等待超时，请到电脑端查看任务状态。")
        }
    }

    private fun applyFinished(job: JobDto) {
        when (job.status) {
            "done" -> {
                val stems = job.outputs.map { output: OutputFileDto ->
                    Stem(
                        jobId = job.jobId,
                        stem = output.stem,
                        label = output.label,
                        format = output.format,
                        sizeBytes = output.sizeBytes,
                        durationSec = output.durationSec,
                    )
                }
                val parts = buildList {
                    add("${stems.size} 条音轨")
                    if (job.durationSec > 0) add("时长 ${formatDuration(job.durationSec)}")
                    if (job.elapsedSec > 0) add("耗时 ${"%.1f".format(job.elapsedSec)}s")
                    if (job.device.isNotBlank()) add(job.device.uppercase())
                }
                _state.update {
                    it.copy(
                        isBusy = false,
                        isUploading = false,
                        jobProgress = 1f,
                        stage = "完成",
                        currentJobId = job.jobId,
                        stems = stems,
                        summary = parts.joinToString(" · "),
                        history = listOf(job) + it.history.filterNot { old -> old.jobId == job.jobId }.take(11),
                    )
                }
                maybeNotify(job)
            }
            "failed" -> {
                _state.update { it.copy(isBusy = false, isUploading = false) }
                setError(job.message.ifBlank { "分离失败" })
                maybeNotify(job)
            }
            "canceled" -> {
                _state.update { it.copy(isBusy = false, isUploading = false, stage = "已取消") }
            }
        }
    }

    /** 后台完成时才发系统通知，前台由界面直接展示结果。 */
    private fun maybeNotify(job: JobDto) {
        if (AppForegroundState.isForeground) {
            return
        }
        NotificationHelper.notifyFinished(getApplication(), job)
    }

    fun cancelJob() {
        val jobId = _state.value.currentJobId
        jobWatch?.cancel()
        if (jobId.isBlank()) {
            _state.update { it.copy(isBusy = false, isUploading = false, stage = "已取消") }
            return
        }
        viewModelScope.launch {
            runCatching { api.cancelJob(jobId) }
                .onFailure { setError("取消失败：${it.message}") }
            // 等待服务端确认最终状态，避免 UI 与真实状态脱节
            _state.update { it.copy(stage = "正在取消…") }
            var confirmed = false
            var attempts = 0
            while (!confirmed && attempts < 30) {
                attempts++
                delay(400)
                val job = runCatching { api.getJob(jobId) }.getOrNull() ?: break
                if (job.isFinished) {
                    confirmed = true
                    applyFinished(job)
                }
            }
            if (!confirmed) {
                _state.update { it.copy(isBusy = false, isUploading = false, stage = "已取消") }
            }
        }
    }

    // ---------------- 试听 ----------------

    fun togglePlay(stem: Stem) {
        val playerState = _state.value
        if (playerState.playingStem == stem.stem && player != null) {
            val mp = player ?: return
            if (mp.isPlaying) {
                mp.pause()
                _state.update { it.copy(isPlaying = false) }
            } else {
                mp.start()
                _state.update { it.copy(isPlaying = true) }
                ensurePositionTimer()
            }
            return
        }

        viewModelScope.launch {
            try {
                val cacheFile = previewFile(stem)
                if (!cacheFile.isFile || cacheFile.length() == 0L) {
                    _state.update { it.copy(isUploading = true, stage = "下载 ${stem.label}…") }
                    api.downloadStem(stem.jobId, stem.stem, cacheFile)
                    _state.update { it.copy(isUploading = false) }
                }
                withContext(Dispatchers.Main) {
                    player?.release()
                    player = MediaPlayer().apply {
                        setDataSource(cacheFile.absolutePath)
                        setOnCompletionListener {
                            _state.update { s -> s.copy(isPlaying = false, playbackPositionMs = 0) }
                        }
                        setOnErrorListener { _, what, extra ->
                            setError("播放失败（$what/$extra）")
                            true
                        }
                        prepare()
                        start()
                    }
                    _state.update {
                        it.copy(
                            playingStem = stem.stem,
                            isPlaying = true,
                            playbackPositionMs = 0,
                            playbackDurationMs = player?.duration?.toLong() ?: 0L,
                        )
                    }
                    ensurePositionTimer()
                }
            } catch (error: ApiException) {
                _state.update { it.copy(isUploading = false) }
                setError("试听失败：${error.message}")
            } catch (error: Exception) {
                _state.update { it.copy(isUploading = false) }
                setError("播放失败：${error.message}")
            }
        }
    }

    fun seekTo(positionMs: Long) {
        player?.let { mp ->
            mp.seekTo(positionMs.toInt())
            _state.update { it.copy(playbackPositionMs = positionMs) }
        }
    }

    fun stopPlayback() {
        player?.let { mp ->
            runCatching { mp.stop() }
            mp.release()
        }
        player = null
        _state.update { it.copy(isPlaying = false, playingStem = "", playbackPositionMs = 0) }
    }

    private fun ensurePositionTimer() {
        if (positionTimer?.isActive == true) return
        positionTimer = viewModelScope.launch {
            while (true) {
                val mp = player ?: break
                val current = runCatching { mp.currentPosition.toLong() }.getOrDefault(0L)
                val duration = runCatching { mp.duration.toLong() }.getOrDefault(0L)
                _state.update {
                    it.copy(
                        playbackPositionMs = current,
                        playbackDurationMs = if (duration > 0) duration else it.playbackDurationMs,
                    )
                }
                if (current >= duration && duration > 0) break
                delay(250)
            }
        }
    }

    // ---------------- 保存到音乐库 ----------------

    /** 把音轨写入系统音乐库（Music/MusicSplit）。 */
    fun saveStem(stem: Stem) {
        val context = getApplication<Application>()
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q &&
            ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.WRITE_EXTERNAL_STORAGE,
            ) != PackageManager.PERMISSION_GRANTED
        ) {
            setError("保存到音乐库需要存储权限，请授予后重试。")
            return
        }
        viewModelScope.launch {
            try {
                val displayName = "MusicSplit-${stem.jobId.take(8)}-${sanitizeName(stem.label)}.${stem.format}"
                val uri = MusicLibrarySaver.save(
                    context = context,
                    displayName = displayName,
                    mimeType = mimeForFormat(stem.format),
                ) { output ->
                    api.downloadStemTo(stem.jobId, stem.stem, output)
                }
                Log.i(TAG, "saved $displayName -> $uri")
                Toast.makeText(context, "已保存到音乐库：Music/MusicSplit", Toast.LENGTH_LONG).show()
            } catch (error: ApiException) {
                setError("保存失败：${error.message}")
            } catch (error: Exception) {
                setError("保存失败：${error.message ?: "未知错误"}")
            }
        }
    }

    private fun sanitizeName(value: String): String {
        return value.replace(Regex("[\\\\/:*?\"<>|]"), "_").ifBlank { "track" }
    }

    private fun mimeForFormat(format: String): String = when (format.lowercase()) {
        "mp3" -> "audio/mpeg"
        "flac" -> "audio/flac"
        "wav" -> "audio/wav"
        else -> "audio/*"
    }

    // ---------------- 历史 ----------------

    fun loadHistory() {
        viewModelScope.launch {
            runCatching { api.listJobs(12) }
                .onSuccess { jobs -> _state.update { it.copy(history = jobs) } }
                .onFailure { android.util.Log.w(TAG, "读取历史失败", it) }
        }
    }

    /** 点击历史任务：把该任务的音轨回填到结果区。 */
    fun loadHistoryJob(job: JobDto) {
        if (job.status != "done") {
            setError("该任务${when (job.status) {
                "running", "queued" -> "仍在处理中"
                "failed" -> "已失败"
                else -> "不可查看"
            }}")
            return
        }
        val stems = job.outputs.map { output ->
            Stem(
                jobId = job.jobId,
                stem = output.stem,
                label = output.label,
                format = output.format,
                sizeBytes = output.sizeBytes,
                durationSec = output.durationSec,
            )
        }
        _state.update {
            it.copy(
                stems = stems,
                summary = "${stems.size} 条音轨 · ${job.sourceName}",
                stage = "完成",
                jobProgress = 1f,
                currentJobId = job.jobId,
                errorMessage = "",
            )
        }
        viewModelScope.launch { runCatching { settingsStore.saveLastJobId(job.jobId) } }
    }

    // ---------------- 工具 ----------------

    private fun previewFile(stem: Stem): File {
        val context = getApplication<Application>()
        val dir = File(context.cacheDir, "preview").apply { mkdirs() }
        return File(dir, "${stem.jobId}-${stem.stem}.${stem.format}")
    }

    private fun copyToCache(context: Context, uri: Uri): File {
        val target = File(context.cacheDir, "upload-${UUID.randomUUID()}.bin")
        val input = context.contentResolver.openInputStream(uri)
            ?: throw IllegalStateException("无法打开所选文件")
        input.use { source ->
            target.outputStream().use { sink -> source.copyTo(sink, 128 * 1024) }
        }
        return target
    }

    private fun setError(message: String) {
        _state.update { it.copy(errorMessage = message) }
    }

    fun clearError() {
        _state.update { it.copy(errorMessage = "") }
    }

    private fun formatBytes(bytes: Long): String {
        if (bytes <= 0) return "未知大小"
        val kb = 1024.0
        return when {
            bytes < kb -> "$bytes B"
            bytes < kb * kb -> "${"%.0f".format(bytes / kb)} KB"
            else -> "${"%.1f".format(bytes / (kb * kb))} MB"
        }
    }

    private fun formatDuration(seconds: Double): String {
        val total = seconds.toInt()
        return "${total / 60}:${(total % 60).toString().padStart(2, '0')}"
    }

    private fun guessMime(name: String): String {
        return when (name.substringAfterLast('.', "").lowercase()) {
            "mp3" -> "audio/mpeg"
            "wav" -> "audio/wav"
            "flac" -> "audio/flac"
            "m4a", "mp4" -> "audio/mp4"
            "aac" -> "audio/aac"
            "ogg", "opus" -> "audio/ogg"
            "wma" -> "audio/x-ms-wma"
            "aiff", "aif" -> "audio/aiff"
            "mkv" -> "video/x-matroska"
            "mov" -> "video/quicktime"
            "webm" -> "video/webm"
            else -> "application/octet-stream"
        }
    }

    override fun onCleared() {
        super.onCleared()
        jobWatch?.cancel()
        positionTimer?.cancel()
        player?.let { mp ->
            runCatching { mp.stop() }
            mp.release()
        }
        player = null
    }
}