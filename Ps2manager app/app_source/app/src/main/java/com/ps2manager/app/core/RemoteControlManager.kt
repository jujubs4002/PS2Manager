package com.ps2manager.app.core

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.util.Base64
import com.ps2manager.app.CrashPromptActivity
import com.ps2manager.app.ui.CriticalErrorReportModal
import com.ps2manager.app.ui.NormalErrorModal
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.io.File
import java.io.FileOutputStream
import java.io.InputStreamReader
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean
import java.util.zip.ZipInputStream
import kotlin.math.max

data class RemoteBlockState(
    val id: Int,
    val message: String,
    val updatedAt: String
)

data class RemotePatchMeta(
    val id: Int,
    val patchVersion: Int,
    val filename: String,
    val size: Long,
    val sha256: String,
    val chunks: Int,
    val chunkBase: String,
    val directUrl: String,
    val notes: String,
    val createdAt: String
)

data class EffectiveRemoteState(
    val notice: RemoteNotice?,
    val block: RemoteBlockState?,
    val patch: RemotePatchMeta?,
    val disabledTabs: Set<String>
)

data class MyFeedbackItem(
    val id: String,
    val message: String,
    val dateStr: String,
    val ts: Long,
    val reply: String,
    val replyDate: String,
    val replyTs: Long
)

data class PatchStatusSummary(
    val current: Int,
    val downloaded: List<Int>,
    val lastDownloaded: Int,
    val pending: Int,
    val pendingId: Int,
    val pendingMeta: RemotePatchMeta?,
    val pendingApkFile: File?
)

object RemoteControlManager {
    private val mainHandler = Handler(Looper.getMainLooper())
    private val started = AtomicBoolean(false)
    private val patchDownloadActive = AtomicBoolean(false)
    @Volatile
    private var stopFlag = false
    @Volatile
    private var activeConn: HttpURLConnection? = null
    private var rootObj: JSONObject = JSONObject()
    private var lastSig: String? = null
    @Volatile
    var latestState: EffectiveRemoteState? = null
        private set
    private var stateListener: ((EffectiveRemoteState) -> Unit)? = null
    private val lock = Any()
    // Session-only declined patch IDs (intentionally NOT persisted so prompt returns next app open)
    private val sessionDeclinedPatchIds = mutableSetOf<Int>()
    @Volatile
    private var latestPendingPatchMeta: RemotePatchMeta? = null

    fun markPatchDeclinedForSession(patchId: Int) {
        synchronized(lock) {
            sessionDeclinedPatchIds.add(patchId)
            emitIfChangedLocked()
        }
    }

    fun clearDeclinedForSession(patchId: Int) {
        synchronized(lock) {
            sessionDeclinedPatchIds.remove(patchId)
        }
    }

    fun isPatchDeclinedForSession(patchId: Int): Boolean {
        synchronized(lock) {
            return sessionDeclinedPatchIds.contains(patchId)
        }
    }

    fun confirmBuiltinPatchLevelOnBoot() {
        try {
            val vk = versionToFbKey(APP_VERSION)
            val builtin = APP_BUILTIN_PATCH_LEVEL
            if (builtin <= 0) return
            val pendApkPv = Cfg.getInt("pending_apk_patch_version", 0)
            val pendApkId = Cfg.getInt("pending_apk_patch_id", 0)
            val curInstalled = getInstalledPatchVersion()

            if (builtin > curInstalled || (pendApkPv in 1..builtin)) {
                val finalPv = max(curInstalled, builtin)
                val rawMap = Cfg.getString("installed_patch_versions_json", "{}").ifBlank { "{}" }
                val mapObj = try { JSONObject(rawMap) } catch (_: Exception) { JSONObject() }
                mapObj.put(vk, finalPv)
                Cfg.data["installed_patch_versions_json"] = mapObj.toString()
                Cfg.data["installed_patch_version"] = finalPv

                addDownloadedPatchVersionLocked(vk, finalPv)
                if (pendApkId > 0 && pendApkPv <= builtin) {
                    val cur = appliedPatchIds().toMutableList()
                    if (!cur.contains(pendApkId)) cur.add(pendApkId)
                    Cfg.data["applied_patch_ids"] = cur.takeLast(80).toMutableList()
                    Cfg.data["last_patch_id"] = pendApkId
                }
                if (pendApkPv <= builtin) {
                    Cfg.data["pending_apk_patch_version"] = 0
                    Cfg.data["pending_apk_patch_id"] = 0
                    val oldApkPath = Cfg.getString("pending_apk_path", "")
                    if (oldApkPath.isNotEmpty()) {
                        try { File(oldApkPath).delete() } catch (_: Exception) {}
                    }
                    Cfg.data["pending_apk_path"] = ""
                }
                Cfg.data["boot_patch_checked_version"] = APP_VERSION
                Cfg.data["boot_patch_verified_clean"] = true

                val liveDir = File(DataManager.appDataDir, "live_patch").apply { mkdirs() }
                val marker = JSONObject().apply {
                    put("app_version", APP_VERSION)
                    put("app_version_key", vk)
                    put("patch_version", finalPv)
                    put("patch_id", Cfg.getInt("last_patch_id", 0))
                }
                File(liveDir, ".patch_version").writeText(marker.toString(2), Charsets.UTF_8)
                Cfg.save()
            }
        } catch (_: Exception) {
        }
    }

