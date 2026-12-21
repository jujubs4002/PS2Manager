package com.ps2manager.app.workers

import android.content.Context
import android.hardware.usb.UsbConstants
import android.hardware.usb.UsbManager
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.os.StatFs
import android.os.storage.StorageManager
import android.provider.DocumentsContract
import com.ps2manager.app.core.GameAnalyzer
import com.ps2manager.app.core.StorageUriResolver
import com.ps2manager.app.core.TransferLockManager
import com.ps2manager.app.core.UserOperationalException
import com.ps2manager.app.core.formatSize
import com.ps2manager.app.core.t
import java.io.BufferedInputStream
import java.io.BufferedOutputStream
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.io.RandomAccessFile
import java.net.HttpURLConnection
import java.net.URL
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Locale
import java.util.zip.CRC32
import java.util.zip.ZipFile
import java.util.zip.ZipInputStream
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

fun throttleProgress(mainHandler: Handler, onProgress: (Float) -> Unit): (Float) -> Unit {
    var lastVal = -1f
    var lastTs = 0L
    return { v ->
        val clamped = v.coerceIn(0f, 1f)
        val now = System.currentTimeMillis()
        if (clamped >= 0.999f || clamped <= 0.001f || abs(clamped - lastVal) >= 0.01f || (now - lastTs) >= 55L) {
            lastVal = clamped
            lastTs = now
            mainHandler.post { onProgress(clamped) }
        }
    }
}

data class DriveInfo(
    val device: String,
    val mountpoint: String,
    val fstype: String,
    val total: Long,
    val used: Long,
    val free: Long,
    val totalStr: String,
    val usedStr: String,
    val freeStr: String,
    val percent: Float,
    val isRemovable: Boolean
)

data class OplStorageInspection(
    val folders: Map<String, Boolean>,
    val folderCounts: Map<String, Int>,
    val ulGamesCount: Int,
    val status: String
)

object DriveManager {
    val OPL_FOLDERS = listOf("DVD", "CD", "ART", "CFG", "VMC", "CHT", "APPS", "THM", "POPS")
    private var appContext: Context? = null
    private var lastCacheTs = 0L
    private var cachedAllDrives = emptyList<DriveInfo>()
    private val discoveredUsbUuids = mutableSetOf<String>()

    fun init(context: Context) {
        appContext = context.applicationContext
    }

    fun registerDiscoveredUsbUuid(uuid: String) {
        val clean = uuid.trim()
        if (clean.isNotEmpty() && !clean.equals("primary", true) && !clean.equals("home", true)) {
            discoveredUsbUuids.add(clean)
            lastCacheTs = 0L
        }
    }

    private data class MountEntry(
        val device: String,
        val mountpoint: String,
        val prettyFs: String,
        val isRemovableCandidate: Boolean
    )

    private fun parseSystemMounts(): List<MountEntry> {
        val entries = mutableListOf<MountEntry>()
        val mountFiles = listOf(File("/proc/self/mounts"), File("/proc/mounts"))
        val srcFile = mountFiles.firstOrNull { it.exists() && it.canRead() } ?: return entries
        try {
            srcFile.forEachLine { line ->
                val parts = line.split(" ")
                if (parts.size >= 3) {
                    val dev = parts[0].trim()
                    val mp = parts[1].replace("\\040", " ").trim()
                    val rawFs = parts[2].lowercase(Locale.US).trim()
                    val prettyFs = when {
                        rawFs.contains("exfat") || rawFs.contains("texfat") || rawFs.contains("sdfat") -> "exFAT"
                        rawFs.contains("vfat") || rawFs.contains("fat32") || rawFs.contains("msdos") || rawFs == "fat" -> "FAT32"
                        rawFs.contains("ntfs") || rawFs.contains("fuseblk") -> "NTFS/exFAT"
                        rawFs.contains("ext4") || rawFs.contains("f2fs") -> "EXT4/F2FS"
                        else -> rawFs.uppercase(Locale.US)
                    }
                    val isInternalMp = mp.startsWith("/storage/emulated") ||
                        mp.equals("/storage/self", true) ||
                        mp.startsWith("/storage/knox") ||
                        mp.startsWith("/storage/enc_emulated") ||
                        mp.startsWith("/data") ||
                        mp.startsWith("/system") ||
                        mp.startsWith("/vendor") ||
                        mp.startsWith("/apex")

                    val isRemovable = !isInternalMp && (
                        dev.startsWith("/dev/block/vold/public:") ||
                            dev.startsWith("/dev/block/sd") ||
                            mp.startsWith("/mnt/media_rw/") ||
                            mp.startsWith("/mnt/runtime/default/") ||
                            mp.startsWith("/mnt/runtime/write/") ||
                            mp.startsWith("/mnt/runtime/read/") ||
                            (mp.startsWith("/storage/") && mp.count { it == '/' } == 2) ||
                            mp.startsWith("/mnt/usb") ||
                            mp.startsWith("/mnt/otg") ||
                            mp.contains("usbotg", true) ||
                            mp.contains("UsbDrive", true)
                        )
                    if (!mp.endsWith("/emulated") && !mp.endsWith("/self")) {
                        entries.add(MountEntry(dev, mp, prettyFs, isRemovable))
                    }
                }
            }
        } catch (_: Exception) {
        }
        return entries
    }

    private fun detectConnectedUsbHardwareNames(ctx: Context?): List<String> {
        if (ctx == null) return emptyList()
        val names = mutableListOf<String>()
        try {
            val usbMgr = ctx.getSystemService(Context.USB_SERVICE) as? UsbManager ?: return emptyList()
            for (dev in usbMgr.deviceList.values) {
                var isStorageOrOtg = (dev.deviceClass == UsbConstants.USB_CLASS_MASS_STORAGE)
                if (!isStorageOrOtg) {
                    for (i in 0 until dev.interfaceCount) {
                        val intf = dev.getInterface(i)
                        if (intf.interfaceClass == UsbConstants.USB_CLASS_MASS_STORAGE) {
                            isStorageOrOtg = true
                            break
                        }
                    }
                }
                if (isStorageOrOtg || (dev.deviceClass != UsbConstants.USB_CLASS_HUB && dev.interfaceCount > 0)) {
                    val mfg = try { dev.manufacturerName?.trim() } catch (_: Exception) { null }
                    val prod = try { dev.productName?.trim() } catch (_: Exception) { null }
                    val label = listOfNotNull(mfg, prod)
                        .filter { it.isNotEmpty() }
                        .distinct()
                        .joinToString(" ")
                        .ifEmpty { "USB OTG (${String.format("%04X:%04X", dev.vendorId, dev.productId)})" }
                    names.add(label)
                }
            }
        } catch (_: Exception) {
        }
        return names
    }

