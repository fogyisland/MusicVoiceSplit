package com.vectortide.musicsplit.ui

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.GraphicEq
import androidx.compose.material.icons.filled.MusicNote
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.vectortide.musicsplit.ui.theme.Accent
import com.vectortide.musicsplit.ui.theme.Accent2
import com.vectortide.musicsplit.ui.theme.Accent3
import com.vectortide.musicsplit.ui.theme.BorderColor
import com.vectortide.musicsplit.ui.theme.Danger
import com.vectortide.musicsplit.ui.theme.Ok
import com.vectortide.musicsplit.ui.theme.Surface
import com.vectortide.musicsplit.ui.theme.SurfaceAlt
import com.vectortide.musicsplit.ui.theme.TextMuted
import com.vectortide.musicsplit.ui.theme.TextPrimary
import com.vectortide.musicsplit.ui.theme.Warn

/** 品牌图标（与桌面端同款音柱）。 */
@Composable
fun BrandMark(size: Int = 42) {
    Box(
        modifier = Modifier
            .size(size.dp)
            .clip(RoundedCornerShape((size * 0.3).dp))
            .background(Brush.linearGradient(listOf(Accent, Accent2))),
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            imageVector = Icons.Filled.GraphicEq,
            contentDescription = null,
            tint = Color.White,
            modifier = Modifier.size((size * 0.55).dp),
        )
    }
}

/** 统一卡片容器。 */
@Composable
fun GlassCard(
    modifier: Modifier = Modifier,
    content: @Composable () -> Unit,
) {
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(20.dp))
            .background(Surface)
            .border(1.dp, BorderColor, RoundedCornerShape(20.dp))
            .padding(18.dp),
    ) {
        content()
    }
}

/** 小节标题。 */
@Composable
fun SectionLabel(text: String, trailing: String? = null) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = text,
            style = MaterialTheme.typography.labelLarge,
            color = TextMuted,
            fontWeight = FontWeight.SemiBold,
            letterSpacing = 1.sp,
        )
        if (trailing != null) {
            Text(text = trailing, style = MaterialTheme.typography.bodySmall, color = TextMuted)
        }
    }
}

/** 状态圆点。 */
@Composable
fun StatusDot(color: Color, size: Int = 8) {
    Box(
        modifier = Modifier
            .size(size.dp)
            .clip(CircleShape)
            .background(color),
    )
}

/** 分段选择。 */
@Composable
fun SegmentedRow(
    options: List<Pair<String, String>>,
    selected: String,
    enabled: Boolean = true,
    onSelect: (String) -> Unit,
) {
    Row(
        modifier = Modifier
            .clip(RoundedCornerShape(14.dp))
            .background(Color(0x0DFFFFFF))
            .border(1.dp, BorderColor, RoundedCornerShape(14.dp))
            .padding(4.dp),
        horizontalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        options.forEach { (value, label) ->
            val isActive = value == selected
            Box(
                modifier = Modifier
                    .weight(1f, fill = false)
                    .clip(RoundedCornerShape(10.dp))
                    .then(
                        if (isActive) {
                            Modifier.background(
                                Brush.linearGradient(listOf(Accent, Accent2)),
                            )
                        } else {
                            Modifier
                        },
                    )
                    .clickable(enabled = enabled) { onSelect(value) }
                    .padding(horizontal = 14.dp, vertical = 9.dp),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    text = label,
                    style = MaterialTheme.typography.labelLarge,
                    color = if (isActive) Color.White else TextMuted,
                    fontWeight = if (isActive) FontWeight.SemiBold else FontWeight.Normal,
                )
            }
        }
    }
}

/** 进度条。 */
@Composable
fun SlimProgress(
    progress: Float,
    modifier: Modifier = Modifier,
    colors: List<Color> = listOf(Accent, Accent2),
) {
    Box(
        modifier = modifier
            .fillMaxWidth()
            .height(7.dp)
            .clip(RoundedCornerShape(99.dp))
            .background(Color(0x1AFFFFFF)),
    ) {
        Box(
            modifier = Modifier
                .fillMaxWidth(progress.coerceIn(0f, 1f))
                .height(7.dp)
                .clip(RoundedCornerShape(99.dp))
                .background(Brush.horizontalGradient(colors)),
        )
    }
}

/** 空态动画：跳动的音柱。 */
@Composable
fun IdleBars() {
    val transition = rememberInfiniteTransition(label = "idle")
    Row(
        horizontalArrangement = Arrangement.spacedBy(5.dp),
        verticalAlignment = Alignment.Bottom,
    ) {
        val heights = listOf(14, 26, 36, 22, 16)
        heights.forEachIndexed { index, base ->
            val animated by transition.animateFloat(
                initialValue = 0.35f,
                targetValue = 1f,
                animationSpec = infiniteRepeatable(
                    animation = tween(durationMillis = 1200, easing = LinearEasing, delayMillis = index * 120),
                    repeatMode = RepeatMode.Reverse,
                ),
                label = "bar$index",
            )
            Box(
                modifier = Modifier
                    .width(6.dp)
                    .height((base * animated).dp)
                    .clip(RoundedCornerShape(4.dp))
                    .background(Brush.verticalGradient(listOf(Accent2, Accent))),
            )
        }
    }
}

/** 音轨徽标。 */
@Composable
fun StemBadge(badge: String, isAccent: Boolean) {
    val color = if (isAccent) Accent3 else Accent2
    Box(
        modifier = Modifier
            .size(34.dp)
            .clip(RoundedCornerShape(10.dp))
            .background(Color(0x1A7C5CFF))
            .border(1.dp, color.copy(alpha = 0.55f), RoundedCornerShape(10.dp)),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = badge,
            style = MaterialTheme.typography.labelSmall,
            color = color,
            fontWeight = FontWeight.SemiBold,
        )
    }
}