    private fun addDownloadedPatchVersionLocked(vk: String, pv: Int) {
        if (pv <= 0) return
        try {
            val raw = Cfg.getString("downloaded_patch_versions_json", "{}").ifBlank { "{}" }
            val obj = try { JSONObject(raw) } catch (_: Exception) { JSONObject() }
            val arr = obj.optJSONArray(vk) ?: JSONArray()
            val set = sortedSetOf<Int>()
            for (i in 0 until arr.length()) {
                val v = arr.optInt(i, 0)
                if (v > 0) set.add(v)
            }
            set.add(pv)
            val outArr = JSONArray()
            for (v in set) outArr.put(v)
            obj.put(vk, outArr)
            Cfg.data["downloaded_patch_versions_json"] = obj.toString()
            Cfg.data["last_downloaded_patch_version"] = max(Cfg.getInt("last_downloaded_patch_version", 0), pv)
        } catch (_: Exception) {
        }
    }

    fun getDownloadedPatchVersions(): List<Int> {
        val set = sortedSetOf<Int>()
        try {
            val raw = Cfg.getString("downloaded_patch_versions_json", "{}").ifBlank { "{}" }
            val obj = JSONObject(raw)
            for (vk in candidateVersionKeys()) {
                val arr = obj.optJSONArray(vk) ?: continue
                for (i in 0 until arr.length()) {
                    val v = arr.optInt(i, 0)
                    if (v > 0) set.add(v)
                }
            }
        } catch (_: Exception) {}
        val cur = getInstalledPatchVersion()
        if (cur > 0) set.add(cur)
        val lastDl = Cfg.getInt("last_downloaded_patch_version", 0)
        if (lastDl > 0) set.add(lastDl)
        return set.toList()
    }

    fun getReadyDownloadedApkForPatch(patchVersion: Int = 0): File? {
        val p = Cfg.getString("pending_apk_path", "").trim()
        val pv = Cfg.getInt("pending_apk_patch_version", 0)
        if (p.isEmpty() || pv <= 0) return null
        if (patchVersion > 0 && pv < patchVersion) return null
        val f = File(p)
        return if (f.isFile && f.length() > 100_000L) f else null
    }

    private fun updatePendingPatchTracker(pendingMeta: RemotePatchMeta?, notifyTelemetry: Boolean) {
        val newPv = pendingMeta?.patchVersion ?: 0
        val newPid = pendingMeta?.id ?: 0
        var changed = false
        synchronized(lock) {
            latestPendingPatchMeta = pendingMeta
            val prevPv = Cfg.getInt("last_pending_patch_version", 0)
            val prevPid = Cfg.getInt("last_pending_patch_id", 0)
            if (prevPv != newPv || prevPid != newPid) {
                Cfg.data["last_pending_patch_version"] = newPv
                Cfg.data["last_pending_patch_id"] = newPid
                Cfg.save()
                changed = true
            }
        }
        if (changed && notifyTelemetry) {
            TelemetryManager.triggerPatchSync()
        }
    }

