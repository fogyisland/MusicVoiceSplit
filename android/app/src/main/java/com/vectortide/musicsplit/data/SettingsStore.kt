package com.vectortide.musicsplit.data

import android.content.Context
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.floatPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map

private val Context.settingsStore by preferencesDataStore(name = "musicsplit_settings")

/** 本地偏好：服务地址、上次的分离选项。 */
class SettingsStore(private val context: Context) {

    companion object {
        private val KEY_SERVER_URL = stringPreferencesKey("server_url")
        private val KEY_AUTH_TOKEN = stringPreferencesKey("auth_token")
        private val KEY_STEM_MODE = stringPreferencesKey("stem_mode")
        private val KEY_FORMAT = stringPreferencesKey("output_format")
        private val KEY_AUTO_CONNECT = booleanPreferencesKey("auto_connect")
        private val KEY_VOLUME = floatPreferencesKey("volume")
        private val KEY_LAST_JOB_ID = stringPreferencesKey("last_job_id")
    }

    data class Snapshot(
        val serverUrl: String,
        val authToken: String = "",
        val stemMode: String,
        val outputFormat: String,
        val autoConnect: Boolean,
        val volume: Float,
        val lastJobId: String = "",
    )

    private val defaultServerUrl = ""

    suspend fun load(): Snapshot {
        val prefs = context.settingsStore.data.first()
        return Snapshot(
            serverUrl = prefs[KEY_SERVER_URL] ?: defaultServerUrl,
            authToken = prefs[KEY_AUTH_TOKEN] ?: "",
            stemMode = prefs[KEY_STEM_MODE] ?: "vocals",
            outputFormat = prefs[KEY_FORMAT] ?: "wav",
            autoConnect = prefs[KEY_AUTO_CONNECT] ?: true,
            volume = prefs[KEY_VOLUME] ?: 0.9f,
            lastJobId = prefs[KEY_LAST_JOB_ID] ?: "",
        )
    }

    suspend fun saveServerUrl(url: String) {
        context.settingsStore.edit { prefs -> prefs[KEY_SERVER_URL] = url }
    }

    suspend fun saveAuthToken(token: String) {
        context.settingsStore.edit { prefs -> prefs[KEY_AUTH_TOKEN] = token.trim() }
    }

    suspend fun saveStemMode(mode: String) {
        context.settingsStore.edit { prefs -> prefs[KEY_STEM_MODE] = mode }
    }

    suspend fun saveOutputFormat(format: String) {
        context.settingsStore.edit { prefs -> prefs[KEY_FORMAT] = format }
    }

    suspend fun saveAutoConnect(enabled: Boolean) {
        context.settingsStore.edit { prefs -> prefs[KEY_AUTO_CONNECT] = enabled }
    }

    suspend fun saveVolume(value: Float) {
        context.settingsStore.edit { prefs -> prefs[KEY_VOLUME] = value.coerceIn(0f, 1f) }
    }

    suspend fun saveLastJobId(jobId: String) {
        context.settingsStore.edit { prefs -> prefs[KEY_LAST_JOB_ID] = jobId }
    }

    suspend fun lastJobId(): String {
        return context.settingsStore.data.first()[KEY_LAST_JOB_ID] ?: ""
    }

    suspend fun clearLastJobId() {
        context.settingsStore.edit { prefs -> prefs.remove(KEY_LAST_JOB_ID) }
    }

    suspend fun observeServerUrl() = context.settingsStore.data.map { it[KEY_SERVER_URL] ?: "" }

    suspend fun clear() {
        context.settingsStore.edit { it.clear() }
    }
}