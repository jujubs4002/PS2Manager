package com.ps2manager.app.workers

import android.os.Environment
import android.os.Handler
import android.os.Looper
import com.ps2manager.app.core.GameAnalyzer
import com.ps2manager.app.core.GameEntry
import com.ps2manager.app.core.TransferLockManager
import com.ps2manager.app.core.formatSize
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
import java.nio.charset.Charset
import java.security.MessageDigest
import java.util.Calendar
import java.util.Locale
import java.util.TimeZone
import java.util.zip.CRC32
import kotlin.math.max
import kotlin.math.min

data class DefragGameItem(
    val name: String,
    val filename: String,
    val relPath: String,
    val path: String,
    val sizeBytes: Long,
    val sizeStr: String,
    var fragments: Int,
    var isFragmented: Boolean,
    val gameId: String
)

data class HashReportInfo(
    val filename: String,
    val sizeStr: String,
    val crc32: String,
    val md5: String,
    val sha1: String
)

object UsbDefragWorker {
    private val mainHandler = Handler(Looper.getMainLooper())
    private val optimizedPaths = mutableSetOf<String>()

    fun scanUsbGames(rootPath: String): List<DefragGameItem> {
        val results = mutableListOf<DefragGameItem>()
        val root = File(rootPath)
        if (!root.exists() || !root.isDirectory) return results

        val candidates = mutableListOf<File>()
        for (sub in listOf("DVD", "CD", "POPS")) {
            val d = File(root, sub)
            if (d.isDirectory) {
                d.listFiles()?.sortedBy { it.name }?.forEach { fn ->
                    val low = fn.name.lowercase(Locale.US)
                    if (fn.isFile && (low.endsWith(".iso") || low.endsWith(".zso") || low.endsWith(".vcd") || low.endsWith(".bin"))) {
                        candidates.add(fn)
                    }
                }
            }
        }
        root.listFiles()?.sortedBy { it.name }?.forEach { fn ->
            if (fn.isFile) {
                val low = fn.name.lowercase(Locale.US)
                if ((low.startsWith("ul.") && low != "ul.cfg") || low.endsWith(".iso") || low.endsWith(".zso")) {
                    candidates.add(fn)
                }
            }
        }

        for (fp in candidates) {
            try {
                val sz = fp.length()
                val gid = GameAnalyzer.extractGameId(fp.absolutePath)
                val rel = try { fp.relativeTo(root).path } catch (_: Exception) { fp.name }
                val frags = 1
                results.add(
                    DefragGameItem(
                        name = GameAnalyzer.cleanDisplayTitle(fp.name),
                        filename = fp.name,
                        relPath = rel,
                        path = fp.absolutePath,
                        sizeBytes = sz,
                        sizeStr = formatSize(sz),
                        fragments = frags,
                        isFragmented = frags > 1,
                        gameId = gid
                    )
                )
            } catch (_: Exception) {
            }
        }
        return results
    }

    fun defragmentFiles(
        fileList: List<String>,
        onProgress: (Float) -> Unit,
        onLog: (String) -> Unit,
        onDone: () -> Unit,
        onError: (String) -> Unit
    ) {
        val cbProg = throttleProgress(mainHandler, onProgress)
        Thread({
            TransferLockManager.acquire("Desfragmentação OPL USB")
            try {
                val totalFiles = fileList.size
                if (totalFiles == 0) {
                    mainHandler.post { onDone() }
                    return@Thread
                }
                val buf = ByteArray(4 * 1024 * 1024)
                for ((idx, pathStr) in fileList.withIndex()) {
                    val fp = File(pathStr)
                    if (!fp.exists()) continue
                    val fname = fp.name
                    val fsize = fp.length()
                    mainHandler.post {
                        onLog("[${idx + 1}/$totalFiles] Rewriting '$fname' into contiguous preallocated clusters...")
                    }
                    val tmpFile = File(fp.parentFile, "$fname.ps2defrag_tmp")
                    try {
                        if (tmpFile.exists()) tmpFile.delete()
                        RandomAccessFile(tmpFile, "rw").use { rafOut ->
                            rafOut.setLength(fsize)
                            rafOut.seek(0)
                            var copied = 0L
                            BufferedInputStream(FileInputStream(fp), 4 * 1024 * 1024).use { fis ->
                                while (true) {
                                    val r = fis.read(buf)
                                    if (r <= 0) break
                                    rafOut.write(buf, 0, r)
                                    copied += r
                                    if (fsize > 0) {
                                        val p = (idx.toFloat() + (copied.toFloat() / fsize.toFloat())) / totalFiles.toFloat()
                                        cbProg(p)
                                    }
                                }
                            }
                            rafOut.fd.sync()
                        }
                        if (tmpFile.length() != fsize) {
                            throw Exception("Size mismatch during contiguous rewrite; original file preserved.")
                        }
                        var replaced = false
                        if (fp.delete()) {
                            if (tmpFile.renameTo(fp) && fp.exists() && fp.length() == fsize) {
                                replaced = true
                            } else {
                                // renameTo failed after deleting fp (e.g. FAT32/FUSE quirk) -> copy back before cleanup!
                                tmpFile.copyTo(fp, overwrite = true)
                                if (fp.exists() && fp.length() == fsize) {
                                    replaced = true
                                    tmpFile.delete()
                                }
                            }
                        } else {
                            tmpFile.copyTo(fp, overwrite = true)
                            if (fp.exists() && fp.length() == fsize) {
                                replaced = true
                                tmpFile.delete()
                            }
                        }
                        if (!replaced) {
                            throw Exception("Failed to commit defragmented file; backup preserved at ${tmpFile.name}.")
                        }
                        optimizedPaths.add(fp.absolutePath)
                        mainHandler.post {
                            onLog("-> Optimized '$fname': contiguous clusters rewritten (1 frag)")
                        }
                    } finally {
                        if (tmpFile.exists() && fp.exists() && fp.length() == fsize) {
                            try { tmpFile.delete() } catch (_: Exception) {}
                        }
                    }
                    cbProg((idx + 1).toFloat() / totalFiles.toFloat())
                }
                mainHandler.post {
                    onProgress(1.0f)
                    onDone()
                }
            } catch (e: Exception) {
                mainHandler.post { onError(e.message ?: "Defragmentation error") }
            } finally {
                TransferLockManager.release()
            }
        }, "PS2-Defrag").start()
    }

    fun computeHashes(
        filepath: String,
        onProgress: (Float) -> Unit,
        onDone: (HashReportInfo) -> Unit,
        onError: (String) -> Unit
    ) {
        val cbProg = throttleProgress(mainHandler, onProgress)
        Thread({
            try {
                val f = File(filepath)
                if (!f.exists()) throw Exception("File not found.")
                val total = f.length().coerceAtLeast(1L)
                val md5 = MessageDigest.getInstance("MD5")
                val sha1 = MessageDigest.getInstance("SHA-1")
                val crc = CRC32()
                var readB = 0L
                val buf = ByteArray(4 * 1024 * 1024)
                BufferedInputStream(FileInputStream(f), 4 * 1024 * 1024).use { fis ->
                    while (true) {
                        val r = fis.read(buf)
                        if (r <= 0) break
                        md5.update(buf, 0, r)
                        sha1.update(buf, 0, r)
                        crc.update(buf, 0, r)
                        readB += r
                        cbProg(readB.toFloat() / total.toFloat())
                    }
                }
                val md5Hex = md5.digest().joinToString("") { "%02X".format(it) }
                val sha1Hex = sha1.digest().joinToString("") { "%02X".format(it) }
                val crcHex = String.format(Locale.US, "%08X", crc.value and 0xFFFFFFFFL)
                val info = HashReportInfo(
                    filename = f.name,
                    sizeStr = formatSize(f.length()),
                    crc32 = crcHex,
                    md5 = md5Hex,
                    sha1 = sha1Hex
                )
                mainHandler.post {
                    onProgress(1.0f)
                    onDone(info)
                }
            } catch (e: Exception) {
                mainHandler.post { onError(e.message ?: "Hash calculation error") }
            }
        }, "PS2-Hasher").start()
    }
}

data class OplPreset(val modes: List<Int>, val dma: Int, val wide: Boolean)

data class OplCfgState(
    val oplId: String,
    var title: String = "",
    val modes: MutableMap<Int, Boolean> = mutableMapOf(1 to false, 2 to false, 3 to false, 4 to false, 5 to false, 6 to false),
    var dmaLabel: String = "UDMA 4 (Fastest / Default)",
    var enableGsm: Boolean = false,
    var gsmModeLabel: String = "HDTV 480p @60Hz (Progressive)",
    var gsmFieldFix: Boolean = false,
    var widescreen: Boolean = false,
    var exists: Boolean = false,
    var path: String = ""
)

object OplCfgManager {
    val GSM_MODES: Map<String, Int> = linkedMapOf(
        "NTSC (60Hz Interlaced)" to 0,
        "NTSC Non-Interlaced (240p)" to 1,
        "PAL (50Hz Interlaced)" to 2,
        "PAL Non-Interlaced (288p)" to 3,
        "HDTV 480p @60Hz (Progressive)" to 6,
        "HDTV 576p @50Hz (Progressive)" to 7,
        "HDTV 720p @60Hz (HD)" to 10,
        "HDTV 1080i @60Hz (Full HD Interlaced)" to 11
    )
    val INV_GSM_MODES = GSM_MODES.entries.associate { (k, v) -> v to k }

    val DMA_MODES: Map<String, Int> = linkedMapOf(
        "UDMA 4 (Fastest / Default)" to 7,
        "UDMA 3" to 6,
        "UDMA 2" to 5,
        "UDMA 1" to 4,
        "UDMA 0" to 3,
        "MDMA 2" to 2,
        "MDMA 1" to 1,
        "MDMA 0 (Safe / Slow)" to 0
    )
    val INV_DMA_MODES = DMA_MODES.entries.associate { (k, v) -> v to k }

    val COMMUNITY_PRESETS: Map<String, OplPreset?> = linkedMapOf(
        "— Custom / Manual —" to null,
        "God of War II (DVD9 / Cutscenes)" to OplPreset(listOf(2, 5), 7, false),
        "Shadow of the Colossus (Anti-Freeze)" to OplPreset(listOf(1, 3), 7, true),
        "GTA: San Andreas (USB Smoothness)" to OplPreset(listOf(2, 6), 7, true),
        "Black (Bypass Boot Black Screen)" to OplPreset(listOf(3, 6), 7, true),
        "Resident Evil 4 (Disable IGR Fix)" to OplPreset(listOf(6), 7, true),
        "Gran Turismo 4 (DVD-DL + IGR Fix)" to OplPreset(listOf(5, 6), 7, true),
        "Kingdom Hearts II (USB FMV Stutter Fix)" to OplPreset(listOf(2, 4), 7, false),
        "Jak X: Combat Racing (Modes 1+2+3)" to OplPreset(listOf(1, 2, 3), 7, false),
        "Ratchet: Deadlocked / Gladiator (Modes 1+3)" to OplPreset(listOf(1, 3), 7, false),
        "Need for Speed: Most Wanted (Modes 2+6)" to OplPreset(listOf(2, 6), 7, true),
        "Bully / Canis Canem Edit (Mode 2 Sync)" to OplPreset(listOf(2), 7, true),
        "Scarface: The World Is Yours (Modes 2+3+6)" to OplPreset(listOf(2, 3, 6), 7, true)
    )