    fun getDrives(force: Boolean = false, includeLocalStorage: Boolean = false): List<DriveInfo> {
        val now = System.currentTimeMillis()
        if (!force && (now - lastCacheTs) < 1200L && cachedAllDrives.isNotEmpty()) {
            val removables = cachedAllDrives.filter { it.isRemovable }
            return if (includeLocalStorage) cachedAllDrives else removables
        }

        val ctx = appContext
        val list = mutableListOf<DriveInfo>()
        val seenKeys = mutableSetOf<String>()
        val appDirByVolumeRoot = mutableMapOf<String, File>()

        // 0) Call getExternalFilesDirs(null) & externalMediaDirs FIRST so Android binds external/USB volumes for our app UID
        if (ctx != null) {
            try {
                val allAppDirs = mutableListOf<File>()
                ctx.getExternalFilesDirs(null)?.filterNotNull()?.let { allAppDirs.addAll(it) }
                @Suppress("DEPRECATION")
                ctx.externalMediaDirs?.filterNotNull()?.let { allAppDirs.addAll(it) }
                for (d in allAppDirs) {
                    val rootPath = d.absolutePath.substringBefore("/Android/").trimEnd('/')
                    if (rootPath.isNotEmpty() && !rootPath.contains("/emulated")) {
                        appDirByVolumeRoot[rootPath] = d
                    }
                }
            } catch (_: Exception) {
            }

            // Also inspect any persisted SAF URI permissions for external/USB volume UUIDs
            try {
                for (perm in ctx.contentResolver.persistedUriPermissions) {
                    val treeId = try { DocumentsContract.getTreeDocumentId(perm.uri) } catch (_: Exception) { null }
                    val uuid = treeId?.substringBefore(':')?.trim()
                    if (!uuid.isNullOrEmpty() && !uuid.equals("primary", true) && !uuid.equals("home", true)) {
                        discoveredUsbUuids.add(uuid)
                    }
                }
            } catch (_: Exception) {
            }
        }

        val mountEntries = parseSystemMounts()
        val fsByPath = mutableMapOf<String, String>()
        val fsByUuid = mutableMapOf<String, String>()
        for (me in mountEntries) {
            fsByPath[me.mountpoint] = me.prettyFs
            val lastSeg = me.mountpoint.substringAfterLast('/')
            if (lastSeg.isNotEmpty() && me.prettyFs != "FUSE" && me.prettyFs != "SDCARDFS") {
                fsByUuid[lastSeg.uppercase(Locale.US)] = me.prettyFs
            }
        }

        val usbHwNames = detectConnectedUsbHardwareNames(ctx)
        val primaryUsbHwName = usbHwNames.firstOrNull()

        fun detectFsType(path: String, removable: Boolean): String {
            val uuid = path.substringAfterLast('/').uppercase(Locale.US)
            fsByUuid[uuid]?.let { return it }
            fsByPath[path]?.let { if (it != "FUSE" && it != "SDCARDFS") return it }
            for ((mp, fs) in fsByPath) {
                if (path.startsWith(mp) && mp != "/" && fs != "FUSE" && fs != "SDCARDFS") return fs
            }
            return if (removable) "FAT32/exFAT" else "Internal"
        }

        fun normalizeVolumeKey(path: String): String {
            val clean = path.trimEnd('/')
            val seg = clean.substringAfterLast('/')
            if (clean.startsWith("/mnt/media_rw/") || clean.startsWith("/mnt/runtime/")) {
                return "/storage/$seg".lowercase(Locale.US)
            }
            return clean.lowercase(Locale.US)
        }

        fun queryVolumeStats(dir: File): Pair<Long, Long> {
            val candidates = mutableListOf<String>()
            candidates.add(dir.absolutePath)
            val clean = dir.absolutePath.trimEnd('/')
            val seg = clean.substringAfterLast('/')
            appDirByVolumeRoot[clean]?.let { candidates.add(it.absolutePath) }
            appDirByVolumeRoot["/storage/$seg"]?.let { candidates.add(it.absolutePath) }
            if (!clean.startsWith("/storage/")) {
                candidates.add("/storage/$seg")
            }
            candidates.add("/mnt/media_rw/$seg")
            candidates.add("/mnt/runtime/default/$seg")

            for (c in candidates.distinct()) {
                try {
                    val st = StatFs(c)
                    val tot = st.totalBytes
                    val avail = st.availableBytes
                    if (tot > 0L) return tot to avail
                } catch (_: Exception) {
                }
            }
            return 0L to 0L
        }

        fun addPath(dir: File, label: String, removable: Boolean, forceInclude: Boolean = false) {
            try {
                val rawPath = dir.absolutePath.trimEnd('/')
                if (rawPath.equals("/storage/emulated", true) ||
                    rawPath.equals("/storage/self", true) ||
                    rawPath.equals("/storage", true) ||
                    rawPath.equals("/mnt", true)
                ) return

                // Prefer /storage/<UUID> over /mnt/media_rw/<UUID> when possible
                val seg = rawPath.substringAfterLast('/')
                val publicStorageDir = File("/storage/$seg")
                val effectiveDir = if ((rawPath.startsWith("/mnt/media_rw/") || rawPath.startsWith("/mnt/runtime/")) &&
                    (publicStorageDir.exists() || appDirByVolumeRoot.containsKey(publicStorageDir.absolutePath))
                ) {
                    publicStorageDir
                } else {
                    dir
                }

                if (!removable && (!effectiveDir.exists() || !effectiveDir.isDirectory)) return
                val volKey = normalizeVolumeKey(effectiveDir.absolutePath)
                if (!seenKeys.add(volKey)) return

                val (total, free) = queryVolumeStats(effectiveDir)
                if (total <= 0L && !forceInclude) return

                val used = max(0L, total - free)
                val pct = if (total > 0L) ((used.toDouble() / total.toDouble()) * 100.0).toFloat().coerceIn(0f, 100f) else 0f
                val fsType = detectFsType(effectiveDir.absolutePath, removable)

                val finalLabel = if (removable && !primaryUsbHwName.isNullOrBlank() && !label.contains(primaryUsbHwName, true)) {
                    "$primaryUsbHwName ($seg)"
                } else {
                    label
                }

                list.add(
                    DriveInfo(
                        device = finalLabel,
                        mountpoint = effectiveDir.absolutePath,
                        fstype = fsType,
                        total = total,
                        used = used,
                        free = free,
                        totalStr = if (total > 0L) formatSize(total) else "USB OTG",
                        usedStr = if (total > 0L) formatSize(used) else "0 B",
                        freeStr = if (total > 0L) formatSize(free) else "Online",
                        percent = pct,
                        isRemovable = removable
                    )
                )
            } catch (_: Exception) {
            }
        }

        // 1) StorageManager API (detects USB OTG pendrives and external SD cards even when /storage listing is blocked by SELinux)
        if (ctx != null) {
            try {
                val sm = ctx.getSystemService(Context.STORAGE_SERVICE) as? StorageManager
                sm?.storageVolumes?.forEach { vol ->
                    val isRem = vol.isRemovable || !vol.isPrimary
                    val st = (vol.state ?: "").lowercase(Locale.US)
                    val isMountedOrReady = st != Environment.MEDIA_UNMOUNTED &&
                        st != Environment.MEDIA_REMOVED &&
                        st != Environment.MEDIA_BAD_REMOVAL &&
                        st != Environment.MEDIA_NOFS
                    if (isRem && isMountedOrReady) {
                        val path = StorageUriResolver.getVolumePath(vol)
                        if (!path.isNullOrEmpty()) {
                            val desc = try { vol.getDescription(ctx) } catch (_: Exception) { null }
                            val uuid = vol.uuid ?: File(path).name
                            val lbl = if (!desc.isNullOrBlank()) "$desc ($uuid)" else "USB Drive ($uuid)"
                            addPath(File(path), lbl, removable = true, forceInclude = true)
                        }
                    }
                }
            } catch (_: Exception) {
            }

            // 2) Secondary volumes from getExternalFilesDirs(null) & externalMediaDirs (no rootFile.canRead() gate!)
            for ((rootPath, _) in appDirByVolumeRoot) {
                val rootFile = File(rootPath)
                addPath(rootFile, "USB OTG (${rootFile.name})", removable = true, forceInclude = true)
            }
        }

        // 3) Active removable mounts from /proc/self/mounts and /proc/mounts
        for (me in mountEntries) {
            if (me.isRemovableCandidate) {
                val seg = me.mountpoint.substringAfterLast('/')
                addPath(File(me.mountpoint), "USB OTG ($seg)", removable = true, forceInclude = true)
            }
        }

        // 4) Discovered USB UUIDs from SAF / native picker
        for (uuid in discoveredUsbUuids) {
            val cand = File("/storage/$uuid")
            val (tot, _) = queryVolumeStats(cand)
            if (cand.exists() || tot > 0L || usbHwNames.isNotEmpty()) {
                addPath(cand, "USB OTG ($uuid)", removable = true, forceInclude = true)
            }
        }

        // 5) Direct scan of /storage, /mnt/media_rw, /mnt/usb_storage, /mnt/usbotg (if readable)
        val rootsToCheck = listOf("/storage", "/mnt/media_rw", "/mnt/usb_storage", "/mnt/usbotg")
        for (rPath in rootsToCheck) {
            try {
                val rootDir = File(rPath)
                rootDir.listFiles()?.forEach { child ->
                    val name = child.name
                    if (child.isDirectory &&
                        !name.equals("emulated", true) &&
                        !name.equals("self", true) &&
                        !name.equals("enc_emulated", true) &&
                        !name.equals("knox-emulated", true)
                    ) {
                        addPath(child, "USB OTG ($name)", removable = true, forceInclude = true)
                    }
                }
            } catch (_: Exception) {
            }
        }

        // 6) Hardware USB OTG fallback: if UsbManager confirms a physical USB Pendrive is plugged in
        //    but Android hasn't finished exposing its /storage/<UUID> path yet
        if (list.none { it.isRemovable } && usbHwNames.isNotEmpty()) {
            val fallbackDir = File(Environment.getExternalStorageDirectory(), "PS2_OPL").apply { mkdirs() }
            list.add(
                DriveInfo(
                    device = "${usbHwNames.first()} (OTG)",
                    mountpoint = fallbackDir.absolutePath,
                    fstype = "USB OTG",
                    total = 0L,
                    used = 0L,
                    free = 0L,
                    totalStr = "USB OTG",
                    usedStr = "0 B",
                    freeStr = "Conectado",
                    percent = 0f,
                    isRemovable = true
                )
            )
        }

        // 7) Local internal storage fallbacks (used when includeLocalStorage == true)
        try {
            val extRoot = Environment.getExternalStorageDirectory()
            val oplDir = File(extRoot, "PS2_OPL").apply { mkdirs() }
            val dlDir = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS).apply { mkdirs() }
            addPath(oplDir, "PS2_OPL (Internal)", removable = false)
            addPath(dlDir, "Downloads", removable = false)
            addPath(extRoot, "Internal Storage", removable = false)
        } catch (_: Exception) {
        }

        lastCacheTs = now
        cachedAllDrives = list
        val removables = list.filter { it.isRemovable }
        return if (includeLocalStorage) list else removables
    }

    fun getRemovableDrives(force: Boolean = false): List<DriveInfo> =
        getDrives(force = force, includeLocalStorage = false)

    fun getRemovableCount(force: Boolean = false): Int =
        getRemovableDrives(force = force).size

    fun getPrimaryUsbMountpoint(force: Boolean = false): String? =
        getRemovableDrives(force = force).firstOrNull()?.mountpoint

    /**
     * When a USB Pendrive is connected, returns the Pendrive root directly!
     * Otherwise returns the internal PS2_OPL folder.
     */
    fun getPreferredOplRoot(force: Boolean = false): String {
        val usbMp = getPrimaryUsbMountpoint(force = force)
        if (!usbMp.isNullOrEmpty()) return usbMp
        return try {
            File(Environment.getExternalStorageDirectory(), "PS2_OPL").apply { mkdirs() }.absolutePath
        } catch (_: Exception) {
            Environment.getExternalStorageDirectory().absolutePath
        }
    }

    fun getPreferredSubfolder(subName: String, force: Boolean = false): String {
        val root = File(getPreferredOplRoot(force = force))
        val sub = File(root, subName)
        try { sub.mkdirs() } catch (_: Exception) {}
        return sub.absolutePath
    }

    fun inspectOplStorage(mountpoint: String): OplStorageInspection {
        val coreFolders = listOf("DVD", "CD", "ART", "CFG", "VMC", "CHT", "APPS", "THM", "POPS")
        val root = File(mountpoint)
        val rootChildren = try { root.listFiles() } catch (_: Exception) { null }
        val existsMap = linkedMapOf<String, Boolean>()
        val countMap = linkedMapOf<String, Int>()

        for (fName in coreFolders) {
            val dir = rootChildren?.firstOrNull { it.isDirectory && it.name.equals(fName, ignoreCase = true) }
                ?: File(root, fName)
            val exists = dir.exists() && dir.isDirectory
            existsMap[fName] = exists
            val count = if (exists) {
                try {
                    dir.listFiles()?.count { f ->
                        when (fName) {
                            "DVD", "CD" -> f.isFile && (f.name.endsWith(".iso", true) || f.name.endsWith(".zso", true) || f.name.endsWith(".bin", true))
                            "POPS" -> f.isFile && f.name.endsWith(".vcd", true)
                            "CFG" -> f.isFile && f.name.endsWith(".cfg", true)
                            "CHT" -> f.isFile && (f.name.endsWith(".cht", true) || f.name.endsWith(".disabled", true))
                            "VMC" -> f.isFile && (f.name.endsWith(".bin", true) || f.name.endsWith(".ps2", true) || f.name.endsWith(".vmc", true))
                            "APPS" -> f.isDirectory || f.name.endsWith(".elf", true)
                            else -> f.isFile
                        }
                    } ?: 0
                } catch (_: Exception) { 0 }
            } else 0
            countMap[fName] = count
        }

        val ulFile = rootChildren?.firstOrNull { it.isFile && it.name.equals("ul.cfg", ignoreCase = true) }
            ?: File(root, "ul.cfg")
        val ulCount = if (ulFile.exists() && ulFile.isFile) (ulFile.length() / 64L).toInt() else 0
        val status = when {
            existsMap.values.all { it } -> "VALID"
            existsMap.values.any { it } || ulCount > 0 -> "PARTIAL"
            else -> "EMPTY"
        }
        return OplStorageInspection(existsMap, countMap, ulCount, status)
    }

    fun analyzeOplStructure(mountpoint: String): Map<String, Boolean> =
        inspectOplStorage(mountpoint).folders

    fun createOplStructure(mountpoint: String): List<String> {
        val created = mutableListOf<String>()
        val root = File(mountpoint)
        if (!root.exists()) root.mkdirs()
        for (f in OPL_FOLDERS) {
            val target = File(root, f)
            if (!target.exists()) {
                if (target.mkdirs()) created.add(f)
            }
        }
        return created
    }
}

object ArtScraperWorker {
    fun formatOplId(gameId: String): String {
        val clean = gameId.replace("-", "").replace("_", "").replace(".", "").trim().uppercase(Locale.US)
        if (clean.length == 9) {
            return "${clean.substring(0, 4)}_${clean.substring(4, 7)}.${clean.substring(7)}"
        }
        return gameId.trim()
    }

    fun getRepoId(gameId: String): String {
        val clean = gameId.replace("-", "").replace("_", "").replace(".", "").trim().uppercase(Locale.US)
        if (clean.length == 9) {
            return "${clean.substring(0, 4)}-${clean.substring(4)}"
        }
        return gameId.trim()
    }

    fun scanForIds(mountpoint: String): List<String> {
        val ids = sortedSetOf<String>()
        val root = File(mountpoint)
        val dirs = listOf(File(root, "DVD"), File(root, "CD"), root)
        for (folder in dirs) {
            if (folder.exists() && folder.isDirectory) {
                folder.listFiles()?.forEach { f ->
                    if (f.isFile) {
                        val low = f.name.lowercase(Locale.US)
                        if (low.endsWith(".iso") || low.endsWith(".zso") || low.endsWith(".bin")) {
                            val gid = GameAnalyzer.extractGameId(f.absolutePath)
                            if (gid != "Unknown") ids.add(gid)
                        }
                    }
                }
            }
        }
        val ulFile = File(root, "ul.cfg")
        if (ulFile.exists() && ulFile.isFile) {
            try {
                FileInputStream(ulFile).use { fis ->
                    val entry = ByteArray(64)
                    while (fis.read(entry) == 64) {
                        val rawId = String(entry, 32, 15, Charsets.US_ASCII).trimEnd('\u0000', ' ')
                        if (rawId.startsWith("ul.")) {
                            ids.add(rawId.removePrefix("ul."))
                        }
                    }
                }
            } catch (_: Exception) {
            }
        }
        val cfgDir = File(root, "CFG")
        if (cfgDir.exists() && cfgDir.isDirectory) {
            cfgDir.listFiles()?.forEach { f ->
                if (f.isFile && f.name.endsWith(".cfg", true)) {
                    val gid = GameAnalyzer.extractGameId(f.name)
                    if (gid != "Unknown") ids.add(gid)
                }
            }
        }
        return ids.toList()
    }

