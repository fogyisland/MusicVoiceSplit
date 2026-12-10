package com.vectortide.musicsplit.data

import android.util.Log
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.asRequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.util.concurrent.TimeUnit

/** 服务调用异常，message 直接面向用户。 */
class ApiException(message: String, cause: Throwable? = null) : Exception(message, cause)

/**
 * 分离服务的 HTTP 客户端（OkHttp）。
 * 上传带进度回调，支持取消与超长音频。
 */
class SplitApiClient {

    companion object {
        private const val TAG = "SplitApiClient"
        private const val CONNECT_TIMEOUT_SEC = 8L
        private const val READ_TIMEOUT_SEC = 60L
        private const val UPLOAD_TIMEOUT_SEC = 3000L
    }

    private val httpClient: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(CONNECT_TIMEOUT_SEC, TimeUnit.SECONDS)
        .readTimeout(READ_TIMEOUT_SEC, TimeUnit.SECONDS)
        .writeTimeout(UPLOAD_TIMEOUT_SEC, TimeUnit.SECONDS)
        .retryOnConnectionFailure(true)
        .build()

    /** 上传用客户端：写超时更长。 */
    private val uploadClient: OkHttpClient = httpClient.newBuilder()
        .writeTimeout(UPLOAD_TIMEOUT_SEC, TimeUnit.SECONDS)
        .readTimeout(UPLOAD_TIMEOUT_SEC, TimeUnit.SECONDS)
        .build()

    @Volatile
    var baseUrl: String = ""
        private set

    @Volatile
    private var authToken: String = ""

    /** 设置访问令牌；服务未开启鉴权时留空即可。 */
    fun setAuthToken(value: String) {
        authToken = value.trim()
    }

    private fun applyAuth(builder: Request.Builder): Request.Builder {
        if (authToken.isNotBlank()) {
            builder.header("Authorization", "Bearer $authToken")
        }
        return builder
    }

    fun setBaseUrl(value: String) {
        baseUrl = value.trimEnd('/')
    }

    val hasBaseUrl: Boolean get() = baseUrl.isNotBlank()

    private fun buildUrl(path: String): String = "${baseUrl}${path}"

    suspend fun getHealth(): HealthInfo = withContext(Dispatchers.IO) {
        val json = execute(applyAuth(Request.Builder().url(buildUrl("/api/health")).get()).build())
        val root = JSONObject(json)
        val engine = root.optJSONObject("engine") ?: JSONObject()
        val limits = root.optJSONObject("limits") ?: JSONObject()
        HealthInfo(
            service = root.optString("service"),
            version = root.optString("version"),
            status = root.optString("status"),
            engine = EngineInfo(
                running = engine.optBoolean("running"),
                ready = engine.optBoolean("ready"),
                device = engine.optString("device"),
                model = engine.optString("model"),
                sampleRate = engine.optInt("sample_rate", 44100),
                torch = engine.optString("torch"),
                cuda = engine.optBoolean("cuda"),
                fatal = engine.optString("fatal"),
            ),
            limits = LimitsInfo(
                maxUploadMb = limits.optInt("max_upload_mb", 300),
                formats = limits.optJSONArray("formats").toStringList(),
                stemModes = limits.optJSONArray("stem_modes").toStringList(),
            ),
        )
    }

    /**
     * 上传并创建分离任务。
     * @param onProgress 0..1 的上传进度
     */
    suspend fun createJob(
        file: File,
        displayName: String,
        mimeType: String,
        stemMode: String,
        outputFormat: String,
        onProgress: (Float) -> Unit,
    ): JobDto = withContext(Dispatchers.IO) {
        if (!file.isFile) {
            throw ApiException("文件不可读：${file.path}")
        }
        val mediaType = (mimeType.ifBlank { "application/octet-stream" }).toMediaType()
        val fileBody = ProgressRequestBody(file, mediaType, onProgress)
        val multipart = MultipartBody.Builder()
            .setType(MultipartBody.FORM)
            .addFormDataPart("file", displayName, fileBody)
            .addFormDataPart("stem_mode", stemMode)
            .addFormDataPart("output_format", outputFormat)
            .build()

        val request = applyAuth(Request.Builder()
            .url(buildUrl("/api/jobs"))
            .post(multipart)
        ).build()

        val json = executeWith(uploadClient, request)
        // 服务端返回 {"job": {...}}，必须取出内层对象
        val root = JSONObject(json)
        val jobObject = root.optJSONObject("job")
            ?: throw ApiException("服务端响应缺少 job 字段")
        val job = parseJob(jobObject)
        if (job.jobId.isBlank()) {
            throw ApiException("服务端未返回任务编号")
        }
        job
    }