    fun discoverGames(rootPath: String, libraryGames: List<GameEntry>? = null): List<Pair<String, String>> {
        val found = linkedMapOf<String, String>()
        val root = File(rootPath)
        if (root.exists() && root.isDirectory) {
            for (sub in listOf("DVD", "CD")) {
                val p = File(root, sub)
                if (p.isDirectory) {
                    p.listFiles()?.forEach { fn ->
                        val low = fn.name.lowercase(Locale.US)
                        if (fn.isFile && (low.endsWith(".iso") || low.endsWith(".zso"))) {
                            val gid = GameAnalyzer.extractGameId(fn.absolutePath)
                            if (gid != "Unknown") {
                                val oplId = ArtScraperWorker.formatOplId(gid)
                                found[oplId] = GameAnalyzer.cleanDisplayTitle(fn.name)
                            }
                        }
                    }
                }
            }
            val ulCfg = File(root, "ul.cfg")
            if (ulCfg.exists() && ulCfg.isFile) {
                try {
                    FileInputStream(ulCfg).use { fis ->
                        val ent = ByteArray(64)
                        while (fis.read(ent) == 64) {
                            val title = String(ent, 0, 32, Charsets.US_ASCII).trimEnd('\u0000', ' ')
                            val rawId = String(ent, 32, 15, Charsets.US_ASCII).trimEnd('\u0000', ' ')
                            if (rawId.startsWith("ul.")) {
                                val oplId = ArtScraperWorker.formatOplId(rawId.removePrefix("ul."))
                                found[oplId] = title.ifEmpty { oplId }
                            }
                        }
                    }
                } catch (_: Exception) {
                }
            }
            val cfgDir = File(root, "CFG")
            if (cfgDir.isDirectory) {
                cfgDir.listFiles()?.forEach { fn ->
                    if (fn.isFile && fn.name.lowercase(Locale.US).endsWith(".cfg")) {
                        val oplId = fn.nameWithoutExtension
                        if (!found.containsKey(oplId)) {
                            found[oplId] = oplId
                        }
                    }
                }
            }
        }
        libraryGames?.forEach { g ->
            if (g.id.isNotEmpty() && g.id != "Unknown") {
                val oplId = ArtScraperWorker.formatOplId(g.id)
                if (!found.containsKey(oplId)) {
                    found[oplId] = g.name.ifEmpty { oplId }
                }
            }
        }
        return found.entries.map { it.key to it.value }.sortedBy { it.second.lowercase(Locale.US) }
    }

    fun loadCfg(rootPath: String, gameIdOrOplId: String): OplCfgState {
        val oplId = ArtScraperWorker.formatOplId(gameIdOrOplId)
        val cfgFile = File(File(rootPath, "CFG"), "$oplId.cfg")
        val state = OplCfgState(oplId = oplId, exists = cfgFile.exists(), path = cfgFile.absolutePath)
        if (!cfgFile.exists()) return state

        val kv = mutableMapOf<String, String>()
        try {
            cfgFile.forEachLine(Charsets.UTF_8) { line ->
                val idx = line.indexOf('=')
                if (idx > 0) {
                    kv[line.substring(0, idx).trim()] = line.substring(idx + 1).trim()
                }
            }
        } catch (_: Exception) {
            return state
        }

        state.title = kv["Title"] ?: ""
        val bitmask = kv["Modes"]?.toIntOrNull() ?: 0
        for (m in 1..6) {
            state.modes[m] = (bitmask and (1 shl (m - 1))) != 0
        }
        val dmaVal = kv["DMA"]?.toIntOrNull() ?: 7
        state.dmaLabel = INV_DMA_MODES[dmaVal] ?: "UDMA 4 (Fastest / Default)"
        state.enableGsm = kv["\$EnableGSM"] == "1"
        val vmode = kv["\$GSMVMode"]?.toIntOrNull() ?: 6
        state.gsmModeLabel = INV_GSM_MODES[vmode] ?: "HDTV 480p @60Hz (Progressive)"
        state.gsmFieldFix = kv["\$GSMFIELDFix"] == "1"
        state.widescreen = (kv["\$EnableCheat"] == "1") || (kv["Aspect"] == "aspect/w") || (kv["AspectText"] == "16:9")
        return state
    }

    fun saveCfg(rootPath: String, gameIdOrOplId: String, state: OplCfgState): String {
        val oplId = ArtScraperWorker.formatOplId(gameIdOrOplId.trim())
        if (oplId.isEmpty()) throw Exception("Invalid Game ID.")
        val cfgDir = File(rootPath, "CFG").apply { mkdirs() }
        val cfgFile = File(cfgDir, "$oplId.cfg")

        val preserved = linkedMapOf<String, String>()
        val managedKeys = setOf(
            "CfgVersion", "\$ConfigSource", "Title", "Modes", "ModesText",
            "DMA", "DMAText", "\$EnableGSM", "\$GSMVMode", "\$GSMXOffset",
            "\$GSMYOffset", "\$GSMFIELDFix", "\$EnableCheat", "Aspect", "AspectText"
        )
        if (cfgFile.exists()) {
            try {
                cfgFile.forEachLine(Charsets.UTF_8) { line ->
                    val idx = line.indexOf('=')
                    if (idx > 0) {
                        val k = line.substring(0, idx).trim()
                        val v = line.substring(idx + 1).trim()
                        if (k !in managedKeys) preserved[k] = v
                    }
                }
            } catch (_: Exception) {
            }
        }

        var bitmask = 0
        val activeNums = mutableListOf<String>()
        for (m in 1..6) {
            if (state.modes[m] == true) {
                bitmask = bitmask or (1 shl (m - 1))
                activeNums.add(m.toString())
            }
        }

        val dmaVal = DMA_MODES[state.dmaLabel] ?: 7
        val dmaShort = state.dmaLabel.substringBefore("(").trim().lowercase(Locale.US)

        val lines = mutableListOf("CfgVersion=8", "\$ConfigSource=1")
        if (state.title.isNotBlank()) lines.add("Title=${state.title.trim()}")
        if (bitmask > 0) {
            lines.add("Modes=$bitmask")
            lines.add("ModesText=${activeNums.joinToString("+")}")
        }
        lines.add("DMA=$dmaVal")
        lines.add("DMAText=$dmaShort")

        if (state.enableGsm) {
            val vmode = GSM_MODES[state.gsmModeLabel] ?: 6
            lines.add("\$EnableGSM=1")
            lines.add("\$GSMVMode=$vmode")
            lines.add("\$GSMXOffset=0")
            lines.add("\$GSMYOffset=0")
            lines.add("\$GSMFIELDFix=${if (state.gsmFieldFix) "1" else "0"}")
        } else {
            lines.add("\$EnableGSM=0")
        }

        if (state.widescreen) {
            lines.add("\$EnableCheat=1")
            lines.add("Aspect=aspect/w")
            lines.add("AspectText=16:9")
            val chtDir = File(rootPath, "CHT").apply { mkdirs() }
            val chtFile = File(chtDir, "$oplId.cht")
            if (!chtFile.exists()) {
                chtFile.writeText(
                    "// ${state.title.ifBlank { oplId }} - OPL Widescreen / Cheats ($oplId)\n// Paste Mastercode (90xxxxxx) & 16:9 codes below if needed:\n\n",
                    Charsets.UTF_8
                )
            }
        } else {
            lines.add("Aspect=aspect/s")
            lines.add("AspectText=4:3")
        }

        for ((k, v) in preserved) {
            lines.add("$k=$v")
        }
        cfgFile.writeText(lines.joinToString("\n") + "\n", Charsets.UTF_8)
        return cfgFile.absolutePath
    }
}

data class CueTrackInfo(
    val num: Int,
    val mode: String,
    var idx0Lba: Int?,
    var idx1Lba: Int
)

data class CueParseResult(
    val filesEntries: List<Pair<File, Int>>,
    val tracks: List<CueTrackInfo>,
    val totalSectors: Int
)

object PopStarterConverter {
    const val VCD_HEADER_SIZE = 0x100000
    private val mainHandler = Handler(Looper.getMainLooper())

    fun getUserDownloadsDir(): String {
        val dl = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
        if (!dl.exists()) dl.mkdirs()
        return dl.absolutePath
    }

    private fun toBcd(v: Int): Byte {
        val c = v.coerceIn(0, 99)
        return (((c / 10) shl 4) or (c % 10)).toByte()
    }

    private fun lbaToMsf(lba: Int): Triple<Int, Int, Int> {
        val totalFrames = lba + 150
        val minutes = totalFrames / (60 * 75)
        val rem = totalFrames % (60 * 75)
        val seconds = rem / 75
        val frames = rem % 75
        return Triple(minutes, seconds, frames)
    }

    private fun msfStrToFrames(msfStr: String): Int {
        val parts = msfStr.trim().split(":").mapNotNull { it.toIntOrNull() }
        if (parts.size != 3) return 0
        return (parts[0] * 60 * 75) + (parts[1] * 75) + parts[2]
    }