    fun downloadSingleArt(mountpoint: String, gameId: String): Boolean {
        return try {
            val artFolder = File(mountpoint, "ART").apply { mkdirs() }
            val oplId = formatOplId(gameId)
            val targetFile = File(artFolder, "${oplId}_COV.jpg")
            if (targetFile.exists() && targetFile.length() > 128) return true
            val urlStr = "https://raw.githubusercontent.com/xlenore/ps2-covers/main/covers/default/${getRepoId(gameId)}.jpg"
            val conn = (URL(urlStr).openConnection() as HttpURLConnection).apply {
                connectTimeout = 6000
                readTimeout = 6000
                setRequestProperty("User-Agent", "Mozilla/5.0")
            }
            if (conn.responseCode == 200) {
                conn.inputStream.use { inp ->
                    FileOutputStream(targetFile).use { out ->
                        inp.copyTo(out)
                    }
                }
                true
            } else false
        } catch (_: Exception) {
            false
        }
    }
}

object BinConverter {
    private val mainHandler = Handler(Looper.getMainLooper())

    fun convert(
        binPath: String,
        isoPath: String,
        onProgress: (Float) -> Unit,
        onDone: (String) -> Unit,
        onError: (String) -> Unit,
        ps1Mode: Boolean = true
    ) {
        val cbProg = throttleProgress(mainHandler, onProgress)
        Thread({
            TransferLockManager.acquire("Conversão BIN para ISO")
            try {
                val inFile = File(binPath)
                if (!inFile.exists()) throw Exception("Source BIN file not found.")
                val outFile = File(isoPath)
                outFile.parentFile?.mkdirs()

                val totalSize = inFile.length()
                val sectorSize = 2352
                var dataOffset = if (ps1Mode) 24 else 16

                try {
                    RandomAccessFile(inFile, "r").use { probe ->
                        if (probe.length() >= 17L * 2352L) {
                            probe.seek(16L * 2352L)
                            val sec16 = ByteArray(64)
                            probe.readFully(sec16)
                            val sig16 = String(sec16, 16, 6, Charsets.ISO_8859_1)
                            val sig24 = String(sec16, 24, 6, Charsets.ISO_8859_1)
                            if (sig16 == "\u0001CD001") dataOffset = 16
                            else if (sig24 == "\u0001CD001") dataOffset = 24
                        }
                    }
                } catch (_: Exception) {
                }

                val dataSize = 2048
                var processed = 0L
                val batchSectors = 512
                val inBatch = ByteArray(sectorSize * batchSectors)
                val outBatch = ByteArray(dataSize * batchSectors)

                BufferedInputStream(FileInputStream(inFile), 2 * 1024 * 1024).use { fis ->
                    BufferedOutputStream(FileOutputStream(outFile), 2 * 1024 * 1024).use { fos ->
                        while (true) {
                            var readTotal = 0
                            while (readTotal < inBatch.size) {
                                val r = fis.read(inBatch, readTotal, inBatch.size - readTotal)
                                if (r <= 0) break
                                readTotal += r
                            }
                            val fullSectors = readTotal / sectorSize
                            if (fullSectors <= 0) break
                            for (s in 0 until fullSectors) {
                                System.arraycopy(inBatch, s * sectorSize + dataOffset, outBatch, s * dataSize, dataSize)
                            }
                            fos.write(outBatch, 0, fullSectors * dataSize)
                            processed += (fullSectors * sectorSize).toLong()
                            if (totalSize > 0) {
                                cbProg(min(0.99f, processed.toFloat() / totalSize.toFloat()))
                            }
                        }
                        fos.flush()
                    }
                }
                mainHandler.post {
                    onProgress(1.0f)
                    onDone(outFile.absolutePath)
                }
            } catch (e: Exception) {
                mainHandler.post { onError(e.message ?: "BIN conversion error") }
            } finally {
                TransferLockManager.release()
            }
        }, "PS2-BinConverter").start()
    }
}

object USBUtilWorker {
    private val mainHandler = Handler(Looper.getMainLooper())

    /**
     * Exact OPL / USBUtil ul.cfg CRC32 algorithm (inverted 256-entry polynomial 0x04C11DB7 table
     * over ASCII title + trailing NUL byte). Fixes OPL not detecting split >4GB games.
     */
    fun oplUsbutilCrc32(nameBytes: ByteArray): Long {
        val crctab = LongArray(256)
        for (table in 0 until 256) {
            var c = (table.toLong() shl 24) and 0xFFFFFFFFL
            for (bit in 0 until 8) {
                c = if ((c and 0x80000000L) != 0L) {
                    ((c shl 1) xor 0x04C11DB7L) and 0xFFFFFFFFL
                } else {
                    (c shl 1) and 0xFFFFFFFFL
                }
            }
            crctab[255 - table] = c
        }
        var crc = 0L
        for (i in 0..nameBytes.size) {
            val b = if (i < nameBytes.size) (nameBytes[i].toInt() and 0xFF) else 0
            val idx = (b xor ((crc ushr 24).toInt() and 0xFF)) and 0xFF
            crc = (crctab[idx] xor ((crc shl 8) and 0xFFFFFFFFL)) and 0xFFFFFFFFL
        }
        return crc
    }

    fun splitSync(
        isoPath: String,
        dstDir: String,
        gameName: String,
        onProgress: (Float) -> Unit
    ) {
        val cbProg = throttleProgress(mainHandler, onProgress)
        val isoFile = File(isoPath)
        val outFolder = File(dstDir)
        if (!isoFile.exists()) throw Exception("Source ISO file does not exist.")
        if (!outFolder.exists()) outFolder.mkdirs()

        val rawId = GameAnalyzer.extractGameId(isoPath)
        val cleanId = if (rawId == "Unknown" || rawId.length < 8) {
            "SLUS_200.00"
        } else {
            ArtScraperWorker.formatOplId(rawId)
        }

        val normName = java.text.Normalizer.normalize(gameName, java.text.Normalizer.Form.NFKD)
            .replace(Regex("[^\\p{ASCII}]"), "")
            .replace(Regex("[^A-Za-z0-9 _\\-.]"), "")
            .trim()
            .take(32)
            .ifEmpty { "PS2_Game" }
        val nameBytes = normName.toByteArray(Charsets.US_ASCII)
        val crc = oplUsbutilCrc32(nameBytes)

        val totalSize = isoFile.length()
        val chunkSize = 1073741824L // 1 GB
        val numParts = ((totalSize + chunkSize - 1L) / chunkSize).toInt().coerceAtLeast(1)
        val mediaType: Byte = if (totalSize >= 700L * 1024L * 1024L) 0x14 else 0x12

        val buf = ByteArray(4 * 1024 * 1024)
        BufferedInputStream(FileInputStream(isoFile), 4 * 1024 * 1024).use { fis ->
            for (i in 0 until numParts) {
                val partName = String.format(Locale.US, "ul.%08X.%s.%02d", crc, cleanId, i)
                val partFile = File(outFolder, partName)
                val bytesToWrite = min(chunkSize, totalSize - (i.toLong() * chunkSize))
                var written = 0L
                BufferedOutputStream(FileOutputStream(partFile), 4 * 1024 * 1024).use { fos ->
                    while (written < bytesToWrite) {
                        val toRead = min(buf.size.toLong(), bytesToWrite - written).toInt()
                        val r = fis.read(buf, 0, toRead)
                        if (r <= 0) break
                        fos.write(buf, 0, r)
                        written += r
                        if (totalSize > 0) {
                            cbProg(((i.toLong() * chunkSize + written).toDouble() / totalSize.toDouble()).toFloat())
                        }
                    }
                    fos.flush()
                }
            }
        }

        val cfgFile = File(outFolder, "ul.cfg")
        val entry = ByteArray(64)
        System.arraycopy(nameBytes, 0, entry, 0, min(32, nameBytes.size))
        val idBytes = "ul.$cleanId".toByteArray(Charsets.US_ASCII)
        System.arraycopy(idBytes, 0, entry, 32, min(15, idBytes.size))
        entry[47] = numParts.toByte()
        entry[48] = mediaType
        FileOutputStream(cfgFile, true).use { it.write(entry) }
    }

    fun splitAndGenerate(
        isoPath: String,
        dstDir: String,
        gameName: String,
        onProgress: (Float) -> Unit,
        onDone: () -> Unit,
        onError: (String) -> Unit
    ) {
        Thread({
            TransferLockManager.acquire("Divisão USBUtil (FAT32)")
            try {
                splitSync(isoPath, dstDir, gameName, onProgress)
                mainHandler.post {
                    onProgress(1.0f)
                    onDone()
                }
            } catch (e: Exception) {
                mainHandler.post { onError(e.message ?: "USBUtil split failed") }
            } finally {
                TransferLockManager.release()
            }
        }, "PS2-USBUtil").start()
    }
}

object RealIsoTool {
    private val mainHandler = Handler(Looper.getMainLooper())

    private data class IsoRecord(
        val name: String,
        val lba: Long,
        val size: Long,
        val isDir: Boolean
    )

    private fun readLe32(buf: ByteArray, off: Int): Long {
        return ((buf[off].toLong() and 0xFF)) or
            ((buf[off + 1].toLong() and 0xFF) shl 8) or
            ((buf[off + 2].toLong() and 0xFF) shl 16) or
            ((buf[off + 3].toLong() and 0xFF) shl 24)
    }

    private fun writeBothEndian16(buf: ByteArray, off: Int, v: Int) {
        buf[off] = (v and 0xFF).toByte()
        buf[off + 1] = ((v ushr 8) and 0xFF).toByte()
        buf[off + 2] = ((v ushr 8) and 0xFF).toByte()
        buf[off + 3] = (v and 0xFF).toByte()
    }

    private fun writeBothEndian32(buf: ByteArray, off: Int, v: Long) {
        buf[off] = (v and 0xFF).toByte()
        buf[off + 1] = ((v ushr 8) and 0xFF).toByte()
        buf[off + 2] = ((v ushr 16) and 0xFF).toByte()
        buf[off + 3] = ((v ushr 24) and 0xFF).toByte()
        buf[off + 4] = ((v ushr 24) and 0xFF).toByte()
        buf[off + 5] = ((v ushr 16) and 0xFF).toByte()
        buf[off + 6] = ((v ushr 8) and 0xFF).toByte()
        buf[off + 7] = (v and 0xFF).toByte()
    }

    private fun parseDirRecords(raf: RandomAccessFile, dirLba: Long, dirLen: Long): List<IsoRecord> {
        val records = mutableListOf<IsoRecord>()
        val size = dirLen.coerceAtMost(4 * 1024 * 1024).toInt()
        val data = ByteArray(size)
        raf.seek(dirLba * 2048L)
        raf.readFully(data)
        var pos = 0
        while (pos < size) {
            val recLen = data[pos].toInt() and 0xFF
            if (recLen == 0) {
                val nextSector = ((pos / 2048) + 1) * 2048
                if (nextSector >= size) break
                pos = nextSector
                continue
            }
            if (pos + recLen > size || recLen < 34) break
            val extLba = readLe32(data, pos + 2)
            val dataLen = readLe32(data, pos + 10)
            val flags = data[pos + 25].toInt() and 0xFF
            val isDir = (flags and 0x02) != 0
            val idLen = data[pos + 32].toInt() and 0xFF
            if (idLen > 0 && pos + 33 + idLen <= pos + recLen) {
                val rawId = data.copyOfRange(pos + 33, pos + 33 + idLen)
                if (!(idLen == 1 && (rawId[0] == 0.toByte() || rawId[0] == 1.toByte()))) {
                    val cleanName = String(rawId, Charsets.ISO_8859_1).substringBefore(';').trim()
                    if (cleanName.isNotEmpty()) {
                        records.add(IsoRecord(cleanName, extLba, dataLen, isDir))
                    }
                }
            }
            pos += recLen
        }
        return records
    }

