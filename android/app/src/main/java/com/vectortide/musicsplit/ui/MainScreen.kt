package com.vectortide.musicsplit.ui

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.CloudUpload
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Stop
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.vectortide.musicsplit.data.JobDto
import com.vectortide.musicsplit.data.Stem
import com.vectortide.musicsplit.ui.theme.Accent
import com.vectortide.musicsplit.ui.theme.Accent2
import com.vectortide.musicsplit.ui.theme.BorderColor
import com.vectortide.musicsplit.ui.theme.Danger
import com.vectortide.musicsplit.ui.theme.Ok
import com.vectortide.musicsplit.ui.theme.SurfaceAlt
import com.vectortide.musicsplit.ui.theme.TextMuted
import com.vectortide.musicsplit.ui.theme.TextPrimary
import com.vectortide.musicsplit.ui.theme.Warn

@Composable
fun MainScreen(viewModel: MainViewModel) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val context = LocalContext.current

    val picker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocument(),
    ) { uri: Uri? -> viewModel.onFilePicked(uri) }

    var pendingSaveStem by remember { mutableStateOf<Stem?>(null) }
    val writePermissionLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestPermission(),
    ) { granted ->
        val stem = pendingSaveStem
        pendingSaveStem = null
        // 无论是否授权都交给 saveStem：未授权时由它给出统一提示
        if (stem != null) {
            viewModel.saveStem(stem)
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(ScreenGradient)
            .statusBarsPadding(),
    ) {
        // ---------- 顶栏 ----------
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 18.dp, vertical = 14.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            BrandMark()
            Spacer(Modifier.width(11.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = "MusicSplit",
                    style = MaterialTheme.typography.headlineSmall,
                    color = TextPrimary,
                )
                Text(
                    text = "人声 · 伴奏 分离",
                    style = MaterialTheme.typography.bodySmall,
                    color = TextMuted,
                )
            }
            StatusPill(
                connected = state.isConnected,
                text = when {
                    state.isConnecting -> "连接中"
                    state.isConnected -> "已连接 · ${state.deviceLabel}"
                    else -> "未连接"
                },
            )
        }

        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp)
                .navigationBarsPadding(),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            // ---------- 连接区 ----------
            GlassCard(modifier = Modifier.fillMaxWidth()) {
                Column {
                    SectionLabel("1 · 连接电脑端", trailing = state.engineLabel)
                    Spacer(Modifier.height(10.dp))
                    OutlinedTextField(
                        value = state.serverUrl,
                        onValueChange = viewModel::updateServerUrl,
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                        placeholder = { Text("http://192.168.1.10:8711", color = TextMuted, fontSize = 13.sp) },
                        textStyle = MaterialTheme.typography.bodyMedium.copy(color = TextPrimary),
                        shape = RoundedCornerShape(12.dp),
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedBorderColor = Accent,
                            unfocusedBorderColor = BorderColor,
                            focusedContainerColor = Color(0x0FFFFFFF),
                            unfocusedContainerColor = Color(0x0FFFFFFF),
                            cursorColor = Accent2,
                        ),
                    )
                    Spacer(Modifier.height(8.dp))
                    OutlinedTextField(
                        value = state.authToken,
                        onValueChange = viewModel::updateAuthToken,
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                        placeholder = { Text("访问令牌（服务未开启鉴权可留空）", color = TextMuted, fontSize = 13.sp) },
                        textStyle = MaterialTheme.typography.bodyMedium.copy(color = TextPrimary),
                        shape = RoundedCornerShape(12.dp),
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedBorderColor = Accent,
                            unfocusedBorderColor = BorderColor,
                            focusedContainerColor = Color(0x0FFFFFFF),
                            unfocusedContainerColor = Color(0x0FFFFFFF),
                            cursorColor = Accent2,
                        ),
                    )
                    Spacer(Modifier.height(10.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(9.dp)) {
                        PrimaryButton(
                            text = if (state.isConnecting) "连接中…" else "连接",
                            onClick = { viewModel.connect() },
                            modifier = Modifier.weight(1f),
                            enabled = !state.isConnecting,
                        )
                        GhostButton(
                            text = if (state.isDiscovering) "搜索中…" else "自动发现",
                            onClick = viewModel::discover,
                            modifier = Modifier.weight(1f),
                            enabled = !state.isDiscovering,
                            leadingIcon = Icons.Filled.Search,
                        )
                    }
                    if (state.discoveries.isNotEmpty()) {
                        Spacer(Modifier.height(10.dp))
                        state.discoveries.take(4).forEach { item ->
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(vertical = 3.dp)
                                    .clip(RoundedCornerShape(10.dp))
                                    .background(Color(0x1234D399))
                                    .clickable { viewModel.connect(url = item.url) }
                                    .padding(horizontal = 12.dp, vertical = 9.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                StatusDot(Ok)
                                Spacer(Modifier.width(8.dp))
                                Text(
                                    text = item.url,
                                    style = MaterialTheme.typography.bodySmall,
                                    color = TextPrimary,
                                    modifier = Modifier.weight(1f),
                                )
                                Text(
                                    text = if (item.kind == "gateway") "网关" else "引擎",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = TextMuted,
                                )
                            }
                        }
                    }
                    Spacer(Modifier.height(8.dp))
                    Text(
                        text = state.statusDetail,
                        style = MaterialTheme.typography.bodySmall,
                        color = TextMuted,
                    )
                }
            }

            // ---------- 文件与设置 ----------
            GlassCard(modifier = Modifier.fillMaxWidth()) {
                Column {
                    SectionLabel("2 · 选择音频", trailing = "上限 ${state.maxUploadMb} MB")
                    Spacer(Modifier.height(10.dp))

                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(16.dp))
                            .background(Color(0x0AFFFFFF))
                            .border(1.5.dp, BorderColor, RoundedCornerShape(16.dp))
                            .clickable { picker.launch(arrayOf("audio/*", "video/*")) }
                            .padding(vertical = 26.dp),
                        contentAlignment = Alignment.Center,
                    ) {
                        Column(horizontalAlignment = Alignment.CenterHorizontally) {
                            Icon(
                                Icons.Filled.CloudUpload,
                                contentDescription = null,
                                tint = Accent2,
                                modifier = Modifier.size(34.dp),
                            )
                            Spacer(Modifier.height(8.dp))
                            Text(
                                text = "选择音频文件",
                                style = MaterialTheme.typography.titleMedium,
                                color = TextPrimary,
                                fontWeight = FontWeight.SemiBold,
                            )
                            Text(
                                text = "MP3 / WAV / FLAC / M4A / MP4",
                                style = MaterialTheme.typography.bodySmall,
                                color = TextMuted,
                            )
                        }
                    }

                    if (state.hasPickedFile) {
                        Spacer(Modifier.height(10.dp))
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clip(RoundedCornerShape(12.dp))
                                .background(Color(0x1234D399))
                                .border(1.dp, Ok.copy(alpha = 0.35f), RoundedCornerShape(12.dp))
                                .padding(horizontal = 12.dp, vertical = 10.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    text = state.pickedName,
                                    style = MaterialTheme.typography.bodyMedium,
                                    color = TextPrimary,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                                Text(
                                    text = state.pickedDetail,
                                    style = MaterialTheme.typography.bodySmall,
                                    color = TextMuted,
                                )
                            }
                            IconButton(onClick = viewModel::clearPickedFile) {
                                Icon(Icons.Filled.Close, contentDescription = "移除", tint = TextMuted)
                            }
                        }
                    }

                    Spacer(Modifier.height(18.dp))
                    SectionLabel("3 · 分离设置")
                    Spacer(Modifier.height(10.dp))
                    FieldLabel("音轨")
                    SegmentedRow(
                        options = listOf(
                            "vocals" to "人声 + 伴奏",
                            "four" to "人声/鼓/贝斯/其他",
                            "six" to "6 轨·吉他/钢琴",
                        ),
                        selected = state.stemMode,
                        enabled = !state.isBusy,
                        onSelect = viewModel::setStemMode,
                    )
                    Spacer(Modifier.height(13.dp))
                    FieldLabel("输出格式")
                    SegmentedRow(
                        options = listOf("wav" to "WAV", "flac" to "FLAC", "mp3" to "MP3"),
                        selected = state.outputFormat,
                        enabled = !state.isBusy,
                        onSelect = viewModel::setOutputFormat,
                    )

                    Spacer(Modifier.height(18.dp))
                    PrimaryButton(
                        text = if (state.isBusy) "分离中…" else "开始分离",
                        onClick = viewModel::startSeparation,
                        enabled = state.hasPickedFile && state.isConnected && !state.isBusy,
                        loading = state.isBusy,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }

            // ---------- 结果区 ----------
            GlassCard(modifier = Modifier.fillMaxWidth()) {
                Column {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = "4 · 分离结果",
                            style = MaterialTheme.typography.labelLarge,
                            color = TextMuted,
                            fontWeight = FontWeight.SemiBold,
                            letterSpacing = 1.sp,
                        )
                        if (state.isBusy) {
                            GhostButton(
                                text = "取消",
                                onClick = viewModel::cancelJob,
                                leadingIcon = Icons.Filled.Close,
                            )
                        }
                    }

                    if (state.summary.isNotBlank() && !state.showProgress) {
                        Spacer(Modifier.height(6.dp))
                        Text(state.summary, style = MaterialTheme.typography.bodySmall, color = TextMuted)
                    }

                    if (state.errorMessage.isNotBlank()) {
                        Spacer(Modifier.height(12.dp))
                        ErrorBanner(state.errorMessage, viewModel::clearError)
                    }

                    if (state.showProgress) {
                        Spacer(Modifier.height(12.dp))
                        ProgressCard(
                            stage = state.stage,
                            progress = if (state.isUploading) state.uploadProgress * 0.15f else state.jobProgress,
                            detail = buildString {
                                if (state.isUploading) {
                                    append("上传中 ")
                                    append((state.uploadProgress * 100).toInt())
                                    append("%")
                                } else {
                                    append("引擎 ")
                                    append(state.deviceLabel)
                                }
                            },
                        )
                    }

                    if (state.stems.isEmpty() && !state.showProgress && state.errorMessage.isBlank()) {
                        EmptyState("选择文件并开始分离，结果会显示在这里")
                    }

                    state.stems.forEach { stem ->
                        Spacer(Modifier.height(11.dp))
                        StemCard(
                            stem = stem,
                            isPlaying = state.playingStem == stem.stem && state.isPlaying,
                            positionMs = if (state.playingStem == stem.stem) state.playbackPositionMs else 0,
                            durationMs = if (state.playingStem == stem.stem) state.playbackDurationMs else 0,
                            onToggle = { viewModel.togglePlay(stem) },
                            onSeek = viewModel::seekTo,
                            onSave = {
                                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q ||
                                    ContextCompat.checkSelfPermission(
                                        context,
                                        Manifest.permission.WRITE_EXTERNAL_STORAGE,
                                    ) == PackageManager.PERMISSION_GRANTED
                                ) {
                                    viewModel.saveStem(stem)
                                } else {
                                    pendingSaveStem = stem
                                    writePermissionLauncher.launch(Manifest.permission.WRITE_EXTERNAL_STORAGE)
                                }
                            },
                        )
                    }
                }
            }

            // ---------- 历史 ----------
            if (state.history.isNotEmpty()) {
                GlassCard(modifier = Modifier.fillMaxWidth()) {
                    Column {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                text = "最近任务",
                                style = MaterialTheme.typography.labelLarge,
                                color = TextMuted,
                                fontWeight = FontWeight.SemiBold,
                                letterSpacing = 1.sp,
                            )
                            GhostButton(
                                text = "刷新",
                                onClick = viewModel::loadHistory,
                                leadingIcon = Icons.Filled.Refresh,
                            )
                        }
                        Spacer(Modifier.height(9.dp))
                        state.history.take(6).forEach { job ->
                            HistoryRow(
                                title = job.sourceName,
                                subtitle = "${statusLabel(job.status)} · ${job.outputs.size} 条音轨",
                                statusColor = statusColor(statusLabel(job.status)),
                            ) {
                                // 点击历史任务时回填该任务的音轨
                                if (job.status == "done") {
                                    viewModel.loadHistoryJob(job)
                                }
                            }
                            Spacer(Modifier.height(7.dp))
                        }
                    }
                }
            }

            Spacer(Modifier.height(20.dp))
        }
    }
}

