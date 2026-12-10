package com.vectortide.musicsplit.data

import android.content.ContentValues
import android.content.Context
import android.media.MediaScannerConnection
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException
import java.io.OutputStream

/**
 * 把分离出的音轨写入系统音乐库（Music/MusicSplit）。
 *
 * Android 10+ 走 MediaStore（无需存储权限），Android 8/9 写入公共音乐目录
 * 并触发媒体扫描（需要 WRITE_EXTERNAL_STORAGE）。
 */
object MusicLibrarySaver {

    private const val RELATIVE_PATH = "Music/MusicSplit"
    private const val FOLDER_NAME = "MusicSplit"

    suspend fun save(
        context: Context,
        displayName: String,
        mimeType: String,
        write: suspend (OutputStream) -> Unit,
    ): Uri = withContext(Dispatchers.IO) {
        val resolver = context.contentResolver
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val values = ContentValues().apply {
                put(MediaStore.Audio.Media.DISPLAY_NAME, displayName)
                put(MediaStore.Audio.Media.MIME_TYPE, mimeType)
                put(MediaStore.Audio.Media.RELATIVE_PATH, RELATIVE_PATH)
                put(MediaStore.Audio.Media.IS_PENDING, 1)
            }
            val uri = resolver.insert(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, values)
                ?: throw IOException("无法在音乐库中创建文件")
            try {
                val target = resolver.openOutputStream(uri)
                    ?: throw IOException("无法写入音乐库文件")
                target.use { output -> write(output) }
                val published = ContentValues().apply {
                    put(MediaStore.Audio.Media.IS_PENDING, 0)
                }
                resolver.update(uri, published, null, null)
                uri
            } catch (error: Exception) {
                resolver.delete(uri, null, null)
                throw error
            }
        } else {
            @Suppress("DEPRECATION")
            val folder = File(
                Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_MUSIC),
                FOLDER_NAME,
            )
            if (!folder.isDirectory && !folder.mkdirs()) {
                throw IOException("无法创建目录：${folder.absolutePath}")
            }
            val target = File(folder, displayName)
            target.outputStream().use { output -> write(output) }
            MediaScannerConnection.scanFile(
                context,
                arrayOf(target.absolutePath),
                arrayOf(mimeType),
                null,
            )
            Uri.fromFile(target)
        }
    }
}