    fun getPatchStatusSummary(): PatchStatusSummary {
        val cur = getInstalledPatchVersion()
        val dl = getDownloadedPatchVersions()
        val lastDl = dl.maxOrNull() ?: Cfg.getInt("last_downloaded_patch_version", 0)
        var pm = latestPendingPatchMeta
        if (pm != null && isPatchAlreadyInstalled(pm)) pm = null
        var pendPv = pm?.patchVersion ?: Cfg.getInt("last_pending_patch_version", 0)
        var pendId = pm?.id ?: Cfg.getInt("last_pending_patch_id", 0)
        val pendApkPv = Cfg.getInt("pending_apk_patch_version", 0)
        if (pendApkPv > cur && pendApkPv > pendPv) {
            pendPv = pendApkPv
            pendId = Cfg.getInt("pending_apk_patch_id", pendId)
        }
        if (pendPv > 0 && cur >= pendPv) {
            pendPv = 0
            pendId = 0
            pm = null
        }
        val apkF = if (pendPv > 0) getReadyDownloadedApkForPatch(pendPv) else null
        return PatchStatusSummary(
            current = cur,
            downloaded = dl,
            lastDownloaded = lastDl,
            pending = pendPv,
            pendingId = pendId,
            pendingMeta = pm,
            pendingApkFile = apkF
        )
    }

    fun needsStartupAutoPatch(): Boolean {
        val checked = normalizeVersion(Cfg.getString("boot_patch_checked_version", ""))
        val cur = normalizeVersion(APP_VERSION)
        if (checked != cur) return true
        if (!Cfg.getBoolean("setup_done", false) && !Cfg.getBoolean("boot_patch_verified_clean", false)) return true
        return false
    }

    private fun selectNewestPatch(candidates: List<RemotePatchMeta?>): RemotePatchMeta? {
        return candidates
            .filterNotNull()
            .filter { it.id > 0 }
            .maxWithOrNull(compareBy<RemotePatchMeta> { it.patchVersion }.thenBy { it.id })
    }

    fun fetchLatestPatchForVersionSync(timeoutMs: Int = 6000): Pair<Boolean, RemotePatchMeta?> {
        return Pair(false, null)
    }

    fun normalizeVersion(v: String): String =
        v.trim().lowercase(Locale.ROOT).trimStart('v')

    fun versionToFbKey(v: String): String {
        val n = normalizeVersion(v)
        if (n.isEmpty()) return ""
        return n.replace(Regex("[^a-z0-9_-]"), "_")
    }

    private fun candidateVersionKeys(): List<String> {
        val full = versionToFbKey(APP_VERSION) // e.g. "0_2_beta"
        val baseNum = Regex("^\\d+(?:\\.\\d+)*").find(normalizeVersion(APP_VERSION))?.value?.let { versionToFbKey(it) } ?: ""
        return listOf(full, baseNum).filter { it.isNotEmpty() }.distinct()
    }

    fun start(onStateChange: (EffectiveRemoteState) -> Unit) {
        synchronized(lock) {
            stateListener = onStateChange
            latestState?.let { st -> mainHandler.post { onStateChange(st) } }
        }
        if (started.compareAndSet(false, true)) {
            stopFlag = false
            Thread({ sseLoop() }, "PS2Manager-OfflineRemote").apply {
                isDaemon = true
                start()
            }
        }
    }

    fun stop() {
        stopFlag = true
        started.set(false)
        val conn = activeConn
        activeConn = null
        if (conn != null) {
            Thread({
                try { conn.disconnect() } catch (_: Exception) {}
            }, "PS2Manager-SSEStop").apply {
                isDaemon = true
                start()
            }
        }
    }

    private fun sseLoop() {
        // Remote database sync is disabled in the open-source build.
    }

    private fun handleSseEvent(eventName: String, dataStr: String) {
        val ev = eventName.lowercase(Locale.ROOT)
        if (ev == "keep-alive" || ev == "auth_revoked") return
        if (ev == "cancel") throw RuntimeException("SSE cancelled")
        if (ev != "put" && ev != "patch") return
        try {
            val payload = JSONObject(dataStr)
            val path = payload.optString("path", "/")
            val data = if (payload.isNull("data")) null else payload.opt("data")
            synchronized(lock) {
                rootObj = if (ev == "put") {
                    applySsePut(rootObj, path, data)
                } else {
                    applySsePatch(rootObj, path, data)
                }
                emitIfChangedLocked()
            }
        } catch (_: Exception) {
        }
    }