// ---------------- 小组件 ----------------

@Composable
private fun PrimaryButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    loading: Boolean = false,
) {
    Box(
        modifier = modifier
            .height(48.dp)
            .clip(RoundedCornerShape(13.dp))
            .background(if (enabled) AccentGradient else BrushLinearDim)
            .clickable(enabled = enabled && !loading) { onClick() },
        contentAlignment = Alignment.Center,
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (loading) {
                CircularProgressIndicator(
                    modifier = Modifier.size(16.dp),
                    strokeWidth = 2.dp,
                    color = Color.White,
                )
                Spacer(Modifier.width(9.dp))
            }
            Text(
                text = text,
                style = MaterialTheme.typography.titleMedium,
                color = if (enabled) Color.White else TextMuted,
                fontWeight = FontWeight.SemiBold,
            )
        }
    }
}

@Composable
private fun GhostButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    leadingIcon: androidx.compose.ui.graphics.vector.ImageVector? = null,
) {
    Row(
        modifier = modifier
            .height(44.dp)
            .clip(RoundedCornerShape(12.dp))
            .background(Color(0x14FFFFFF))
            .border(1.dp, BorderColor, RoundedCornerShape(12.dp))
            .clickable(enabled = enabled) { onClick() }
            .padding(horizontal = 14.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.Center,
    ) {
        if (leadingIcon != null) {
            Icon(leadingIcon, contentDescription = null, tint = TextMuted, modifier = Modifier.size(16.dp))
            Spacer(Modifier.width(6.dp))
        }
        Text(
            text = text,
            style = MaterialTheme.typography.labelLarge,
            color = if (enabled) TextPrimary else TextMuted,
        )
    }
}

@Composable
private fun StemCard(
    stem: Stem,
    isPlaying: Boolean,
    positionMs: Long,
    durationMs: Long,
    onToggle: () -> Unit,
    onSeek: (Long) -> Unit,
    onSave: () -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(SurfaceAlt)
            .border(1.dp, BorderColor, RoundedCornerShape(16.dp))
            .padding(14.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            StemBadge(stem.badge, stem.isAccompaniment)
            Spacer(Modifier.width(10.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = stem.label,
                    style = MaterialTheme.typography.titleMedium,
                    color = TextPrimary,
                    fontWeight = FontWeight.SemiBold,
                )
                Text(
                    text = "${stem.format.uppercase()} · ${formatSize(stem.sizeBytes)} · ${formatDuration(stem.durationSec)}",
                    style = MaterialTheme.typography.bodySmall,
                    color = TextMuted,
                )
            }
            IconButton(onClick = onToggle) {
                Icon(
                    imageVector = if (isPlaying) Icons.Filled.Pause else Icons.Filled.PlayArrow,
                    contentDescription = if (isPlaying) "暂停" else "试听",
                    tint = Accent2,
                )
            }
            StemMenu(stem, onSave)
        }

        val max = if (durationMs > 0) durationMs.toFloat() else 1f
        val value = positionMs.toFloat().coerceIn(0f, max)
        Slider(
            value = value,
            onValueChange = { onSeek(it.toLong()) },
            valueRange = 0f..max,
            colors = SliderDefaults.colors(
                thumbColor = Accent2,
                activeTrackColor = Accent,
                inactiveTrackColor = Color(0x33FFFFFF),
            ),
            modifier = Modifier
                .fillMaxWidth()
                .height(28.dp),
        )
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text(formatTime(positionMs), style = MaterialTheme.typography.labelSmall, color = TextMuted)
            Text(
                if (durationMs > 0) formatTime(durationMs) else formatDuration(stem.durationSec),
                style = MaterialTheme.typography.labelSmall,
                color = TextMuted,
            )
        }
    }
}