/** 错误提示条。 */
@Composable
fun ErrorBanner(message: String, onDismiss: () -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(Color(0x1AFB7185))
            .border(1.dp, Danger.copy(alpha = 0.45f), RoundedCornerShape(12.dp))
            .padding(14.dp),
        verticalAlignment = Alignment.Top,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = "出现问题",
                style = MaterialTheme.typography.titleMedium,
                color = Color(0xFFFFD7DE),
                fontWeight = FontWeight.SemiBold,
            )
            Spacer(Modifier.height(3.dp))
            Text(
                text = message,
                style = MaterialTheme.typography.bodySmall,
                color = Color(0xFFFFD7DE),
            )
        }
        Text(
            text = "✕",
            style = MaterialTheme.typography.titleMedium,
            color = TextMuted,
            modifier = Modifier
                .clip(RoundedCornerShape(8.dp))
                .clickable(onClick = onDismiss)
                .padding(horizontal = 8.dp, vertical = 2.dp),
        )
    }
}

/** 播放条的公共属性。 */
data class PlaybackInfo(
    val positionMs: Long,
    val durationMs: Long,
    val isPlaying: Boolean,
)

/** 通用的空态展示。 */
@Composable
fun EmptyState(text: String) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 40.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        IdleBars()
        Spacer(Modifier.height(18.dp))
        Text(text = text, style = MaterialTheme.typography.bodyMedium, color = TextMuted)
    }
}

/** 顶部状态胶囊。 */
@Composable
fun StatusPill(
    connected: Boolean,
    text: String,
    modifier: Modifier = Modifier,
) {
    val color = if (connected) Ok else Danger
    Row(
        modifier = modifier
            .clip(CircleShape)
            .background(Color(0x0DFFFFFF))
            .border(1.dp, color.copy(alpha = 0.4f), CircleShape)
            .padding(horizontal = 12.dp, vertical = 7.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        StatusDot(color)
        Spacer(Modifier.width(7.dp))
        Text(text = text, style = MaterialTheme.typography.bodySmall, color = color)
    }
}

/** 简单的小标题 + 数值。 */
@Composable
fun MetricRow(label: String, value: String) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(text = label, style = MaterialTheme.typography.bodySmall, color = TextMuted)
        Text(text = value, style = MaterialTheme.typography.bodySmall, color = TextPrimary)
    }
}

/** 用于分段控件之上的字段标题。 */
@Composable
fun FieldLabel(text: String) {
    Text(
        text = text,
        style = MaterialTheme.typography.bodySmall,
        color = TextMuted,
        modifier = Modifier.padding(bottom = 7.dp),
    )
}

/** 进度卡片。 */
@Composable
fun ProgressCard(
    stage: String,
    progress: Float,
    detail: String,
    modifier: Modifier = Modifier,
) {
    Column(
        modifier = modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(Color(0x147C5CFF))
            .border(1.dp, Accent.copy(alpha = 0.32f), RoundedCornerShape(16.dp))
            .padding(16.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text(
                text = stage,
                style = MaterialTheme.typography.titleMedium,
                color = TextPrimary,
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                text = "${(progress * 100).toInt()}%",
                style = MaterialTheme.typography.titleMedium,
                color = Accent2,
                fontWeight = FontWeight.SemiBold,
            )
        }
        Spacer(Modifier.height(10.dp))
        SlimProgress(progress)
        if (detail.isNotBlank()) {
            Spacer(Modifier.height(9.dp))
            Text(text = detail, style = MaterialTheme.typography.bodySmall, color = TextMuted)
        }
    }
}

/** 历史任务行。 */
@Composable
fun HistoryRow(
    title: String,
    subtitle: String,
    statusColor: Color,
    onClick: () -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(Color(0x0AFFFFFF))
            .border(1.dp, BorderColor, RoundedCornerShape(12.dp))
            .clickable(onClick = onClick)
            .padding(horizontal = 13.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = title,
                style = MaterialTheme.typography.bodyMedium,
                color = TextPrimary,
                maxLines = 1,
            )
            Text(text = subtitle, style = MaterialTheme.typography.bodySmall, color = TextMuted)
        }
        StatusDot(statusColor)
    }
}

/** 状态颜色映射。 */
fun statusColor(label: String): Color = when (label) {
    "已完成", "引擎就绪" -> Ok
    "分离中", "排队中", "引擎加载中" -> Warn
    "失败", "连接失败" -> Danger
    else -> TextMuted
}

/** 简单渐变按钮的自定义色。 */
val AccentGradient = Brush.linearGradient(listOf(Accent, Accent2))

/** 供列表分隔使用。 */
@Composable
fun VSpace(height: Int) = Spacer(Modifier.height(height.dp))

/** 常用表面色。 */
val CardSurface = Surface
val CardSurfaceAlt = SurfaceAlt

/** 屏幕背景渐变。 */
val ScreenGradient = Brush.linearGradient(
    colors = listOf(Color(0xFF0B0A1A), Color(0xFF0A0B14), Color(0xFF08111A)),
    start = Offset(0f, 0f),
    end = Offset(1200f, 2200f),
)

@Composable
fun IconLabel(icon: androidx.compose.ui.graphics.vector.ImageVector, text: String) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Icon(icon, contentDescription = null, tint = Accent2, modifier = Modifier.size(16.dp))
        Spacer(Modifier.width(6.dp))
        Text(text = text, style = MaterialTheme.typography.bodySmall, color = TextMuted)
    }
}

/** 文件选择占位的图标。 */
val MusicIcon get() = Icons.Filled.MusicNote