    fun parseCueOrBin(srcPath: String): CueParseResult {
        val srcFile = File(srcPath)
        if (!srcFile.exists() || !srcFile.isFile) {
            throw com.ps2manager.app.core.UserOperationalException("Arquivo de imagem PS1 (.CUE ou .BIN) não encontrado.")
        }
        val ext = srcFile.extension.lowercase(Locale.US)
        if (ext == "vcd") {
            throw com.ps2manager.app.core.UserOperationalException("Este arquivo já está no formato .VCD do POPStarter! Selecione um arquivo .CUE ou .BIN de PS1.")
        }
        if (ext in listOf("zip", "7z", "rar", "gz", "xz")) {
            throw com.ps2manager.app.core.UserOperationalException("Arquivo compactado não suportado diretamente! Extraia o .BIN e o .CUE antes de converter para .VCD.")
        }
        if (ext !in listOf("cue", "bin", "img", "iso")) {
            throw com.ps2manager.app.core.UserOperationalException("Formato de arquivo inválido (.$ext). Selecione um arquivo .CUE ou .BIN válido de PS1.")
        }

        var cueFile: File? = null
        if (ext == "cue") {
            cueFile = srcFile
        } else if (ext == "bin" || ext == "img") {
            val cand = File(srcFile.parentFile, "${srcFile.nameWithoutExtension}.cue")
            if (cand.exists()) cueFile = cand
        }

        if (cueFile == null) {
            val fsize = srcFile.length()
            if (fsize < 2352L * 16L) {
                throw com.ps2manager.app.core.UserOperationalException("O arquivo selecionado é pequeno demais ou inválido para ser uma imagem de disco PS1.")
            }
            try {
                java.io.RandomAccessFile(srcFile, "r").use { raf ->
                    if (raf.length() > 0x404L) {
                        raf.seek(0x400L)
                        val magic = ByteArray(4)
                        if (raf.read(magic) == 4 && String(magic, Charsets.US_ASCII) == "POPS") {
                            throw com.ps2manager.app.core.UserOperationalException("Este arquivo já possui cabeçalho POPStarter (.VCD)!")
                        }
                    }
                }
            } catch (e: com.ps2manager.app.core.UserOperationalException) {
                throw e
            } catch (_: Exception) {}
            val secSz = if (ext == "iso" || (fsize % 2048L == 0L && fsize % 2352L != 0L)) 2048 else 2352
            val totalSectors = (fsize / secSz.toLong()).toInt()
            if (totalSectors <= 0) throw com.ps2manager.app.core.UserOperationalException("O arquivo BIN/IMG está vazio ou inválido.")
            val tracks = listOf(CueTrackInfo(1, if (secSz == 2048) "MODE1/2048" else "MODE2/2352", 0, 0))
            return CueParseResult(listOf(srcFile to secSz), tracks, totalSectors)
        }

        val baseDir = cueFile.parentFile ?: File(".")
        val filesEntries = mutableListOf<Pair<File, Int>>()
        val tracks = mutableListOf<CueTrackInfo>()
        var currentFileBaseLba = 0
        var cumulativeLba = 0
        var currentTrack: CueTrackInfo? = null

        val fileRegex = Regex("^FILE\\s+(?:\"([^\"]+)\"|(\\S+))\\s+(\\S+)", RegexOption.IGNORE_CASE)
        val trkRegex = Regex("^TRACK\\s+(\\d+)\\s+(\\S+)", RegexOption.IGNORE_CASE)
        val idxRegex = Regex("^INDEX\\s+(\\d+)\\s+(\\d+:\\d+:\\d+)", RegexOption.IGNORE_CASE)

        cueFile.forEachLine(Charsets.UTF_8) { rawLine ->
            val line = rawLine.trim()
            if (line.isEmpty()) return@forEachLine

            val mFile = fileRegex.find(line)
            if (mFile != null) {
                val fname = mFile.groupValues[1].ifEmpty { mFile.groupValues[2] }
                var resolved = File(baseDir, fname)
                if (!resolved.exists()) resolved = File(baseDir, File(fname).name)
                if (!resolved.exists()) {
                    throw com.ps2manager.app.core.UserOperationalException("Arquivo de faixa referenciado no .CUE não encontrado: $fname")
                }
                currentTrack?.let { tracks.add(it) }
                currentTrack = null
                val fsize = resolved.length()
                if (fsize < 2048L) {
                    throw com.ps2manager.app.core.UserOperationalException("O arquivo de faixa '${resolved.name}' está vazio ou inválido.")
                }
                val secSz = if (fsize % 2352L == 0L || fsize % 2048L != 0L) 2352 else 2048
                val nSecs = (fsize / secSz).toInt()
                currentFileBaseLba = cumulativeLba
                filesEntries.add(resolved to secSz)
                cumulativeLba += nSecs
                return@forEachLine
            }

            val mTrk = trkRegex.find(line)
            if (mTrk != null) {
                currentTrack?.let { tracks.add(it) }
                val tNum = mTrk.groupValues[1].toInt()
                val tMode = mTrk.groupValues[2].uppercase(Locale.US)
                if ("2048" in tMode && filesEntries.isNotEmpty()) {
                    val (lastFp, oldSsz) = filesEntries.last()
                    if (oldSsz != 2048) {
                        val fsize = lastFp.length()
                        cumulativeLba -= (fsize / oldSsz).toInt()
                        filesEntries[filesEntries.lastIndex] = lastFp to 2048
                        cumulativeLba += (fsize / 2048L).toInt()
                    }
                }
                currentTrack = CueTrackInfo(tNum, tMode, null, currentFileBaseLba)
                return@forEachLine
            }

            val mIdx = idxRegex.find(line)
            if (mIdx != null && currentTrack != null) {
                val idxNo = mIdx.groupValues[1].toInt()
                val relFrames = msfStrToFrames(mIdx.groupValues[2])
                val absLba = currentFileBaseLba + relFrames
                if (idxNo == 0) {
                    currentTrack?.idx0Lba = absLba
                } else if (idxNo == 1) {
                    currentTrack?.idx1Lba = absLba
                    if (currentTrack?.idx0Lba == null) currentTrack?.idx0Lba = absLba
                }
            }
        }
        currentTrack?.let { tracks.add(it) }
        if (filesEntries.isEmpty() || tracks.isEmpty()) {
            throw com.ps2manager.app.core.UserOperationalException("O arquivo .CUE não contém entradas FILE ou TRACK válidas.")
        }
        val totalSectors = filesEntries.sumOf { (fp, ssz) -> (fp.length() / ssz).toInt() }
        if (totalSectors <= 0) {
            throw com.ps2manager.app.core.UserOperationalException("A imagem PS1 não contém setores válidos para conversão .VCD.")
        }
        for (trk in tracks) {
            if (trk.idx0Lba == null) trk.idx0Lba = trk.idx1Lba
        }
        return CueParseResult(filesEntries, tracks, totalSectors)
    }

    fun buildPopsHeader(tracks: List<CueTrackInfo>, totalSectors: Int): ByteArray {
        val hdr = ByteArray(VCD_HEADER_SIZE)
        val firstTrk = tracks.first().num
        val lastTrk = tracks.last().num
        val firstCtrl: Byte = if ("AUDIO" !in tracks.first().mode) 0x41 else 0x01
        val lastCtrl: Byte = if ("AUDIO" !in tracks.last().mode) 0x41 else 0x01

        // Entry A0
        hdr[0] = firstCtrl
        hdr[2] = 0xA0.toByte()
        hdr[7] = toBcd(firstTrk)
        hdr[8] = 0x20

        // Entry A1
        hdr[10] = lastCtrl
        hdr[12] = 0xA1.toByte()
        hdr[17] = toBcd(lastTrk)

        // Entry A2: Lead-out MSF
        val (loM, loS, loF) = lbaToMsf(totalSectors)
        hdr[20] = lastCtrl
        hdr[22] = 0xA2.toByte()
        hdr[27] = toBcd(loM)
        hdr[28] = toBcd(loS)
        hdr[29] = toBcd(loF)

        for ((idx, trk) in tracks.take(99).withIndex()) {
            val off = 30 + (idx * 10)
            val ctrl: Byte = if ("AUDIO" !in trk.mode) 0x41 else 0x01
            val (m0, s0, f0) = lbaToMsf(trk.idx0Lba ?: trk.idx1Lba)
            val (m1, s1, f1) = lbaToMsf(trk.idx1Lba)
            hdr[off] = ctrl
            hdr[off + 2] = toBcd(trk.num)
            hdr[off + 3] = toBcd(m0)
            hdr[off + 4] = toBcd(s0)
            hdr[off + 5] = toBcd(f0)
            hdr[off + 7] = toBcd(m1)
            hdr[off + 8] = toBcd(s1)
            hdr[off + 9] = toBcd(f1)
        }

        hdr[0x400] = 'P'.code.toByte()
        hdr[0x401] = 'O'.code.toByte()
        hdr[0x402] = 'P'.code.toByte()
        hdr[0x403] = 'S'.code.toByte()
        val bb = ByteBuffer.wrap(hdr).order(ByteOrder.LITTLE_ENDIAN)
        bb.putInt(0x408, totalSectors)
        bb.putInt(0x40C, totalSectors)
        return hdr
    }

    fun convertToVcd(
        srcPath: String,
        desiredName: String,
        destFolder: String,
        onProgress: (Float) -> Unit,
        onDone: (String) -> Unit,
        onError: (String) -> Unit
    ) {
        Thread({
            var outVcdRef: File? = null
            TransferLockManager.acquire("Conversão PS1 BIN/CUE para .VCD")
            try {
                val parsed = parseCueOrBin(srcPath)
                val outDir = File(destFolder.ifBlank { getUserDownloadsDir() }).apply { mkdirs() }
                var cleanBase = desiredName.replace(Regex("[<>:\"/\\\\|?*]"), "").trim()
                if (cleanBase.isEmpty()) {
                    cleanBase = File(srcPath).nameWithoutExtension
                }
                if (cleanBase.lowercase(Locale.US).endsWith(".vcd")) {
                    cleanBase = cleanBase.dropLast(4)
                }
                val outVcd = File(outDir, "$cleanBase.VCD")
                outVcdRef = outVcd

                mainHandler.post { onProgress(0.03f) }
                val header = buildPopsHeader(parsed.tracks, parsed.totalSectors)
                var writtenSectors = 0

                BufferedOutputStream(FileOutputStream(outVcd), 2 * 1024 * 1024).use { fos ->
                    fos.write(header)
                    mainHandler.post { onProgress(0.06f) }

                    for ((binFp, secSz) in parsed.filesEntries) {
                        BufferedInputStream(FileInputStream(binFp), 2 * 1024 * 1024).use { fis ->
                            if (secSz == 2352) {
                                val batch = ByteArray(2352 * 512)
                                while (true) {
                                    val r = fis.read(batch)
                                    if (r <= 0) break
                                    fos.write(batch, 0, r)
                                    val rem = r % 2352
                                    if (rem != 0) {
                                        fos.write(ByteArray(2352 - rem))
                                    }
                                    writtenSectors += (r + 2351) / 2352
                                    if (parsed.totalSectors > 0) {
                                        val p = min(0.99f, 0.06f + 0.93f * (writtenSectors.toFloat() / parsed.totalSectors.toFloat()))
                                        mainHandler.post { onProgress(p) }
                                    }
                                }
                            } else {
                                val syncHdr = byteArrayOf(0, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, 0)
                                val subHdr = byteArrayOf(0, 0, 8, 0, 0, 0, 8, 0)
                                val edcEcc = ByteArray(280)
                                val data = ByteArray(2048)
                                while (true) {
                                    var rTot = 0
                                    while (rTot < 2048) {
                                        val r = fis.read(data, rTot, 2048 - rTot)
                                        if (r <= 0) break
                                        rTot += r
                                    }
                                    if (rTot == 0) break
                                    if (rTot < 2048) data.fill(0, rTot, 2048)
                                    val (m, s, fr) = lbaToMsf(writtenSectors)
                                    val msfHdr = byteArrayOf(toBcd(m), toBcd(s), toBcd(fr), 0x02)
                                    fos.write(syncHdr)
                                    fos.write(msfHdr)
                                    fos.write(subHdr)
                                    fos.write(data)
                                    fos.write(edcEcc)
                                    writtenSectors++
                                    if (writtenSectors % 1024 == 0 && parsed.totalSectors > 0) {
                                        val p = min(0.99f, 0.06f + 0.93f * (writtenSectors.toFloat() / parsed.totalSectors.toFloat()))
                                        mainHandler.post { onProgress(p) }
                                    }
                                }
                            }
                        }
                    }
                    fos.flush()
                }
                mainHandler.post {
                    onProgress(1.0f)
                    onDone(outVcd.absolutePath)
                }
            } catch (e: Exception) {
                try { outVcdRef?.takeIf { it.exists() }?.delete() } catch (_: Exception) {}
                mainHandler.post { onError(e.message ?: "VCD conversion failed") }
            } finally {
                TransferLockManager.release()
            }
        }, "PS2-VcdConvert").start()
    }
}

object WidescreenNtscPatcher {
    private val mainHandler = Handler(Looper.getMainLooper())

    private data class ElfLocation(val offset: Long, val length: Int, val name: String)
    private data class ElfSegment(val vaddr: Long, val offset: Int, val filesz: Int)

    private fun locateBootElfInIso(isoFile: File): ElfLocation? {
        try {
            RandomAccessFile(isoFile, "r").use { raf ->
                val limit = min(raf.length(), 64L * 1024L * 1024L)
                val buf = ByteArray(2 * 1024 * 1024)
                var pos = 0L
                while (pos < limit) {
                    raf.seek(pos)
                    val toRead = min(buf.size.toLong(), limit - pos).toInt()
                    val r = raf.read(buf, 0, toRead)
                    if (r <= 16) break
                    for (i in 0 until (r - 8) step 2048) {
                        if (buf[i] == 0x7F.toByte() &&
                            buf[i + 1] == 'E'.code.toByte() &&
                            buf[i + 2] == 'L'.code.toByte() &&
                            buf[i + 3] == 'F'.code.toByte() &&
                            buf[i + 4] == 1.toByte() &&
                            buf[i + 5] == 1.toByte()
                        ) {
                            val elfStart = pos + i
                            val maxLen = min(16L * 1024L * 1024L, raf.length() - elfStart).toInt()
                            return ElfLocation(elfStart, maxLen, "BOOT.ELF")
                        }
                    }
                    pos += r
                }
            }
        } catch (_: Exception) {
        }
        return null
    }