    private fun applySsePut(root: JSONObject, path: String, data: Any?): JSONObject {
        val parts = path.split('/').filter { it.isNotEmpty() }
        if (parts.isEmpty()) {
            return (data as? JSONObject) ?: JSONObject()
        }
        var cur = root
        for (i in 0 until parts.size - 1) {
            val seg = parts[i]
            var nxt = cur.optJSONObject(seg)
            if (nxt == null) {
                nxt = JSONObject()
                cur.put(seg, nxt)
            }
            cur = nxt
        }
        val leaf = parts.last()
        if (data == null || data === JSONObject.NULL) {
            cur.remove(leaf)
        } else {
            cur.put(leaf, data)
        }
        return root
    }

    private fun applySsePatch(root: JSONObject, path: String, data: Any?): JSONObject {
        val mapObj = data as? JSONObject ?: return root
        val parts = path.split('/').filter { it.isNotEmpty() }
        var cur = root
        for (seg in parts) {
            var nxt = cur.optJSONObject(seg)
            if (nxt == null) {
                nxt = JSONObject()
                cur.put(seg, nxt)
            }
            cur = nxt
        }
        val keys = mapObj.keys()
        while (keys.hasNext()) {
            val k = keys.next()
            if (mapObj.isNull(k)) {
                cur.remove(k)
            } else {
                cur.put(k, mapObj.get(k))
            }
        }
        return root
    }

    private fun noticeMatchesMobile(obj: JSONObject?): Boolean {
        if (obj == null) return false
        val plat = obj.optString("p", obj.optString("platform", "")).trim().lowercase(Locale.ROOT)
        return plat.isEmpty() || plat in listOf("all", "both", "mobile", "android")
    }

    private fun extractValidNotice(obj: JSONObject?): RemoteNotice? {
        if (obj == null) return null
        if (!noticeMatchesMobile(obj)) return null
        val nid = obj.optInt("id", 0)
        if (nid <= 0) return null
        val kind = obj.optString("k", "").trim().lowercase(Locale.ROOT)
        if (kind !in listOf("new", "update", "warn", "warnuu")) return null
        if (kind == "update") {
            val ver = obj.optString("v", "").trim().take(40)
            if (ver.isEmpty() || normalizeVersion(ver) == normalizeVersion(APP_VERSION)) return null
            return RemoteNotice(id = nid, k = "update", m = "", v = ver)
        }
        val msg = obj.optString("m", "").trim().take(1200)
        if (msg.isEmpty()) return null
        return RemoteNotice(id = nid, k = kind, m = msg, v = "")
    }

    private fun extractActiveBlock(obj: JSONObject?): RemoteBlockState? {
        if (obj == null || !obj.optBoolean("active", false)) return null
        val msg = obj.optString("message", "").trim().ifEmpty { t("blk_default_msg") }
        return RemoteBlockState(
            id = obj.optInt("id", 0),
            message = msg,
            updatedAt = obj.optString("updated_at", "")
        )
    }

    private fun extractValidPatch(obj: JSONObject?): RemotePatchMeta? {
        if (obj == null) return null
        val plat = obj.optString("p", obj.optString("platform", "")).trim().lowercase(Locale.ROOT)
        if (plat.isNotEmpty() && plat !in listOf("all", "both", "universal", "mobile", "android")) return null
        val pid = obj.optInt("id", 0)
        if (pid <= 0) return null
        val chunks = obj.optInt("chunks", 0)
        val chunkBase = obj.optString("chunk_base", "").trim().trim('/')
        val directUrl = obj.optString("url", "").trim()
        if (!((chunks > 0 && chunkBase.isNotEmpty()) || directUrl.isNotEmpty())) return null
        return RemotePatchMeta(
            id = pid,
            patchVersion = obj.optInt("patch_version", 0).coerceAtLeast(0),
            filename = obj.optString("filename", "patch_$pid.zip").ifBlank { "patch_$pid.zip" },
            size = obj.optLong("size", 0L),
            sha256 = obj.optString("sha256", "").trim().lowercase(Locale.ROOT),
            chunks = chunks,
            chunkBase = chunkBase,
            directUrl = directUrl,
            notes = obj.optString("notes", "").trim(),
            createdAt = obj.optString("created_at", "").trim()
        )
    }

