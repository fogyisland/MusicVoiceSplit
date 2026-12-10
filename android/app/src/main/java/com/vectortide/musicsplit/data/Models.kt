package com.vectortide.musicsplit.data

/**
 * 与分离服务的 REST 接口对应的数据模型。
 */
data class JobDto(
    val jobId: String,
    val sourceName: String,
    val status: String,
    val progress: Float,
    val stage: String,
    val message: String,
    val stemMode: String,
    val outputFormat: String,
    val device: String,
    val model: String,
    val durationSec: Double,
    val sampleRate: Int,
    val channels: Int,
    val elapsedSec: Double,
    val createdAt: Double,
    val outputs: List<OutputFileDto>,
) {
    val isFinished: Boolean get() = status == "done" || status == "failed" || status == "canceled"
    val isRunning: Boolean get() = status == "queued" || status == "running"
}

data class OutputFileDto(
    val stem: String,
    val label: String,
    val fileName: String,
    val sizeBytes: Long,
    val durationSec: Double,
    val format: String,
)

data class EngineInfo(
    val running: Boolean,
    val ready: Boolean,
    val device: String,
    val model: String,
    val sampleRate: Int,
    val torch: String,
    val cuda: Boolean,
    val fatal: String,
)

data class LimitsInfo(
    val maxUploadMb: Int,
    val formats: List<String>,
    val stemModes: List<String>,
)

data class HealthInfo(
    val service: String,
    val version: String,
    val status: String,
    val engine: EngineInfo,
    val limits: LimitsInfo,
)

/** UI 层使用的音轨模型。 */
data class Stem(
    val jobId: String,
    val stem: String,
    val label: String,
    val format: String,
    val sizeBytes: Long,
    val durationSec: Double,
) {
    val badge: String
        get() = when (stem) {
            "vocals" -> "VOX"
            "no_vocals" -> "伴"
            "drums" -> "鼓"
            "bass" -> "贝"
            "other" -> "他"
            "guitar" -> "吉"
            "piano" -> "钢"
            else -> "音"
        }

    val isAccompaniment: Boolean get() = stem == "no_vocals"
}