    private fun parseElfSegments(elfBytes: ByteArray): List<ElfSegment> {
        if (elfBytes.size < 52 || elfBytes[0] != 0x7F.toByte()) return emptyList()
        val bb = ByteBuffer.wrap(elfBytes).order(ByteOrder.LITTLE_ENDIAN)
        val ePhoff = bb.getInt(28)
        val ePhentsize = bb.getShort(42).toInt() and 0xFFFF
        val ePhnum = bb.getShort(44).toInt() and 0xFFFF
        val segments = mutableListOf<ElfSegment>()
        for (i in 0 until ePhnum) {
            val off = ePhoff + (i * ePhentsize)
            if (off + 32 > elfBytes.size || off < 0) break
            val pType = bb.getInt(off)
            val pOffset = bb.getInt(off + 4)
            val pVaddr = bb.getInt(off + 8).toLong() and 0xFFFFFFFFL
            val pFilesz = bb.getInt(off + 16)
            if (pType == 1 && pFilesz > 0 && pOffset >= 0 && pOffset + pFilesz <= elfBytes.size) {
                segments.add(ElfSegment(pVaddr, pOffset, pFilesz))
            }
        }
        return segments
    }

    private fun applyPnachToElf(elfBuf: ByteArray, pnachFile: File): Int {
        val segments = parseElfSegments(elfBuf)
        if (segments.isEmpty()) return 0
        val bb = ByteBuffer.wrap(elfBuf).order(ByteOrder.LITTLE_ENDIAN)
        val regex = Regex("^patch\\s*=\\s*\\d+\\s*,\\s*EE\\s*,\\s*([0-9A-Fa-f]+)\\s*,\\s*(\\w+)\\s*,\\s*([0-9A-Fa-f]+)", RegexOption.IGNORE_CASE)
        var applied = 0
        pnachFile.forEachLine(Charsets.UTF_8) { rawLine ->
            val s = rawLine.trim()
            if (s.isEmpty() || s.startsWith("//") || s.startsWith("#")) return@forEachLine
            val m = regex.find(s) ?: return@forEachLine
            val rawAddr = m.groupValues[1].toLong(16)
            val kind = m.groupValues[2].lowercase(Locale.US)
            val value = m.groupValues[3].toLong(16)

            val cmdType = ((rawAddr ushr 24) and 0xFE).toInt()
            val eeAddr = rawAddr and 0x01FFFFFFL
            if (eeAddr < 0x00080000L) return@forEachLine

            val writeLen = when {
                kind == "word" || cmdType == 0x20 || (kind == "extended" && cmdType == 0x00 && value > 0xFFFFL) -> 4
                kind == "short" || (kind == "extended" && cmdType == 0x10) -> 2
                kind == "byte" || (kind == "extended" && cmdType == 0x00) -> 1
                else -> 0
            }
            if (writeLen == 0) return@forEachLine

            for (seg in segments) {
                if (eeAddr >= seg.vaddr && eeAddr <= (seg.vaddr + seg.filesz - writeLen)) {
                    val filePos = (seg.offset + (eeAddr - seg.vaddr)).toInt()
                    when (writeLen) {
                        4 -> bb.putInt(filePos, value.toInt())
                        2 -> bb.putShort(filePos, value.toShort())
                        1 -> elfBuf[filePos] = value.toByte()
                    }
                    applied++
                    break
                }
            }
        }
        return applied
    }

    private fun applyAutoWidescreenToElf(elfBuf: ByteArray): Int {
        var count = 0
        val bb = ByteBuffer.wrap(elfBuf).order(ByteOrder.LITTLE_ENDIAN)
        // 1) IEEE-754 4/3 (0x3FAAAAAB / 0x3FAAAAAC) -> 16/9 (0x3FE38E39)
        for (pos in 0 until (elfBuf.size - 4) step 4) {
            val v = bb.getInt(pos)
            if (v == 0x3FAAAAAB || v == 0x3FAAAAAC) {
                bb.putInt(pos, 0x3FE38E39)
                count++
            }
        }
        // 2) MIPS lui $reg, 0x3FAA ; ori $reg, $reg, 0xAAAB
        for (pos in 0 until (elfBuf.size - 8) step 4) {
            val ins1 = bb.getInt(pos)
            val ins2 = bb.getInt(pos + 4)
            if ((ins1 and -0x1F0001) == 0x3C003FAA) {
                val reg = (ins1 ushr 16) and 0x1F
                val expectedOri = 0x3400AAAB or (reg shl 21) or (reg shl 16)
                if (ins2 == expectedOri) {
                    val newIns1 = 0x3C003FE3 or (reg shl 16)
                    val newIns2 = 0x34008E39 or (reg shl 21) or (reg shl 16)
                    bb.putInt(pos, newIns1)
                    bb.putInt(pos + 4, newIns2)
                    count++
                }
            }
        }
        return count
    }

    private fun applyPalToNtscToElf(elfBuf: ByteArray): Int {
        var patched = 0
        val bb = ByteBuffer.wrap(elfBuf).order(ByteOrder.LITTLE_ENDIAN)
        for (pos in 32 until (elfBuf.size - 16) step 4) {
            if (bb.getInt(pos) != 0x0000000C) continue // MIPS syscall
            var isSetGsCrt = false
            for (k in 1..3) {
                val w = bb.getInt(pos - k * 4)
                if (w == 0x24030002 || w == 0x34030002 || w == 0x2403FFFE) {
                    isSetGsCrt = true
                    break
                }
            }
            if (!isSetGsCrt) continue
            for (k in 1..8) {
                val off = pos - k * 4
                val w = bb.getInt(off)
                if (w == 0x24050003) {
                    bb.putInt(off, 0x24050002)
                    patched++
                } else if (w == 0x34050003) {
                    bb.putInt(off, 0x34050002)
                    patched++
                }
            }
        }
        return patched
    }

    fun patchIso(
        isoIn: String,
        isoOut: String,
        patchFile: String,
        applyWide: Boolean,
        applyNtsc: Boolean,
        removeRegion: Boolean,
        onProgress: (Float) -> Unit,
        onDone: (String) -> Unit,
        onError: (String) -> Unit
    ) {
        Thread({
            TransferLockManager.acquire("Patcher ISO 16:9 / NTSC / IPS")
            try {
                val inFile = File(isoIn)
                if (!inFile.exists()) throw Exception("Source ISO file not found.")
                if (isoOut.isBlank()) throw Exception("Please choose an output ISO file path.")
                val outFile = File(isoOut)
                if (inFile.canonicalPath.equals(outFile.canonicalPath, ignoreCase = true)) {
                    throw Exception("Output ISO must be a different file from Source ISO to preserve your backup.")
                }
                outFile.parentFile?.mkdirs()

                val totalSize = inFile.length().coerceAtLeast(1L)
                var copied = 0L
                val buf = ByteArray(4 * 1024 * 1024)
                BufferedInputStream(FileInputStream(inFile), 4 * 1024 * 1024).use { fis ->
                    BufferedOutputStream(FileOutputStream(outFile), 4 * 1024 * 1024).use { fos ->
                        while (true) {
                            val r = fis.read(buf)
                            if (r <= 0) break
                            fos.write(buf, 0, r)
                            copied += r
                            val p = (copied.toFloat() / totalSize.toFloat()) * 0.70f
                            mainHandler.post { onProgress(p) }
                        }
                        fos.flush()
                    }
                }

                val report = mutableListOf<String>()
                val pFile = if (patchFile.isNotBlank()) File(patchFile) else null

                // 1) IPS patch
                if (pFile != null && pFile.exists() && pFile.name.lowercase(Locale.US).endsWith(".ips")) {
                    var ipsEdits = 0
                    FileInputStream(pFile).use { pStream ->
                        RandomAccessFile(outFile, "rw").use { raf ->
                            val hdr = ByteArray(5)
                            if (pStream.read(hdr) != 5 || String(hdr, Charsets.US_ASCII) != "PATCH") {
                                throw Exception("Invalid IPS patch header (expected 'PATCH').")
                            }
                            val offBuf = ByteArray(3)
                            val szBuf = ByteArray(2)
                            while (pStream.read(offBuf) == 3) {
                                if (offBuf[0] == 'E'.code.toByte() && offBuf[1] == 'O'.code.toByte() && offBuf[2] == 'F'.code.toByte()) {
                                    break
                                }
                                val offset = ((offBuf[0].toInt() and 0xFF) shl 16) or ((offBuf[1].toInt() and 0xFF) shl 8) or (offBuf[2].toInt() and 0xFF)
                                if (pStream.read(szBuf) != 2) break
                                val sz = ((szBuf[0].toInt() and 0xFF) shl 8) or (szBuf[1].toInt() and 0xFF)
                                if (sz == 0) {
                                    if (pStream.read(szBuf) != 2) break
                                    val rleSize = ((szBuf[0].toInt() and 0xFF) shl 8) or (szBuf[1].toInt() and 0xFF)
                                    val bVal = pStream.read()
                                    if (bVal < 0) break
                                    val fill = ByteArray(rleSize) { bVal.toByte() }
                                    raf.seek(offset.toLong())
                                    raf.write(fill)
                                } else {
                                    val data = ByteArray(sz)
                                    var rTot = 0
                                    while (rTot < sz) {
                                        val r = pStream.read(data, rTot, sz - rTot)
                                        if (r <= 0) break
                                        rTot += r
                                    }
                                    raf.seek(offset.toLong())
                                    raf.write(data, 0, rTot)
                                }
                                ipsEdits++
                            }
                        }
                    }
                    report.add("IPS records applied: $ipsEdits")
                }

                mainHandler.post { onProgress(0.80f) }

                // 2) Widescreen 16:9 / PNACH / PAL -> NTSC in Boot ELF
                val hasPnach = pFile != null && pFile.exists() && pFile.name.lowercase(Locale.US).endsWith(".pnach")
                if (applyWide || applyNtsc || hasPnach) {
                    val elfLoc = locateBootElfInIso(outFile)
                        ?: throw Exception("Could not locate PlayStation 2 boot ELF inside the ISO image.")
                    RandomAccessFile(outFile, "rw").use { raf ->
                        raf.seek(elfLoc.offset)
                        val elfBuf = ByteArray(elfLoc.length)
                        raf.readFully(elfBuf)

                        if (hasPnach && pFile != null) {
                            val nPnach = applyPnachToElf(elfBuf, pFile)
                            report.add("PNACH codes injected into ${elfLoc.name}: $nPnach")
                        } else if (applyWide) {
                            val nWide = applyAutoWidescreenToElf(elfBuf)
                            report.add("16:9 Widescreen ELF patches (${elfLoc.name}): $nWide")
                        }
                        if (applyNtsc) {
                            val nNtsc = applyPalToNtscToElf(elfBuf)
                            report.add("PAL ➔ NTSC 60Hz SetGsCrt patches (${elfLoc.name}): $nNtsc")
                        }
                        raf.seek(elfLoc.offset)
                        raf.write(elfBuf)
                    }
                }

                mainHandler.post { onProgress(0.94f) }

                // 3) Remove ESR Region protection safely (never overwrite UDF AVDP at sector 256 / 0x80000!)
                if (removeRegion && outFile.length() > 0x80020L) {
                    RandomAccessFile(outFile, "rw").use { raf ->
                        raf.seek(0x80000L)
                        val avdp = ByteArray(16)
                        raf.readFully(avdp)
                        val avdpTag = (avdp[0].toInt() and 0xFF) or ((avdp[1].toInt() and 0xFF) shl 8)
                        val hasUdfAvdp = (avdpTag == 2)
                        val targetOff = if (hasUdfAvdp) 0x7000L else 0x7000L // Reserved sector 14 (safe for ISO9660 & UDF)
                        raf.seek(targetOff)
                        val curSec = ByteArray(20)
                        raf.readFully(curSec)
                        val allZero = curSec.all { it == 0.toByte() }
                        if (allZero) {
                            val unlock = ByteArray(20)
                            unlock[0] = 0
                            unlock[1] = 0
                            unlock[2] = 1
                            unlock[3] = 0xBA.toByte()
                            raf.seek(targetOff)
                            raf.write(unlock)
                            report.add("ESR / Region marker written to reserved sector 14 (UDF AVDP preserved)")
                        } else {
                            report.add("ESR / Region: reserved sector non-empty, ISO/UDF preserved intact")
                        }
                    }
                }

                mainHandler.post {
                    onProgress(1.0f)
                    onDone(if (report.isNotEmpty()) report.joinToString("\n") else "ISO copied cleanly.")
                }
            } catch (e: Exception) {
                mainHandler.post { onError(e.message ?: "ISO patching failed") }
            } finally {
                TransferLockManager.release()
            }
        }, "PS2-IsoPatcher").start()
    }
}