    fun extract(
        src: String,
        dst: String,
        onProgress: (Float) -> Unit,
        onDone: () -> Unit,
        onError: (String) -> Unit
    ) {
        val cbProg = throttleProgress(mainHandler, onProgress)
        Thread({
            TransferLockManager.acquire("Extração de ISO")
            try {
                val isoFile = File(src)
                if (!isoFile.exists()) throw Exception("Source ISO file not found.")
                val outRoot = File(dst)
                outRoot.mkdirs()

                RandomAccessFile(isoFile, "r").use { raf ->
                    if (raf.length() < 17L * 2048L) throw Exception("Invalid or truncated ISO9660 file.")
                    raf.seek(16L * 2048L)
                    val pvd = ByteArray(2048)
                    raf.readFully(pvd)
                    val sig = String(pvd, 1, 5, Charsets.US_ASCII)
                    if (sig != "CD001") throw Exception("Not a standard ISO9660 image (missing CD001 signature).")

                    val rootLba = readLe32(pvd, 156 + 2)
                    val rootLen = readLe32(pvd, 156 + 10)

                    data class ExtractTask(val lba: Long, val size: Long, val outFile: File)
                    val tasks = mutableListOf<ExtractTask>()

                    fun walk(dirLba: Long, dirLen: Long, targetDir: File) {
                        targetDir.mkdirs()
                        val children = parseDirRecords(raf, dirLba, dirLen)
                        for (ch in children) {
                            val f = File(targetDir, ch.name)
                            if (ch.isDir) {
                                walk(ch.lba, ch.size, f)
                            } else {
                                tasks.add(ExtractTask(ch.lba, ch.size, f))
                            }
                        }
                    }

                    walk(rootLba, rootLen, outRoot)
                    val totalBytes = tasks.sumOf { it.size }.coerceAtLeast(1L)
                    var extractedBytes = 0L
                    val buf = ByteArray(2 * 1024 * 1024)

                    for (task in tasks) {
                        task.outFile.parentFile?.mkdirs()
                        raf.seek(task.lba * 2048L)
                        var rem = task.size
                        BufferedOutputStream(FileOutputStream(task.outFile), 1024 * 1024).use { fos ->
                            while (rem > 0) {
                                val toRead = min(buf.size.toLong(), rem).toInt()
                                val r = raf.read(buf, 0, toRead)
                                if (r <= 0) break
                                fos.write(buf, 0, r)
                                rem -= r
                                extractedBytes += r
                                cbProg((extractedBytes.toDouble() / totalBytes.toDouble()).toFloat())
                            }
                            fos.flush()
                        }
                    }
                }
                mainHandler.post {
                    onProgress(1.0f)
                    onDone()
                }
            } catch (e: Exception) {
                mainHandler.post { onError(e.message ?: "ISO extraction failed") }
            } finally {
                TransferLockManager.release()
            }
        }, "PS2-IsoExtract").start()
    }

    fun repack(
        srcDir: String,
        dstIso: String,
        onProgress: (Float) -> Unit,
        onDone: () -> Unit,
        onError: (String) -> Unit
    ) {
        val cbProg = throttleProgress(mainHandler, onProgress)
        Thread({
            TransferLockManager.acquire("Reempacotamento de Pasta para ISO")
            try {
                val rootDir = File(srcDir)
                if (!rootDir.exists() || !rootDir.isDirectory) throw Exception("Source folder does not exist.")
                val outIso = File(dstIso)
                outIso.parentFile?.mkdirs()

                data class FileNode(val srcFile: File, val isoName: String, var lba: Long = 0, val size: Long = srcFile.length())
                data class DirNode(val name: String, val relPath: String, val files: MutableList<FileNode> = mutableListOf(), val subDirs: MutableList<String> = mutableListOf(), var dirLba: Long = 0, var dirBytes: ByteArray = ByteArray(0))

                val dirMap = linkedMapOf<String, DirNode>()
                dirMap[""] = DirNode("", "")

                rootDir.walkTopDown().forEach { f ->
                    if (f != rootDir) {
                        val rel = f.relativeTo(rootDir).invariantSeparatorsPath
                        val parts = rel.split("/").map { p -> p.uppercase(Locale.US).replace(Regex("[^A-Z0-9_.]"), "_") }
                        val cleanRel = parts.joinToString("/")
                        val parentRel = if (parts.size > 1) parts.dropLast(1).joinToString("/") else ""
                        if (f.isDirectory) {
                            if (!dirMap.containsKey(cleanRel)) {
                                dirMap[cleanRel] = DirNode(parts.last(), cleanRel)
                            }
                            dirMap[parentRel]?.subDirs?.add(cleanRel)
                        } else if (f.isFile) {
                            val isoFileName = "${parts.last()};1"
                            dirMap.getOrPut(parentRel) { DirNode(parentRel.substringAfterLast('/'), parentRel) }
                                .files.add(FileNode(f, isoFileName))
                        }
                    }
                }

                dirMap[""]?.files?.sortWith(compareBy<FileNode> { if (it.isoName.startsWith("SYSTEM.CNF")) 0 else 1 }.thenBy { it.isoName })

                var nextLba = 18L
                for (d in dirMap.values) {
                    d.dirLba = nextLba
                    val estEntries = 2 + d.subDirs.size + d.files.size
                    val estSectors = max(1, (estEntries * 64 + 2047) / 2048)
                    nextLba += estSectors
                }

                val allFiles = mutableListOf<FileNode>()
                for (d in dirMap.values) {
                    for (fn in d.files) {
                        fn.lba = nextLba
                        val sectors = max(1L, (fn.size + 2047L) / 2048L)
                        nextLba += sectors
                        allFiles.add(fn)
                    }
                }
                val totalSectors = nextLba

                fun buildDirEntry(lba: Long, size: Long, isDir: Boolean, nameBytes: ByteArray): ByteArray {
                    val idLen = nameBytes.size
                    val pad = if (idLen % 2 == 0) 1 else 0
                    val recLen = 33 + idLen + pad
                    val rec = ByteArray(recLen)
                    rec[0] = recLen.toByte()
                    writeBothEndian32(rec, 2, lba)
                    writeBothEndian32(rec, 10, size)
                    rec[18] = 126.toByte()
                    rec[19] = 11.toByte()
                    rec[20] = 21.toByte()
                    rec[25] = if (isDir) 0x02 else 0x00
                    writeBothEndian16(rec, 28, 1)
                    rec[32] = idLen.toByte()
                    System.arraycopy(nameBytes, 0, rec, 33, idLen)
                    return rec
                }

                for ((relKey, d) in dirMap) {
                    val parentKey = if (relKey.contains("/")) relKey.substringBeforeLast("/") else ""
                    val parentDir = dirMap[parentKey] ?: dirMap[""]!!
                    val estEntries = 2 + d.subDirs.size + d.files.size
                    val numSec = max(1, (estEntries * 64 + 2047) / 2048)
                    val dirData = ByteArray(numSec * 2048)
                    var pos = 0

                    fun appendRec(rec: ByteArray) {
                        val curSecEnd = ((pos / 2048) + 1) * 2048
                        if (pos + rec.size > curSecEnd) {
                            pos = curSecEnd
                        }
                        if (pos + rec.size <= dirData.size) {
                            System.arraycopy(rec, 0, dirData, pos, rec.size)
                            pos += rec.size
                        }
                    }

                    appendRec(buildDirEntry(d.dirLba, dirData.size.toLong(), true, byteArrayOf(0)))
                    appendRec(buildDirEntry(parentDir.dirLba, (max(1, (2 + parentDir.subDirs.size + parentDir.files.size) * 64 + 2047) / 2048) * 2048L, true, byteArrayOf(1)))

                    for (subKey in d.subDirs) {
                        val sub = dirMap[subKey] ?: continue
                        val subSec = max(1, (2 + sub.subDirs.size + sub.files.size) * 64 + 2047) / 2048
                        appendRec(buildDirEntry(sub.dirLba, subSec * 2048L, true, sub.name.toByteArray(Charsets.US_ASCII)))
                    }
                    for (fn in d.files) {
                        appendRec(buildDirEntry(fn.lba, fn.size, false, fn.isoName.toByteArray(Charsets.US_ASCII)))
                    }
                    d.dirBytes = dirData
                }

                BufferedOutputStream(FileOutputStream(outIso), 4 * 1024 * 1024).use { fos ->
                    val zeroSector = ByteArray(2048)
                    for (i in 0 until 16) fos.write(zeroSector)

                    val pvd = ByteArray(2048)
                    pvd[0] = 1
                    System.arraycopy("CD001".toByteArray(Charsets.US_ASCII), 0, pvd, 1, 5)
                    pvd[6] = 1
                    val sysId = "PLAYSTATION".padEnd(32, ' ').toByteArray(Charsets.US_ASCII)
                    System.arraycopy(sysId, 0, pvd, 8, 32)
                    val volId = "PS2_GAME".padEnd(32, ' ').toByteArray(Charsets.US_ASCII)
                    System.arraycopy(volId, 0, pvd, 40, 32)
                    writeBothEndian32(pvd, 80, totalSectors)
                    writeBothEndian16(pvd, 120, 1)
                    writeBothEndian16(pvd, 124, 1)
                    writeBothEndian16(pvd, 128, 2048)
                    val rootDirNode = dirMap[""]!!
                    val rootRec = buildDirEntry(rootDirNode.dirLba, rootDirNode.dirBytes.size.toLong(), true, byteArrayOf(0))
                    System.arraycopy(rootRec, 0, pvd, 156, rootRec.size)
                    pvd[881] = 1
                    fos.write(pvd)

                    val term = ByteArray(2048)
                    term[0] = 0xFF.toByte()
                    System.arraycopy("CD001".toByteArray(Charsets.US_ASCII), 0, term, 1, 5)
                    term[6] = 1
                    fos.write(term)

                    for (d in dirMap.values) {
                        fos.write(d.dirBytes)
                    }

                    val totalBytes = allFiles.sumOf { it.size }.coerceAtLeast(1L)
                    var writtenBytes = 0L
                    val buf = ByteArray(2 * 1024 * 1024)
                    for (fn in allFiles) {
                        var fileWritten = 0L
                        FileInputStream(fn.srcFile).use { fis ->
                            while (true) {
                                val r = fis.read(buf)
                                if (r <= 0) break
                                fos.write(buf, 0, r)
                                fileWritten += r
                                writtenBytes += r
                                cbProg(0.1f + 0.88f * (writtenBytes.toFloat() / totalBytes.toFloat()))
                            }
                        }
                        val rem = (fileWritten % 2048L).toInt()
                        if (rem != 0) {
                            fos.write(zeroSector, 0, 2048 - rem)
                        } else if (fn.size == 0L) {
                            fos.write(zeroSector)
                        }
                    }
                    fos.flush()
                }

                mainHandler.post {
                    onProgress(1.0f)
                    onDone()
                }
            } catch (e: Exception) {
                mainHandler.post { onError(e.message ?: "ISO repack failed") }
            } finally {
                TransferLockManager.release()
            }
        }, "PS2-IsoRepack").start()
    }