    private fun readLocalPatchMarkerVersion(): Int {
        var best = APP_BUILTIN_PATCH_LEVEL
        val liveDir = File(DataManager.appDataDir, "live_patch")
        val candKeys = candidateVersionKeys()
        // Only trust .patch_version (written strictly when actually applied/booted, NOT raw patch_manifest.json!)
        val f = File(liveDir, ".patch_version")
        if (f.exists()) {
            try {
                val obj = JSONObject(f.readText(Charsets.UTF_8))
                val pv = obj.optInt("patch_version", 0)
                val mkVer = obj.optString("app_version_key", "").ifBlank {
                    val mt = obj.optString("mobile_target", "")
                    if (mt.isNotBlank()) versionToFbKey(mt) else ""
                }
                if (pv > 0 && (mkVer.isEmpty() || mkVer in candKeys)) {
                    best = max(best, pv)
                }
            } catch (_: Exception) {
            }
        }
        return best
    }

    fun getInstalledPatchVersion(): Int {
        var best = 0
        try {
            val raw = Cfg.getString("installed_patch_versions_json", "{}")
            val obj = JSONObject(raw.ifBlank { "{}" })
            for (vk in candidateVersionKeys()) {
                best = max(best, obj.optInt(vk, 0))
            }
        } catch (_: Exception) {
        }
        best = max(best, readLocalPatchMarkerVersion())
        return best
    }

    fun isPatchAlreadyInstalled(meta: RemotePatchMeta): Boolean {
        if (meta.patchVersion > 0) {
            if (getInstalledPatchVersion() >= meta.patchVersion) return true
        }
        return appliedPatchIds().contains(meta.id)
    }

    @Suppress("UNCHECKED_CAST")
    private fun appliedPatchIds(): Set<Int> {
        val raw = (Cfg.data["applied_patch_ids"] as? List<*>) ?: emptyList<Any>()
        return raw.mapNotNull {
            when (it) {
                is Number -> it.toInt()
                is String -> it.toIntOrNull()
                else -> null
            }
        }.toSet()
    }

    private fun computeEffectiveState(root: JSONObject): EffectiveRemoteState {
        val ctrl = root.optJSONObject("_ctrl")
        val gCtrl = ctrl?.optJSONObject("global")
        val scopedAll = ctrl?.optJSONObject("scoped")
        val candKeys = candidateVersionKeys()
        val scopedMatches = mutableListOf<JSONObject>()
        if (scopedAll != null) {
            for (vk in candKeys) {
                val found = scopedAll.optJSONObject(vk)
                if (found != null) {
                    scopedMatches.add(found)
                }
            }
        }
        val sCtrl: JSONObject? = scopedMatches.firstOrNull()
        val uBlocks = ctrl?.optJSONObject("user_blocks")
        val installId = Cfg.getString("telemetry_install_id", "")

        // 1. Notice (mobile-specific scoped > scoped > mobile-specific global > root global)
        val effNotice = extractValidNotice(sCtrl?.optJSONObject("news_mobile"))
            ?: extractValidNotice(sCtrl?.optJSONObject("news"))
            ?: extractValidNotice(gCtrl?.optJSONObject("news_mobile"))
            ?: extractValidNotice(root)

        // 2. Block (user-specific > version-scoped > global)
        val effBlock = extractActiveBlock(if (installId.isNotEmpty()) uBlocks?.optJSONObject(installId) else null)
            ?: extractActiveBlock(sCtrl?.optJSONObject("block"))
            ?: extractActiveBlock(gCtrl?.optJSONObject("block"))

        // 3. Patch — ALWAYS pick strictly the SINGLE newest patch (highest patchVersion, then id).
        // Never downloads older patches when a newer patch exists or is already installed!
        val patchCandidates = mutableListOf<RemotePatchMeta?>()
        for (sc in scopedMatches) {
            patchCandidates.add(extractValidPatch(sc.optJSONObject("patch")))
        }
        patchCandidates.add(extractValidPatch(gCtrl?.optJSONObject("patch")))
        val rawPatch = selectNewestPatch(patchCandidates)
        val uninstalledPatch = if (rawPatch != null && !isPatchAlreadyInstalled(rawPatch)) rawPatch else null
        updatePendingPatchTracker(uninstalledPatch, notifyTelemetry = true)
        val effPatch = if (
            uninstalledPatch != null
            && !sessionDeclinedPatchIds.contains(uninstalledPatch.id)
        ) uninstalledPatch else null

        // 4. Tab Maintenance (default all enabled; global false disables, scoped overrides)
        val disabled = mutableSetOf<String>()
        gCtrl?.optJSONObject("tabs")?.let { gt ->
            val it = gt.keys()
            while (it.hasNext()) {
                val tk = it.next()
                if (!gt.optBoolean(tk, true)) disabled.add(tk)
            }
        }
        sCtrl?.optJSONObject("tabs")?.let { st ->
            val it = st.keys()
            while (it.hasNext()) {
                val tk = it.next()
                if (!st.optBoolean(tk, true)) disabled.add(tk) else disabled.remove(tk)
            }
        }

        return EffectiveRemoteState(
            notice = effNotice,
            block = effBlock,
            patch = effPatch,
            disabledTabs = disabled
        )
    }

