package com.ps2manager.app.ui

import android.app.AlertDialog
import android.content.Context
import android.content.Intent
import android.graphics.BitmapFactory
import android.graphics.Color
import android.net.Uri
import android.os.Environment
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.CheckBox
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.SeekBar
import android.widget.Switch
import android.widget.TextView
import com.ps2manager.app.MainActivity
import com.ps2manager.app.core.Cfg
import com.ps2manager.app.core.CrashReporter
import com.ps2manager.app.core.GameAnalyzer
import com.ps2manager.app.core.SoundFx
import com.ps2manager.app.core.SysLogger
import com.ps2manager.app.core.THEMES
import com.ps2manager.app.core.TelemetryManager
import com.ps2manager.app.core.formatSize
import com.ps2manager.app.core.t
import com.ps2manager.app.workers.APAManager
import com.ps2manager.app.workers.ApaPartitionInfo
import com.ps2manager.app.workers.BatchIsoZsoWorker
import com.ps2manager.app.workers.BinConverter
import com.ps2manager.app.workers.CloneAndMigrateWorker
import com.ps2manager.app.workers.DriveManager
import com.ps2manager.app.workers.OplAppsManager
import com.ps2manager.app.workers.PopStarterConverter
import com.ps2manager.app.workers.RealIsoTool
import com.ps2manager.app.workers.WidescreenNtscPatcher
import java.io.File
import java.util.Locale

class IsoStudioPageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    private val modes = listOf(t("iso_mode_ext"), t("iso_mode_rep"), t("iso_mode_zso"), t("iso_mode_bin"), t("iso_mode_batch_zso"))
    private var curModeIdx = 0
    private val cardSingle: LinearLayout
    private val cardBatch: LinearLayout
    private val entSrc: EditText
    private val entDst: EditText
    private val zsoRow: LinearLayout
    private val cmbZso: DesktopUI.CtkOptionMenu
    private val btnAction: TextView
    private val prog: DesktopUI.CtkProgressBar

    // Batch ISO <-> ZSO state
    private val batchQueue = mutableListOf<String>()
    private val entBatchOut: EditText
    private val cmbBatchLvl: DesktopUI.CtkOptionMenu
    private val lblBatchEst: TextView
    private val txtBatchQueue: EditText
    private val lblBatchStatus: TextView
    private val progBatch: DesktopUI.CtkProgressBar
    private val btnBatchStart: TextView
    private val btnBatchCancel: TextView
    private var batchWorker: BatchIsoZsoWorker? = null

    init {
        orientation = VERTICAL
        addView(
            DesktopUI.pageHeader(context, t("tab_iso"), ""),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 10)
            }
        )

        val seg = DesktopUI.CtkSegmentedTabs(context, modes) { onModeChange(it) }
        addView(seg, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 10)
        })

        val scroll = ScrollView(context).apply { isVerticalScrollBarEnabled = false }
        val host = FrameLayout(context)

        cardSingle = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 18), DesktopUI.dp(context, 16), DesktopUI.dp(context, 18), DesktopUI.dp(context, 16))
        }

        cardSingle.addView(DesktopUI.label(context, t("iso_file"), sizeSp = 11.5f, typeface = DesktopUI.FONT_BOLD))
        val sRow = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 12))
        }
        entSrc = DesktopUI.entry(context, heightDp = 33, bgKey = "bg_main")
        sRow.addView(entSrc, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        sRow.addView(DesktopUI.button(context, t("btn_browse"), heightDp = 33, widthDp = 92) {
            browseSrc()
        })
        cardSingle.addView(sRow)

        cardSingle.addView(DesktopUI.label(context, t("iso_out"), sizeSp = 11.5f, typeface = DesktopUI.FONT_BOLD))
        val dRow = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 12))
        }
        entDst = DesktopUI.entry(context, heightDp = 33, bgKey = "bg_main")
        dRow.addView(entDst, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        dRow.addView(DesktopUI.button(context, t("btn_browse"), heightDp = 33, widthDp = 92) {
            browseDst()
        })
        cardSingle.addView(dRow)

        zsoRow = LinearLayout(context).apply {
            orientation = HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            visibility = View.GONE
            setPadding(0, 0, 0, DesktopUI.dp(context, 12))
        }
        zsoRow.addView(DesktopUI.label(context, t("iso_zso_lvl"), sizeSp = 11f, typeface = DesktopUI.FONT_BOLD).apply {
            setPadding(0, 0, DesktopUI.dp(context, 10), 0)
        })
        cmbZso = DesktopUI.CtkOptionMenu(
            context,
            listOf("Fast (LZ4 Standard - Recommended)", "Ultra (LZ4-HC Maximum Compression)"),
            heightDp = 31
        )
        zsoRow.addView(cmbZso, LayoutParams(DesktopUI.dp(context, 280), LayoutParams.WRAP_CONTENT))
        cardSingle.addView(zsoRow)

        btnAction = DesktopUI.button(context, t("iso_btn_ext"), fgKey = "accent", heightDp = 40, fontSizeSp = 12f) {
            execute()
        }
        cardSingle.addView(btnAction, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 14)
        })

        prog = DesktopUI.CtkProgressBar(context, colorKey = "highlight", heightDp = 6)
        cardSingle.addView(prog, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        host.addView(cardSingle, FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))

        // 5th sub-tab: Batch ISO <-> ZSO + Live Space Estimator
        cardBatch = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 16), DesktopUI.dp(context, 14), DesktopUI.dp(context, 16), DesktopUI.dp(context, 14))
            visibility = View.GONE
        }
        val bTop = LinearLayout(context).apply { orientation = HORIZONTAL }
        bTop.addView(DesktopUI.button(context, t("iso_batch_add"), fgKey = "accent", heightDp = 33, fontSizeSp = 10.5f) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("iso_batch_add"), listOf("iso", "zso")) { fp ->
                if (fp.isNotBlank() && !batchQueue.contains(fp)) {
                    batchQueue.add(fp)
                    refreshBatchEstimate()
                }
            }
        }, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 4) })
        bTop.addView(DesktopUI.button(context, t("iso_batch_folder"), fgKey = "chip_bg", textColorHex = Cfg.getColorHex("text_main"), heightDp = 33, fontSizeSp = 10.5f, hasBorder = true) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FOLDER, t("iso_batch_folder")) { dir ->
                val found = File(dir).listFiles()?.filter {
                    it.isFile && (it.name.endsWith(".iso", true) || it.name.endsWith(".zso", true))
                }?.sortedBy { it.name } ?: emptyList()
                for (f in found) {
                    if (!batchQueue.contains(f.absolutePath)) batchQueue.add(f.absolutePath)
                }
                refreshBatchEstimate()
            }
        }, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 4); marginEnd = DesktopUI.dp(context, 4) })
        bTop.addView(DesktopUI.button(context, t("batch_clear"), fgKey = "danger", heightDp = 33, widthDp = 76, fontSizeSp = 10.5f) {
            SoundFx.playClick()
            batchQueue.clear()
            refreshBatchEstimate()
        })
        cardBatch.addView(bTop, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val bOutRow = LinearLayout(context).apply {
            orientation = HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        entBatchOut = DesktopUI.entry(context, placeholder = t("iso_batch_out_lbl"), heightDp = 31, bgKey = "bg_main")
        bOutRow.addView(entBatchOut, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 6) })
        bOutRow.addView(DesktopUI.button(context, t("btn_browse"), fgKey = "chip_bg", textColorHex = Cfg.getColorHex("text_main"), heightDp = 31, widthDp = 82, hasBorder = true) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FOLDER, t("iso_batch_out_lbl")) { dir ->
                entBatchOut.setText(dir)
            }
        })
        cardBatch.addView(bOutRow, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        cmbBatchLvl = DesktopUI.CtkOptionMenu(
            context,
            listOf("Fast (LZ4 Standard - Recommended)", "Ultra (LZ4-HC Maximum Compression)"),
            heightDp = 30
        ) { refreshBatchEstimate() }
        cardBatch.addView(cmbBatchLvl, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        lblBatchEst = DesktopUI.label(context, t("iso_batch_empty"), sizeSp = 10f, colorKey = "highlight", typeface = DesktopUI.FONT_MONO_BOLD)
        cardBatch.addView(lblBatchEst, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 6)
        })

        txtBatchQueue = DesktopUI.textbox(context, initialText = t("iso_batch_empty"), heightDp = 96, editable = false, bgKey = "bg_main")
        cardBatch.addView(txtBatchQueue, LayoutParams(LayoutParams.MATCH_PARENT, DesktopUI.dp(context, 96)).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        lblBatchStatus = DesktopUI.label(context, "", sizeSp = 10f, colorKey = "text_muted")
        cardBatch.addView(lblBatchStatus, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 4)
        })

        progBatch = DesktopUI.CtkProgressBar(context, colorKey = "highlight", heightDp = 6)
        cardBatch.addView(progBatch, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 10)
        })

        val bAct = LinearLayout(context).apply { orientation = HORIZONTAL }
        btnBatchStart = DesktopUI.button(context, t("iso_batch_start"), fgKey = "success", heightDp = 38, fontSizeSp = 11.5f) {
            startBatchConvert()
        }
        btnBatchCancel = DesktopUI.button(context, t("btn_cancel"), fgKey = "danger", widthDp = 96, heightDp = 38, fontSizeSp = 11f) {
            SoundFx.playCancel()
            batchWorker?.cancel()
        }.apply { isEnabled = false }
        bAct.addView(btnBatchStart, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 6) })
        bAct.addView(btnBatchCancel)
        cardBatch.addView(bAct)

        host.addView(cardBatch, FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        scroll.addView(host)
        addView(scroll, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
    }

    private fun refreshBatchEstimate() {
        if (batchQueue.isEmpty()) {
            lblBatchEst.text = t("iso_batch_empty")
            txtBatchQueue.setText(t("iso_batch_empty"))
            return
        }
        val snapshot = batchQueue.toList()
        val highComp = "Ultra" in cmbBatchLvl.get()
        txtBatchQueue.setText(snapshot.mapIndexed { idx, p -> "${idx + 1}. ${File(p).name} (${formatSize(File(p).length())})" }.joinToString("\n"))
        lblBatchEst.text = "Estimating space for ${snapshot.size} file(s)..."
        Thread {
            var inSum = 0L
            var estOutSum = 0L
            for (p in snapshot) {
                val (rawSz, estSz) = RealIsoTool.estimateZsoOutputSize(p, highComp)
                inSum += rawSz
                estOutSum += estSz
            }
            val diff = inSum - estOutSum
            val diffStr = if (diff >= 0) "Saves ~${formatSize(diff)}" else "Expands +${formatSize(-diff)}"
            post {
                lblBatchEst.text = "Queue: ${snapshot.size} | Input: ${formatSize(inSum)} -> Est. Output: ${formatSize(estOutSum)} ($diffStr)"
            }
        }.start()
    }

    private fun startBatchConvert() {
        SoundFx.playClick()
        if (batchQueue.isEmpty()) {
            SoundFx.playWarning()
            DesktopUI.msgBoxInfo(context, t("warning"), t("iso_batch_empty"))
            return
        }
        btnBatchStart.isEnabled = false
        btnBatchCancel.isEnabled = true
        progBatch.set(0f)
        app.beginTabTask("iso")
        val w = BatchIsoZsoWorker(
            files = batchQueue.toList(),
            outDir = entBatchOut.text.toString().trim(),
            highCompression = "Ultra" in cmbBatchLvl.get(),
            onProgress = { p, st ->
                progBatch.set(p)
                lblBatchStatus.text = st
            },
            onDone = { count, totalIn, totalOut ->
                app.endTabTask("iso")
                batchWorker = null
                btnBatchStart.isEnabled = true
                btnBatchCancel.isEnabled = false
                progBatch.set(1f)
                SoundFx.playSuccess()
                val diff = totalIn - totalOut
                val summary = "${t("iso_batch_done")}\nFiles: $count\nInput: ${formatSize(totalIn)} -> Output: ${formatSize(totalOut)}" +
                    if (diff >= 0) "\nSaved: ${formatSize(diff)}" else ""
                DesktopUI.msgBoxInfo(context, t("success"), summary)
            },
            onError = { err ->
                app.endTabTask("iso")
                batchWorker = null
                btnBatchStart.isEnabled = true
                btnBatchCancel.isEnabled = false
                lblBatchStatus.text = err
                SoundFx.playError()
                CrashReporter.handleOperationError(context, "Batch ISO / ZSO", err)
            }
        )
        batchWorker = w
        w.start()
    }

    private fun onModeChange(label: String) {
        curModeIdx = modes.indexOf(label).coerceAtLeast(0)
        if (curModeIdx == 4) {
            cardSingle.visibility = View.GONE
            cardBatch.visibility = View.VISIBLE
            return
        }
        cardBatch.visibility = View.GONE
        cardSingle.visibility = View.VISIBLE
        entSrc.setText("")
        entDst.setText("")
        val btnKeys = listOf("iso_btn_ext", "iso_btn_rep", "iso_btn_zso", "iso_btn_bin")
        btnAction.text = t(btnKeys[curModeIdx])
        zsoRow.visibility = if (curModeIdx == 2) View.VISIBLE else View.GONE
    }

    private fun browseSrc() {
        SoundFx.playClick()
        when (curModeIdx) {
            1 -> DesktopFileDialog.show(context, FileDialogMode.OPEN_FOLDER, t("iso_file")) { p ->
                entSrc.setText(p)
                if (entDst.text.toString().isBlank()) {
                    entDst.setText("${p.trimEnd('/', '\\')}_Repacked.iso")
                }
            }
            3 -> DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("iso_file"), listOf("bin")) { p ->
                entSrc.setText(p)
                if (entDst.text.toString().isBlank()) {
                    val f = File(p)
                    entDst.setText(File(f.parentFile, "${f.nameWithoutExtension}.iso").absolutePath)
                }
            }
            else -> DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("iso_file"), listOf("iso")) { p ->
                entSrc.setText(p)
                if (entDst.text.toString().isBlank()) {
                    val f = File(p)
                    val base = File(f.parentFile, f.nameWithoutExtension).absolutePath
                    if (curModeIdx == 0) entDst.setText("${base}_Extracted")
                    else if (curModeIdx == 2) entDst.setText("$base.zso")
                }
            }
        }
    }

    private fun browseDst() {
        SoundFx.playClick()
        val initParent = entSrc.text.toString().trim().let { if (it.isNotEmpty()) File(it).parent else null }
        when (curModeIdx) {
            0 -> DesktopFileDialog.show(context, FileDialogMode.OPEN_FOLDER, t("iso_out"), initialDir = initParent) { p ->
                entDst.setText(p)
            }
            2 -> DesktopFileDialog.show(context, FileDialogMode.SAVE_FILE, t("iso_out"), listOf("zso"), initialDir = initParent, defaultFileName = "Game.zso") { p ->
                entDst.setText(p)
            }
            else -> DesktopFileDialog.show(context, FileDialogMode.SAVE_FILE, t("iso_out"), listOf("iso"), initialDir = initParent, defaultFileName = "Game.iso") { p ->
                entDst.setText(p)
            }
        }
    }

    private fun execute() {
        SoundFx.playClick()
        val s = entSrc.text.toString().trim()
        val d = entDst.text.toString().trim()
        if (s.isEmpty() || d.isEmpty()) {
            SoundFx.playError()
            DesktopUI.msgBoxError(context, t("error"), t("iso_empty"))
            return
        }
        btnAction.isEnabled = false
        prog.set(0f)
        app.beginTabTask("iso")

        val onOk: () -> Unit = {
            app.endTabTask("iso")
            btnAction.isEnabled = true
            prog.set(1f)
            SoundFx.playSuccess()
            DesktopUI.msgBoxInfo(context, t("success"), "${t("iso_succ")}\n$d")
        }
        val onErr: (String) -> Unit = { err ->
            app.endTabTask("iso")
            btnAction.isEnabled = true
            SoundFx.playError()
            CrashReporter.handleOperationError(context, "Estúdio ISO / ZSO", err)
        }

        when (curModeIdx) {
            0 -> RealIsoTool.extract(s, d, { prog.set(it) }, onOk, onErr)
            1 -> RealIsoTool.repack(s, d, { prog.set(it) }, onOk, onErr)
            2 -> RealIsoTool.compressZso(s, d, cmbZso.get(), { prog.set(it) }, onOk, onErr)
            else -> BinConverter.convert(s, d, { prog.set(it) }, { onOk() }, onErr, ps1Mode = true)
        }
    }

    override fun refresh() {}
}