    private fun lz4CompressSector(src: ByteArray, highCompression: Boolean = false): ByteArray {
        val n = src.size
        val out = ByteArray(n + 64)
        var outPos = 0
        val hashBits = if (highCompression) 12 else 10
        val hashSize = 1 shl hashBits
        val hashMask = hashSize - 1
        val shift = 32 - hashBits
        val hashTable = IntArray(hashSize) { -1 }

        var anchor = 0
        var ip = 0
        val limit = n - 12
        val matchLimit = n - 5

        fun readInt(idx: Int): Int {
            return (src[idx].toInt() and 0xFF) or
                ((src[idx + 1].toInt() and 0xFF) shl 8) or
                ((src[idx + 2].toInt() and 0xFF) shl 16) or
                ((src[idx + 3].toInt() and 0xFF) shl 24)
        }

        while (ip < limit) {
            val v = readInt(ip)
            val h = ((v * -1640531535) ushr shift) and hashMask
            val ref = hashTable[h]
            hashTable[h] = ip

            if (ref >= 0 && (ip - ref) <= 0xFFFF && readInt(ref) == v) {
                val litLen = ip - anchor
                var mLen = 4
                while (ip + mLen < matchLimit && src[ref + mLen] == src[ip + mLen]) {
                    mLen++
                }
                val matchCode = mLen - 4
                val tokenPos = outPos++
                if (outPos + litLen + (litLen / 255) + (matchCode / 255) + 8 >= n) {
                    return src
                }
                val litToken = min(15, litLen)
                val matchToken = min(15, matchCode)
                out[tokenPos] = ((litToken shl 4) or matchToken).toByte()

                if (litLen >= 15) {
                    var rem = litLen - 15
                    while (rem >= 255) {
                        out[outPos++] = 0xFF.toByte()
                        rem -= 255
                    }
                    out[outPos++] = rem.toByte()
                }
                System.arraycopy(src, anchor, out, outPos, litLen)
                outPos += litLen

                val offset = ip - ref
                out[outPos++] = (offset and 0xFF).toByte()
                out[outPos++] = ((offset ushr 8) and 0xFF).toByte()

                if (matchCode >= 15) {
                    var rem = matchCode - 15
                    while (rem >= 255) {
                        out[outPos++] = 0xFF.toByte()
                        rem -= 255
                    }
                    out[outPos++] = rem.toByte()
                }

                ip += mLen
                anchor = ip
            } else {
                ip++
            }
        }

        val lastLiterals = n - anchor
        if (outPos + lastLiterals + (lastLiterals / 255) + 2 >= n) {
            return src
        }
        val litToken = min(15, lastLiterals)
        out[outPos++] = (litToken shl 4).toByte()
        if (lastLiterals >= 15) {
            var rem = lastLiterals - 15
            while (rem >= 255) {
                out[outPos++] = 0xFF.toByte()
                rem -= 255
            }
            out[outPos++] = rem.toByte()
        }
        System.arraycopy(src, anchor, out, outPos, lastLiterals)
        outPos += lastLiterals
        return out.copyOf(outPos)
    }

    private fun lz4DecompressBlock(src: ByteArray, srcLen: Int, dstSize: Int): ByteArray {
        val out = ByteArray(dstSize)
        var ip = 0
        var op = 0
        while (ip < srcLen && op < dstSize) {
            val token = src[ip++].toInt() and 0xFF
            var litLen = (token ushr 4) and 0x0F
            if (litLen == 15) {
                while (ip < srcLen) {
                    val s = src[ip++].toInt() and 0xFF
                    litLen += s
                    if (s != 255) break
                }
            }
            val copyLit = min(litLen, min(srcLen - ip, dstSize - op))
            if (copyLit > 0) {
                System.arraycopy(src, ip, out, op, copyLit)
                ip += copyLit
                op += copyLit
            }
            if (ip >= srcLen || op >= dstSize) break

            if (ip + 2 > srcLen) break
            val offset = (src[ip].toInt() and 0xFF) or ((src[ip + 1].toInt() and 0xFF) shl 8)
            ip += 2
            if (offset <= 0 || offset > op) break

            var matchLen = (token and 0x0F) + 4
            if ((token and 0x0F) == 15) {
                while (ip < srcLen) {
                    val s = src[ip++].toInt() and 0xFF
                    matchLen += s
                    if (s != 255) break
                }
            }
            var ref = op - offset
            val end = min(dstSize, op + matchLen)
            while (op < end) {
                out[op++] = out[ref++]
            }
        }
        return out
    }

    private fun lz4DecompressBlockStrict(src: ByteArray, srcLen: Int, dstSize: Int): ByteArray? {
        val out = ByteArray(dstSize)
        var ip = 0
        var op = 0
        while (ip < srcLen && op < dstSize) {
            val token = src[ip++].toInt() and 0xFF
            var litLen = (token ushr 4) and 0x0F
            if (litLen == 15) {
                while (ip < srcLen) {
                    val s = src[ip++].toInt() and 0xFF
                    litLen += s
                    if (s != 255) break
                }
            }
            if (ip + litLen > srcLen || op + litLen > dstSize) return null
            if (litLen > 0) {
                System.arraycopy(src, ip, out, op, litLen)
                ip += litLen
                op += litLen
            }
            if (ip == srcLen && op == dstSize) return out
            if (ip >= srcLen || op >= dstSize) return null

            if (ip + 2 > srcLen) return null
            val offset = (src[ip].toInt() and 0xFF) or ((src[ip + 1].toInt() and 0xFF) shl 8)
            ip += 2
            if (offset <= 0 || offset > op) return null

            var matchLen = (token and 0x0F) + 4
            if ((token and 0x0F) == 15) {
                while (ip < srcLen) {
                    val s = src[ip++].toInt() and 0xFF
                    matchLen += s
                    if (s != 255) break
                }
            }
            if (op + matchLen > dstSize) return null
            var ref = op - offset
            val end = op + matchLen
            while (op < end) {
                out[op++] = out[ref++]
            }
        }
        return if (op == dstSize && ip == srcLen) out else null
    }

    fun estimateZsoOutputSize(srcPath: String, highCompression: Boolean = false): Pair<Long, Long> {
        val f = File(srcPath)
        if (!f.isFile) return 0L to 0L
        val sz = f.length()
        if (sz <= 0L) return 0L to 0L
        if (srcPath.lowercase(Locale.US).endsWith(".zso")) {
            return try {
                RandomAccessFile(f, "r").use { raf ->
                    val hdr = ByteArray(24)
                    raf.readFully(hdr)
                    if (String(hdr, 0, 4, Charsets.US_ASCII) == "ZISO") {
                        val uncomp = ByteBuffer.wrap(hdr).order(ByteOrder.LITTLE_ENDIAN).getLong(8)
                        sz to uncomp.coerceAtLeast(sz)
                    } else sz to sz
                }
            } catch (_: Exception) {
                sz to sz
            }
        }
        // Sample 64 sectors evenly across ISO for fast & realistic LZ4 compression ratio estimation
        return try {
            val sectorSize = 2048
            val totalSectors = (sz / sectorSize).coerceAtLeast(1L)
            val samples = min(64L, totalSectors).toInt()
            var rawSum = 0L
            var compSum = 0L
            val buf = ByteArray(sectorSize)
            RandomAccessFile(f, "r").use { raf ->
                for (i in 0 until samples) {
                    val secIdx = if (samples > 1) (i.toLong() * (totalSectors - 1L)) / (samples - 1L) else 0L
                    raf.seek(secIdx * sectorSize)
                    val r = raf.read(buf)
                    if (r < sectorSize) continue
                    rawSum += sectorSize
                    val c = lz4CompressSector(buf, highCompression)
                    val stored = if (c.size >= sectorSize) sectorSize else ((c.size + 3) and -4)
                    compSum += stored
                }
            }
            val headerOverhead = 24L + (totalSectors + 1L) * 4L
            val est = if (rawSum > 0L) {
                headerOverhead + ((sz.toDouble() * (compSum.toDouble() / rawSum.toDouble())).toLong())
            } else sz
            sz to est.coerceIn(headerOverhead, sz + headerOverhead)
        } catch (_: Exception) {
            sz to (sz * 0.72).toLong()
        }
    }

    fun decompressZsoSync(src: String, dst: String, onProgress: (Float) -> Unit, isCancelled: () -> Boolean = { false }) {
        val inFile = File(src)
        if (!inFile.exists()) throw Exception("Source ZSO file not found.")
        val outFile = File(dst)
        outFile.parentFile?.mkdirs()

        RandomAccessFile(inFile, "r").use { raf ->
            val hdr = ByteArray(24)
            raf.readFully(hdr)
            if (String(hdr, 0, 4, Charsets.US_ASCII) != "ZISO") {
                throw Exception("Invalid ZSO header (missing ZISO magic).")
            }
            val bb = ByteBuffer.wrap(hdr).order(ByteOrder.LITTLE_ENDIAN)
            val uncompressedSize = bb.getLong(8)
            val blockSize = bb.getInt(16).let { if (it <= 0) 2048 else it }
            val alignShift = hdr[21].toInt() and 0xFF
            val maxPad = (1 shl alignShift).coerceAtLeast(1)
            val totalBlocks = ((uncompressedSize + blockSize - 1L) / blockSize).toInt()

            val indexBytes = ByteArray((totalBlocks + 1) * 4)
            raf.seek(24L)
            raf.readFully(indexBytes)
            val idxBb = ByteBuffer.wrap(indexBytes).order(ByteOrder.LITTLE_ENDIAN)
            val indices = IntArray(totalBlocks + 1) { idxBb.getInt(it * 4) }

            val compBuf = ByteArray(blockSize * 2)
            val zeroPad = ByteArray(blockSize)
            BufferedOutputStream(FileOutputStream(outFile), 4 * 1024 * 1024).use { fos ->
                for (i in 0 until totalBlocks) {
                    if (isCancelled()) throw UserOperationalException("Operation cancelled.")
                    val rawIdx = indices[i]
                    val isPlain = (rawIdx and -0x80000000) != 0
                    val startPos = ((rawIdx.toLong() and 0x7FFFFFFFL) shl alignShift)
                    val nextPos = ((indices[i + 1].toLong() and 0x7FFFFFFFL) shl alignShift)
                    val readLen = (nextPos - startPos).toInt().coerceIn(0, compBuf.size)

                    raf.seek(startPos)
                    raf.readFully(compBuf, 0, readLen)
                    if (isPlain) {
                        val copyN = min(readLen, blockSize)
                        fos.write(compBuf, 0, copyN)
                        if (copyN < blockSize) fos.write(zeroPad, 0, blockSize - copyN)
                    } else {
                        var dec: ByteArray? = null
                        for (trim in 0 until maxPad) {
                            val tryLen = readLen - trim
                            if (tryLen <= 0) break
                            dec = lz4DecompressBlockStrict(compBuf, tryLen, blockSize)
                            if (dec != null) break
                        }
                        fos.write(dec ?: lz4DecompressBlock(compBuf, readLen, blockSize))
                    }
                    if (i % 1500 == 0 && totalBlocks > 0) {
                        onProgress(i.toFloat() / totalBlocks.toFloat())
                    }
                }
                fos.flush()
            }
            if (outFile.length() > uncompressedSize && uncompressedSize > 0L) {
                RandomAccessFile(outFile, "rw").use { it.setLength(uncompressedSize) }
            }
        }
    }

    fun decompressZso(
        src: String,
        dst: String,
        onProgress: (Float) -> Unit,
        onDone: () -> Unit,
        onError: (String) -> Unit
    ) {
        val cbProg = throttleProgress(mainHandler, onProgress)
        Thread({
            TransferLockManager.acquire("Descompressão ZSO para ISO")
            try {
                decompressZsoSync(src, dst, cbProg)
                mainHandler.post {
                    onProgress(1.0f)
                    onDone()
                }
            } catch (e: Exception) {
                mainHandler.post { onError(e.message ?: "ZSO decompression failed") }
            } finally {
                TransferLockManager.release()
            }
        }, "PS2-ZsoDecompress").start()
    }