    private fun emitIfChangedLocked() {
        val st = computeEffectiveState(rootObj)
        val sig = "${st.notice}|${st.block}|${st.patch}|${st.disabledTabs.sorted()}"
        if (sig == lastSig) return
        lastSig = sig
        latestState = st
        val cb = stateListener
        if (cb != null) {
            mainHandler.post { cb(st) }
        }
    }

    private fun recordPatchDownloaded(meta: RemotePatchMeta, manifestPv: Int = 0) {
        val vk = versionToFbKey(APP_VERSION)
        val effPv = max(meta.patchVersion, manifestPv)
        synchronized(lock) {
            if (effPv > 0) addDownloadedPatchVersionLocked(vk, effPv)
            try {
                val rawHist = Cfg.getString("patch_download_history_json", "[]").ifBlank { "[]" }
                val arr = try { JSONArray(rawHist) } catch (_: Exception) { JSONArray() }
                val out = JSONArray()
                out.put(JSONObject().apply {
                    put("patch_id", meta.id)
                    put("patch_version", effPv)
                    put("filename", meta.filename)
                    put("app_version", APP_VERSION)
                    put("downloaded_at", SimpleDateFormat("dd/MM/yyyy HH:mm:ss", Locale.US).format(Date()))
                    put("applied", false)
                })
                for (i in 0 until minOf(arr.length(), 24)) {
                    out.put(arr.get(i))
                }
                Cfg.data["patch_download_history_json"] = out.toString()
            } catch (_: Exception) {}
            Cfg.save()
        }
        TelemetryManager.triggerPatchSync()
    }

    @Suppress("UNCHECKED_CAST")
    private fun recordPatchApplied(patchId: Int, patchVersion: Int = 0) {
        val vk = versionToFbKey(APP_VERSION)
        var manifestPv = 0
        try {
            val mf = File(File(DataManager.appDataDir, "live_patch"), "patch_manifest.json")
            if (mf.exists()) {
                manifestPv = JSONObject(mf.readText(Charsets.UTF_8)).optInt("patch_version", 0)
            }
        } catch (_: Exception) {
        }
        val effPv = max(patchVersion, manifestPv)

        val cur = appliedPatchIds().toMutableList()
        if (!cur.contains(patchId)) cur.add(patchId)
        Cfg.data["applied_patch_ids"] = cur.takeLast(80).toMutableList()
        Cfg.data["last_patch_id"] = patchId
        Cfg.data["boot_patch_checked_version"] = APP_VERSION
        Cfg.data["boot_patch_verified_clean"] = true
        Cfg.data["pending_apk_patch_version"] = 0
        Cfg.data["pending_apk_patch_id"] = 0
        Cfg.data["pending_apk_path"] = ""

        if (effPv > 0) {
            try {
                val rawMap = Cfg.getString("installed_patch_versions_json", "{}").ifBlank { "{}" }
                val mapObj = JSONObject(rawMap)
                val finalPv = max(mapObj.optInt(vk, 0), effPv)
                mapObj.put(vk, finalPv)
                Cfg.data["installed_patch_versions_json"] = mapObj.toString()
                Cfg.data["installed_patch_version"] = finalPv
                addDownloadedPatchVersionLocked(vk, effPv)

                val liveDir = File(DataManager.appDataDir, "live_patch").apply { mkdirs() }
                val marker = JSONObject().apply {
                    put("app_version", APP_VERSION)
                    put("app_version_key", vk)
                    put("patch_version", finalPv)
                    put("patch_id", patchId)
                }
                File(liveDir, ".patch_version").writeText(marker.toString(2), Charsets.UTF_8)
            } catch (_: Exception) {
            }
        }
        updatePendingPatchTracker(null, notifyTelemetry = false)
        Cfg.save()
        TelemetryManager.triggerPatchSync()
    }

