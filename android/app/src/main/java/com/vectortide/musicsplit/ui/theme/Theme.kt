package com.vectortide.musicsplit.ui.theme

import android.app.Activity
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.SideEffect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.LocalView
import androidx.core.view.WindowCompat

// 与桌面端 / Web 端保持一致的调色板
val Bg = Color(0xFF0A0B14)
val Surface = Color(0xFF141628)
val SurfaceAlt = Color(0xFF1B1E32)
val BorderColor = Color(0xFF2A2E48)
val Accent = Color(0xFF7C5CFF)
val Accent2 = Color(0xFF22D3EE)
val Accent3 = Color(0xFFF472B6)
val TextPrimary = Color(0xFFEEF1FF)
val TextMuted = Color(0xFF9AA1C4)
val Ok = Color(0xFF34D399)
val Warn = Color(0xFFFBBF24)
val Danger = Color(0xFFFB7185)

private val MusicSplitColors = darkColorScheme(
    primary = Accent,
    onPrimary = Color.White,
    primaryContainer = Color(0xFF2A1F63),
    onPrimaryContainer = TextPrimary,
    secondary = Accent2,
    onSecondary = Color(0xFF04222A),
    tertiary = Accent3,
    background = Bg,
    onBackground = TextPrimary,
    surface = Surface,
    onSurface = TextPrimary,
    surfaceVariant = SurfaceAlt,
    onSurfaceVariant = TextMuted,
    outline = BorderColor,
    error = Danger,
    onError = Color(0xFF3B0A13),
)

@Composable
fun MusicSplitTheme(
    darkTheme: Boolean = isSystemInDarkTheme(),
    content: @Composable () -> Unit,
) {
    // 应用仅有暗色主题，保持与桌面端一致
    val colorScheme = MusicSplitColors
    val view = LocalView.current
    if (!view.isInEditMode) {
        SideEffect {
            val window = (view.context as? Activity)?.window ?: return@SideEffect
            window.statusBarColor = Bg.toArgb()
            window.navigationBarColor = Bg.toArgb()
            WindowCompat.getInsetsController(window, view).apply {
                isAppearanceLightStatusBars = false
                isAppearanceLightNavigationBars = false
            }
        }
    }

    MaterialTheme(
        colorScheme = colorScheme,
        typography = MusicSplitTypography,
        content = content,
    )
}