    fun compressZsoSync(src: String, dst: String, highComp: Boolean, onProgress: (Float) -> Unit, isCancelled: () -> Boolean = { false }) {
        val inFile = File(src)
        if (!inFile.exists()) throw Exception("Source ISO file not found.")
        val outFile = File(dst)
        outFile.parentFile?.mkdirs()

        val sectorSize = 2048
        val isoSize = inFile.length()
        val totalBlocks = ((isoSize + sectorSize - 1L) / sectorSize).toInt()
        val indices = IntArray(totalBlocks + 1)

        RandomAccessFile(outFile, "rw").use { rafOut ->
            rafOut.setLength(0)
            val headerAndIndexSize = 24L + ((totalBlocks + 1).toLong() * 4L)
            rafOut.seek(headerAndIndexSize)
            var writePos = headerAndIndexSize

            BufferedInputStream(FileInputStream(inFile), 4 * 1024 * 1024).use { fis ->
                val blockBuf = ByteArray(sectorSize)
                val padBuf = ByteArray(4)
                val chunkOut = ByteBuffer.allocate(512 * 1024)

                fun flushChunk() {
                    if (chunkOut.position() > 0) {
                        rafOut.write(chunkOut.array(), 0, chunkOut.position())
                        chunkOut.clear()
                    }
                }

                for (i in 0 until totalBlocks) {
                    if (isCancelled()) throw UserOperationalException("Operation cancelled.")
                    var rTotal = 0
                    while (rTotal < sectorSize) {
                        val r = fis.read(blockBuf, rTotal, sectorSize - rTotal)
                        if (r <= 0) break
                        rTotal += r
                    }
                    if (rTotal == 0) break
                    if (rTotal < sectorSize) {
                        blockBuf.fill(0, rTotal, sectorSize)
                    }

                    val pad = (((writePos + 3L) and -4L) - writePos).toInt()
                    if (pad > 0) {
                        if (chunkOut.remaining() < pad) flushChunk()
                        chunkOut.put(padBuf, 0, pad)
                        writePos += pad
                    }

                    var idxVal = (writePos ushr 2).toInt()
                    val compressed = lz4CompressSector(blockBuf, highComp)
                    if (compressed.size >= sectorSize) {
                        idxVal = idxVal or -0x80000000
                        if (chunkOut.remaining() < sectorSize) flushChunk()
                        chunkOut.put(blockBuf)
                        writePos += sectorSize
                    } else {
                        if (chunkOut.remaining() < compressed.size) flushChunk()
                        chunkOut.put(compressed)
                        writePos += compressed.size
                    }
                    indices[i] = idxVal

                    if (i % 1500 == 0 && totalBlocks > 0) {
                        onProgress(i.toFloat() / totalBlocks.toFloat())
                    }
                }

                val endPad = (((writePos + 3L) and -4L) - writePos).toInt()
                if (endPad > 0) {
                    if (chunkOut.remaining() < endPad) flushChunk()
                    chunkOut.put(padBuf, 0, endPad)
                    writePos += endPad
                }
                flushChunk()
                indices[totalBlocks] = (writePos ushr 2).toInt()
            }

            val hdrBuf = ByteBuffer.allocate(24 + indices.size * 4).order(ByteOrder.LITTLE_ENDIAN)
            hdrBuf.put("ZISO".toByteArray(Charsets.US_ASCII))
            hdrBuf.putInt(24)
            hdrBuf.putLong(isoSize)
            hdrBuf.putInt(sectorSize)
            hdrBuf.put(1.toByte())
            hdrBuf.put(2.toByte())
            hdrBuf.putShort(0.toShort())
            for (idx in indices) {
                hdrBuf.putInt(idx)
            }
            rafOut.seek(0)
            rafOut.write(hdrBuf.array())
        }
    }

    fun compressZso(
        src: String,
        dst: String,
        levelStr: String,
        onProgress: (Float) -> Unit,
        onDone: () -> Unit,
        onError: (String) -> Unit
    ) {
        if (src.lowercase(Locale.US).endsWith(".zso") && dst.lowercase(Locale.US).endsWith(".iso")) {
            decompressZso(src, dst, onProgress, onDone, onError)
            return
        }
        val cbProg = throttleProgress(mainHandler, onProgress)
        val highComp = "Ultra" in levelStr
        Thread({
            TransferLockManager.acquire("Compressão ZSO")
            try {
                compressZsoSync(src, dst, highComp, cbProg)
                mainHandler.post {
                    onProgress(1.0f)
                    onDone()
                }
            } catch (e: Exception) {
                mainHandler.post { onError(e.message ?: "ZSO compression failed") }
            } finally {
                TransferLockManager.release()
            }
        }, "PS2-ZsoCompress").start()
    }
}

class BatchIsoZsoWorker(
    private val files: List<String>,
    private val outDir: String,
    private val highCompression: Boolean,
    private val onProgress: (Float, String) -> Unit,
    private val onDone: (Int, Long, Long) -> Unit,
    private val onError: (String) -> Unit
) {
    private val mainHandler = Handler(Looper.getMainLooper())
    @Volatile
    private var cancelled = false

    fun cancel() {
        cancelled = true
    }

    fun start() {
        Thread({
            TransferLockManager.acquire("Batch ISO <-> ZSO")
            try {
                var converted = 0
                var totalIn = 0L
                var totalOut = 0L
                val total = files.size.coerceAtLeast(1)
                for ((idx, srcPath) in files.withIndex()) {
                    if (cancelled) throw UserOperationalException("Batch conversion cancelled.")
                    val srcFile = File(srcPath)
                    if (!srcFile.isFile) continue
                    val low = srcFile.name.lowercase(Locale.US)
                    val targetDir = if (outDir.isNotBlank()) File(outDir).apply { mkdirs() } else srcFile.parentFile
                    val isZso = low.endsWith(".zso")
                    val dstExt = if (isZso) ".iso" else ".zso"
                    val dstFile = File(targetDir, "${srcFile.nameWithoutExtension}$dstExt")
                    val label = "[${idx + 1}/$total] ${srcFile.name} -> ${dstFile.name}"
                    mainHandler.post { onProgress(idx.toFloat() / total.toFloat(), label) }

                    val itemCb: (Float) -> Unit = { p ->
                        val overall = (idx.toFloat() + p.coerceIn(0f, 1f)) / total.toFloat()
                        mainHandler.post { onProgress(overall, label) }
                    }
                    if (isZso) {
                        RealIsoTool.decompressZsoSync(srcFile.absolutePath, dstFile.absolutePath, itemCb) { cancelled }
                    } else {
                        RealIsoTool.compressZsoSync(srcFile.absolutePath, dstFile.absolutePath, highCompression, itemCb) { cancelled }
                    }
                    totalIn += srcFile.length()
                    totalOut += dstFile.length()
                    converted++
                }
                mainHandler.post {
                    onProgress(1.0f, t("iso_batch_done"))
                    onDone(converted, totalIn, totalOut)
                }
            } catch (ex: Exception) {
                mainHandler.post { onError(ex.message ?: "Batch ISO/ZSO error") }
            } finally {
                TransferLockManager.release()
            }
        }, "PS2-BatchIsoZso").start()
    }
}

object SingleInstallWorker {
    private val mainHandler = Handler(Looper.getMainLooper())

    fun install(
        isoPath: String,
        targetDriveOrFolder: String,
        gameName: String,
        autoCover: Boolean,
        onProgress: (Float) -> Unit,
        onDone: () -> Unit,
        onError: (String) -> Unit
    ) {
        val cbProg = throttleProgress(mainHandler, onProgress)
        Thread({
            TransferLockManager.acquire("Instalação de Jogo no Destino")
            try {
                val isoFile = File(isoPath)
                if (!isoFile.exists()) throw Exception("ISO file not found.")
                val mpDir = File(targetDriveOrFolder)
                if (!mpDir.exists()) mpDir.mkdirs()

                DriveManager.createOplStructure(mpDir.absolutePath)
                val size = isoFile.length()
                val gameId = GameAnalyzer.extractGameId(isoPath)
                val oplId = if (gameId != "Unknown") ArtScraperWorker.formatOplId(gameId) else ""
                val cleanName = gameName.replace(Regex("[^a-zA-Z0-9_\\-. ]"), "").trim().take(32).ifEmpty { "PS2_Game" }
                var ext = "." + isoFile.extension.lowercase(Locale.US)
                if (ext != ".iso" && ext != ".zso") ext = ".iso"

                cbProg(0.05f)

                if (size > 4294967295L && ext == ".iso") {
                    USBUtilWorker.splitSync(isoPath, mpDir.absolutePath, cleanName) { v ->
                        cbProg(0.05f + 0.85f * v)
                    }
                } else {
                    val subFolder = if (size < 700L * 1024L * 1024L) "CD" else "DVD"
                    val targetFolder = File(mpDir, subFolder).apply { mkdirs() }
                    val finalFilename = if (oplId.isNotEmpty()) "$oplId.$cleanName$ext" else "$cleanName$ext"
                    val destFile = File(targetFolder, finalFilename)

                    var copied = 0L
                    val buf = ByteArray(4 * 1024 * 1024)
                    BufferedInputStream(FileInputStream(isoFile), 4 * 1024 * 1024).use { fis ->
                        BufferedOutputStream(FileOutputStream(destFile), 4 * 1024 * 1024).use { fos ->
                            while (true) {
                                val r = fis.read(buf)
                                if (r <= 0) break
                                fos.write(buf, 0, r)
                                copied += r
                                if (size > 0) {
                                    cbProg(0.05f + 0.85f * (copied.toFloat() / size.toFloat()))
                                }
                            }
                            fos.flush()
                        }
                    }
                }

                if (autoCover && gameId != "Unknown") {
                    ArtScraperWorker.downloadSingleArt(mpDir.absolutePath, gameId)
                }

                mainHandler.post {
                    onProgress(1.0f)
                    onDone()
                }
            } catch (e: Exception) {
                mainHandler.post { onError(e.message ?: "Installation failed") }
            } finally {
                TransferLockManager.release()
            }
        }, "PS2-SingleInstall").start()
    }
}

data class BatchQueueItem(
    val path: String,
    val name: String,
    val sizeStr: String
)

class BatchInstallWorker(
    private val items: List<BatchQueueItem>,
    private val targetFolder: String,
    private val autoCover: Boolean,
    private val onItemProg: (Float) -> Unit,
    private val onTotalProg: (Float) -> Unit,
    private val onLog: (String) -> Unit,
    private val onDone: (Boolean) -> Unit
) {
    private val mainHandler = Handler(Looper.getMainLooper())

    fun start() {
        Thread({
            TransferLockManager.acquire("Fila de Instalação em Lote")
            try {
                val total = items.size
                if (total == 0) {
                    mainHandler.post { onDone(true) }
                    return@Thread
                }
                for ((idx, item) in items.withIndex()) {
                    mainHandler.post { onLog("[${idx + 1}/$total] Installing: ${item.name}...") }
                    val lock = Object()
                    var finished = false
                    var errText: String? = null

                    SingleInstallWorker.install(
                        isoPath = item.path,
                        targetDriveOrFolder = targetFolder,
                        gameName = item.name,
                        autoCover = autoCover,
                        onProgress = { v ->
                            mainHandler.post {
                                onItemProg(v)
                                onTotalProg((idx + v) / total.toFloat())
                            }
                        },
                        onDone = {
                            synchronized(lock) {
                                finished = true
                                lock.notifyAll()
                            }
                        },
                        onError = { e ->
                            synchronized(lock) {
                                errText = e
                                finished = true
                                lock.notifyAll()
                            }
                        }
                    )

                    synchronized(lock) {
                        while (!finished) {
                            lock.wait(250)
                        }
                    }

                    if (errText != null) {
                        mainHandler.post { onLog("-> ERROR on ${item.name}: $errText") }
                    } else {
                        mainHandler.post { onLog("-> SUCCESS: ${item.name} installed.") }
                    }
                    mainHandler.post { onTotalProg((idx + 1).toFloat() / total.toFloat()) }
                }
                mainHandler.post {
                    onTotalProg(1.0f)
                    onDone(true)
                }
            } catch (e: Exception) {
                mainHandler.post {
                    onLog("Fatal error in batch: ${e.message}")
                    onDone(false)
                }
            } finally {
                TransferLockManager.release()
            }
        }, "PS2-BatchInstall").start()
    }
}