    private fun readUrlTextWithRetry(urlStr: String, timeoutMs: Int = 25000, attempts: Int = 3): String {
        var lastEx: Exception? = null
        for (attempt in 0 until attempts.coerceAtLeast(1)) {
            var conn: HttpURLConnection? = null
            try {
                conn = (URL(urlStr).openConnection() as HttpURLConnection).apply {
                    connectTimeout = timeoutMs
                    readTimeout = timeoutMs
                    useCaches = false
                    setRequestProperty("User-Agent", "PS2Manager/$APP_VERSION")
                    setRequestProperty("Cache-Control", "no-cache")
                }
                val code = conn.responseCode
                if (code !in 200..299) {
                    throw RuntimeException("HTTP $code")
                }
                return conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }.trim()
            } catch (ex: Exception) {
                lastEx = ex
                if (attempt + 1 < attempts) {
                    try { Thread.sleep(750L * (attempt + 1)) } catch (_: Exception) {}
                }
            } finally {
                try { conn?.disconnect() } catch (_: Exception) {}
            }
        }
        throw RuntimeException("Falha na conexão ao baixar patch (${lastEx?.message ?: "rede"})")
    }

    fun downloadAndApplyPatch(
        meta: RemotePatchMeta,
        onProg: (Float) -> Unit,
        onStatus: (String) -> Unit,
        onDone: (File?) -> Unit,
        onErr: (String) -> Unit
    ) {
        onErr("Remote database is disabled in this open-source build.")
    }

    fun loadLocalFeedbacks(): List<MyFeedbackItem> {
        val out = mutableListOf<MyFeedbackItem>()
        try {
            val raw = Cfg.getString("my_feedbacks_json", "[]").ifBlank { "[]" }
            val arr = JSONArray(raw)
            for (i in 0 until arr.length()) {
                val o = arr.optJSONObject(i) ?: continue
                val id = o.optString("id", "").trim()
                val msg = o.optString("message", "").trim()
                if (id.isEmpty() || msg.isEmpty()) continue
                out.add(
                    MyFeedbackItem(
                        id = id,
                        message = msg,
                        dateStr = o.optString("date_str", ""),
                        ts = o.optLong("ts", 0L),
                        reply = o.optString("reply", "").trim(),
                        replyDate = o.optString("reply_date", "").trim(),
                        replyTs = o.optLong("reply_ts", 0L)
                    )
                )
            }
        } catch (_: Exception) {}
        return out.sortedByDescending { it.ts }
    }

    private fun saveLocalFeedbacks(items: List<MyFeedbackItem>) {
        try {
            val arr = JSONArray()
            for (it in items.sortedByDescending { it.ts }.take(100)) {
                arr.put(JSONObject().apply {
                    put("id", it.id)
                    put("message", it.message)
                    put("date_str", it.dateStr)
                    put("ts", it.ts)
                    put("reply", it.reply)
                    put("reply_date", it.replyDate)
                    put("reply_ts", it.replyTs)
                })
            }
            Cfg.data["my_feedbacks_json"] = arr.toString()
            Cfg.save()
        } catch (_: Exception) {}
    }

    fun sendFeedbackAsync(message: String, cbDone: (Boolean, String) -> Unit) {
        cbDone(false, "Remote database is disabled in this open-source build.")
    }

    fun fetchMyFeedbacksAsync(cbDone: (List<MyFeedbackItem>, Boolean) -> Unit) {
        cbDone(loadLocalFeedbacks(), false)
    }

    fun sendCrashReportSync(
        source: String,
        summary: String,
        fullLog: String,
        errorType: String = "critical_function",
        activeTab: String = "",
        timeoutMs: Int = 10000
    ): Pair<Boolean, String> {
        return Pair(false, "Remote database is disabled in this open-source build.")
    }

    fun sendCrashReportAsync(
        source: String,
        summary: String,
        fullLog: String,
        errorType: String = "critical_function",
        activeTab: String = "",
        cbDone: ((Boolean, String) -> Unit)? = null
    ) {
        Thread({
            val (ok, err) = sendCrashReportSync(source, summary, fullLog, errorType, activeTab)
            cbDone?.invoke(ok, err)
        }, "PS2Manager-CrashUpload").start()
    }
}

object CrashReporter {
    private val mainHandler = Handler(Looper.getMainLooper())
    private val handlerInstalled = AtomicBoolean(false)
    @Volatile
    private var modalOpen = false
    private var lastSig = ""
    private var lastSigTs = 0L

    private fun pendingFile(context: Context): File =
        File(File(context.filesDir, "PS2Manager").apply { mkdirs() }, "pending_crash_report.json")