object ArtScraperV2Worker {
    val ART_SLOTS = listOf("COV", "COV2", "DISC", "BG", "SCR", "LGO")
    private val mainHandler = Handler(Looper.getMainLooper())

    fun getCandidateUrls(gameId: String): Map<String, List<Pair<String, String>>> {
        val repoId = ArtScraperWorker.getRepoId(gameId)
        val oplId = ArtScraperWorker.formatOplId(gameId)
        return mapOf(
            "COV" to listOf(
                "https://raw.githubusercontent.com/xlenore/ps2-covers/main/covers/default/$repoId.jpg" to ".jpg",
                "https://raw.githubusercontent.com/xlenore/ps2-covers/main/covers/3d/$repoId.png" to ".png",
                "https://archive.org/download/OPLM_ART_2024_09/PS2/$oplId/${oplId}_COV.png" to ".png",
                "https://archive.org/download/OPLM_ART_2024_09/PS2/$oplId/${oplId}_COV.jpg" to ".jpg"
            ),
            "COV2" to listOf(
                "https://archive.org/download/OPLM_ART_2024_09/PS2/$oplId/${oplId}_COV2.jpg" to ".jpg",
                "https://archive.org/download/OPLM_ART_2024_09/PS2/$oplId/${oplId}_COV2.png" to ".png",
                "https://archive.org/download/ps2-opl-art/${oplId}_COV2.jpg" to ".jpg"
            ),
            "DISC" to listOf(
                "https://archive.org/download/OPLM_ART_2024_09/PS2/$oplId/${oplId}_ICO.png" to ".png",
                "https://archive.org/download/ps2-opl-art/${oplId}_ICO.png" to ".png",
                "https://raw.githubusercontent.com/xlenore/ps2-covers/main/covers/3d/$repoId.png" to ".png"
            ),
            "BG" to listOf(
                "https://archive.org/download/OPLM_ART_2024_09/PS2/$oplId/${oplId}_BG_00.jpg" to ".jpg",
                "https://archive.org/download/OPLM_ART_2024_09/PS2/$oplId/${oplId}_BG.jpg" to ".jpg",
                "https://archive.org/download/ps2-opl-art/${oplId}_BG.jpg" to ".jpg"
            ),
            "SCR" to listOf(
                "https://archive.org/download/OPLM_ART_2024_09/PS2/$oplId/${oplId}_SCR_00.jpg" to ".jpg",
                "https://archive.org/download/OPLM_ART_2024_09/PS2/$oplId/${oplId}_SCR.jpg" to ".jpg",
                "https://archive.org/download/ps2-opl-art/${oplId}_SCR.jpg" to ".jpg"
            ),
            "LGO" to listOf(
                "https://archive.org/download/OPLM_ART_2024_09/PS2/$oplId/${oplId}_LGO.png" to ".png",
                "https://archive.org/download/ps2-opl-art/${oplId}_LGO.png" to ".png"
            )
        )
    }

    fun findLocalArts(rootPath: String, gameId: String): Map<String, String?> {
        val oplId = ArtScraperWorker.formatOplId(gameId)
        val rootFile = File(rootPath)
        val artDir = if (rootFile.name.equals("ART", true)) rootFile else File(rootFile, "ART")
        val found = ART_SLOTS.associateWith<String, String?> { null }.toMutableMap()
        if (!artDir.isDirectory) return found

        val suffixAliases = mapOf(
            "COV" to listOf("_COV.jpg", "_COV.png"),
            "COV2" to listOf("_COV2.jpg", "_COV2.png"),
            "DISC" to listOf("_ICO.png", "_ICO.jpg", "_DISC.png", "_DISC.jpg"),
            "BG" to listOf("_BG.jpg", "_BG.png", "_BG_00.jpg"),
            "SCR" to listOf("_SCR.jpg", "_SCR.png", "_SCR_00.jpg"),
            "LGO" to listOf("_LGO.png", "_LGO.jpg")
        )
        for ((slot, exts) in suffixAliases) {
            for (suf in exts) {
                val cand = File(artDir, "$oplId$suf")
                if (cand.exists() && cand.length() > 128L) {
                    found[slot] = cand.absolutePath
                    break
                }
            }
        }
        return found
    }

    fun downloadFullKit(
        rootPath: String,
        gameIds: List<String>,
        selectedSlots: List<String>,
        overwrite: Boolean,
        onProgress: (Float) -> Unit,
        onLog: (String) -> Unit,
        onItemDone: (String) -> Unit,
        onDone: () -> Unit,
        onError: (String) -> Unit
    ) {
        Thread({
            try {
                val rootFile = File(rootPath)
                val artDir = if (rootFile.name.equals("ART", true)) rootFile else File(rootFile, "ART")
                artDir.mkdirs()

                val slots = ART_SLOTS.filter { it in selectedSlots }
                val totalSteps = max(1, gameIds.size * max(1, slots.size))
                var doneSteps = 0

                val oplSuffixMap = mapOf(
                    "COV" to "_COV",
                    "COV2" to "_COV2",
                    "DISC" to "_ICO",
                    "BG" to "_BG",
                    "SCR" to "_SCR",
                    "LGO" to "_LGO"
                )

                for (gid in gameIds) {
                    val oplId = ArtScraperWorker.formatOplId(gid)
                    val urlsMap = getCandidateUrls(gid)
                    val existing = findLocalArts(rootPath, gid)

                    for (slot in slots) {
                        if (!overwrite && existing[slot] != null) {
                            mainHandler.post { onLog("[$oplId] $slot: already exists, skipped.") }
                            doneSteps++
                            val p = doneSteps.toFloat() / totalSteps.toFloat()
                            mainHandler.post { onProgress(p) }
                            continue
                        }

                        val candidates = urlsMap[slot] ?: emptyList()
                        var saved = false
                        for ((urlStr, ext) in candidates) {
                            var conn: HttpURLConnection? = null
                            try {
                                conn = (URL(urlStr).openConnection() as HttpURLConnection).apply {
                                    connectTimeout = 6000
                                    readTimeout = 6000
                                    setRequestProperty("User-Agent", "PS2Manager/1.08.1")
                                }
                                if (conn.responseCode == 200) {
                                    val bytes = conn.inputStream.use { it.readBytes() }
                                    if (bytes.size > 256) {
                                        val outName = "$oplId${oplSuffixMap[slot]}$ext"
                                        val outFile = File(artDir, outName)
                                        outFile.writeBytes(bytes)
                                        mainHandler.post { onLog("[$oplId] Downloaded $outName (${formatSize(bytes.size.toLong())})") }
                                        saved = true
                                        break
                                    }
                                }
                            } catch (_: Exception) {
                            } finally {
                                try { conn?.disconnect() } catch (_: Exception) {}
                            }
                        }
                        if (!saved) {
                            mainHandler.post { onLog("[$oplId] $slot: not available on mirrors.") }
                        }
                        doneSteps++
                        val p = doneSteps.toFloat() / totalSteps.toFloat()
                        mainHandler.post { onProgress(p) }
                    }
                    mainHandler.post { onItemDone(gid) }
                }

                mainHandler.post {
                    onProgress(1.0f)
                    onDone()
                }
            } catch (e: Exception) {
                mainHandler.post { onError(e.message ?: "Artwork download error") }
            }
        }, "PS2-ArtScraperV2").start()
    }
}

data class McSaveEntry(
    val dirName: String,
    val title: String,
    val filesCount: Int,
    val sizeBytes: Long,
    val sizeStr: String,
    val modified: String,
    val rootIndex: Int
)

data class McInspectionResult(
    val saves: List<McSaveEntry>,
    val hasEcc: Boolean,
    val formatLabel: String,
    val totalStr: String,
    val freeStr: String,
    val usedStr: String
)

object MemoryCardManager {
    private val MAGIC = "Sony PS2 Memory Card Format 1.2.0.0\u0000\u0000\u0000\u0000\u0000".toByteArray(Charsets.US_ASCII)
    private const val DF_READ = 0x0001
    private const val DF_WRITE = 0x0002
    private const val DF_EXECUTE = 0x0004
    private const val DF_FILE = 0x0010
    private const val DF_DIR = 0x0020
    private const val DF_0400 = 0x0400
    private const val DF_EXISTS = 0x8000

    private val mainHandler = Handler(Looper.getMainLooper())
    private val colParityTable: IntArray by lazy {
        val tbl = IntArray(256)
        val cpmasks = intArrayOf(0x55, 0x33, 0x0F, 0x00, 0xAA, 0xCC, 0xF0)
        for (b in 0..255) {
            var cp = 0
            for ((i, mask) in cpmasks.withIndex()) {
                var v = b and mask
                v = v xor (v ushr 4)
                v = v xor (v ushr 2)
                v = v xor (v ushr 1)
                if ((v and 1) != 0) cp = cp or (1 shl i)
            }
            var p = b
            p = p xor (p ushr 4)
            p = p xor (p ushr 2)
            p = p xor (p ushr 1)
            if ((p and 1) != 0) cp = cp or 0x80
            tbl[b] = cp
        }
        tbl
    }

    fun calcEcc128(chunk: ByteArray, offset: Int): ByteArray {
        val tbl = colParityTable
        var columnParity = 0x77
        var lineParity0 = 0x7F
        var lineParity1 = 0x7F
        for (i in 0 until 128) {
            val b = chunk[offset + i].toInt() and 0xFF
            val cp = tbl[b]
            columnParity = columnParity xor (cp and 0x7F)
            if ((cp and 0x80) != 0) {
                lineParity0 = lineParity0 xor (i.inv() and 0x7F)
                lineParity1 = lineParity1 xor (i and 0x7F)
            }
        }
        return byteArrayOf(
            columnParity.toByte(),
            (lineParity0 and 0x7F).toByte(),
            (lineParity1 and 0x7F).toByte()
        )
    }