@Composable
private fun StemMenu(stem: Stem, onSave: () -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    val context = LocalContext.current
    Box {
        IconButton(onClick = { expanded = true }) {
            Icon(Icons.Filled.MoreVert, contentDescription = "更多", tint = TextMuted)
        }
        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
            DropdownMenuItem(
                text = { Text("保存到音乐库") },
                leadingIcon = { Icon(Icons.Filled.Download, contentDescription = null) },
                onClick = {
                    expanded = false
                    onSave()
                },
            )
            DropdownMenuItem(
                text = { Text("用系统播放器打开") },
                leadingIcon = { Icon(Icons.Filled.PlayArrow, contentDescription = null) },
                onClick = {
                    expanded = false
                    val cacheFile = java.io.File(
                        java.io.File(context.cacheDir, "preview"),
                        "${stem.jobId}-${stem.stem}.${stem.format}",
                    )
                    if (!cacheFile.isFile) {
                        return@DropdownMenuItem
                    }
                    runCatching {
                        val uri = androidx.core.content.FileProvider.getUriForFile(
                            context,
                            "${context.packageName}.fileprovider",
                            cacheFile,
                        )
                        val intent = Intent(Intent.ACTION_VIEW).apply {
                            setDataAndType(uri, mimeForFormat(stem.format))
                            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                        }
                        context.startActivity(intent)
                    }.onFailure {
                        android.util.Log.w("StemMenu", "打开系统播放器失败", it)
                    }
                },
            )
            DropdownMenuItem(
                text = { Text("分享文件") },
                leadingIcon = { Icon(Icons.Filled.Download, contentDescription = null) },
                onClick = {
                    expanded = false
                    val cacheFile = java.io.File(
                        java.io.File(context.cacheDir, "preview"),
                        "${stem.jobId}-${stem.stem}.${stem.format}",
                    )
                    if (!cacheFile.isFile) {
                        return@DropdownMenuItem
                    }
                    runCatching {
                        val uri = androidx.core.content.FileProvider.getUriForFile(
                            context,
                            "${context.packageName}.fileprovider",
                            cacheFile,
                        )
                        val intent = Intent(Intent.ACTION_SEND).apply {
                            type = mimeForFormat(stem.format)
                            putExtra(Intent.EXTRA_STREAM, uri)
                            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                        }
                        context.startActivity(
                            Intent.createChooser(intent, "分享 ${stem.label}"),
                        )
                    }.onFailure {
                        android.util.Log.w("StemMenu", "分享失败", it)
                    }
                },
            )
        }
    }
}