    fun installGlobalHandler(context: Context) {
        if (!handlerInstalled.compareAndSet(false, true)) return
        val appCtx = context.applicationContext
        val prev = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { thread, throwable ->
            try {
                val source = "Crash Fatal (${thread.name})"
                val summary = "${throwable.javaClass.simpleName}: ${throwable.message ?: "Exceção não tratada"}"
                val fullLog = SysLogger.buildCriticalReportLog(source, summary, throwable)
                val obj = JSONObject().apply {
                    put("source", source)
                    put("summary", summary)
                    put("full_log", fullLog)
                    put("error_type", "app_crash")
                    put("active_tab", SysLogger.activeTab)
                    put("install_id", Cfg.getString("telemetry_install_id", "mob_unknown"))
                    put("user_number", Cfg.getInt("telemetry_user_num", 0))
                }
                pendingFile(appCtx).writeText(obj.toString(), Charsets.UTF_8)

                val intent = Intent(appCtx, CrashPromptActivity::class.java).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)
                    putExtra("pending_file", pendingFile(appCtx).absolutePath)
                }
                appCtx.startActivity(intent)
                Thread.sleep(350L)
            } catch (_: Exception) {
            }
            try {
                prev?.uncaughtException(thread, throwable)
            } catch (_: Exception) {
            }
            android.os.Process.killProcess(android.os.Process.myPid())
            kotlin.system.exitProcess(10)
        }
    }

    fun checkPendingCrashOnStartup(activity: Activity) {
        val f = pendingFile(activity)
        if (!f.exists()) return
        try {
            val obj = JSONObject(f.readText(Charsets.UTF_8))
            f.delete()
            val source = obj.optString("source", "Crash Anterior")
            val summary = obj.optString("summary", "O aplicativo fechou inesperadamente")
            val fullLog = obj.optString("full_log", "")
            if (fullLog.isNotBlank()) {
                showModal(activity, source, summary, fullLog, isFatal = true)
            }
        } catch (_: Exception) {
            try { f.delete() } catch (_: Exception) {}
        }
    }

    fun showNormalOperationalError(context: Context, source: String, errorText: String) {
        val msg = errorText.trim().ifEmpty { "Operação não pôde ser concluída." }
        SysLogger.log("[$source] $msg", "WARN", "OP_ERR")
        val act = context as? Activity ?: return
        mainHandler.post {
            if (act.isFinishing || act.isDestroyed) return@post
            SoundFx.playWarning()
            NormalErrorModal.show(act, source, msg)
        }
    }

    fun handleOperationError(
        context: Context,
        source: String,
        errorText: String,
        throwable: Throwable? = null
    ) {
        val summary = errorText.ifBlank { throwable?.message ?: "Erro operacional" }
        if (isNormalOperationalError(summary, throwable, source)) {
            showNormalOperationalError(context, source, summary)
            return
        }
        reportCriticalFunctionError(context, source, summary, throwable, forceCritical = true)
    }

    fun reportCriticalFunctionError(
        context: Context,
        source: String,
        errorText: String,
        throwable: Throwable? = null,
        forceCritical: Boolean = false
    ) {
        val summary = errorText.ifBlank { throwable?.message ?: "Erro crítico na função" }
        if (!forceCritical && isNormalOperationalError(summary, throwable, source)) {
            showNormalOperationalError(context, source, summary)
            return
        }
        val fullLog = SysLogger.buildCriticalReportLog(source, summary, throwable)
        val act = context as? Activity ?: return
        showModal(act, source, summary, fullLog, isFatal = false)
    }

    private fun showModal(
        activity: Activity,
        source: String,
        summary: String,
        fullLog: String,
        isFatal: Boolean
    ) {
        val now = System.currentTimeMillis()
        val sig = "$source:${summary.take(100)}"
        synchronized(this) {
            if (modalOpen) return
            if (!isFatal && sig == lastSig && (now - lastSigTs) < 4000L) return
            lastSig = sig
            lastSigTs = now
            modalOpen = true
        }
        mainHandler.post {
            if (activity.isFinishing || activity.isDestroyed) {
                modalOpen = false
                return@post
            }
            SoundFx.playError()
            CriticalErrorReportModal.show(
                context = activity,
                source = source,
                summary = summary,
                fullLog = fullLog,
                isFatal = isFatal
            ) {
                modalOpen = false
            }
        }
    }
}