data class ApaPartitionInfo(
    val id: String,
    val name: String,
    val offset: Long,
    val startSector: Long,
    val type: Int,
    val sizeBytes: Long,
    val sizeStr: String,
    val isGame: Boolean
)

object APAManager {
    private val mainHandler = Handler(Looper.getMainLooper())
    private const val APA_STEP = 134217728L

    fun createFakeVhd(): String? {
        return try {
            val baseDir = DriveManager.getPrimaryUsbMountpoint()?.let { File(it) }
                ?: Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
            if (!baseDir.exists()) baseDir.mkdirs()
            val outFile = File(baseDir, "PS2_APA_Sample.img")
            RandomAccessFile(outFile, "rw").use { raf ->
                raf.setLength(3L * APA_STEP)

                fun writeApa(offset: Long, partId: String, ptype: Int, lengthSectors: Int = 262144) {
                    raf.seek(offset)
                    val hdr = ByteBuffer.allocate(64).order(ByteOrder.LITTLE_ENDIAN)
                    hdr.putInt(0)
                    hdr.put(byteArrayOf('A'.code.toByte(), 'P'.code.toByte(), 'A'.code.toByte(), 0))
                    hdr.putInt(lengthSectors)
                    hdr.putInt(0)
                    val idBytes = ByteArray(32)
                    val raw = partId.toByteArray(Charsets.UTF_8)
                    System.arraycopy(raw, 0, idBytes, 0, min(32, raw.size))
                    hdr.put(idBytes)
                    hdr.put(ByteArray(8))
                    hdr.putInt(0)
                    hdr.putInt(ptype)
                    raf.write(hdr.array())
                }

                writeApa(0L, "__mbr", 0x0000)
                writeApa(APA_STEP, "+OPL", 0x0001)
                raf.seek(APA_STEP + 1024L)
                raf.write("DIR: ART\nDIR: APPS\nDIR: CFG\nFILE: ART/SLUS_209.46_COV.png\n".toByteArray(Charsets.UTF_8))
                writeApa(APA_STEP * 2L, "PP.HDL.God_of_War_II", 0x0100)
            }
            outFile.absolutePath
        } catch (_: Exception) {
            null
        }
    }

    fun readApaPartitions(imagePath: String): List<ApaPartitionInfo> {
        val f = File(imagePath.trim())
        if (!f.exists() || !f.isFile) return emptyList()
        val list = mutableListOf<ApaPartitionInfo>()
        try {
            RandomAccessFile(f, "r").use { raf ->
                val len = raf.length()
                val hdr = ByteArray(64)
                for (i in 0 until 4096) {
                    val offset = i.toLong() * APA_STEP
                    if (offset + 64L > len) break
                    raf.seek(offset)
                    raf.readFully(hdr)
                    if (hdr[4] == 'A'.code.toByte() && hdr[5] == 'P'.code.toByte() && hdr[6] == 'A'.code.toByte()) {
                        val bb = ByteBuffer.wrap(hdr).order(ByteOrder.LITTLE_ENDIAN)
                        val lengthSectors = bb.getInt(8).toLong() and 0xFFFFFFFFL
                        val partId = String(hdr, 16, 32, Charsets.UTF_8).trimEnd('\u0000', ' ')
                        val partType = bb.getInt(60)
                        val realSize = if (lengthSectors > 0) lengthSectors * 512L else APA_STEP
                        list.add(
                            ApaPartitionInfo(
                                id = partId,
                                name = partId,
                                offset = offset,
                                startSector = offset / 512L,
                                type = partType,
                                sizeBytes = realSize,
                                sizeStr = formatSize(realSize),
                                isGame = partId.startsWith("PP.HDL.")
                            )
                        )
                    }
                }
            }
        } catch (_: Exception) {
        }
        return list
    }

    fun backupRaw(
        source: String,
        dest: String,
        onProgress: (Float) -> Unit,
        onDone: () -> Unit,
        onError: (String) -> Unit
    ) {
        val cbProg = throttleProgress(mainHandler, onProgress)
        Thread({
            TransferLockManager.acquire("Backup APA Raw")
            try {
                val srcFile = File(source.trim())
                if (!srcFile.exists()) throw Exception("Source APA image not found.")
                val dstFile = File(dest.trim())
                dstFile.parentFile?.mkdirs()
                val total = srcFile.length().coerceAtLeast(1L)
                var copied = 0L
                val buf = ByteArray(4 * 1024 * 1024)
                BufferedInputStream(FileInputStream(srcFile), 4 * 1024 * 1024).use { fis ->
                    BufferedOutputStream(FileOutputStream(dstFile), 4 * 1024 * 1024).use { fos ->
                        while (true) {
                            val r = fis.read(buf)
                            if (r <= 0) break
                            fos.write(buf, 0, r)
                            copied += r
                            cbProg(copied.toFloat() / total.toFloat())
                        }
                        fos.flush()
                    }
                }
                mainHandler.post {
                    onProgress(1.0f)
                    onDone()
                }
            } catch (e: Exception) {
                mainHandler.post { onError(e.message ?: "APA raw backup failed") }
            } finally {
                TransferLockManager.release()
            }
        }, "PS2-ApaBackup").start()
    }

    fun extractContents(
        source: String,
        destFolder: String,
        onProgress: (Float) -> Unit,
        onDone: () -> Unit,
        onError: (String) -> Unit
    ) {
        val cbProg = throttleProgress(mainHandler, onProgress)
        Thread({
            TransferLockManager.acquire("Extração de Jogos APA")
            try {
                val parts = readApaPartitions(source)
                if (parts.isEmpty()) throw Exception("No APA signature detected on source!")
                val gameParts = parts.filter { it.isGame }
                if (gameParts.isEmpty()) throw Exception("No HDL games (PP.HDL.*) found on image.")

                val outDir = File(destFolder)
                outDir.mkdirs()

                RandomAccessFile(File(source.trim()), "r").use { raf ->
                    val totalGames = gameParts.size
                    val buf = ByteArray(4 * 1024 * 1024)
                    for ((idx, p) in gameParts.withIndex()) {
                        val cleanTitle = p.id.removePrefix("PP.HDL.")
                        val outFile = File(outDir, "$cleanTitle.iso")
                        val dataOffset = p.offset + (4L * 1024L * 1024L)
                        val targetSize = max(2048L, min(p.sizeBytes - 4L * 1024L * 1024L, raf.length() - dataOffset))
                        raf.seek(dataOffset)
                        var readBytes = 0L
                        BufferedOutputStream(FileOutputStream(outFile), 4 * 1024 * 1024).use { fos ->
                            while (readBytes < targetSize) {
                                val toRead = min(buf.size.toLong(), targetSize - readBytes).toInt()
                                val r = raf.read(buf, 0, toRead)
                                if (r <= 0) break
                                fos.write(buf, 0, r)
                                readBytes += r
                                val prog = (idx.toFloat() / totalGames.toFloat()) + ((readBytes.toFloat() / targetSize.toFloat()) / totalGames.toFloat())
                                cbProg(prog)
                            }
                            fos.flush()
                        }
                    }
                }
                mainHandler.post {
                    onProgress(1.0f)
                    onDone()
                }
            } catch (e: Exception) {
                mainHandler.post { onError(e.message ?: "APA extraction failed") }
            } finally {
                TransferLockManager.release()
            }
        }, "PS2-ApaExtract").start()
    }
}

object CloneAndMigrateWorker {
    private val mainHandler = Handler(Looper.getMainLooper())

    fun cloneDirectory(
        srcPath: String,
        dstPath: String,
        cleanDstFirst: Boolean,
        onLog: (String) -> Unit,
        onProgress: (Float) -> Unit,
        onDone: (Boolean) -> Unit
    ) {
        val cbProg = throttleProgress(mainHandler, onProgress)
        Thread({
            TransferLockManager.acquire("Clonagem de Unidade / Pasta OPL")
            try {
                val srcRoot = File(srcPath)
                val dstRoot = File(dstPath)
                if (!srcRoot.exists() || !srcRoot.isDirectory) throw Exception("Source folder not accessible.")
                if (srcRoot.canonicalPath == dstRoot.canonicalPath) throw Exception("Source and destination cannot be identical.")

                cbProg(0f)
                if (cleanDstFirst && dstRoot.exists()) {
                    mainHandler.post { onLog("Cleaning destination folder...") }
                    DriveManager.OPL_FOLDERS.forEach { sub ->
                        File(dstRoot, sub).deleteRecursively()
                    }
                }
                dstRoot.mkdirs()

                val allFiles = srcRoot.walkTopDown().filter { it.isFile }.toList()
                val totalBytes = allFiles.sumOf { it.length() }.coerceAtLeast(1L)
                var copiedBytes = 0L
                val buf = ByteArray(2 * 1024 * 1024)

                for (sFile in allFiles) {
                    val rel = sFile.relativeTo(srcRoot).path
                    val dFile = File(dstRoot, rel)
                    dFile.parentFile?.mkdirs()
                    mainHandler.post { onLog("Copying $rel...") }
                    BufferedInputStream(FileInputStream(sFile), 2 * 1024 * 1024).use { fis ->
                        BufferedOutputStream(FileOutputStream(dFile), 2 * 1024 * 1024).use { fos ->
                            while (true) {
                                val r = fis.read(buf)
                                if (r <= 0) break
                                fos.write(buf, 0, r)
                                copiedBytes += r
                                cbProg(copiedBytes.toFloat() / totalBytes.toFloat())
                            }
                            fos.flush()
                        }
                    }
                }
                DriveManager.createOplStructure(dstRoot.absolutePath)
                mainHandler.post {
                    onProgress(1.0f)
                    onLog("Clone finished successfully!")
                    onDone(true)
                }
            } catch (e: Exception) {
                mainHandler.post {
                    onLog("ERROR: ${e.message}")
                    onDone(false)
                }
            } finally {
                TransferLockManager.release()
            }
        }, "PS2-CloneWorker").start()
    }

    fun rebuildOplStorage(
        targetPath: String,
        fsMode: String,
        onLog: (String) -> Unit,
        onProgress: (Float) -> Unit,
        onDone: (Boolean) -> Unit
    ) {
        Thread({
            TransferLockManager.acquire("Reconstrução de Estrutura OPL")
            try {
                val root = File(targetPath)
                if (!root.exists()) root.mkdirs()
                mainHandler.post {
                    onProgress(0.15f)
                    onLog("Verifying target OPL storage ($fsMode mode)...")
                }
                val created = DriveManager.createOplStructure(root.absolutePath)
                mainHandler.post {
                    onProgress(0.55f)
                    onLog("Created/verified OPL folders: ${DriveManager.OPL_FOLDERS.joinToString(", ")}")
                }
                var moved = 0
                root.listFiles()?.forEach { f ->
                    if (f.isFile) {
                        val low = f.name.lowercase(Locale.US)
                        if (low.endsWith(".iso") || low.endsWith(".zso")) {
                            val sub = if (f.length() < 700L * 1024L * 1024L) "CD" else "DVD"
                            val dst = File(File(root, sub), f.name)
                            if (f.renameTo(dst)) moved++
                        } else if (low.endsWith(".vcd")) {
                            val dst = File(File(root, "POPS"), f.name)
                            if (f.renameTo(dst)) moved++
                        }
                    }
                }
                mainHandler.post {
                    onProgress(1.0f)
                    onLog("OPL storage ready! Organized $moved loose game file(s). New folders: ${created.size}")
                    onDone(true)
                }
            } catch (e: Exception) {
                mainHandler.post {
                    onLog("ERROR: ${e.message}")
                    onDone(false)
                }
            } finally {
                TransferLockManager.release()
            }
        }, "PS2-MigrateWorker").start()
    }
}