class IsoPatcherV2PageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    private var entIso: EditText
    private lateinit var entOut: EditText
    private var entPatch: EditText
    private val swWide: Switch
    private val swNtsc: Switch
    private val swReg: Switch
    private val btnRun: TextView
    private val prog: DesktopUI.CtkProgressBar

    init {
        orientation = VERTICAL
        addView(
            DesktopUI.pageHeader(context, t("tab_patcher"), t("patch_sub")),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 10)
            }
        )

        val card = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 18), DesktopUI.dp(context, 14), DesktopUI.dp(context, 18), DesktopUI.dp(context, 14))
        }

        card.addView(DesktopUI.label(context, t("patch_iso"), sizeSp = 11f, typeface = DesktopUI.FONT_BOLD))
        val r1 = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 3), 0, DesktopUI.dp(context, 8))
        }
        entIso = DesktopUI.entry(context, heightDp = 31, bgKey = "bg_main")
        r1.addView(entIso, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        r1.addView(DesktopUI.button(context, t("btn_browse"), heightDp = 31, widthDp = 88) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("patch_iso"), listOf("iso")) { f ->
                entIso.setText(f)
                if (entOut.text.toString().isBlank()) {
                    val file = File(f)
                    entOut.setText(File(file.parentFile, "${file.nameWithoutExtension}_16x9_Patched.iso").absolutePath)
                }
            }
        })
        card.addView(r1)

        card.addView(DesktopUI.label(context, t("patch_out"), sizeSp = 11f, typeface = DesktopUI.FONT_BOLD))
        val r2 = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 3), 0, DesktopUI.dp(context, 8))
        }
        entOut = DesktopUI.entry(context, heightDp = 31, bgKey = "bg_main")
        r2.addView(entOut, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        r2.addView(DesktopUI.button(context, t("btn_browse"), heightDp = 31, widthDp = 88) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.SAVE_FILE, t("patch_out"), listOf("iso"), defaultFileName = "Game_16x9_Patched.iso") { f ->
                entOut.setText(f)
            }
        })
        card.addView(r2)

        card.addView(DesktopUI.label(context, t("patch_file"), sizeSp = 11f, typeface = DesktopUI.FONT_BOLD))
        val r3 = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 3), 0, DesktopUI.dp(context, 10))
        }
        entPatch = DesktopUI.entry(context, heightDp = 31, bgKey = "bg_main")
        r3.addView(entPatch, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        r3.addView(DesktopUI.button(context, t("btn_browse"), heightDp = 31, widthDp = 88) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("patch_file"), listOf("ips", "pnach")) { f ->
                entPatch.setText(f)
            }
        })
        card.addView(r3)

        val opts = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "chip").apply {
            setPadding(DesktopUI.dp(context, 12), DesktopUI.dp(context, 6), DesktopUI.dp(context, 12), DesktopUI.dp(context, 6))
        }
        val (rw, s1) = DesktopUI.switchRow(context, t("patch_wide"), true, isBold = true) { SoundFx.playClick() }
        val (rn, s2) = DesktopUI.switchRow(context, t("patch_ntsc"), false, isBold = true) { SoundFx.playClick() }
        val (rr, s3) = DesktopUI.switchRow(context, t("patch_reg"), true) { SoundFx.playClick() }
        swWide = s1
        swNtsc = s2
        swReg = s3
        opts.addView(rw)
        opts.addView(rn)
        opts.addView(rr)
        card.addView(opts, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 10)
        })

        btnRun = DesktopUI.button(context, t("patch_btn"), fgKey = "accent", heightDp = 38, fontSizeSp = 12f) {
            applyAllPatches()
        }
        card.addView(btnRun, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 10)
        })

        prog = DesktopUI.CtkProgressBar(context, colorKey = "highlight", heightDp = 6)
        card.addView(prog, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        addView(card, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
    }

    private fun applyAllPatches() {
        SoundFx.playClick()
        btnRun.isEnabled = false
        prog.set(0f)
        app.beginTabTask("patcher")
        WidescreenNtscPatcher.patchIso(
            isoIn = entIso.text.toString().trim(),
            isoOut = entOut.text.toString().trim(),
            patchFile = entPatch.text.toString().trim(),
            applyWide = swWide.isChecked,
            applyNtsc = swNtsc.isChecked,
            removeRegion = swReg.isChecked,
            onProgress = { prog.set(it) },
            onDone = { rep ->
                app.endTabTask("patcher")
                btnRun.isEnabled = true
                SoundFx.playSuccess()
                DesktopUI.msgBoxInfo(context, t("success"), "${t("patch_success")}\n\n$rep")
            },
            onError = { err ->
                app.endTabTask("patcher")
                btnRun.isEnabled = true
                SoundFx.playError()
                CrashReporter.handleOperationError(context, "Patcher 16:9 & NTSC", err)
            }
        )
    }

    override fun refresh() {}
}

class PopStarterPageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    private val entSrc: EditText
    private val lblCueInfo: TextView
    private val entName: EditText
    private val entDestDir: EditText
    private val btnConv: TextView
    private val prog: DesktopUI.CtkProgressBar

    init {
        orientation = VERTICAL
        addView(
            DesktopUI.pageHeader(context, t("tab_pops"), t("pops_sub")),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 12)
            }
        )

        val card = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 20), DesktopUI.dp(context, 16), DesktopUI.dp(context, 20), DesktopUI.dp(context, 16))
        }

        card.addView(DesktopUI.label(context, t("pops_src"), sizeSp = 11.5f, typeface = DesktopUI.FONT_BOLD))
        val rSrc = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 6))
        }
        entSrc = DesktopUI.entry(context, heightDp = 33, bgKey = "bg_main")
        rSrc.addView(entSrc, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        rSrc.addView(DesktopUI.button(context, t("btn_browse"), heightDp = 33, widthDp = 96) {
            browsePs1()
        })
        card.addView(rSrc)

        lblCueInfo = DesktopUI.label(context, "—", sizeSp = 10.5f, colorKey = "highlight", typeface = DesktopUI.FONT_MONO).apply {
            setPadding(0, 0, 0, DesktopUI.dp(context, 10))
        }
        card.addView(lblCueInfo)

        card.addView(DesktopUI.label(context, t("pops_name"), sizeSp = 11.5f, typeface = DesktopUI.FONT_BOLD))
        entName = DesktopUI.entry(context, heightDp = 33, bgKey = "bg_main")
        card.addView(entName, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 4)
            bottomMargin = DesktopUI.dp(context, 12)
        })

        card.addView(DesktopUI.label(context, t("pops_dest_note"), sizeSp = 10.5f, colorKey = "text_muted"))
        val rDst = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 14))
        }
        val initPopsDir = DriveManager.getPrimaryUsbMountpoint()?.let { File(it, "POPS").apply { mkdirs() }.absolutePath }
            ?: PopStarterConverter.getUserDownloadsDir()
        entDestDir = DesktopUI.entry(context, initialText = initPopsDir, heightDp = 32, bgKey = "bg_main", isMono = true)
        rDst.addView(entDestDir, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        rDst.addView(DesktopUI.button(context, t("btn_browse"), fgKey = "chip_bg", heightDp = 32, widthDp = 96, hasBorder = true) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FOLDER, t("pops_dest_note"), initialDir = entDestDir.text.toString()) { dir ->
                entDestDir.setText(dir)
            }
        })
        card.addView(rDst)

        btnConv = DesktopUI.button(context, t("pops_btn"), fgKey = "accent", heightDp = 38, fontSizeSp = 12f) {
            startVcdConvert()
        }
        card.addView(btnConv, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 12)
        })

        prog = DesktopUI.CtkProgressBar(context, colorKey = "highlight", heightDp = 6)
        card.addView(prog, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        addView(card, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
    }

    private fun browsePs1() {
        SoundFx.playClick()
        DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("pops_src"), listOf("cue", "bin", "img")) { fp ->
            entSrc.setText(fp)
            val base = File(fp).nameWithoutExtension
            entName.setText("$base.VCD")
            try {
                val parsed = PopStarterConverter.parseCueOrBin(fp)
                val estSz = formatSize(0x100000L + parsed.totalSectors.toLong() * 2352L)
                lblCueInfo.setTextColor(Cfg.getColorInt("highlight"))
                lblCueInfo.text = "${parsed.tracks.size} track(s) • ${parsed.filesEntries.size} file(s) • ${parsed.totalSectors} sectors (~$estSz)"
            } catch (e: Exception) {
                lblCueInfo.setTextColor(Cfg.getColorInt("warning"))
                lblCueInfo.text = "Aviso: ${e.message ?: "Arquivo inválido"}"
            }
        }
    }

    private fun startVcdConvert() {
        SoundFx.playClick()
        val src = entSrc.text.toString().trim()
        if (src.isEmpty() || !File(src).exists()) {
            SoundFx.playError()
            DesktopUI.msgBoxError(context, t("error"), t("iso_empty"))
            return
        }
        btnConv.isEnabled = false
        prog.set(0f)
        app.beginTabTask("pops")
        PopStarterConverter.convertToVcd(
            srcPath = src,
            desiredName = entName.text.toString().trim(),
            destFolder = entDestDir.text.toString().trim(),
            onProgress = { prog.set(it) },
            onDone = { outVcd ->
                app.endTabTask("pops")
                btnConv.isEnabled = true
                prog.set(1f)
                SoundFx.playSuccess()
                app.notifyToast(t("pops_done"), "success")
                DesktopUI.msgBoxInfo(context, t("success"), "${t("pops_done")}\n\n$outVcd")
            },
            onError = { err ->
                app.endTabTask("pops")
                btnConv.isEnabled = true
                SoundFx.playError()
                CrashReporter.handleOperationError(context, "PS1 POPStarter (.VCD)", err)
            }
        )
    }

    override fun refresh() {
        val usbMp = DriveManager.getPrimaryUsbMountpoint()
        if (!usbMp.isNullOrEmpty()) {
            entDestDir.setText(File(usbMp, "POPS").apply { mkdirs() }.absolutePath)
        }
    }
}

class DvdBurnerPageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    private val entIso: EditText
    private val cmbDrv: DesktopUI.CtkOptionMenu
    private val cmbSpd: DesktopUI.CtkOptionMenu
    private val lblStatus: TextView
    private val prog: DesktopUI.CtkProgressBar

    init {
        orientation = VERTICAL
        addView(
            DesktopUI.pageHeader(context, t("burn_title"), ""),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 12)
            }
        )

        val card = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 18), DesktopUI.dp(context, 16), DesktopUI.dp(context, 18), DesktopUI.dp(context, 16))
        }
        card.addView(DesktopUI.label(context, t("burn_iso"), sizeSp = 11.5f, typeface = DesktopUI.FONT_BOLD))
        val rIso = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 12))
        }
        entIso = DesktopUI.entry(context, heightDp = 33, bgKey = "bg_main")
        rIso.addView(entIso, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        rIso.addView(DesktopUI.button(context, t("btn_select"), heightDp = 33, widthDp = 90) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("burn_iso"), listOf("iso")) { fp ->
                entIso.setText(fp)
            }
        })
        card.addView(rIso)

        card.addView(DesktopUI.label(context, t("burn_drv"), sizeSp = 11.5f, typeface = DesktopUI.FONT_BOLD))
        cmbDrv = DesktopUI.CtkOptionMenu(context, listOf(t("burn_no_drives")), heightDp = 33)
        card.addView(cmbDrv, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 4)
            bottomMargin = DesktopUI.dp(context, 12)
        })

        card.addView(DesktopUI.label(context, t("burn_spd"), sizeSp = 11.5f, typeface = DesktopUI.FONT_BOLD))
        cmbSpd = DesktopUI.CtkOptionMenu(context, listOf("2x", "4x (PS2 Recommended)", "8x", "MAX"), "4x (PS2 Recommended)", heightDp = 33)
        card.addView(cmbSpd, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 4)
            bottomMargin = DesktopUI.dp(context, 16)
        })

        card.addView(DesktopUI.button(context, t("burn_btn"), fgKey = "danger", heightDp = 40, fontSizeSp = 12f) {
            SoundFx.playClick()
            val iso = entIso.text.toString().trim()
            if (iso.isEmpty() || !File(iso).exists()) {
                SoundFx.playError()
                DesktopUI.msgBoxError(context, t("error"), t("burn_err_select_iso"))
                return@button
            }
            SoundFx.playError()
            DesktopUI.msgBoxError(context, t("error"), t("burn_err_nomedia"))
        }, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        lblStatus = DesktopUI.label(context, t("burn_ready"), sizeSp = 10.5f, colorKey = "text_muted").apply {
            gravity = Gravity.CENTER
        }
        card.addView(lblStatus, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 4)
        })
        prog = DesktopUI.CtkProgressBar(context, colorKey = "accent", heightDp = 6)
        card.addView(prog, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        addView(card, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
    }

    override fun refresh() {}
}

class OpticalDiscPageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    private val tabs = listOf(t("tab_rip"), t("tab_disc"))
    private val body: FrameLayout
    private val fRip: LinearLayout
    private val fAna: LinearLayout

    init {
        orientation = VERTICAL
        addView(
            DesktopUI.pageHeader(context, t("tab_rip"), ""),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 10)
            }
        )

        val seg = DesktopUI.CtkSegmentedTabs(context, tabs) { sw(it) }
        addView(seg, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 10)
        })

        body = FrameLayout(context)
        addView(body, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))

        fRip = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 18), DesktopUI.dp(context, 16), DesktopUI.dp(context, 18), DesktopUI.dp(context, 16))
        }
        fAna = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 18), DesktopUI.dp(context, 16), DesktopUI.dp(context, 18), DesktopUI.dp(context, 16))
        }

        // Rip subpage
        fRip.addView(DesktopUI.label(context, t("disc_drv"), sizeSp = 11f, typeface = DesktopUI.FONT_BOLD))
        val rSrc = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 12))
        }
        val entRipSrc = DesktopUI.entry(context, placeholder = t("disc_none"), heightDp = 33, bgKey = "bg_main")
        rSrc.addView(entRipSrc, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        rSrc.addView(DesktopUI.button(context, t("btn_browse"), heightDp = 33, widthDp = 90) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("disc_drv"), listOf("iso", "bin", "img")) { fp ->
                entRipSrc.setText(fp)
            }
        })
        fRip.addView(rSrc)

        fRip.addView(DesktopUI.label(context, t("rip_out"), sizeSp = 11f, typeface = DesktopUI.FONT_BOLD))
        val rOut = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 16))
        }
        val entRipOut = DesktopUI.entry(context, heightDp = 33, bgKey = "bg_main")
        rOut.addView(entRipOut, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        rOut.addView(DesktopUI.button(context, t("btn_browse"), heightDp = 33, widthDp = 90) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.SAVE_FILE, t("rip_out"), listOf("iso"), defaultFileName = "PS2_DISC.iso") { fp ->
                entRipOut.setText(fp)
            }
        })
        fRip.addView(rOut)

        val progRip = DesktopUI.CtkProgressBar(context, colorKey = "highlight", heightDp = 6)
        fRip.addView(progRip, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 12)
        })
        fRip.addView(DesktopUI.button(context, t("rip_btn"), fgKey = "accent", heightDp = 38) {
            SoundFx.playClick()
            val src = entRipSrc.text.toString().trim()
            val dst = entRipOut.text.toString().trim()
            if (src.isEmpty() || !File(src).exists() || dst.isEmpty()) {
                SoundFx.playError()
                DesktopUI.msgBoxError(context, t("error"), t("iso_empty"))
                return@button
            }
            if (src.lowercase(Locale.US).endsWith(".bin")) {
                BinConverter.convert(src, dst, { progRip.set(it) }, {
                    SoundFx.playSuccess()
                    DesktopUI.msgBoxInfo(context, t("success"), "${t("rip_done")}\n$dst")
                }, { err ->
                    SoundFx.playError()
                    DesktopUI.msgBoxError(context, t("error"), err)
                }, ps1Mode = false)
            } else {
                Thread {
                    try {
                        File(src).copyTo(File(dst), overwrite = true)
                        post {
                            progRip.set(1f)
                            SoundFx.playSuccess()
                            DesktopUI.msgBoxInfo(context, t("success"), "${t("rip_done")}\n$dst")
                        }
                    } catch (e: Exception) {
                        post {
                            SoundFx.playError()
                            DesktopUI.msgBoxError(context, t("error"), e.message ?: "Error")
                        }
                    }
                }.start()
            }
        })

        // Analyze subpage
        val rAna = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, 0, 0, DesktopUI.dp(context, 10))
        }
        val entAnaSrc = DesktopUI.entry(context, placeholder = "Select .iso / .bin / .zso to inspect...", heightDp = 33, bgKey = "bg_main")
        rAna.addView(entAnaSrc, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        rAna.addView(DesktopUI.button(context, t("btn_browse"), heightDp = 33, widthDp = 90) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("tab_disc"), listOf("iso", "bin", "zso")) { fp ->
                entAnaSrc.setText(fp)
            }
        })
        fAna.addView(rAna)

        val txtAna = DesktopUI.textbox(context, initialText = "", heightDp = 140, editable = false, bgKey = "bg_main")
        fAna.addView(txtAna, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 10)
        })
        fAna.addView(DesktopUI.button(context, t("disc_btn"), fgKey = "accent", heightDp = 38) {
            SoundFx.playClick()
            val fp = entAnaSrc.text.toString().trim()
            if (fp.isEmpty() || !File(fp).exists()) return@button
            val info = GameAnalyzer.analyze(fp)
            val sectors = File(fp).length() / 2048L
            val report = "Source  : ${File(fp).name}\nStatus  : Valid PS2 Disc Image (${info.status})\nVolume  : ${info.sizeStr} ($sectors sectors)\nGame ID : ${info.id}\nRegion  : ${info.region}\nMedia   : ${info.mediaType} (${info.format})"
            txtAna.setText(report)
            SoundFx.playSuccess()
        })

        sw(tabs[0])
    }

    private fun sw(v: String) {
        body.removeAllViews()
        body.addView(if (v == tabs[0]) fRip else fAna, FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
    }

    override fun refresh() {}
}

class DiskOpsPageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    private val tabs = listOf(t("sub_clone").trim(), t("tab_mig"))
    private val body: FrameLayout
    private val fCln: LinearLayout
    private val fMig: LinearLayout
    private val entCloneSrc: EditText
    private val entMigDrv: EditText

    init {
        orientation = VERTICAL
        addView(
            DesktopUI.pageHeader(context, t("tab_mig"), ""),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 10)
            }
        )

        val seg = DesktopUI.CtkSegmentedTabs(context, tabs) { sw(it) }
        addView(seg, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 10)
        })

        body = FrameLayout(context)
        addView(body, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))

        fCln = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 18), DesktopUI.dp(context, 14), DesktopUI.dp(context, 18), DesktopUI.dp(context, 14))
        }
        fMig = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 18), DesktopUI.dp(context, 14), DesktopUI.dp(context, 18), DesktopUI.dp(context, 14))
        }

        val defRoot = DriveManager.getDrives().firstOrNull()?.mountpoint ?: File(Environment.getExternalStorageDirectory(), "PS2_OPL").absolutePath

        // Clone UI
        fCln.addView(DesktopUI.label(context, t("clone_src"), sizeSp = 11f, typeface = DesktopUI.FONT_BOLD))
        val rCs = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 3), 0, DesktopUI.dp(context, 8))
        }
        entCloneSrc = DesktopUI.entry(context, initialText = defRoot, heightDp = 31, bgKey = "bg_main")
        rCs.addView(entCloneSrc, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        rCs.addView(DesktopUI.button(context, t("btn_browse"), heightDp = 31, widthDp = 88) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FOLDER, t("clone_src"), initialDir = entCloneSrc.text.toString()) { p ->
                entCloneSrc.setText(p)
            }
        })
        fCln.addView(rCs)

        fCln.addView(DesktopUI.label(context, t("clone_dst"), sizeSp = 11f, typeface = DesktopUI.FONT_BOLD))
        val rCd = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 3), 0, DesktopUI.dp(context, 6))
        }
        val entCloneDst = DesktopUI.entry(context, placeholder = "/storage/...", heightDp = 31, bgKey = "bg_main")
        rCd.addView(entCloneDst, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        rCd.addView(DesktopUI.button(context, t("btn_browse"), heightDp = 31, widthDp = 88) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FOLDER, t("clone_dst")) { p ->
                entCloneDst.setText(p)
            }
        })
        fCln.addView(rCd)

        val (chkRow, cbFmt) = DesktopUI.checkBoxRow(context, t("clone_fmt_dst"), false) {}
        fCln.addView(chkRow, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 6)
        })

        val logC = DesktopUI.textbox(context, initialText = "", heightDp = 75, editable = false, bgKey = "bg_main")
        fCln.addView(logC, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 6)
        })
        val progC = DesktopUI.CtkProgressBar(context, colorKey = "highlight", heightDp = 5)
        fCln.addView(progC, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })
        fCln.addView(DesktopUI.button(context, t("clone_btn"), fgKey = "accent", heightDp = 36) {
            SoundFx.playClick()
            val s = entCloneSrc.text.toString().trim()
            val d = entCloneDst.text.toString().trim()
            if (s.isEmpty() || d.isEmpty()) return@button
            CloneAndMigrateWorker.cloneDirectory(
                srcPath = s,
                dstPath = d,
                cleanDstFirst = cbFmt.isChecked,
                onLog = { m ->
                    val cur = logC.text.toString()
                    logC.setText(if (cur.isEmpty()) m else "$cur\n$m")
                    logC.setSelection(logC.text.length)
                },
                onProgress = { progC.set(it) },
                onDone = { ok -> if (ok) SoundFx.playSuccess() else SoundFx.playError() }
            )
        })

        // Migrate UI
        fMig.addView(DesktopUI.label(context, t("mig_drv"), sizeSp = 11f, typeface = DesktopUI.FONT_BOLD))
        val rMd = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 3), 0, DesktopUI.dp(context, 8))
        }
        entMigDrv = DesktopUI.entry(context, initialText = defRoot, heightDp = 31, bgKey = "bg_main")
        rMd.addView(entMigDrv, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        rMd.addView(DesktopUI.button(context, t("btn_browse"), heightDp = 31, widthDp = 88) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FOLDER, t("mig_drv"), initialDir = entMigDrv.text.toString()) { p ->
                entMigDrv.setText(p)
            }
        })
        fMig.addView(rMd)

        fMig.addView(DesktopUI.label(context, t("mig_fs"), sizeSp = 11f, typeface = DesktopUI.FONT_BOLD))
        val cmbMf = DesktopUI.CtkOptionMenu(context, listOf("exFAT", "FAT32"), heightDp = 31)
        fMig.addView(cmbMf, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 3)
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val logM = DesktopUI.textbox(context, initialText = "", heightDp = 85, editable = false, bgKey = "bg_main")
        fMig.addView(logM, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 6)
        })
        val progM = DesktopUI.CtkProgressBar(context, colorKey = "highlight", heightDp = 5)
        fMig.addView(progM, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })
        fMig.addView(DesktopUI.button(context, t("mig_btn"), fgKey = "danger", heightDp = 36) {
            SoundFx.playClick()
            val target = entMigDrv.text.toString().trim()
            if (target.isEmpty()) return@button
            DesktopUI.msgBoxConfirm(context, t("confirm"), t("mig_conf"), onYes = {
                CloneAndMigrateWorker.rebuildOplStorage(
                    targetPath = target,
                    fsMode = cmbMf.get(),
                    onLog = { m ->
                        val cur = logM.text.toString()
                        logM.setText(if (cur.isEmpty()) m else "$cur\n$m")
                        logM.setSelection(logM.text.length)
                    },
                    onProgress = { progM.set(it) },
                    onDone = { ok -> if (ok) SoundFx.playSuccess() else SoundFx.playError() }
                )
            })
        })

        sw(tabs[0])
    }

    private fun sw(v: String) {
        body.removeAllViews()
        body.addView(if (v == tabs[0]) fCln else fMig, FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
    }

    override fun refresh() {
        val usbMp = DriveManager.getPrimaryUsbMountpoint()
        if (!usbMp.isNullOrEmpty()) {
            entCloneSrc.setText(usbMp)
            entMigDrv.setText(usbMp)
        }
    }
}

class CheatManagerPageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    private val entFolder: EditText
    private val listCol: LinearLayout
    private var selectedFile: File? = null

    init {
        orientation = VERTICAL
        addView(
            DesktopUI.pageHeader(context, t("tab_cht"), ""),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 10)
            }
        )

        val folderCard = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card", orientation = HORIZONTAL).apply {
            gravity = Gravity.CENTER_VERTICAL
            setPadding(DesktopUI.dp(context, 14), DesktopUI.dp(context, 10), DesktopUI.dp(context, 14), DesktopUI.dp(context, 10))
        }
        folderCard.addView(DesktopUI.label(context, t("cht_folder"), sizeSp = 11f, typeface = DesktopUI.FONT_BOLD).apply {
            setPadding(0, 0, DesktopUI.dp(context, 8), 0)
        })
        val savedCht = Cfg.getString("last_cht_folder", "").ifEmpty {
            val base = DriveManager.getDrives().firstOrNull()?.mountpoint ?: File(Environment.getExternalStorageDirectory(), "PS2_OPL").absolutePath
            File(base, "CHT").apply { mkdirs() }.absolutePath
        }
        entFolder = DesktopUI.entry(context, initialText = savedCht, heightDp = 31, bgKey = "bg_main")
        folderCard.addView(entFolder, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        folderCard.addView(DesktopUI.button(context, t("btn_browse"), heightDp = 31, widthDp = 88) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FOLDER, t("cht_folder"), initialDir = entFolder.text.toString()) { d ->
                entFolder.setText(d)
                Cfg.data["last_cht_folder"] = d
                Cfg.save()
                refresh()
            }
        })
        addView(folderCard, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val actRow = LinearLayout(context).apply { orientation = HORIZONTAL }
        actRow.addView(DesktopUI.button(context, t("cht_add"), fgKey = "accent", heightDp = 32) {
            openAdd()
        }, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply { marginEnd = DesktopUI.dp(context, 6) })

        actRow.addView(DesktopUI.button(context, t("cht_edit"), fgKey = "warning", textColorHex = "#000000", heightDp = 32) {
            SoundFx.playClick()
            val sel = selectedFile
            if (sel != null && sel.exists()) {
                Modals.showCheatEditor(context, entFolder.text.toString().trim(), sel) { refresh() }
            } else {
                SoundFx.playWarning()
                DesktopUI.msgBoxInfo(context, t("warning"), t("cht_none"))
            }
        }, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply { marginEnd = DesktopUI.dp(context, 6) })

        actRow.addView(DesktopUI.button(context, t("cht_enable"), fgKey = "success", heightDp = 32) {
            SoundFx.playClick()
            val sel = selectedFile
            if (sel != null && sel.name.endsWith(".disabled", true)) {
                sel.renameTo(File(sel.parentFile, sel.name.dropLast(9)))
                SoundFx.playSuccess()
                refresh()
            }
        }, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply { marginEnd = DesktopUI.dp(context, 6) })

        actRow.addView(DesktopUI.button(context, t("cht_disable"), fgKey = "danger", heightDp = 32) {
            SoundFx.playClick()
            val sel = selectedFile
            if (sel != null && sel.name.endsWith(".cht", true)) {
                sel.renameTo(File(sel.parentFile, "${sel.name}.disabled"))
                SoundFx.playSuccess()
                refresh()
            }
        })
        addView(actRow, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val listCard = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 6), DesktopUI.dp(context, 6), DesktopUI.dp(context, 6), DesktopUI.dp(context, 6))
        }
        val scroll = ScrollView(context)
        listCol = LinearLayout(context).apply { orientation = VERTICAL }
        scroll.addView(listCol)
        listCard.addView(scroll, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
        addView(listCard, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        refresh()
    }

    private fun openAdd() {
        SoundFx.playClick()
        val folder = entFolder.text.toString().trim()
        if (folder.isEmpty()) return
        File(folder).mkdirs()
        val options = arrayOf(t("cht_import"), t("cht_create"))
        AlertDialog.Builder(context)
            .setTitle(t("cht_add"))
            .setItems(options) { _, which ->
                if (which == 0) {
                    DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("cht_import"), listOf("cht")) { f ->
                        try {
                            val src = File(f)
                            src.copyTo(File(folder, src.name), overwrite = true)
                            SoundFx.playSuccess()
                            refresh()
                        } catch (e: Exception) {
                            SoundFx.playError()
                            DesktopUI.msgBoxError(context, t("error"), e.message ?: "Error")
                        }
                    }
                } else {
                    Modals.showCheatEditor(context, folder, null) { refresh() }
                }
            }
            .show()
    }

    override fun refresh() {
        val customSaved = Cfg.getString("last_cht_folder", "").trim()
        if (customSaved.isEmpty() || !File(customSaved).isDirectory) {
            val usbMp = DriveManager.getPrimaryUsbMountpoint()
            if (!usbMp.isNullOrEmpty()) {
                val usbCht = File(usbMp, "CHT").apply { mkdirs() }.absolutePath
                if (entFolder.text.toString() != usbCht) {
                    entFolder.setText(usbCht)
                }
            }
        }
        val dir = File(entFolder.text.toString().trim())
        listCol.removeAllViews()
        if (!dir.exists() || !dir.isDirectory) return
        val files = dir.listFiles()?.filter {
            val low = it.name.lowercase(Locale.US)
            low.endsWith(".cht") || low.endsWith(".disabled")
        }?.sortedBy { it.name } ?: emptyList()

        for (f in files) {
            val isDis = f.name.lowercase(Locale.US).endsWith(".disabled")
            val isSel = (selectedFile?.absolutePath == f.absolutePath)
            val colKey = if (isDis) "danger" else "success"
            val card = DesktopUI.cardFrame(
                context,
                bgKey = if (isSel) "card_hover" else "bg_main",
                radiusType = "chip",
                borderKey = if (isSel) "accent" else "border",
                orientation = HORIZONTAL
            ).apply {
                gravity = Gravity.CENTER_VERTICAL
                minimumHeight = DesktopUI.dp(context, 40)
                setOnClickListener {
                    SoundFx.playClick()
                    selectedFile = f
                    refresh()
                }
            }
            val bar = View(context).apply { setBackgroundColor(Cfg.getColorInt(colKey)) }
            card.addView(bar, LayoutParams(DesktopUI.dp(context, 4), LayoutParams.MATCH_PARENT).apply {
                marginEnd = DesktopUI.dp(context, 12)
            })
            card.addView(
                DesktopUI.label(context, f.name, sizeSp = 11.5f, typeface = DesktopUI.FONT_MONO_BOLD),
                LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f)
            )
            card.addView(
                DesktopUI.label(context, if (isDis) t("cht_disabled") else t("cht_enabled"), sizeSp = 10f, colorKey = colKey, typeface = DesktopUI.FONT_BOLD).apply {
                    setPadding(0, 0, DesktopUI.dp(context, 14), 0)
                }
            )
            listCol.addView(card, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 3)
            })
        }
    }
}

class AppsManagerPageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    private val entTitle: EditText
    private val entElf: EditText
    private val entDrive: EditText

    init {
        orientation = VERTICAL
        addView(
            DesktopUI.pageHeader(context, t("tab_apps"), ""),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 12)
            }
        )

        val card = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 18), DesktopUI.dp(context, 16), DesktopUI.dp(context, 18), DesktopUI.dp(context, 16))
        }

        card.addView(DesktopUI.label(context, t("app_name"), sizeSp = 11f, typeface = DesktopUI.FONT_BOLD))
        entTitle = DesktopUI.entry(context, heightDp = 33, bgKey = "bg_main")
        card.addView(entTitle, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 4)
            bottomMargin = DesktopUI.dp(context, 12)
        })

        card.addView(DesktopUI.label(context, t("app_elf"), sizeSp = 11f, typeface = DesktopUI.FONT_BOLD))
        val rElf = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 12))
        }
        entElf = DesktopUI.entry(context, heightDp = 33, bgKey = "bg_main")
        rElf.addView(entElf, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        rElf.addView(DesktopUI.button(context, t("btn_browse"), heightDp = 33, widthDp = 88) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("app_elf"), listOf("elf")) { f ->
                entElf.setText(f)
                if (entTitle.text.toString().isBlank()) {
                    entTitle.setText(File(f).nameWithoutExtension)
                }
            }
        })
        card.addView(rElf)

        card.addView(DesktopUI.label(context, t("app_drv"), sizeSp = 11f, typeface = DesktopUI.FONT_BOLD))
        val rDrv = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 18))
        }
        val defRoot = DriveManager.getDrives().firstOrNull()?.mountpoint ?: File(Environment.getExternalStorageDirectory(), "PS2_OPL").absolutePath
        entDrive = DesktopUI.entry(context, initialText = defRoot, heightDp = 33, bgKey = "bg_main")
        rDrv.addView(entDrive, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        rDrv.addView(DesktopUI.button(context, t("btn_browse"), fgKey = "chip_bg", heightDp = 33, widthDp = 88, hasBorder = true) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FOLDER, t("app_drv"), initialDir = entDrive.text.toString()) { dir ->
                entDrive.setText(dir)
            }
        })
        card.addView(rDrv)

        card.addView(DesktopUI.button(context, t("app_btn"), fgKey = "accent", heightDp = 40, fontSizeSp = 12f) {
            SoundFx.playClick()
            val err = OplAppsManager.installApp(
                appName = entTitle.text.toString().trim(),
                elfPath = entElf.text.toString().trim(),
                usbMountpoint = entDrive.text.toString().trim()
            )
            if (err == null) {
                SoundFx.playSuccess()
                DesktopUI.msgBoxInfo(context, t("success"), t("app_succ"))
            } else {
                SoundFx.playError()
                DesktopUI.msgBoxError(context, t("error"), err)
            }
        })
        addView(card, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
    }

    override fun refresh() {
        val usbMp = DriveManager.getPrimaryUsbMountpoint()
        if (!usbMp.isNullOrEmpty()) {
            entDrive.setText(usbMp)
        }
    }
}

class ApaPageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    private val entImg: EditText
    private val progApa: DesktopUI.CtkProgressBar
    private val listCol: LinearLayout

    init {
        orientation = VERTICAL
        addView(
            DesktopUI.pageHeader(context, t("apa_title"), ""),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 10)
            }
        )

        val top = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 16), DesktopUI.dp(context, 12), DesktopUI.dp(context, 16), DesktopUI.dp(context, 12))
        }
        top.addView(DesktopUI.label(context, t("apa_drv"), sizeSp = 11f, typeface = DesktopUI.FONT_BOLD))
        val defSample = File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS), "PS2_APA_Sample.img").absolutePath
        entImg = DesktopUI.entry(context, initialText = defSample, heightDp = 32, bgKey = "bg_main", isMono = true)
        top.addView(entImg, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 4)
            bottomMargin = DesktopUI.dp(context, 8)
        })

        progApa = DesktopUI.CtkProgressBar(context, colorKey = "highlight", heightDp = 5)
        top.addView(progApa, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val bar = LinearLayout(context).apply { orientation = HORIZONTAL }
        bar.addView(DesktopUI.button(context, t("apa_btn_open"), fgKey = "accent", heightDp = 33) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("apa_btn_open"), listOf("img", "bin", "raw")) { f ->
                entImg.setText(f)
                scanImage()
            }
        }, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 4) })

        bar.addView(DesktopUI.button(context, t("apa_btn_scan_drv"), fgKey = "chip_bg", heightDp = 33, hasBorder = true) {
            SoundFx.playClick()
            scanImage()
        }, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 4); marginEnd = DesktopUI.dp(context, 4) })

        bar.addView(DesktopUI.button(context, t("apa_btn_raw"), fgKey = "accent", heightDp = 33) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.SAVE_FILE, t("apa_btn_raw"), listOf("img"), defaultFileName = "APA_Backup.img") { dst ->
                APAManager.backupRaw(
                    source = entImg.text.toString().trim(),
                    dest = dst,
                    onProgress = { progApa.set(it) },
                    onDone = {
                        SoundFx.playSuccess()
                        app.notifyToast("APA backup saved", "success")
                    },
                    onError = { err ->
                        SoundFx.playError()
                        CrashReporter.handleOperationError(context, "Explorador HDD APA", err)
                    }
                )
            }
        }, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 4); marginEnd = DesktopUI.dp(context, 4) })

        bar.addView(DesktopUI.button(context, t("apa_btn_ext"), fgKey = "success", heightDp = 33) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FOLDER, t("apa_btn_ext")) { dstDir ->
                APAManager.extractContents(
                    source = entImg.text.toString().trim(),
                    destFolder = dstDir,
                    onProgress = { progApa.set(it) },
                    onDone = {
                        SoundFx.playSuccess()
                        app.notifyToast(t("iso_succ"), "success")
                    },
                    onError = { err ->
                        SoundFx.playError()
                        CrashReporter.handleOperationError(context, "Explorador HDD APA", err)
                    }
                )
            }
        }, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 4) })

        top.addView(bar)
        addView(top, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val listCard = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 6), DesktopUI.dp(context, 6), DesktopUI.dp(context, 6), DesktopUI.dp(context, 6))
        }
        val scroll = ScrollView(context)
        listCol = LinearLayout(context).apply { orientation = VERTICAL }
        scroll.addView(listCol)
        listCard.addView(scroll, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
        addView(listCard, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
    }

    private fun scanImage() {
        val parts = APAManager.readApaPartitions(entImg.text.toString().trim())
        if (parts.isNotEmpty()) SoundFx.playSuccess() else SoundFx.playWarning()
        renderParts(parts)
    }

    private fun renderParts(parts: List<ApaPartitionInfo>) {
        listCol.removeAllViews()
        for (p in parts) {
            val r = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "chip", orientation = HORIZONTAL).apply {
                gravity = Gravity.CENTER_VERTICAL
                minimumHeight = DesktopUI.dp(context, 40)
                setPadding(DesktopUI.dp(context, 12), 0, DesktopUI.dp(context, 12), 0)
            }
            r.addView(
                DesktopUI.label(context, p.name, sizeSp = 11.5f, colorKey = if (p.isGame) "highlight" else "accent", typeface = DesktopUI.FONT_MONO_BOLD),
                LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f)
            )
            r.addView(
                DesktopUI.label(context, "${p.sizeStr} • Sector ${p.startSector}", sizeSp = 10f, colorKey = "text_muted", typeface = DesktopUI.FONT_MONO)
            )
            listCol.addView(r, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 3)
            })
        }
    }

    override fun refresh() {}
}

class SettingsPageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    private val bgPreviewHolder: FrameLayout
    private val lblTranspVal: TextView
    private val lblBlurVal: TextView
    private lateinit var myFeedbacksPanel: MyFeedbacksPanelView

    init {
        orientation = VERTICAL
        addView(
            DesktopUI.pageHeader(context, t("tab_set"), t("set_sub")),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 10)
            }
        )

        val cols = LinearLayout(context).apply { orientation = HORIZONTAL }

        // Left column: Appearance, Language, Audio & Performance
        val leftCard = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 14), DesktopUI.dp(context, 10), DesktopUI.dp(context, 14), DesktopUI.dp(context, 10))
        }
        val leftScroll = ScrollView(context)
        val frmLeft = LinearLayout(context).apply { orientation = VERTICAL }

        frmLeft.addView(DesktopUI.label(context, t("set_app"), sizeSp = 11.5f, colorKey = "accent", typeface = DesktopUI.FONT_BOLD).apply {
            setPadding(0, 0, 0, DesktopUI.dp(context, 6))
        })

        val langMap = linkedMapOf(
            "EN" to "English [EN]",
            "PT_BR" to "Português (Brasil) [PT_BR]",
            "PT" to "Português (Portugal) [PT]",
            "ES" to "Español [ES]",
            "RU" to "Русский [RU]",
            "JA" to "日本語 [JA]"
        )
        val invLangMap = langMap.entries.associate { (k, v) -> v to k }
        val curLangLbl = langMap[Cfg.getString("language", "EN")] ?: langMap["EN"]!!

        frmLeft.addView(DesktopUI.label(context, t("set_lang"), sizeSp = 10f, colorKey = "text_muted", typeface = DesktopUI.FONT_BOLD))
        val cmbLang = DesktopUI.CtkOptionMenu(context, langMap.values.toList(), curLangLbl, heightDp = 30) { valStr ->
            Cfg.data["language"] = invLangMap[valStr] ?: "EN"
            Cfg.save()
            app.rebuildFullUi()
        }
        frmLeft.addView(cmbLang, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 2)
            bottomMargin = DesktopUI.dp(context, 8)
        })

        frmLeft.addView(DesktopUI.label(context, t("set_theme"), sizeSp = 10f, colorKey = "text_muted", typeface = DesktopUI.FONT_BOLD))
        val curThemeShown = if (Cfg.isChristmasMode()) "Natal" else Cfg.getString("theme", "Midnight Neon")
        val cmbTheme = DesktopUI.CtkOptionMenu(context, THEMES.keys.toList(), curThemeShown, heightDp = 30) { choice ->
            if (choice == "Natal") {
                Cfg.data["christmas_mode"] = true
            } else {
                Cfg.data["christmas_mode"] = false
                Cfg.data["theme"] = choice
            }
            Cfg.save()
            app.rebuildFullUi()
        }
        frmLeft.addView(cmbTheme, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 2)
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val xmasBox = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "chip").apply {
            setPadding(DesktopUI.dp(context, 10), DesktopUI.dp(context, 6), DesktopUI.dp(context, 10), DesktopUI.dp(context, 6))
        }
        val (rXmas, _) = DesktopUI.switchRow(context, t("set_xmas_mode"), Cfg.isChristmasMode(), textColorKey = "highlight", isBold = true) { v ->
            Cfg.data["christmas_mode"] = v
            Cfg.save()
            SoundFx.playClick()
            app.rebuildFullUi()
        }
        xmasBox.addView(rXmas)
        frmLeft.addView(xmasBox, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val animMap = linkedMapOf(
            "Slide" to t("anim_slide"),
            "Rise" to t("anim_rise"),
            "Zoom" to t("anim_zoom"),
            "Step" to t("anim_step")
        )
        val invAnimMap = animMap.entries.associate { (k, v) -> v to k }
        val curAnimLbl = animMap[Cfg.getString("anim_style", "Slide")] ?: animMap["Slide"]!!

        frmLeft.addView(DesktopUI.label(context, t("set_anim_style"), sizeSp = 10f, colorKey = "text_muted", typeface = DesktopUI.FONT_BOLD))
        val cmbAnim = DesktopUI.CtkOptionMenu(context, animMap.values.toList(), curAnimLbl, heightDp = 30) { valStr ->
            Cfg.data["anim_style"] = invAnimMap[valStr] ?: "Slide"
            Cfg.save()
        }
        frmLeft.addView(cmbAnim, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 2)
            bottomMargin = DesktopUI.dp(context, 10)
        })

        frmLeft.addView(DesktopUI.label(context, t("set_beh"), sizeSp = 11.5f, colorKey = "highlight", typeface = DesktopUI.FONT_BOLD).apply {
            setPadding(0, 0, 0, DesktopUI.dp(context, 4))
        })

        val (rSnd, _) = DesktopUI.switchRow(context, t("set_snd"), Cfg.getBoolean("sound_enabled", true)) { v ->
            Cfg.data["sound_enabled"] = v
            Cfg.save()
            if (v) SoundFx.playClick()
        }
        val (rTabSnd, _) = DesktopUI.switchRow(context, t("set_tab_snd"), Cfg.getBoolean("tab_sound_enabled", true)) { v ->
            Cfg.data["tab_sound_enabled"] = v
            Cfg.save()
            SoundFx.playClick()
        }
        val (rBgm, _) = DesktopUI.switchRow(context, t("set_bgm"), Cfg.getBoolean("bgm_enabled", true)) { v ->
            Cfg.data["bgm_enabled"] = v
            Cfg.save()
            SoundFx.syncFromConfig()
            SoundFx.playClick()
        }
        val (rAnim, _) = DesktopUI.switchRow(context, t("set_anim"), Cfg.getBoolean("animations", true)) { v ->
            Cfg.data["animations"] = v
            Cfg.save()
            SoundFx.playClick()
        }
        frmLeft.addView(rSnd)
        frmLeft.addView(rTabSnd)
        frmLeft.addView(rBgm)
        frmLeft.addView(rAnim)

        val potatoBox = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "chip").apply {
            setPadding(DesktopUI.dp(context, 10), DesktopUI.dp(context, 6), DesktopUI.dp(context, 10), DesktopUI.dp(context, 6))
        }
        val (rPot, _) = DesktopUI.switchRow(context, t("set_potato"), Cfg.getBoolean("laptop_mode", false), textColorKey = "warning", isBold = true) { v ->
            Cfg.data["laptop_mode"] = v
            Cfg.save()
            SoundFx.syncFromConfig()
            app.rebuildFullUi()
        }
        potatoBox.addView(rPot)
        frmLeft.addView(potatoBox, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 6)
            bottomMargin = DesktopUI.dp(context, 10)
        })

        // Privacy & Telemetry section
        frmLeft.addView(DesktopUI.label(context, t("set_priv_hdr"), sizeSp = 11f, colorKey = "highlight", typeface = DesktopUI.FONT_BOLD).apply {
            setPadding(0, 0, 0, DesktopUI.dp(context, 4))
        })
        val privBox = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "chip").apply {
            setPadding(DesktopUI.dp(context, 10), DesktopUI.dp(context, 6), DesktopUI.dp(context, 10), DesktopUI.dp(context, 6))
        }
        var internalPrivSync = false
        lateinit var swPrivMain: Switch
        lateinit var swPrivSub: Switch
        lateinit var subPrivHolder: LinearLayout

        fun syncPrivUi() {
            internalPrivSync = true
            val mode = TelemetryManager.getMode()
            swPrivMain.isChecked = (mode == "full")
            if (mode == "minimal") {
                swPrivSub.isChecked = true
                subPrivHolder.visibility = View.VISIBLE
            } else {
                swPrivSub.isChecked = false
                subPrivHolder.visibility = View.GONE
            }
            internalPrivSync = false
        }

        val (rPrivMain, swMainTmp) = DesktopUI.switchRow(context, t("set_priv_main"), TelemetryManager.getMode() == "full") { checked ->
            if (internalPrivSync) return@switchRow
            if (checked) {
                SoundFx.playClick()
                TelemetryManager.setMode("full")
                syncPrivUi()
            } else {
                internalPrivSync = true
                swPrivMain.isChecked = true
                internalPrivSync = false
                Modals.showTelemetryConfirm(
                    context,
                    onEnableMinimal = {
                        TelemetryManager.setMode("minimal")
                        syncPrivUi()
                    },
                    onKeep = { syncPrivUi() },
                    onDisableAll = {
                        TelemetryManager.setMode("off")
                        syncPrivUi()
                    }
                )
            }
        }
        swPrivMain = swMainTmp
        privBox.addView(rPrivMain)

        subPrivHolder = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "chip").apply {
            setPadding(DesktopUI.dp(context, 8), DesktopUI.dp(context, 4), DesktopUI.dp(context, 8), DesktopUI.dp(context, 4))
        }
        val (rPrivSub, swSubTmp) = DesktopUI.switchRow(context, t("set_priv_sub"), TelemetryManager.getMode() == "minimal", textColorKey = "highlight", isBold = true) { checked ->
            if (internalPrivSync) return@switchRow
            if (checked) {
                SoundFx.playClick()
                TelemetryManager.setMode("minimal")
                syncPrivUi()
            } else {
                internalPrivSync = true
                swPrivSub.isChecked = true
                internalPrivSync = false
                Modals.showTelemetryConfirm(
                    context,
                    onEnableMinimal = {
                        TelemetryManager.setMode("minimal")
                        syncPrivUi()
                    },
                    onKeep = { syncPrivUi() },
                    onDisableAll = {
                        TelemetryManager.setMode("off")
                        syncPrivUi()
                    }
                )
            }
        }
        swPrivSub = swSubTmp
        subPrivHolder.addView(rPrivSub)
        privBox.addView(subPrivHolder, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 4)
        })
        syncPrivUi()
        frmLeft.addView(privBox, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        leftScroll.addView(frmLeft)
        leftCard.addView(leftScroll, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
        cols.addView(leftCard, LayoutParams(0, LayoutParams.MATCH_PARENT, 1f).apply { marginEnd = DesktopUI.dp(context, 5) })

        // Right column: Background & Transparency + System & Diagnostics
        val rightCard = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 14), DesktopUI.dp(context, 10), DesktopUI.dp(context, 14), DesktopUI.dp(context, 10))
        }
        val rightScroll = ScrollView(context)
        val frmRight = LinearLayout(context).apply { orientation = VERTICAL }

        frmRight.addView(DesktopUI.label(context, t("set_bg_title"), sizeSp = 11.5f, colorKey = "highlight", typeface = DesktopUI.FONT_BOLD).apply {
            setPadding(0, 0, 0, DesktopUI.dp(context, 6))
        })

        val bgBox = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "chip").apply {
            setPadding(DesktopUI.dp(context, 10), DesktopUI.dp(context, 8), DesktopUI.dp(context, 10), DesktopUI.dp(context, 10))
        }

        bgPreviewHolder = FrameLayout(context).apply {
            minimumHeight = DesktopUI.dp(context, 38)
            background = DesktopUI.roundedBg(context, Cfg.getColorInt("card_base"), radiusDp = 4f)
        }
        bgBox.addView(bgPreviewHolder, LayoutParams(LayoutParams.MATCH_PARENT, DesktopUI.dp(context, 38)).apply {
            bottomMargin = DesktopUI.dp(context, 6)
        })

        val bgBtns = LinearLayout(context).apply { orientation = HORIZONTAL }
        bgBtns.addView(
            DesktopUI.button(context, t("set_bg_img"), fgKey = "accent", heightDp = 30, fontSizeSp = 10f) {
                pickBgImage()
            },
            LayoutParams(0, LayoutParams.WRAP_CONTENT, 3f).apply { marginEnd = DesktopUI.dp(context, 3) }
        )
        bgBtns.addView(
            DesktopUI.button(context, t("set_bg_col"), fgKey = "chip_bg", heightDp = 30, fontSizeSp = 10f, hasBorder = true) {
                pickBgColor()
            },
            LayoutParams(0, LayoutParams.WRAP_CONTENT, 3f).apply { marginStart = DesktopUI.dp(context, 3); marginEnd = DesktopUI.dp(context, 3) }
        )
        bgBtns.addView(
            DesktopUI.button(context, t("set_bg_reset"), fgKey = "danger", heightDp = 30, fontSizeSp = 10f) {
                resetBgCustom()
            },
            LayoutParams(0, LayoutParams.WRAP_CONTENT, 2f).apply { marginStart = DesktopUI.dp(context, 3) }
        )
        bgBox.addView(bgBtns, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val curTr = Cfg.getInt("bg_transparency", 0).coerceIn(0, 100)
        val curBl = Cfg.getInt("bg_blur", 0).coerceIn(0, 100)

        val trHdr = LinearLayout(context).apply { orientation = HORIZONTAL }
        trHdr.addView(DesktopUI.label(context, t("set_bg_transp"), sizeSp = 10f, colorKey = "text_muted", typeface = DesktopUI.FONT_BOLD), LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f))
        lblTranspVal = DesktopUI.label(context, "$curTr%", sizeSp = 10.5f, colorKey = "highlight", typeface = DesktopUI.FONT_MONO_BOLD)
        trHdr.addView(lblTranspVal)
        bgBox.addView(trHdr)

        val sldTransp = SeekBar(context).apply {
            max = 100
            progress = curTr
            setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                    lblTranspVal.text = "$progress%"
                    Cfg.data["bg_transparency"] = progress
                    Cfg.invalidatePalette()
                    app.applyWindowEffects(liveAlphaOnly = true)
                }
                override fun onStartTrackingTouch(seekBar: SeekBar?) {}
                override fun onStopTrackingTouch(seekBar: SeekBar?) {
                    Cfg.save()
                    app.rebuildFullUi()
                }
            })
        }
        bgBox.addView(sldTransp, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 6)
        })

        val blHdr = LinearLayout(context).apply { orientation = HORIZONTAL }
        blHdr.addView(DesktopUI.label(context, t("set_bg_blur"), sizeSp = 10f, colorKey = "text_muted", typeface = DesktopUI.FONT_BOLD), LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f))
        lblBlurVal = DesktopUI.label(context, "$curBl%", sizeSp = 10.5f, colorKey = "highlight", typeface = DesktopUI.FONT_MONO_BOLD)
        blHdr.addView(lblBlurVal)
        bgBox.addView(blHdr)

        val sldBlur = SeekBar(context).apply {
            max = 100
            progress = curBl
            setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                    lblBlurVal.text = "$progress%"
                    Cfg.data["bg_blur"] = progress
                    Cfg.invalidatePalette()
                }
                override fun onStartTrackingTouch(seekBar: SeekBar?) {}
                override fun onStopTrackingTouch(seekBar: SeekBar?) {
                    Cfg.save()
                    app.applyWindowEffects(liveAlphaOnly = false)
                    app.rebuildFullUi()
                }
            })
        }
        bgBox.addView(sldBlur, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        frmRight.addView(bgBox, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 10)
        })

        frmRight.addView(DesktopUI.label(context, t("dev_tools"), sizeSp = 11.5f, colorKey = "text_main", typeface = DesktopUI.FONT_BOLD).apply {
            setPadding(0, 0, 0, DesktopUI.dp(context, 6))
        })

        fun addDevBtn(text: String, fgKey: String = "chip_bg", hasBorder: Boolean = true, onClick: () -> Unit) {
            frmRight.addView(
                DesktopUI.button(
                    context,
                    text,
                    fgKey = fgKey,
                    textColorHex = if (fgKey == "chip_bg") Cfg.getColorHex("text_main") else "#FFFFFF",
                    heightDp = 32,
                    hasBorder = hasBorder,
                    onClick = onClick
                ),
                LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                    bottomMargin = DesktopUI.dp(context, 5)
                }
            )
        }

        addDevBtn(t("beta_btn"), fgKey = "accent", hasBorder = false) {
            SoundFx.playClick()
            BetaOptionsDialog.show(context, app)
        }
        addDevBtn(t("debug_btn"), fgKey = "warning", hasBorder = false) {
            SoundFx.playClick()
            DebugConsoleDialog.show(context, app)
        }
        if (Cfg.betaShowPatchPanel()) {
            val patchPanel = PatchStatusPanelView(context, app)
            frmRight.addView(patchPanel, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                topMargin = DesktopUI.dp(context, 2)
                bottomMargin = DesktopUI.dp(context, 6)
            })
        }

        addDevBtn(t("roadmap_btn"), fgKey = "accent", hasBorder = false) {
            SoundFx.playClick()
            Modals.showChangelogTimeline(context)
        }
        addDevBtn(t("set_rate")) {
            SoundFx.playClick()
            try {
                context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://docs.google.com/forms/d/e/1FAIpQLSdV8WZMSQGHtGOnhsdI1mxxAwzIdifNLrkBN1adfvRR9vDkYQ/viewform?usp=publish-editor")))
            } catch (_: Exception) {
            }
        }
        addDevBtn(t("fb_btn"), fgKey = "accent", hasBorder = false) {
            SoundFx.playClick()
            FeedbackModalDialog.show(context, app) {
                if (::myFeedbacksPanel.isInitialized) myFeedbacksPanel.refreshAsync()
            }
        }
        myFeedbacksPanel = MyFeedbacksPanelView(context, app)
        frmRight.addView(myFeedbacksPanel, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 4)
            bottomMargin = DesktopUI.dp(context, 8)
        })
        addDevBtn(t("dev_apa_sim")) {
            SoundFx.playClick()
            val p = APAManager.createFakeVhd()
            if (p != null) {
                SoundFx.playSuccess()
                DesktopUI.msgBoxInfo(context, t("success"), "Created APA image:\n$p")
            } else {
                SoundFx.playError()
            }
        }
        addDevBtn(t("set_log")) {
            SoundFx.playClick()
            val p = SysLogger.export(context)
            if (p != null) {
                SoundFx.playSuccess()
                DesktopUI.msgBoxInfo(context, t("success"), "${t("set_log")}:\n$p")
            }
        }

        rightScroll.addView(frmRight)
        rightCard.addView(rightScroll, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
        cols.addView(rightCard, LayoutParams(0, LayoutParams.MATCH_PARENT, 1f).apply { marginStart = DesktopUI.dp(context, 5) })
        addView(cols, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        updateBgPreview()
    }

    private fun updateBgPreview() {
        bgPreviewHolder.removeAllViews()
        val cImg = Cfg.getString("custom_bg_image", "")
        if (cImg.isNotEmpty() && File(cImg).exists()) {
            try {
                val bmp = BitmapFactory.decodeFile(cImg)
                if (bmp != null) {
                    val iv = ImageView(context).apply {
                        setImageBitmap(bmp)
                        scaleType = ImageView.ScaleType.CENTER_CROP
                    }
                    bgPreviewHolder.addView(iv, FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
                    return
                }
            } catch (_: Exception) {
            }
        }
        bgPreviewHolder.background = DesktopUI.roundedBg(context, Cfg.getColorInt("bg_main"), radiusDp = 4f)
    }

    private fun pickBgImage() {
        SoundFx.playClick()
        DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("set_bg_img"), listOf("png", "jpg", "jpeg", "webp", "bmp")) { fp ->
            try {
                val src = File(fp)
                val dst = File(context.filesDir, "custom_bg.${src.extension.ifEmpty { "png" }}")
                src.copyTo(dst, overwrite = true)
                Cfg.data["custom_bg_image"] = dst.absolutePath
                Cfg.data["custom_bg_color"] = ""
                Cfg.save()
                SoundFx.playSuccess()
                app.applyWindowEffects(liveAlphaOnly = false)
                app.rebuildFullUi()
            } catch (_: Exception) {
                SoundFx.playError()
            }
        }
    }

    private fun pickBgColor() {
        SoundFx.playClick()
        val presets = arrayOf(
            "#0D1017 (Default Slate)" to "#0D1017",
            "#081426 (Deep Navy)" to "#081426",
            "#140B1C (Dark Violet)" to "#140B1C",
            "#0A1C16 (Emerald Slate)" to "#0A1C16",
            "#1F1114 (Crimson Dark)" to "#1F1114",
            "#18181B (Pure Zinc)" to "#18181B",
            "#F1F5F9 (Light Ice)" to "#F1F5F9"
        )
        AlertDialog.Builder(context)
            .setTitle(t("set_bg_col"))
            .setItems(presets.map { it.first }.toTypedArray()) { _, which ->
                Cfg.data["custom_bg_color"] = presets[which].second
                Cfg.data["custom_bg_image"] = ""
                Cfg.save()
                SoundFx.playSuccess()
                app.applyWindowEffects(liveAlphaOnly = false)
                app.rebuildFullUi()
            }
            .show()
    }

    private fun resetBgCustom() {
        SoundFx.playClick()
        Cfg.data["custom_bg_color"] = ""
        Cfg.data["custom_bg_image"] = ""
        Cfg.data["bg_transparency"] = 0
        Cfg.data["bg_blur"] = 0
        Cfg.save()
        app.applyWindowEffects(liveAlphaOnly = false)
        app.rebuildFullUi()
    }

    override fun refresh() {
        updateBgPreview()
        if (::myFeedbacksPanel.isInitialized) myFeedbacksPanel.refreshAsync()
    }
}