private fun mimeForFormat(format: String): String = when (format.lowercase()) {
    "mp3" -> "audio/mpeg"
    "flac" -> "audio/flac"
    "wav" -> "audio/wav"
    else -> "audio/*"
}

private val BrushLinearDim = androidx.compose.ui.graphics.Brush.linearGradient(
    listOf(Color(0x337C5CFF), Color(0x3322D3EE)),
)

private fun formatSize(bytes: Long): String {
    if (bytes <= 0) return "—"
    val kb = 1024.0
    return when {
        bytes < kb -> "$bytes B"
        bytes < kb * kb -> "${"%.0f".format(bytes / kb)} KB"
        else -> "${"%.1f".format(bytes / (kb * kb))} MB"
    }
}

private fun formatDuration(seconds: Double): String {
    if (seconds <= 0) return "—"
    val total = seconds.toInt()
    return "${total / 60}:${(total % 60).toString().padStart(2, '0')}"
}

private fun formatTime(ms: Long): String {
    val total = (ms / 1000).toInt().coerceAtLeast(0)
    return "${total / 60}:${(total % 60).toString().padStart(2, '0')}"
}

private fun statusLabel(status: String): String = when (status) {
    "queued" -> "排队中"
    "running" -> "分离中"
    "done" -> "已完成"
    "failed" -> "失败"
    "canceled" -> "已取消"
    else -> status
}