    suspend fun getJob(jobId: String): JobDto = withContext(Dispatchers.IO) {
        if (jobId.isBlank()) {
            throw ApiException("任务编号为空，请重新提交分离")
        }
        val json = execute(applyAuth(Request.Builder().url(buildUrl("/api/jobs/$jobId")).get()).build())
        val jobObject = JSONObject(json).optJSONObject("job")
            ?: throw ApiException("返回数据缺少 job 字段")
        parseJob(jobObject)
    }

    suspend fun listJobs(limit: Int = 12): List<JobDto> = withContext(Dispatchers.IO) {
        val json = execute(applyAuth(Request.Builder().url(buildUrl("/api/jobs?limit=$limit")).get()).build())
        val array = JSONObject(json).optJSONArray("jobs") ?: JSONArray()
        buildList {
            for (index in 0 until array.length()) {
                val item = array.optJSONObject(index) ?: continue
                add(parseJob(item))
            }
        }
    }

    suspend fun cancelJob(jobId: String) = withContext(Dispatchers.IO) {
        val request = applyAuth(Request.Builder()
            .url(buildUrl("/api/jobs/$jobId/cancel"))
            .post(ByteArray(0).toRequestBody(null))
        ).build()
        execute(request)
    }

    suspend fun deleteJob(jobId: String) = withContext(Dispatchers.IO) {
        val request = applyAuth(Request.Builder()
            .url(buildUrl("/api/jobs/$jobId"))
            .delete()
        ).build()
        execute(request)
    }

    /** 下载音轨到本地文件，带进度回调。 */
    suspend fun downloadStem(
        jobId: String,
        stem: String,
        target: File,
        onProgress: ((Float) -> Unit)? = null,
    ): File = withContext(Dispatchers.IO) {
        if (target.exists() && target.length() > 0) {
            return@withContext target
        }
        target.parentFile?.mkdirs()
        val temp = File(target.path + ".part")
        try {
            temp.outputStream().use { output ->
                downloadStemTo(jobId, stem, output, onProgress)
            }
            if (temp.length() == 0L) {
                throw IOException("下载到的文件为空")
            }
            if (target.exists()) target.delete()
            if (!temp.renameTo(target)) {
                temp.copyTo(target, overwrite = true)
                temp.delete()
            }
            Log.i(TAG, "downloaded $stem -> ${target.name} ${target.length()} bytes")
            target
        } catch (error: ApiException) {
            temp.delete()
            throw error
        } catch (error: IOException) {
            temp.delete()
            throw ApiException("下载失败：${error.message}", error)
        }
    }

    /** 把音轨直接写入给定的输出流（保存到音乐库时避免二次落盘）。 */
    suspend fun downloadStemTo(
        jobId: String,
        stem: String,
        sink: java.io.OutputStream,
        onProgress: ((Float) -> Unit)? = null,
    ): Unit = withContext(Dispatchers.IO) {
        val request = applyAuth(Request.Builder()
            .url(buildUrl("/api/jobs/$jobId/files/$stem"))
            .get()
        ).build()
        try {
            httpClient.newCall(request).execute().use { response ->
                if (!response.isSuccessful) {
                    throw ApiException(friendlyError(response.code, response.body?.string()))
                }
                val body = response.body ?: throw IOException("响应体为空")
                val total = body.contentLength()
                body.byteStream().use { input ->
                    val buffer = ByteArray(64 * 1024)
                    var received = 0L
                    while (true) {
                        val read = input.read(buffer)
                        if (read <= 0) break
                        sink.write(buffer, 0, read)
                        received += read
                        if (total > 0) {
                            onProgress?.invoke(received.toFloat() / total.toFloat())
                        }
                    }
                }
            }
        } catch (error: IOException) {
            throw ApiException("下载失败：${error.message}", error)
        }
    }