object OplAppsManager {
    fun installApp(appName: String, elfPath: String, usbMountpoint: String): String? {
        return try {
            val elfFile = File(elfPath.trim())
            if (appName.isBlank() || !elfFile.exists() || !elfFile.isFile) {
                return "Invalid ELF file or app title."
            }
            val mpDir = File(usbMountpoint.trim())
            if (!mpDir.exists()) mpDir.mkdirs()
            val appsDir = File(mpDir, "APPS")
            val safeName = appName.filter { it.isLetterOrDigit() || it == ' ' || it == '_' || it == '-' }.trim().ifEmpty { "PS2App" }
            val targetDir = File(appsDir, safeName).apply { mkdirs() }
            val bootElf = File(targetDir, "boot.elf")
            elfFile.copyTo(bootElf, overwrite = true)
            File(targetDir, "title.cfg").writeText("title=$appName\nboot=boot.elf\n", Charsets.UTF_8)
            null
        } catch (e: Exception) {
            e.message ?: "Error installing ELF"
        }
    }
}

data class ArchiveSpaceReport(
    val predictedBytes: Long,
    val realBytes: Long?,
    val tempFreeBytes: Long,
    val destFreeBytes: Long,
    val tempOk: Boolean,
    val destOk: Boolean,
    val entriesCount: Int,
    val gamesFound: Int
)

class ArchiveInstallWorker(
    private val context: Context,
    private val archivePath: String,
    private val destPath: String,
    private val customName: String,
    private val autoSplitFat32: Boolean,
    private val autoCover: Boolean,
    private val onProgress: (Float) -> Unit,
    private val onStatus: (String) -> Unit,
    private val onSpace: (ArchiveSpaceReport) -> Unit,
    private val onDone: (Int) -> Unit,
    private val onError: (Throwable) -> Unit
) {
    private val mainHandler = Handler(Looper.getMainLooper())
    @Volatile
    private var cancelled = false

    fun cancel() {
        cancelled = true
    }

    companion object {
        private const val TEMP_MARGIN = 64L * 1024L * 1024L
        private const val DST_MARGIN = 16L * 1024L * 1024L
        private const val FAT32_LIMIT = 4294967295L

        private fun freeBytesAt(path: String): Long {
            return try {
                var p = File(path)
                while (!p.exists() && p.parentFile != null) p = p.parentFile!!
                val sf = StatFs(p.absolutePath)
                sf.availableBytes
            } catch (_: Exception) {
                0L
            }
        }

        fun inspectArchive(context: Context, archivePath: String, destPath: String): ArchiveSpaceReport {
            val f = File(archivePath)
            if (!f.exists() || !f.isFile || f.length() < 16L) {
                throw UserOperationalException("Selecione um arquivo compactado válido.")
            }
            val low = f.name.lowercase(Locale.ROOT)
            if (!low.endsWith(".zip")) {
                throw UserOperationalException(
                    "No Mobile, o extrator nativo suporta .ZIP diretamente. Para .7z/.RAR use o PS2Manager no PC."
                )
            }
            var totalUncomp = 0L
            var totalGames = 0L
            var count = 0
            var gamesCnt = 0
            ZipFile(f).use { zf ->
                val en = zf.entries()
                while (en.hasMoreElements()) {
                    val entry = en.nextElement()
                    if (entry.isDirectory) continue
                    count++
                    val sz = max(0L, entry.size)
                    totalUncomp += sz
                    val el = entry.name.lowercase(Locale.ROOT)
                    if (el.endsWith(".iso") || el.endsWith(".zso") || el.endsWith(".bin")) {
                        gamesCnt++
                        totalGames += sz
                    }
                }
            }
            if (totalUncomp <= 0L) totalUncomp = (f.length() * 14L) / 10L
            if (totalGames <= 0L) totalGames = totalUncomp

            val tempDir = File(context.cacheDir, "ps2m_arch_stage").apply { mkdirs() }
            val tempFree = freeBytesAt(tempDir.absolutePath)
            val dstFree = if (destPath.isNotBlank()) freeBytesAt(destPath) else 0L
            return ArchiveSpaceReport(
                predictedBytes = totalUncomp,
                realBytes = null,
                tempFreeBytes = tempFree,
                destFreeBytes = dstFree,
                tempOk = tempFree >= (totalUncomp + TEMP_MARGIN),
                destOk = if (destPath.isBlank()) true else dstFree >= (totalGames + DST_MARGIN),
                entriesCount = count,
                gamesFound = gamesCnt
            )
        }
    }

    fun start() {
        Thread({
            TransferLockManager.acquire("Extração e Instalação de Arquivo Compactado")
            val stageDir = File(context.cacheDir, "ps2m_arch_${System.currentTimeMillis()}")
            try {
                val throttled = throttleProgress(mainHandler, onProgress)
                mainHandler.post { onStatus("1/4 Verificando espaço antes de descompactar...") }
                val pre = inspectArchive(context, archivePath, destPath)
                mainHandler.post { onSpace(pre) }
                if (!pre.tempOk) {
                    throw UserOperationalException(
                        "Espaço insuficiente no armazenamento interno para extrair (${formatSize(pre.predictedBytes)} necessários, ${formatSize(pre.tempFreeBytes)} livres)."
                    )
                }
                if (!pre.destOk) {
                    throw UserOperationalException(
                        "Espaço insuficiente no destino antes da extração (${formatSize(pre.predictedBytes)} necessários, ${formatSize(pre.destFreeBytes)} livres)."
                    )
                }

                // Stage 2: Fast buffered extraction
                stageDir.mkdirs()
                mainHandler.post { onStatus("2/4 Descompactando arquivo...") }
                val buf = ByteArray(2 * 1024 * 1024)
                var written = 0L
                val denom = max(1L, pre.predictedBytes)
                val canonicalStage = stageDir.canonicalPath + File.separator

                ZipInputStream(BufferedInputStream(FileInputStream(archivePath), 1024 * 1024)).use { zis ->
                    while (true) {
                        if (cancelled) throw UserOperationalException("Operação cancelada pelo usuário.")
                        val entry = zis.nextEntry ?: break
                        if (entry.isDirectory) continue
                        val outFile = File(stageDir, entry.name.replace('\\', '/').trimStart('/'))
                        if (!outFile.canonicalPath.startsWith(canonicalStage)) continue
                        outFile.parentFile?.mkdirs()
                        BufferedOutputStream(FileOutputStream(outFile), 1024 * 1024).use { bos ->
                            while (true) {
                                if (cancelled) throw UserOperationalException("Operação cancelada pelo usuário.")
                                val n = zis.read(buf)
                                if (n <= 0) break
                                bos.write(buf, 0, n)
                                written += n
                                throttled(0.05f + 0.45f * min(1f, written.toFloat() / denom.toFloat()))
                            }
                        }
                    }
                }

                // Stage 3: Post-extraction real size & destination free-space re-verification
                mainHandler.post { onStatus("3/4 Re-verificando tamanho real e espaço no destino...") }
                val games = stageDir.walkTopDown().filter { f ->
                    f.isFile && f.length() >= 2048L && (
                        f.name.endsWith(".iso", true) || f.name.endsWith(".zso", true)
                    )
                }.toList()
                if (games.isEmpty()) {
                    throw UserOperationalException("Nenhum jogo (.ISO ou .ZSO) encontrado dentro do arquivo.")
                }

                val realBytes = games.sumOf { it.length() }
                val freshTemp = freeBytesAt(stageDir.absolutePath)
                val freshDst = freeBytesAt(destPath)
                val dstOk = freshDst >= (realBytes + DST_MARGIN)
                mainHandler.post {
                    onSpace(
                        ArchiveSpaceReport(
                            predictedBytes = pre.predictedBytes,
                            realBytes = realBytes,
                            tempFreeBytes = freshTemp,
                            destFreeBytes = freshDst,
                            tempOk = true,
                            destOk = dstOk,
                            entriesCount = pre.entriesCount,
                            gamesFound = games.size
                        )
                    )
                }
                if (!dstOk) {
                    throw UserOperationalException(
                        "Espaço insuficiente no destino após extrair (${formatSize(realBytes)} reais, ${formatSize(freshDst)} livres)."
                    )
                }

                // Stage 4: Transfer extracted games to OPL destination
                val dstDir = File(destPath).apply { mkdirs() }
                DriveManager.createOplStructure(dstDir.absolutePath)
                var copiedAll = 0L
                val totalCopy = max(1L, realBytes)

                for ((idx, g) in games.withIndex()) {
                    if (cancelled) throw UserOperationalException("Operação cancelada pelo usuário.")
                    val gSize = g.length()
                    val gExt = "." + g.extension.lowercase(Locale.ROOT)
                    val gId = GameAnalyzer.extractGameId(g.absolutePath)
                    val oplId = if (gId != "Unknown") ArtScraperWorker.formatOplId(gId) else ""
                    val title = if (customName.isNotBlank() && games.size == 1) customName else GameAnalyzer.cleanDisplayTitle(g.name)
                    val safeTitle = title.filter { it.isLetterOrDigit() || it in " _-" }.trim().take(32).ifEmpty { "PS2Game" }

                    if (autoSplitFat32 && gSize > FAT32_LIMIT && gExt == ".iso") {
                        mainHandler.post { onStatus("4/4 Dividindo > 4 GB (USBUtil) [${idx + 1}/${games.size}]: $safeTitle...") }
                        val baseCopied = copiedAll
                        USBUtilWorker.splitSync(g.absolutePath, dstDir.absolutePath, safeTitle) { v ->
                            throttled(0.52f + 0.45f * min(1f, (baseCopied + (gSize * v).toLong()).toFloat() / totalCopy.toFloat()))
                        }
                        copiedAll += gSize
                    } else {
                        val sub = if (gSize < 700L * 1024L * 1024L) "CD" else "DVD"
                        val outDir = File(dstDir, sub).apply { mkdirs() }
                        val finalName = if (oplId.isNotBlank()) "$oplId.$safeTitle$gExt" else "$safeTitle$gExt"
                        val outF = File(outDir, finalName)
                        mainHandler.post { onStatus("4/4 Enviando para $sub/ [${idx + 1}/${games.size}]: $finalName...") }
                        BufferedInputStream(FileInputStream(g), 1024 * 1024).use { fin ->
                            BufferedOutputStream(FileOutputStream(outF), 1024 * 1024).use { fout ->
                                while (true) {
                                    if (cancelled) throw UserOperationalException("Operação cancelada pelo usuário.")
                                    val n = fin.read(buf)
                                    if (n <= 0) break
                                    fout.write(buf, 0, n)
                                    copiedAll += n
                                    throttled(0.52f + 0.45f * min(1f, copiedAll.toFloat() / totalCopy.toFloat()))
                                }
                            }
                        }
                    }

                    if (autoCover && gId != "Unknown") {
                        try {
                            ArtScraperWorker.downloadSingleArt(dstDir.absolutePath, gId)
                        } catch (_: Exception) {
                        }
                    }
                }

                throttled(1f)
                mainHandler.post { onDone(games.size) }
            } catch (ex: Throwable) {
                mainHandler.post { onError(ex) }
            } finally {
                try {
                    stageDir.deleteRecursively()
                } catch (_: Exception) {
                }
                TransferLockManager.release()
            }
        }, "PS2-ArchiveInstall").start()
    }
}
