package com.vectortide.musicsplit

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.material3.Surface
import androidx.compose.ui.Modifier
import androidx.compose.foundation.layout.fillMaxSize
import androidx.core.content.ContextCompat
import com.vectortide.musicsplit.ui.AppForegroundState
import com.vectortide.musicsplit.ui.MainScreen
import com.vectortide.musicsplit.ui.MainViewModel
import com.vectortide.musicsplit.ui.NotificationHelper
import com.vectortide.musicsplit.ui.theme.Bg
import com.vectortide.musicsplit.ui.theme.MusicSplitTheme

class MainActivity : ComponentActivity() {

    private val viewModel: MainViewModel by viewModels()

    private val notificationPermission = registerForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { granted ->
        // 未授予时任务仍可正常完成，只是不发送通知
        android.util.Log.i("MainActivity", "通知权限: $granted")
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        NotificationHelper.ensureChannel(this)
        requestNotificationPermissionIfNeeded()
        setContent {
            MusicSplitTheme {
                Surface(modifier = Modifier.fillMaxSize(), color = Bg) {
                    MainScreen(viewModel = viewModel)
                }
            }
        }
        handleIncomingIntent(intent)
    }

    override fun onStart() {
        super.onStart()
        AppForegroundState.isForeground = true
    }

    override fun onStop() {
        AppForegroundState.isForeground = false
        super.onStop()
    }

    private fun requestNotificationPermissionIfNeeded() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) {
            return
        }
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            notificationPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }

    override fun onNewIntent(intent: android.content.Intent) {
        super.onNewIntent(intent)
        handleIncomingIntent(intent)
    }

    /** 支持从其它应用分享音频直接进入。 */
    private fun handleIncomingIntent(intent: android.content.Intent?) {
        if (intent?.action != android.content.Intent.ACTION_SEND) {
            return
        }
        @Suppress("DEPRECATION")
        val uri = intent.getParcelableExtra<android.net.Uri>(android.content.Intent.EXTRA_STREAM)
        if (uri != null) {
            viewModel.onFilePicked(uri)
        }
    }
}