    // ---------------- 内部 ----------------

    private fun execute(request: Request): String = executeWith(httpClient, request)

    private fun executeWith(client: OkHttpClient, request: Request): String {
        try {
            client.newCall(request).execute().use { response ->
                val body = response.body?.string().orEmpty()
                if (!response.isSuccessful) {
                    throw ApiException(friendlyError(response.code, body))
                }
                if (body.isBlank()) {
                    throw ApiException("服务返回了空响应")
                }
                return body
            }
        } catch (error: IOException) {
            Log.w(TAG, "请求失败 ${request.url}", error)
            throw ApiException("无法连接服务：${error.message ?: "网络错误"}", error)
        }
    }

    private fun friendlyError(code: Int, body: String?): String {
        val detail = body?.let { raw ->
            runCatching { JSONObject(raw).optString("detail") }.getOrNull()
                ?.takeIf { it.isNotBlank() && it != "null" }
        }
        return detail ?: when (code) {
            401 -> "访问令牌无效或未填写，请在连接区填入服务端发放的令牌"
            404 -> "任务不存在"
            409 -> "任务状态不允许此操作"
            413 -> "文件过大"
            422 -> "音频解析失败，请确认文件有效"
            in 500..599 -> "服务器内部错误（$code）"
            else -> "请求失败（HTTP $code）"
        }
    }

    private fun parseJob(json: JSONObject): JobDto {
        val outputs = mutableListOf<OutputFileDto>()
        val array = json.optJSONArray("outputs") ?: JSONArray()
        for (index in 0 until array.length()) {
            val item = array.optJSONObject(index) ?: continue
            outputs += OutputFileDto(
                stem = item.optString("stem"),
                label = item.optString("label"),
                fileName = item.optString("file_name"),
                sizeBytes = item.optLong("size_bytes"),
                durationSec = item.optDouble("duration_sec"),
                format = item.optString("format"),
            )
        }
        return JobDto(
            jobId = json.optString("job_id"),
            sourceName = json.optString("source_name"),
            status = json.optString("status", "queued"),
            progress = json.optDouble("progress").toFloat(),
            stage = json.optString("stage"),
            message = json.optString("message"),
            stemMode = json.optString("stem_mode"),
            outputFormat = json.optString("output_format"),
            device = json.optString("device"),
            model = json.optString("model"),
            durationSec = json.optDouble("duration_sec"),
            sampleRate = json.optInt("sample_rate"),
            channels = json.optInt("channels"),
            elapsedSec = json.optDouble("elapsed_sec"),
            createdAt = json.optDouble("created_at"),
            outputs = outputs,
        )
    }

    private fun JSONArray?.toStringList(): List<String> {
        if (this == null) return emptyList()
        val result = ArrayList<String>(length())
        for (index in 0 until length()) {
            result += optString(index)
        }
        return result
    }

    /** 包装 RequestBody 以回调上传进度。 */
    private class ProgressRequestBody(
        private val file: File,
        private val mediaType: okhttp3.MediaType,
        private val onProgress: (Float) -> Unit,
    ) : RequestBody() {

        override fun contentType(): okhttp3.MediaType = mediaType

        override fun contentLength(): Long = file.length()

        override fun writeTo(sink: okio.BufferedSink) {
            val total = file.length().coerceAtLeast(1L)
            var written = 0L
            var lastReported = -1L
            file.inputStream().use { input ->
                val buffer = ByteArray(64 * 1024)
                while (true) {
                    val read = input.read(buffer)
                    if (read <= 0) break
                    sink.write(buffer, 0, read)
                    written += read
                    val percent = written * 100 / total
                    if (percent != lastReported) {
                        lastReported = percent
                        onProgress(written.toFloat() / total.toFloat())
                    }
                }
            }
            onProgress(1f)
        }
    }
}