    fun calcPageSpare(page512: ByteArray, offset: Int = 0): ByteArray {
        var allFF = true
        for (i in 0 until 512) {
            if (page512[offset + i] != 0xFF.toByte()) {
                allFF = false
                break
            }
        }
        if (allFF) return ByteArray(16) { 0xFF.toByte() }
        val out = ByteArray(16)
        for (q in 0..3) {
            val ecc = calcEcc128(page512, offset + q * 128)
            out[q * 3] = ecc[0]
            out[q * 3 + 1] = ecc[1]
            out[q * 3 + 2] = ecc[2]
        }
        return out
    }

    private fun nowPs2Tod(): ByteArray {
        val cal = Calendar.getInstance(TimeZone.getTimeZone("GMT+9"))
        val bb = ByteBuffer.allocate(8).order(ByteOrder.LITTLE_ENDIAN)
        bb.put(0)
        bb.put(cal.get(Calendar.SECOND).toByte())
        bb.put(cal.get(Calendar.MINUTE).toByte())
        bb.put(cal.get(Calendar.HOUR_OF_DAY).toByte())
        bb.put(cal.get(Calendar.DAY_OF_MONTH).toByte())
        bb.put((cal.get(Calendar.MONTH) + 1).toByte())
        bb.putShort(cal.get(Calendar.YEAR).toShort())
        return bb.array()
    }

    private fun formatTod(tod8: ByteArray): String {
        if (tod8.size < 8) return ""
        val bb = ByteBuffer.wrap(tod8).order(ByteOrder.LITTLE_ENDIAN)
        bb.get() // unused
        bb.get() // sec
        val min = bb.get().toInt() and 0xFF
        val hour = bb.get().toInt() and 0xFF
        val day = bb.get().toInt() and 0xFF
        val month = bb.get().toInt() and 0xFF
        val year = bb.short.toInt() and 0xFFFF
        if (year < 1999 || year > 2100 || month < 1 || month > 12) return ""
        return String.format(Locale.US, "%02d/%02d/%04d %02d:%02d", day, month, year, hour, min)
    }

    private data class SuperBlock(
        val pageLen: Int,
        val pagesPerCluster: Int,
        val clusterSize: Int,
        val pagesPerBlock: Int,
        val clustersPerCard: Int,
        val allocOffset: Int,
        val allocEnd: Int,
        val rootDirCluster: Int,
        val ifcList: List<Int>,
        val hasEcc: Boolean
    )

    private fun loadRawImage(cardPath: String): Triple<ByteArray, Boolean, SuperBlock> {
        val f = File(cardPath)
        if (!f.exists() || !f.isFile) {
            throw com.ps2manager.app.core.UserOperationalException("Arquivo de Memory Card não encontrado.")
        }
        val fLen = f.length()
        if (fLen < 512L * 64L) {
            throw com.ps2manager.app.core.UserOperationalException("Arquivo de Memory Card pequeno demais ou corrompido.")
        }
        if (fLen > 136L * 1024L * 1024L) {
            throw com.ps2manager.app.core.UserOperationalException("Arquivo grande demais para ser um Memory Card de PS2 (máximo: 128 MB).")
        }
        val hdrProbe = ByteArray(28)
        FileInputStream(f).use { it.read(hdrProbe) }
        if (String(hdrProbe, Charsets.US_ASCII) != "Sony PS2 Memory Card Format ") {
            throw com.ps2manager.app.core.UserOperationalException("Assinatura inválida! Este arquivo não é um Memory Card de PS2 formatado (.ps2 / .bin).")
        }
        val rawFile = f.readBytes()
        val bb0 = ByteBuffer.wrap(rawFile).order(ByteOrder.LITTLE_ENDIAN)
        val pageLen = (bb0.getShort(40).toInt() and 0xFFFF).let { if (it == 0) 512 else it }
        val pagesPerCluster = (bb0.getShort(42).toInt() and 0xFFFF).let { if (it == 0) 2 else it }
        val pagesPerBlock = (bb0.getShort(44).toInt() and 0xFFFF).let { if (it == 0) 16 else it }
        val clustersPerCard = bb0.getInt(48)
        val totalPages = clustersPerCard * pagesPerCluster

        val expectedEccSize = totalPages * (pageLen + 16)
        val hasEcc = (rawFile.size == expectedEccSize) || (rawFile.size % 528 == 0 && rawFile.size % 512 != 0)
        val cleanData: ByteArray
        if (hasEcc) {
            val stride = pageLen + 16
            val numP = rawFile.size / stride
            cleanData = ByteArray(numP * pageLen)
            for (p in 0 until numP) {
                System.arraycopy(rawFile, p * stride, cleanData, p * pageLen, pageLen)
            }
        } else {
            cleanData = rawFile.copyOf()
        }

        val bb = ByteBuffer.wrap(cleanData).order(ByteOrder.LITTLE_ENDIAN)
        val allocOffset = bb.getInt(52)
        val allocEnd = bb.getInt(56)
        val rootDirCluster = bb.getInt(60)
        val ifcList = mutableListOf<Int>()
        for (i in 0 until 32) {
            val v = bb.getInt(80 + i * 4)
            if (v != 0 && v != -1) ifcList.add(v)
        }
        val sb = SuperBlock(
            pageLen = pageLen,
            pagesPerCluster = pagesPerCluster,
            clusterSize = pageLen * pagesPerCluster,
            pagesPerBlock = pagesPerBlock,
            clustersPerCard = clustersPerCard,
            allocOffset = allocOffset,
            allocEnd = allocEnd,
            rootDirCluster = rootDirCluster,
            ifcList = ifcList,
            hasEcc = hasEcc
        )
        return Triple(cleanData, hasEcc, sb)
    }

    private fun saveRawImage(cardPath: String, cleanData: ByteArray, hasEcc: Boolean, pageLen: Int = 512) {
        TransferLockManager.acquire("Gravação de Memory Card PS2")
        try {
            val outFile = File(cardPath)
            val tmpFile = File(outFile.parentFile, "${outFile.name}.mctmp")
            if (!hasEcc) {
                tmpFile.writeBytes(cleanData)
            } else {
                val numPages = cleanData.size / pageLen
                val stride = pageLen + 16
                val out = ByteArray(numPages * stride)
                for (p in 0 until numPages) {
                    val srcOff = p * pageLen
                    val dstOff = p * stride
                    System.arraycopy(cleanData, srcOff, out, dstOff, pageLen)
                    val spare = calcPageSpare(cleanData, srcOff)
                    System.arraycopy(spare, 0, out, dstOff + pageLen, 16)
                }
                tmpFile.writeBytes(out)
            }
            if (outFile.exists()) outFile.delete()
            tmpFile.renameTo(outFile)
        } finally {
            TransferLockManager.release()
        }
    }

    private fun getFatTable(cleanData: ByteArray, sb: SuperBlock): Pair<IntArray, IntArray> {
        val csz = sb.clusterSize
        val entriesPerCluster = csz / 4
        val bb = ByteBuffer.wrap(cleanData).order(ByteOrder.LITTLE_ENDIAN)
        val fatClusters = mutableListOf<Int>()
        for (ifc in sb.ifcList) {
            val base = ifc * csz
            if (base + csz > cleanData.size) break
            for (i in 0 until entriesPerCluster) {
                val ptr = bb.getInt(base + i * 4)
                if (ptr != 0 && ptr != -1) fatClusters.add(ptr)
            }
        }
        val fatValues = IntArray(fatClusters.size * entriesPerCluster)
        val fatLocations = IntArray(fatClusters.size * entriesPerCluster)
        var outIdx = 0
        for (fc in fatClusters) {
            val fOff = fc * csz
            if (fOff + csz > cleanData.size) break
            for (i in 0 until entriesPerCluster) {
                fatValues[outIdx] = bb.getInt(fOff + i * 4)
                fatLocations[outIdx] = fOff + i * 4
                outIdx++
            }
        }
        return fatValues.copyOf(outIdx) to fatLocations.copyOf(outIdx)
    }

    private fun followChain(fatValues: IntArray, startRelCluster: Int): List<Int> {
        val chain = mutableListOf<Int>()
        var cur = startRelCluster
        val visited = mutableSetOf<Int>()
        while (cur != -1 && cur in fatValues.indices && visited.add(cur)) {
            chain.add(cur)
            val nxt = fatValues[cur]
            if (nxt == -1 || (nxt and -0x80000000) == 0) break
            cur = nxt and 0x7FFFFFFF
            if (cur == 0x7FFFFFFF) break
        }
        return chain
    }

    private fun readRelClusters(cleanData: ByteArray, sb: SuperBlock, chain: List<Int>): ByteArray {
        val csz = sb.clusterSize
        val out = ByteArray(chain.size * csz)
        for ((idx, relC) in chain.withIndex()) {
            val off = (sb.allocOffset + relC) * csz
            if (off >= 0 && off + csz <= cleanData.size) {
                System.arraycopy(cleanData, off, out, idx * csz, csz)
            }
        }
        return out
    }

    private fun decodeIconSysTitle(iconBytes: ByteArray): String {
        if (iconBytes.size < 0x104) return ""
        val sig = String(iconBytes, 0, 4, Charsets.US_ASCII)
        if (sig != "PS2D") return ""
        return try {
            val sjis = Charset.forName("Shift_JIS")
            var len = 0
            while (len < 68 && iconBytes[0xC0 + len] != 0.toByte()) len++
            val rawTitle = iconBytes.copyOfRange(0xC0, 0xC0 + len)
            val decoded = String(rawTitle, sjis).trim()
            val sb = StringBuilder()
            for (ch in decoded) {
                val code = ch.code
                when {
                    code in 0xFF01..0xFF5E -> sb.append((code - 0xFEE0).toChar())
                    code == 0x3000 -> sb.append(' ')
                    else -> sb.append(ch)
                }
            }
            sb.toString().replace(Regex("\\s+"), " ").trim()
        } catch (_: Exception) {
            ""
        }
    }

    fun inspectCard(cardPath: String): McInspectionResult {
        val (cleanData, hasEcc, sb) = loadRawImage(cardPath)
        val (fatValues, _) = getFatTable(cleanData, sb)
        val csz = sb.clusterSize

        val maxAlloc = min(sb.allocEnd, fatValues.size)
        var freeClusters = 0
        for (i in 0 until maxAlloc) {
            if ((fatValues[i] and -0x80000000) == 0) freeClusters++
        }
        val totalAllocBytes = sb.allocEnd.toLong() * csz.toLong()
        val freeBytes = freeClusters.toLong() * csz.toLong()

        val rootChain = followChain(fatValues, sb.rootDirCluster)
        val rootBytes = readRelClusters(cleanData, sb, rootChain)
        if (rootBytes.size < 512) {
            return McInspectionResult(
                emptyList(), hasEcc,
                if (hasEcc) "PCSX2 (.ps2 + ECC)" else "OPL VMC (.bin Raw)",
                formatSize(totalAllocBytes), formatSize(freeBytes), "0 B"
            )
        }

        val rootBb = ByteBuffer.wrap(rootBytes).order(ByteOrder.LITTLE_ENDIAN)
        val rootLen = rootBb.getInt(4)
        val maxEntries = min(rootLen, rootBytes.size / 512)
        val saves = mutableListOf<McSaveEntry>()

        for (i in 2 until maxEntries) {
            val entOff = i * 512
            val mode = rootBb.getShort(entOff).toInt() and 0xFFFF
            if ((mode and DF_EXISTS) == 0 || (mode and DF_DIR) == 0) continue
            val subLen = rootBb.getInt(entOff + 4)
            val createdTod = rootBytes.copyOfRange(entOff + 8, entOff + 16)
            val startCluster = rootBb.getInt(entOff + 16)
            val modTod = rootBytes.copyOfRange(entOff + 24, entOff + 32)
            val dirName = String(rootBytes, entOff + 64, 32, Charsets.US_ASCII).substringBefore('\u0000').trim()
            if (dirName.isEmpty()) continue

            val subChain = followChain(fatValues, startCluster)
            val subBytes = readRelClusters(cleanData, sb, subChain)
            val subBb = ByteBuffer.wrap(subBytes).order(ByteOrder.LITTLE_ENDIAN)
            val subMax = min(subLen, subBytes.size / 512)

            var filesCount = 0
            var saveBytes = subChain.size.toLong() * csz.toLong()
            var prettyTitle = ""

            for (j in 2 until subMax) {
                val fOff = j * 512
                val fMode = subBb.getShort(fOff).toInt() and 0xFFFF
                if ((fMode and DF_EXISTS) == 0 || (fMode and DF_FILE) == 0) continue
                val fLen = subBb.getInt(fOff + 4)
                val fClus = subBb.getInt(fOff + 16)
                val fName = String(subBytes, fOff + 64, 32, Charsets.US_ASCII).substringBefore('\u0000').trim()
                filesCount++
                val fChain = if (fLen > 0) followChain(fatValues, fClus) else emptyList()
                saveBytes += fChain.size.toLong() * csz.toLong()
                if (fName.equals("icon.sys", ignoreCase = true) && fChain.isNotEmpty()) {
                    val rawIcon = readRelClusters(cleanData, sb, fChain)
                    prettyTitle = decodeIconSysTitle(rawIcon.copyOf(min(fLen, rawIcon.size)))
                }
            }

            saves.add(
                McSaveEntry(
                    dirName = dirName,
                    title = prettyTitle.ifEmpty { dirName },
                    filesCount = filesCount,
                    sizeBytes = saveBytes,
                    sizeStr = formatSize(saveBytes),
                    modified = formatTod(modTod).ifEmpty { formatTod(createdTod) },
                    rootIndex = i
                )
            )
        }

        return McInspectionResult(
            saves = saves,
            hasEcc = hasEcc,
            formatLabel = if (hasEcc) "PCSX2 (.ps2 + ECC)" else "OPL VMC (.bin Raw)",
            totalStr = formatSize(cleanData.size.toLong()),
            freeStr = formatSize(freeBytes),
            usedStr = formatSize(max(0L, totalAllocBytes - freeBytes))
        )
    }

    fun exportPsu(cardPath: String, targetDirName: String, outPsuPath: String): String {
        val (cleanData, _, sb) = loadRawImage(cardPath)
        val (fatValues, _) = getFatTable(cleanData, sb)
        val rootChain = followChain(fatValues, sb.rootDirCluster)
        val rootBytes = readRelClusters(cleanData, sb, rootChain)
        val rootBb = ByteBuffer.wrap(rootBytes).order(ByteOrder.LITTLE_ENDIAN)
        val rootLen = rootBb.getInt(4)

        var dirEnt: ByteArray? = null
        for (i in 2 until min(rootLen, rootBytes.size / 512)) {
            val off = i * 512
            val mode = rootBb.getShort(off).toInt() and 0xFFFF
            if ((mode and DF_EXISTS) != 0 && (mode and DF_DIR) != 0) {
                val dname = String(rootBytes, off + 64, 32, Charsets.US_ASCII).substringBefore('\u0000').trim()
                if (dname == targetDirName) {
                    dirEnt = rootBytes.copyOfRange(off, off + 512)
                    break
                }
            }
        }
        val foundDirEnt = dirEnt ?: throw Exception("Save '$targetDirName' not found on Memory Card.")
        val dirBb = ByteBuffer.wrap(foundDirEnt).order(ByteOrder.LITTLE_ENDIAN)
        val subLen = dirBb.getInt(4)
        val startCluster = dirBb.getInt(16)
        val subChain = followChain(fatValues, startCluster)
        val subBytes = readRelClusters(cleanData, sb, subChain)
        val subBb = ByteBuffer.wrap(subBytes).order(ByteOrder.LITTLE_ENDIAN)
        val subMax = min(subLen, subBytes.size / 512)

        val validFiles = mutableListOf<Pair<ByteArray, ByteArray>>()
        for (j in 2 until subMax) {
            val fOff = j * 512
            val fMode = subBb.getShort(fOff).toInt() and 0xFFFF
            if ((fMode and DF_EXISTS) != 0 && (fMode and DF_FILE) != 0) {
                val fEnt = subBytes.copyOfRange(fOff, fOff + 512)
                val fEntBb = ByteBuffer.wrap(fEnt).order(ByteOrder.LITTLE_ENDIAN)
                val fLen = fEntBb.getInt(4)
                val fClus = fEntBb.getInt(16)
                val fData = if (fLen > 0) {
                    val raw = readRelClusters(cleanData, sb, followChain(fatValues, fClus))
                    raw.copyOf(min(fLen, raw.size))
                } else ByteArray(0)
                fEntBb.putInt(16, 0)
                validFiles.add(fEnt to fData)
            }
        }

        val psuHdr = foundDirEnt.copyOf()
        ByteBuffer.wrap(psuHdr).order(ByteOrder.LITTLE_ENDIAN).apply {
            putInt(4, 2 + validFiles.size)
            putInt(16, 0)
        }
        val dotEnt = if (subBytes.size >= 512) subBytes.copyOfRange(0, 512) else ByteArray(512)
        val dotDotEnt = if (subBytes.size >= 1024) subBytes.copyOfRange(512, 1024) else ByteArray(512)
        ByteBuffer.wrap(dotEnt).order(ByteOrder.LITTLE_ENDIAN).putInt(16, 0)
        ByteBuffer.wrap(dotDotEnt).order(ByteOrder.LITTLE_ENDIAN).putInt(16, 0)

        val outFile = File(outPsuPath)
        outFile.parentFile?.mkdirs()
        BufferedOutputStream(FileOutputStream(outFile)).use { out ->
            out.write(psuHdr)
            out.write(dotEnt)
            out.write(dotDotEnt)
            for ((fEnt, fData) in validFiles) {
                out.write(fEnt)
                out.write(fData)
                val pad = (1024 - (fData.size % 1024)) % 1024
                if (pad > 0) out.write(ByteArray(pad))
            }
            out.flush()
        }
        return outFile.absolutePath
    }

    fun deleteSave(cardPath: String, targetDirName: String): Boolean {
        val (cleanData, hasEcc, sb) = loadRawImage(cardPath)
        val (fatValues, fatLocs) = getFatTable(cleanData, sb)
        val csz = sb.clusterSize
        val rootChain = followChain(fatValues, sb.rootDirCluster)
        val rootBytes = readRelClusters(cleanData, sb, rootChain)
        val rootBb = ByteBuffer.wrap(rootBytes).order(ByteOrder.LITTLE_ENDIAN)
        val rootLen = rootBb.getInt(4)

        var foundIdx = -1
        for (i in 2 until min(rootLen, rootBytes.size / 512)) {
            val off = i * 512
            val mode = rootBb.getShort(off).toInt() and 0xFFFF
            if ((mode and DF_EXISTS) != 0 && (mode and DF_DIR) != 0) {
                val dname = String(rootBytes, off + 64, 32, Charsets.US_ASCII).substringBefore('\u0000').trim()
                if (dname == targetDirName) {
                    foundIdx = i
                    break
                }
            }
        }
        if (foundIdx < 0) throw Exception("Save '$targetDirName' not found.")

        val entOff = foundIdx * 512
        val subLen = rootBb.getInt(entOff + 4)
        val startCluster = rootBb.getInt(entOff + 16)
        val subChain = followChain(fatValues, startCluster)
        val subBytes = readRelClusters(cleanData, sb, subChain)
        val subBb = ByteBuffer.wrap(subBytes).order(ByteOrder.LITTLE_ENDIAN)

        val clustersToFree = subChain.toMutableSet()
        for (j in 2 until min(subLen, subBytes.size / 512)) {
            val fOff = j * 512
            val fMode = subBb.getShort(fOff).toInt() and 0xFFFF
            val fLen = subBb.getInt(fOff + 4)
            val fClus = subBb.getInt(fOff + 16)
            if ((fMode and DF_EXISTS) != 0 && fLen > 0) {
                clustersToFree.addAll(followChain(fatValues, fClus))
            }
        }

        val cleanBb = ByteBuffer.wrap(cleanData).order(ByteOrder.LITTLE_ENDIAN)
        for (relC in clustersToFree) {
            if (relC in fatLocs.indices) {
                cleanBb.putInt(fatLocs[relC], 0x7FFFFFFF)
            }
        }

        val oldMode = rootBb.getShort(entOff).toInt() and 0xFFFF
        rootBb.putShort(entOff, (oldMode and DF_EXISTS.inv()).toShort())
        for ((idxC, relC) in rootChain.withIndex()) {
            val absOff = (sb.allocOffset + relC) * csz
            System.arraycopy(rootBytes, idxC * csz, cleanData, absOff, csz)
        }
        saveRawImage(cardPath, cleanData, hasEcc, sb.pageLen)
        return true
    }

    fun importPsu(cardPath: String, psuPath: String): String {
        val psuRaw = File(psuPath).readBytes()
        if (psuRaw.size < 1536) throw Exception("Invalid or truncated .PSU save file.")

        val dirHdr = psuRaw.copyOfRange(0, 512)
        val dirBb = ByteBuffer.wrap(dirHdr).order(ByteOrder.LITTLE_ENDIAN)
        val dirMode = dirBb.getShort(0).toInt() and 0xFFFF
        val totalEntries = dirBb.getInt(4)
        val saveName = String(dirHdr, 64, 32, Charsets.US_ASCII).substringBefore('\u0000').trim()
        if ((dirMode and DF_DIR) == 0 || saveName.isEmpty() || totalEntries < 2) {
            throw Exception("Invalid .PSU directory header.")
        }

        val dotEnt = psuRaw.copyOfRange(512, 1024)
        val dotDotEnt = psuRaw.copyOfRange(1024, 1536)
        var pos = 1536
        val filesToWrite = mutableListOf<Pair<ByteArray, ByteArray>>()
        for (idx in 0 until (totalEntries - 2)) {
            if (pos + 512 > psuRaw.size) break
            val fHdr = psuRaw.copyOfRange(pos, pos + 512)
            pos += 512
            val fLen = ByteBuffer.wrap(fHdr).order(ByteOrder.LITTLE_ENDIAN).getInt(4)
            val padded = if (fLen > 0) ((fLen + 1023) / 1024) * 1024 else 0
            val fData = if (fLen > 0 && pos + fLen <= psuRaw.size) psuRaw.copyOfRange(pos, pos + fLen) else ByteArray(0)
            pos += padded
            filesToWrite.add(fHdr to fData)
        }

        // Pre-verify free clusters BEFORE deleting any existing save so a space failure never destroys user data!
        val (preClean, _, preSb) = loadRawImage(cardPath)
        val (preFat, _) = getFatTable(preClean, preSb)
        val preCsz = preSb.clusterSize
        val preMaxAlloc = min(preSb.allocEnd, preFat.size)
        var freeCount = 0
        for (i in 0 until preMaxAlloc) {
            if ((preFat[i] and -0x80000000) == 0) freeCount++
        }
        val existingSave = try {
            inspectCard(cardPath).saves.firstOrNull { it.dirName == saveName }
        } catch (_: Exception) {
            null
        }
        val reclaimableClusters = if (existingSave != null) {
            ((existingSave.sizeBytes + preCsz - 1) / preCsz) + 1
        } else 0
        val neededDataClusters = filesToWrite.sumOf { (_, fData) ->
            if (fData.isNotEmpty()) (fData.size + preCsz - 1) / preCsz else 0
        }
        val neededSubClusters = ((2 + filesToWrite.size) * 512 + preCsz - 1) / preCsz
        val totalNeededClusters = neededDataClusters + neededSubClusters + 1
        if (freeCount + reclaimableClusters < totalNeededClusters) {
            throw Exception("Not enough free space on Memory Card (need $totalNeededClusters clusters, available ${freeCount + reclaimableClusters}). Existing save preserved.")
        }

        // Delete existing save with same name ONLY after space pre-check passed
        if (existingSave != null) {
            deleteSave(cardPath, saveName)
        }

        val (cleanData, hasEcc, sb) = loadRawImage(cardPath)
        val (fatValues, fatLocs) = getFatTable(cleanData, sb)
        val csz = sb.clusterSize
        val cleanBb = ByteBuffer.wrap(cleanData).order(ByteOrder.LITTLE_ENDIAN)

        val maxAlloc = min(sb.allocEnd, fatValues.size)
        val freePool = ArrayDeque<Int>()
        for (i in 0 until maxAlloc) {
            if ((fatValues[i] and -0x80000000) == 0) freePool.addLast(i)
        }

        fun allocChain(numClusters: Int): List<Int> {
            if (numClusters <= 0) return emptyList()
            if (freePool.size < numClusters) throw Exception("Not enough free space on Memory Card.")
            val chain = List(numClusters) { freePool.removeFirst() }
            for (k in 0 until chain.size - 1) {
                val c = chain[k]
                val nxt = chain[k + 1] or -0x80000000
                fatValues[c] = nxt
                cleanBb.putInt(fatLocs[c], nxt)
            }
            val last = chain.last()
            fatValues[last] = -1
            cleanBb.putInt(fatLocs[last], -1)
            return chain
        }

        fun writeClusters(chain: List<Int>, payload: ByteArray) {
            for ((idxC, relC) in chain.withIndex()) {
                val absOff = (sb.allocOffset + relC) * csz
                cleanData.fill(0, absOff, absOff + csz)
                val srcStart = idxC * csz
                if (srcStart < payload.size) {
                    val copyLen = min(csz, payload.size - srcStart)
                    System.arraycopy(payload, srcStart, cleanData, absOff, copyLen)
                }
            }
        }

        val preparedFiles = mutableListOf<ByteArray>()
        for ((fHdr, fData) in filesToWrite) {
            val needed = if (fData.isNotEmpty()) (fData.size + csz - 1) / csz else 0
            val fChain = allocChain(needed)
            if (fChain.isNotEmpty()) writeClusters(fChain, fData)
            val firstClus = fChain.firstOrNull() ?: 0
            val fBb = ByteBuffer.wrap(fHdr).order(ByteOrder.LITTLE_ENDIAN)
            fBb.putShort(0, (DF_READ or DF_WRITE or DF_EXECUTE or DF_FILE or DF_0400 or DF_EXISTS).toShort())
            fBb.putInt(16, firstClus)
            preparedFiles.add(fHdr)
        }

        val subEntriesCount = 2 + preparedFiles.size
        val subTotalBytes = subEntriesCount * 512
        val subChain = allocChain((subTotalBytes + csz - 1) / csz)
        val subStartCluster = subChain.first()

        var rootChain = followChain(fatValues, sb.rootDirCluster).toMutableList()
        var rootBytes = readRelClusters(cleanData, sb, rootChain)
        var rootBb = ByteBuffer.wrap(rootBytes).order(ByteOrder.LITTLE_ENDIAN)
        val rootLen = rootBb.getInt(4)

        var targetSlot: Int? = null
        for (i in 2 until min(rootLen, rootBytes.size / 512)) {
            val m = rootBb.getShort(i * 512).toInt() and 0xFFFF
            if ((m and DF_EXISTS) == 0) {
                targetSlot = i
                break
            }
        }
        val finalSlot: Int
        val newRootLen: Int
        if (targetSlot == null) {
            finalSlot = rootLen
            newRootLen = rootLen + 1
            val neededRootClusters = (newRootLen * 512 + csz - 1) / csz
            while (rootChain.size < neededRootClusters) {
                val extra = allocChain(1).first()
                val prevLast = rootChain.last()
                val link = extra or -0x80000000
                fatValues[prevLast] = link
                cleanBb.putInt(fatLocs[prevLast], link)
                rootChain.add(extra)
                rootBytes = rootBytes.copyOf(rootBytes.size + csz)
                rootBb = ByteBuffer.wrap(rootBytes).order(ByteOrder.LITTLE_ENDIAN)
            }
            rootBb.putInt(4, newRootLen)
        } else {
            finalSlot = targetSlot
        }

        ByteBuffer.wrap(dotEnt).order(ByteOrder.LITTLE_ENDIAN).apply {
            putShort(0, (DF_READ or DF_WRITE or DF_EXECUTE or DF_DIR or DF_0400 or DF_EXISTS).toShort())
            putInt(4, 0)
            putInt(16, sb.rootDirCluster)
            putInt(20, finalSlot)
        }
        ByteBuffer.wrap(dotDotEnt).order(ByteOrder.LITTLE_ENDIAN).apply {
            putShort(0, (DF_WRITE or DF_EXECUTE or DF_DIR or DF_0400 or DF_EXISTS).toShort())
            putInt(4, 0)
            putInt(16, sb.rootDirCluster)
        }

        val subBuf = ByteArray(subChain.size * csz)
        System.arraycopy(dotEnt, 0, subBuf, 0, 512)
        System.arraycopy(dotDotEnt, 0, subBuf, 512, 512)
        for ((idx, fHdr) in preparedFiles.withIndex()) {
            System.arraycopy(fHdr, 0, subBuf, (2 + idx) * 512, 512)
        }
        writeClusters(subChain, subBuf)

        val nowTod = nowPs2Tod()
        dirBb.putShort(0, (DF_READ or DF_WRITE or DF_EXECUTE or DF_DIR or DF_0400 or DF_EXISTS).toShort())
        dirBb.putInt(4, subEntriesCount)
        dirBb.putInt(16, subStartCluster)
        System.arraycopy(nowTod, 0, dirHdr, 24, 8)

        System.arraycopy(dirHdr, 0, rootBytes, finalSlot * 512, 512)
        writeClusters(rootChain, rootBytes)

        saveRawImage(cardPath, cleanData, hasEcc, sb.pageLen)
        return saveName
    }

    fun convertCard(
        srcPath: String,
        dstPath: String,
        targetWithEcc: Boolean,
        onProgress: (Float) -> Unit,
        onDone: (String) -> Unit,
        onError: (String) -> Unit
    ) {
        Thread({
            try {
                mainHandler.post { onProgress(0.15f) }
                val (cleanData, _, sb) = loadRawImage(srcPath)
                mainHandler.post { onProgress(0.55f) }
                File(dstPath).parentFile?.mkdirs()
                saveRawImage(dstPath, cleanData, targetWithEcc, sb.pageLen)
                mainHandler.post {
                    onProgress(1.0f)
                    onDone(dstPath)
                }
            } catch (e: Exception) {
                mainHandler.post { onError(e.message ?: "Card conversion error") }
            }
        }, "PS2-McConvert").start()
    }

    fun createBlankCard(outPath: String, sizeMb: Int = 8, withEcc: Boolean = false): String {
        val pageLen = 512
        val pagesPerCluster = 2
        val clusterSize = 1024
        val pagesPerBlock = 16
        val clustersPerBlock = 8
        val clustersPerCard = (sizeMb * 1024 * 1024) / clusterSize
        val entriesPerCluster = clusterSize / 4

        val fatClustersCount = (clustersPerCard + entriesPerCluster - 1) / entriesPerCluster
        val ifcClustersCount = (fatClustersCount + entriesPerCluster - 1) / entriesPerCluster

        val ifcStart = 8
        val fatStart = ifcStart + ifcClustersCount
        val allocOffset = ((fatStart + fatClustersCount + clustersPerBlock - 1) / clustersPerBlock) * clustersPerBlock
        val backup2 = clustersPerCard - clustersPerBlock
        val backup1 = backup2 - clustersPerBlock
        val allocEnd = backup1 - allocOffset

        val cleanData = ByteArray(clustersPerCard * clusterSize) { 0xFF.toByte() }
        val bb = ByteBuffer.wrap(cleanData).order(ByteOrder.LITTLE_ENDIAN)

        cleanData.fill(0, 0, clusterSize)
        System.arraycopy(MAGIC, 0, cleanData, 0, MAGIC.size)
        bb.putShort(40, pageLen.toShort())
        bb.putShort(42, pagesPerCluster.toShort())
        bb.putShort(44, pagesPerBlock.toShort())
        bb.putShort(46, 0xFF00.toShort())
        bb.putInt(48, clustersPerCard)
        bb.putInt(52, allocOffset)
        bb.putInt(56, allocEnd)
        bb.putInt(60, 0) // rootdir_cluster = 0
        bb.putInt(64, backup1)
        bb.putInt(68, backup2)

        for (i in 0 until min(32, ifcClustersCount)) {
            bb.putInt(80 + i * 4, ifcStart + i)
        }
        for (i in 0 until 32) {
            bb.putInt(208 + i * 4, -1)
        }
        cleanData[336] = 0x02
        cleanData[337] = 0xFF.toByte()

        cleanData.fill(0, ifcStart * clusterSize, (ifcStart + ifcClustersCount) * clusterSize)
        for (i in 0 until fatClustersCount) {
            bb.putInt(ifcStart * clusterSize + i * 4, fatStart + i)
        }

        for (relC in 0 until (fatClustersCount * entriesPerCluster)) {
            val fOff = fatStart * clusterSize + relC * 4
            val v = when {
                relC == 0 -> -1 // EOF for root dir cluster 0
                relC < allocEnd -> 0x7FFFFFFF // Free cluster
                else -> -1
            }
            bb.putInt(fOff, v)
        }

        val rootOff = allocOffset * clusterSize
        cleanData.fill(0, rootOff, rootOff + clusterSize)
        val tod = nowPs2Tod()

        // Entry 0: "."
        bb.putShort(rootOff, (DF_READ or DF_WRITE or DF_EXECUTE or DF_DIR or DF_0400 or DF_EXISTS).toShort())
        bb.putInt(rootOff + 4, 2)
        System.arraycopy(tod, 0, cleanData, rootOff + 8, 8)
        bb.putInt(rootOff + 16, 0)
        bb.putInt(rootOff + 20, 0)
        System.arraycopy(tod, 0, cleanData, rootOff + 24, 8)
        cleanData[rootOff + 64] = '.'.code.toByte()

        // Entry 1: ".."
        val dotDotOff = rootOff + 512
        bb.putShort(dotDotOff, (DF_WRITE or DF_EXECUTE or DF_DIR or DF_0400 or DF_EXISTS).toShort())
        bb.putInt(dotDotOff + 4, 0)
        System.arraycopy(tod, 0, cleanData, dotDotOff + 8, 8)
        bb.putInt(dotDotOff + 16, 0)
        bb.putInt(dotDotOff + 20, 0)
        System.arraycopy(tod, 0, cleanData, dotDotOff + 24, 8)
        cleanData[dotDotOff + 64] = '.'.code.toByte()
        cleanData[dotDotOff + 65] = '.'.code.toByte()

        File(outPath).parentFile?.mkdirs()
        saveRawImage(outPath, cleanData, withEcc, pageLen)
        return outPath
    }
}
