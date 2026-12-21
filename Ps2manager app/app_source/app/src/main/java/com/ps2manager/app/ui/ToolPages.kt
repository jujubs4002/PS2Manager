package com.ps2manager.app.ui

import android.content.Context
import android.graphics.BitmapFactory
import android.os.Environment
import android.view.Gravity
import android.view.View
import android.widget.CheckBox
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Switch
import android.widget.TextView
import com.ps2manager.app.MainActivity
import com.ps2manager.app.core.APP_VERSION
import com.ps2manager.app.core.Cfg
import com.ps2manager.app.core.CrashReporter
import com.ps2manager.app.core.GameAnalyzer
import com.ps2manager.app.core.GameEntry
import com.ps2manager.app.core.SoundFx
import com.ps2manager.app.core.SysLogger
import com.ps2manager.app.core.formatSize
import com.ps2manager.app.core.t
import com.ps2manager.app.workers.ArchiveInstallWorker
import com.ps2manager.app.workers.ArtScraperV2Worker
import com.ps2manager.app.workers.ArtScraperWorker
import com.ps2manager.app.workers.BatchInstallWorker
import com.ps2manager.app.workers.BatchQueueItem
import com.ps2manager.app.workers.DefragGameItem
import com.ps2manager.app.workers.DriveManager
import com.ps2manager.app.workers.McSaveEntry
import com.ps2manager.app.workers.MemoryCardManager
import com.ps2manager.app.workers.OplCfgManager
import com.ps2manager.app.workers.OplCfgState
import com.ps2manager.app.workers.SingleInstallWorker
import com.ps2manager.app.workers.USBUtilWorker
import com.ps2manager.app.workers.UsbDefragWorker
import java.io.File
import java.util.Locale

interface RefreshablePage {
    fun refresh()
}

class DashboardPageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    private val lblGames: TextView
    private val lblUsb: TextView
    private val lblSize: TextView
    private val lblConsole: TextView
    private val usbListCol: LinearLayout

    init {
        orientation = VERTICAL
        addView(
            DesktopUI.pageHeader(context, t("tab_dash"), t("dash_sub"), badgeText = APP_VERSION.lowercase(Locale.US)),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 12)
            }
        )

        val statsRow = LinearLayout(context).apply { orientation = HORIZONTAL }
        lblGames = buildStatCard(statsRow, 0, t("dash_games"), "0", Cfg.getColorInt("accent"))
        lblUsb = buildStatCard(statsRow, 1, t("dash_usb"), "0", Cfg.getColorInt("success"))
        lblSize = buildStatCard(statsRow, 2, t("dash_size"), "0 B", Cfg.getColorInt("highlight"))
        lblConsole = buildStatCard(statsRow, 3, t("dash_console"), Cfg.getString("ps2_type", "SLIM"), Cfg.getColorInt("text_muted"))
        addView(statsRow, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))

        addView(
            DesktopUI.label(context, t("dash_quick"), sizeSp = 10.5f, colorKey = "text_muted", typeface = DesktopUI.FONT_SEMIBOLD).apply {
                setPadding(0, DesktopUI.dp(context, 14), 0, DesktopUI.dp(context, 6))
            }
        )

        val qBar = LinearLayout(context).apply { orientation = HORIZONTAL }
        val quickActions = listOf(
            Triple(t("tab_install"), "install", true),
            Triple(t("usb_mode_defrag"), "usb_defrag", false),
            Triple(t("tab_opl_cfg"), "opl_cfg", false),
            Triple(t("tab_mc"), "mc", false)
        )
        for ((idx, item) in quickActions.withIndex()) {
            val (labelTxt, targetKey, isPrimary) = item
            val btn = DesktopUI.button(
                context,
                text = labelTxt,
                fgKey = if (isPrimary) "accent" else "card_base",
                textColorHex = if (isPrimary) "#FFFFFF" else Cfg.getColorHex("text_main"),
                heightDp = 34,
                fontSizeSp = 10.5f,
                hasBorder = !isPrimary
            ) {
                SoundFx.playClick()
                if (targetKey == "usb_defrag") {
                    app.showPage("usb")
                    (app.getInstantiatedPage("usb") as? UsbOptimizerPageView)?.switchToDefrag()
                } else {
                    app.showPage(targetKey)
                }
            }
            qBar.addView(btn, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply {
                marginStart = if (idx == 0) 0 else DesktopUI.dp(context, 4)
                marginEnd = if (idx == 3) 0 else DesktopUI.dp(context, 4)
            })
        }
        addView(qBar, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))

        addView(
            DesktopUI.label(context, t("dash_storage"), sizeSp = 10.5f, colorKey = "text_muted", typeface = DesktopUI.FONT_SEMIBOLD).apply {
                setPadding(0, DesktopUI.dp(context, 14), 0, DesktopUI.dp(context, 6))
            }
        )

        val usbPanel = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 8), DesktopUI.dp(context, 8), DesktopUI.dp(context, 8), DesktopUI.dp(context, 8))
        }
        val scroll = ScrollView(context)
        usbListCol = LinearLayout(context).apply { orientation = VERTICAL }
        scroll.addView(usbListCol)
        usbPanel.addView(scroll, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
        addView(usbPanel, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
    }

    private fun buildStatCard(parent: LinearLayout, col: Int, title: String, initVal: String, barColor: Int): TextView {
        val card = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card", orientation = HORIZONTAL).apply {
            minimumHeight = DesktopUI.dp(context, 78)
        }
        val leftBar = View(context).apply { setBackgroundColor(barColor) }
        card.addView(leftBar, LayoutParams(DesktopUI.dp(context, 3), LayoutParams.MATCH_PARENT))

        val inner = LinearLayout(context).apply {
            orientation = VERTICAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(DesktopUI.dp(context, 12), DesktopUI.dp(context, 10), DesktopUI.dp(context, 12), DesktopUI.dp(context, 10))
        }
        inner.addView(DesktopUI.label(context, title, sizeSp = 9.5f, colorKey = "text_muted", typeface = DesktopUI.FONT_SEMIBOLD, singleLine = true))
        val valLbl = DesktopUI.label(context, initVal, sizeSp = 18f, colorKey = "text_main", typeface = DesktopUI.FONT_SEMIBOLD, singleLine = true).apply {
            setPadding(0, DesktopUI.dp(context, 2), 0, 0)
        }
        inner.addView(valLbl)
        card.addView(inner, LayoutParams(0, LayoutParams.MATCH_PARENT, 1f))

        parent.addView(card, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply {
            marginStart = if (col == 0) 0 else DesktopUI.dp(context, 4)
            marginEnd = if (col == 3) 0 else DesktopUI.dp(context, 4)
        })
        return valLbl
    }

    override fun refresh() {
        val games = app.library.games
        lblGames.text = games.size.toString()
        val usbDrives = DriveManager.getRemovableDrives(force = false)
        lblUsb.text = usbDrives.size.toString()
        val totalB = games.sumOf { it.sizeBytes }
        lblSize.text = formatSize(totalB)
        lblConsole.text = Cfg.getString("ps2_model", "PS2")
        app.updateSidebarStatus(usbDrives.size)

        usbListCol.removeAllViews()
        if (usbDrives.isEmpty()) {
            usbListCol.addView(
                DesktopUI.label(context, t("dash_no_usb"), sizeSp = 12f, colorKey = "text_muted").apply {
                    gravity = Gravity.CENTER
                    setPadding(0, DesktopUI.dp(context, 26), 0, DesktopUI.dp(context, 26))
                }
            )
            return
        }
        for (d in usbDrives) {
            val inspection = DriveManager.inspectOplStorage(d.mountpoint)
            val row = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "chip").apply {
                setPadding(DesktopUI.dp(context, 14), DesktopUI.dp(context, 8), DesktopUI.dp(context, 14), DesktopUI.dp(context, 10))
            }
            val top = LinearLayout(context).apply {
                orientation = HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
            }
            top.addView(
                DesktopUI.label(context, "${d.device} — ${d.mountpoint}  [${d.fstype}]", sizeSp = 11f, colorKey = "text_main", typeface = DesktopUI.FONT_MONO_BOLD, singleLine = true),
                LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f)
            )
            top.addView(
                DesktopUI.label(context, "${d.usedStr} / ${d.totalStr}  (${d.freeStr} free)", sizeSp = 10f, colorKey = "text_muted", typeface = DesktopUI.FONT_MONO)
            )
            row.addView(top, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 5)
            })
            val pb = DesktopUI.CtkProgressBar(context, colorKey = "accent", heightDp = 5)
            pb.set((d.percent / 100f).coerceIn(0f, 1f))
            row.addView(pb, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 6)
            })

            val folderSummary = inspection.folders.entries.joinToString("  ") { (name, exists) ->
                val cnt = inspection.folderCounts[name] ?: 0
                if (exists) "$name($cnt)" else "- $name"
            } + (if (inspection.ulGamesCount > 0) "  |  ul.cfg(${inspection.ulGamesCount})" else "")

            row.addView(
                DesktopUI.label(context, folderSummary, sizeSp = 9.5f, colorKey = "highlight", typeface = DesktopUI.FONT_MONO, singleLine = true)
            )

            usbListCol.addView(row, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 5)
            })
        }
    }
}

class GamesPageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    private val entSearch: EditText
    private val listCol: LinearLayout

    init {
        orientation = VERTICAL
        addView(
            DesktopUI.pageHeader(context, t("tab_lib"), t("lib_sub"), rightWidgetBuilder = { box ->
                box.addView(
                    DesktopUI.button(context, t("lib_add_iso"), fgKey = "chip_bg", heightDp = 32, hasBorder = true) {
                        addSingleFile()
                    },
                    LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply {
                        marginEnd = DesktopUI.dp(context, 8)
                    }
                )
                box.addView(
                    DesktopUI.button(context, t("lib_scan"), fgKey = "accent", heightDp = 32) {
                        scanFolder()
                    }
                )
            }),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 10)
            }
        )

        entSearch = DesktopUI.entry(context, placeholder = t("lib_search"), heightDp = 36, bgKey = "card_base") {
            renderList()
        }
        addView(entSearch, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val listBox = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 6), DesktopUI.dp(context, 6), DesktopUI.dp(context, 6), DesktopUI.dp(context, 6))
        }
        val scroll = ScrollView(context)
        listCol = LinearLayout(context).apply { orientation = VERTICAL }
        scroll.addView(listCol)
        listBox.addView(scroll, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
        addView(listBox, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
    }

    private fun addSingleFile() {
        SoundFx.playClick()
        DesktopFileDialog.show(
            context = context,
            mode = FileDialogMode.OPEN_FILE,
            title = t("lib_add_iso"),
            extensions = listOf("iso", "zso", "bin"),
            initialDir = DriveManager.getPrimaryUsbMountpoint()
        ) { path ->
            try {
                app.library.add(GameAnalyzer.analyze(path))
                SoundFx.playSuccess()
                app.refreshAllPages()
            } catch (_: Exception) {
            }
        }
    }

    private fun scanFolder() {
        SoundFx.playClick()
        DesktopFileDialog.show(
            context = context,
            mode = FileDialogMode.OPEN_FOLDER,
            title = t("lib_scan"),
            initialDir = DriveManager.getPrimaryUsbMountpoint()
        ) { folderPath ->
            app.library.scanDirectory(folderPath)
            SoundFx.playSuccess()
            app.notifyToast(t("lib_scan_done"), "success")
            app.refreshAllPages()
        }
    }

    override fun refresh() {
        renderList()
    }

    private fun renderList() {
        val q = entSearch.text.toString().lowercase(Locale.US).trim()
        listCol.removeAllViews()
        val games = app.library.games.filter { g ->
            q.isEmpty() || g.name.lowercase(Locale.US).contains(q) || g.id.lowercase(Locale.US).contains(q) || g.region.lowercase(Locale.US).contains(q)
        }
        if (games.isEmpty()) {
            listCol.addView(
                DesktopUI.label(context, t("lib_empty"), sizeSp = 12f, colorKey = "text_muted").apply {
                    gravity = Gravity.CENTER
                    setPadding(0, DesktopUI.dp(context, 42), 0, DesktopUI.dp(context, 42))
                }
            )
            return
        }
        for (g in games) {
            val card = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "chip", orientation = HORIZONTAL).apply {
                gravity = Gravity.CENTER_VERTICAL
                minimumHeight = DesktopUI.dp(context, 42)
                setOnClickListener {
                    SoundFx.playClick()
                    Modals.showGameDetails(
                        context = context,
                        game = g,
                        onTestEmulator = { iso -> app.launchEmulatorForIso(iso) },
                        onSendToInstall = { iso ->
                            app.showPage("install")
                            (app.getInstantiatedPage("install") as? UnifiedInstallPageView)?.setIso(iso)
                        },
                        onSendToOplCfg = { gameEntry ->
                            app.showPage("opl_cfg")
                            (app.getInstantiatedPage("opl_cfg") as? OplConfigPageView)?.selectExternalGame(gameEntry)
                        },
                        onRemoved = { app.refreshAllPages() }
                    )
                }
            }
            val bar = View(context).apply { setBackgroundColor(Cfg.getColorInt("accent")) }
            card.addView(bar, LayoutParams(DesktopUI.dp(context, 3), LayoutParams.MATCH_PARENT).apply {
                marginEnd = DesktopUI.dp(context, 10)
            })

            val idPill = TextView(context).apply {
                text = g.id
                DesktopUI.applyCalibratedTextSize(this, 10f)
                setTextColor(Cfg.getColorInt("highlight"))
                typeface = DesktopUI.FONT_MONO_BOLD
                gravity = Gravity.CENTER
                minWidth = DesktopUI.dp(context, 92)
                setPadding(DesktopUI.dp(context, 8), DesktopUI.dp(context, 3), DesktopUI.dp(context, 8), DesktopUI.dp(context, 3))
                background = DesktopUI.roundedBg(context, Cfg.getColorInt("card_base"), radiusDp = 4f)
            }
            card.addView(idPill, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply {
                marginEnd = DesktopUI.dp(context, 12)
            })

            card.addView(
                DesktopUI.label(context, g.name, sizeSp = 12f, colorKey = "text_main", typeface = DesktopUI.FONT_SEMIBOLD, singleLine = true),
                LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f)
            )
            card.addView(
                DesktopUI.label(context, "${g.region}  •  ${g.format}  •  ${g.sizeStr}", sizeSp = 10f, colorKey = "text_muted", typeface = DesktopUI.FONT_MONO).apply {
                    setPadding(DesktopUI.dp(context, 8), 0, DesktopUI.dp(context, 12), 0)
                }
            )

            listCol.addView(card, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 3)
            })
        }
    }
}

class UnifiedInstallPageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    private val modes = listOf(t("inst_mode_single"), t("inst_mode_batch"), t("inst_mode_split"))
    private val seg: DesktopUI.CtkSegmentedTabs
    private val bodyFrame: FrameLayout
    private val fSingle: LinearLayout
    private val fBatch: LinearLayout
    private val fSplit: LinearLayout

    // Single
    private lateinit var entIso: EditText
    private lateinit var entName: EditText
    private lateinit var entTargetSingle: EditText
    private lateinit var chkArtSingle: CheckBox
    private lateinit var btnInstall: TextView
    private lateinit var lblStatus: TextView
    private lateinit var progSingle: DesktopUI.CtkProgressBar

    // Batch
    private val queueItems = mutableListOf<BatchQueueItem>()
    private lateinit var batchListCol: LinearLayout
    private lateinit var entTargetBatch: EditText
    private lateinit var chkArtBatch: CheckBox
    private lateinit var progBatchTotal: DesktopUI.CtkProgressBar
    private lateinit var progBatchItem: DesktopUI.CtkProgressBar
    private lateinit var btnBatch: TextView

    // Split
    private lateinit var entSplitIso: EditText
    private lateinit var entSplitDst: EditText
    private lateinit var entSplitName: EditText
    private lateinit var btnSplit: TextView
    private lateinit var progSplit: DesktopUI.CtkProgressBar

    init {
        orientation = VERTICAL
        addView(
            DesktopUI.pageHeader(context, t("tab_install"), t("inst_sub")),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 10)
            }
        )

        seg = DesktopUI.CtkSegmentedTabs(context, modes) { switchSubmode(it) }
        addView(seg, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 10)
        })

        bodyFrame = FrameLayout(context)
        addView(bodyFrame, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))

        fSingle = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 18), DesktopUI.dp(context, 14), DesktopUI.dp(context, 18), DesktopUI.dp(context, 14))
        }
        fBatch = LinearLayout(context).apply { orientation = VERTICAL }
        fSplit = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 18), DesktopUI.dp(context, 14), DesktopUI.dp(context, 18), DesktopUI.dp(context, 14))
        }

        buildSingle()
        buildBatch()
        buildSplit()
        switchSubmode(modes[0])
    }

    private fun buildSingle() {
        fSingle.addView(DesktopUI.label(context, t("inst_step1"), sizeSp = 11.5f, typeface = DesktopUI.FONT_BOLD))
        val rIso = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 10))
        }
        entIso = DesktopUI.entry(context, heightDp = 33, bgKey = "bg_main")
        rIso.addView(entIso, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        rIso.addView(DesktopUI.button(context, t("btn_select"), heightDp = 33, widthDp = 92) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("inst_step1"), listOf("iso", "bin", "zso")) { f ->
                setIso(f)
            }
        })
        fSingle.addView(rIso)

        fSingle.addView(DesktopUI.label(context, t("inst_step2"), sizeSp = 11.5f, typeface = DesktopUI.FONT_BOLD))
        entName = DesktopUI.entry(context, heightDp = 33, bgKey = "bg_main")
        fSingle.addView(entName, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 4)
            bottomMargin = DesktopUI.dp(context, 10)
        })

        fSingle.addView(DesktopUI.label(context, t("inst_step3"), sizeSp = 11.5f, typeface = DesktopUI.FONT_BOLD))
        val rDrv = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 10))
        }
        entTargetSingle = DesktopUI.entry(context, initialText = DriveManager.getPreferredOplRoot(), heightDp = 33, bgKey = "bg_main")
        rDrv.addView(entTargetSingle, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        rDrv.addView(DesktopUI.button(context, t("btn_browse"), fgKey = "chip_bg", heightDp = 33, widthDp = 92, hasBorder = true) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FOLDER, t("inst_step3"), initialDir = entTargetSingle.text.toString()) { dir ->
                entTargetSingle.setText(dir)
            }
        })
        fSingle.addView(rDrv)

        val (chkRow, cb) = DesktopUI.checkBoxRow(context, t("inst_auto_art"), true) {}
        chkArtSingle = cb
        fSingle.addView(chkRow, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 10)
        })

        btnInstall = DesktopUI.button(context, t("inst_btn"), fgKey = "success", heightDp = 40, fontSizeSp = 12f) {
            startSingleInstall()
        }
        fSingle.addView(btnInstall, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        lblStatus = DesktopUI.label(context, t("inst_ready"), sizeSp = 10.5f, colorKey = "text_muted").apply {
            gravity = Gravity.CENTER
        }
        fSingle.addView(lblStatus, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 4)
        })

        progSingle = DesktopUI.CtkProgressBar(context, colorKey = "highlight", heightDp = 6)
        fSingle.addView(progSingle, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
    }

    private fun buildBatch() {
        val bTop = LinearLayout(context).apply { orientation = HORIZONTAL }
        bTop.addView(DesktopUI.button(context, t("batch_add"), heightDp = 30) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("batch_add"), listOf("iso", "bin", "zso")) { fp ->
                val f = File(fp)
                if (queueItems.none { it.path == fp }) {
                    queueItems.add(BatchQueueItem(fp, GameAnalyzer.cleanDisplayTitle(f.name).take(32), formatSize(f.length())))
                    refreshQueueView()
                }
            }
        }, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply { marginEnd = DesktopUI.dp(context, 6) })

        bTop.addView(DesktopUI.button(context, t("batch_folder"), heightDp = 30) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FOLDER, t("batch_folder")) { folder ->
                File(folder).walkTopDown().maxDepth(4).forEach { f ->
                    if (f.isFile) {
                        val low = f.name.lowercase(Locale.US)
                        if (low.endsWith(".iso") || low.endsWith(".bin") || low.endsWith(".zso")) {
                            val fp = f.absolutePath
                            if (queueItems.none { it.path == fp }) {
                                queueItems.add(BatchQueueItem(fp, GameAnalyzer.cleanDisplayTitle(f.name).take(32), formatSize(f.length())))
                            }
                        }
                    }
                }
                refreshQueueView()
            }
        })
        bTop.addView(View(context), LayoutParams(0, 1, 1f))
        bTop.addView(DesktopUI.button(context, t("batch_clear"), fgKey = "danger", heightDp = 30) {
            SoundFx.playClick()
            queueItems.clear()
            refreshQueueView()
        })
        fBatch.addView(bTop, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val listCard = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 6), DesktopUI.dp(context, 6), DesktopUI.dp(context, 6), DesktopUI.dp(context, 6))
        }
        val scroll = ScrollView(context)
        batchListCol = LinearLayout(context).apply { orientation = VERTICAL }
        scroll.addView(batchListCol)
        listCard.addView(scroll, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
        fBatch.addView(listCard, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val bBot = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 14), DesktopUI.dp(context, 10), DesktopUI.dp(context, 14), DesktopUI.dp(context, 12))
        }
        val drvR = LinearLayout(context).apply {
            orientation = HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        drvR.addView(DesktopUI.label(context, t("inst_step3"), sizeSp = 10.5f, typeface = DesktopUI.FONT_BOLD).apply {
            setPadding(0, 0, DesktopUI.dp(context, 8), 0)
        })
        entTargetBatch = DesktopUI.entry(context, initialText = DriveManager.getPreferredOplRoot(), heightDp = 30, bgKey = "bg_main")
        drvR.addView(entTargetBatch, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 6) })
        drvR.addView(DesktopUI.button(context, t("btn_browse"), fgKey = "chip_bg", heightDp = 30, widthDp = 82, hasBorder = true) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FOLDER, t("inst_step3"), initialDir = entTargetBatch.text.toString()) { dir ->
                entTargetBatch.setText(dir)
            }
        })
        val (chkRow, cb) = DesktopUI.checkBoxRow(context, t("inst_auto_art"), true) {}
        chkArtBatch = cb
        drvR.addView(chkRow, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply {
            marginStart = DesktopUI.dp(context, 8)
        })
        bBot.addView(drvR, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        progBatchTotal = DesktopUI.CtkProgressBar(context, colorKey = "accent", heightDp = 5)
        bBot.addView(progBatchTotal, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 5)
        })
        progBatchItem = DesktopUI.CtkProgressBar(context, colorKey = "highlight", heightDp = 5)
        bBot.addView(progBatchItem, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        btnBatch = DesktopUI.button(context, t("batch_start"), fgKey = "success", heightDp = 38, fontSizeSp = 11.5f) {
            startBatchInstall()
        }
        bBot.addView(btnBatch, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        fBatch.addView(bBot, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        refreshQueueView()
    }

    private fun buildSplit() {
        fSplit.addView(DesktopUI.label(context, t("util_iso"), sizeSp = 11.5f, typeface = DesktopUI.FONT_BOLD))
        val r1 = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 10))
        }
        entSplitIso = DesktopUI.entry(context, heightDp = 33, bgKey = "bg_main")
        r1.addView(entSplitIso, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        r1.addView(DesktopUI.button(context, t("btn_browse"), heightDp = 33, widthDp = 92) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("util_iso"), listOf("iso")) { f ->
                entSplitIso.setText(f)
                entSplitName.setText(GameAnalyzer.cleanDisplayTitle(File(f).name).take(32))
            }
        })
        fSplit.addView(r1)

        fSplit.addView(DesktopUI.label(context, t("util_dst"), sizeSp = 11.5f, typeface = DesktopUI.FONT_BOLD))
        val r2 = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 10))
        }
        entSplitDst = DesktopUI.entry(context, initialText = DriveManager.getPreferredOplRoot(), heightDp = 33, bgKey = "bg_main")
        r2.addView(entSplitDst, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 8) })
        r2.addView(DesktopUI.button(context, t("btn_browse"), heightDp = 33, widthDp = 92) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FOLDER, t("util_dst"), initialDir = entSplitDst.text.toString()) { dir ->
                entSplitDst.setText(dir)
            }
        })
        fSplit.addView(r2)

        fSplit.addView(DesktopUI.label(context, t("util_name"), sizeSp = 11.5f, typeface = DesktopUI.FONT_BOLD))
        entSplitName = DesktopUI.entry(context, heightDp = 33, bgKey = "bg_main")
        fSplit.addView(entSplitName, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 4)
            bottomMargin = DesktopUI.dp(context, 16)
        })

        btnSplit = DesktopUI.button(context, t("util_btn"), fgKey = "accent", heightDp = 38, fontSizeSp = 11.5f) {
            runSplit()
        }
        fSplit.addView(btnSplit, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 14)
        })

        progSplit = DesktopUI.CtkProgressBar(context, colorKey = "highlight", heightDp = 6)
        fSplit.addView(progSplit, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
    }

    private fun switchSubmode(valStr: String) {
        bodyFrame.removeAllViews()
        when (valStr) {
            modes[0] -> bodyFrame.addView(fSingle, FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
            modes[1] -> bodyFrame.addView(fBatch, FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
            else -> bodyFrame.addView(fSplit, FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
        }
    }

    fun setIso(path: String) {
        seg.set(modes[0])
        switchSubmode(modes[0])
        entIso.setText(path)
        entName.setText(GameAnalyzer.cleanDisplayTitle(File(path).name).take(32))
    }

    override fun refresh() {
        // When a USB Pendrive is connected, route all target folders directly to the Pendrive!
        val usbMp = DriveManager.getPrimaryUsbMountpoint()
        if (!usbMp.isNullOrEmpty()) {
            entTargetSingle.setText(usbMp)
            entTargetBatch.setText(usbMp)
            entSplitDst.setText(usbMp)
        } else {
            val def = DriveManager.getPreferredOplRoot()
            if (entTargetSingle.text.toString().isBlank()) entTargetSingle.setText(def)
            if (entTargetBatch.text.toString().isBlank()) entTargetBatch.setText(def)
            if (entSplitDst.text.toString().isBlank()) entSplitDst.setText(def)
        }
    }

    private fun startSingleInstall() {
        SoundFx.playClick()
        val iso = entIso.text.toString().trim()
        val target = entTargetSingle.text.toString().trim()
        if (iso.isEmpty() || !File(iso).exists() || target.isEmpty()) {
            SoundFx.playError()
            DesktopUI.msgBoxError(context, t("error"), t("inst_err_select"))
            return
        }
        btnInstall.isEnabled = false
        progSingle.set(0f)
        lblStatus.text = t("inst_starting")
        app.beginTabTask("install")

        SingleInstallWorker.install(
            isoPath = iso,
            targetDriveOrFolder = target,
            gameName = entName.text.toString().trim(),
            autoCover = chkArtSingle.isChecked,
            onProgress = { progSingle.set(it) },
            onDone = {
                app.endTabTask("install")
                btnInstall.isEnabled = true
                progSingle.set(1f)
                lblStatus.text = t("inst_done")
                SoundFx.playSuccess()
                DesktopUI.msgBoxInfo(context, t("success"), t("inst_succ_msg"))
            },
            onError = { err ->
                app.endTabTask("install")
                btnInstall.isEnabled = true
                SoundFx.playError()
                CrashReporter.handleOperationError(context, "Instalar no USB (1-Clique)", err)
            }
        )
    }

    private fun refreshQueueView() {
        batchListCol.removeAllViews()
        if (queueItems.isEmpty()) {
            batchListCol.addView(
                DesktopUI.label(context, t("batch_empty"), sizeSp = 11.5f, colorKey = "text_muted").apply {
                    gravity = Gravity.CENTER
                    setPadding(0, DesktopUI.dp(context, 30), 0, DesktopUI.dp(context, 30))
                }
            )
            return
        }
        for ((idx, item) in queueItems.withIndex()) {
            val row = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "chip", orientation = HORIZONTAL).apply {
                gravity = Gravity.CENTER_VERTICAL
                setPadding(DesktopUI.dp(context, 12), DesktopUI.dp(context, 6), DesktopUI.dp(context, 10), DesktopUI.dp(context, 6))
            }
            row.addView(DesktopUI.label(context, "${idx + 1}. ${item.name}", sizeSp = 11f, typeface = DesktopUI.FONT_BOLD))
            row.addView(DesktopUI.label(context, item.sizeStr, sizeSp = 10f, colorKey = "text_muted", typeface = DesktopUI.FONT_MONO).apply {
                setPadding(DesktopUI.dp(context, 10), 0, 0, 0)
            })
            row.addView(View(context), LayoutParams(0, 1, 1f))
            row.addView(DesktopUI.button(context, "✕", fgKey = "danger", heightDp = 24, widthDp = 28, fontSizeSp = 10f) {
                SoundFx.playClick()
                queueItems.removeAt(idx)
                refreshQueueView()
            })
            batchListCol.addView(row, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 3)
            })
        }
    }

    private fun startBatchInstall() {
        SoundFx.playClick()
        if (queueItems.isEmpty()) {
            DesktopUI.msgBoxInfo(context, t("warning"), t("batch_warn_empty"))
            return
        }
        val target = entTargetBatch.text.toString().trim()
        if (target.isEmpty()) {
            DesktopUI.msgBoxError(context, t("error"), t("batch_err_nodrive"))
            return
        }
        btnBatch.isEnabled = false
        progBatchTotal.set(0f)
        progBatchItem.set(0f)

        BatchInstallWorker(
            items = queueItems.toList(),
            targetFolder = target,
            autoCover = chkArtBatch.isChecked,
            onItemProg = { progBatchItem.set(it) },
            onTotalProg = { progBatchTotal.set(it) },
            onLog = { SysLogger.log(it, "BATCH") },
            onDone = {
                btnBatch.isEnabled = true
                SoundFx.playSuccess()
                DesktopUI.msgBoxInfo(context, t("batch_done_title"), t("batch_done_msg"))
                queueItems.clear()
                refreshQueueView()
            }
        ).start()
    }

    private fun runSplit() {
        SoundFx.playClick()
        val s = entSplitIso.text.toString().trim()
        val d = entSplitDst.text.toString().trim()
        if (s.isEmpty() || d.isEmpty()) {
            SoundFx.playError()
            DesktopUI.msgBoxError(context, t("error"), t("iso_empty"))
            return
        }
        btnSplit.isEnabled = false
        progSplit.set(0f)
        app.beginTabTask("install")
        val name = entSplitName.text.toString().trim().ifEmpty { GameAnalyzer.cleanDisplayTitle(File(s).name).take(32) }
        USBUtilWorker.splitAndGenerate(
            isoPath = s,
            dstDir = d,
            gameName = name,
            onProgress = { progSplit.set(it) },
            onDone = {
                app.endTabTask("install")
                btnSplit.isEnabled = true
                SoundFx.playSuccess()
                DesktopUI.msgBoxInfo(context, t("success"), t("util_succ"))
            },
            onError = { err ->
                app.endTabTask("install")
                btnSplit.isEnabled = true
                SoundFx.playError()
                CrashReporter.handleOperationError(context, "USBUtil Split (FAT32)", err)
            }
        )
    }
}

class UsbOptimizerPageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    private val tabNames = listOf(t("usb_mode_drives"), t("usb_mode_defrag"))
    private val seg: DesktopUI.CtkSegmentedTabs
    private val body: FrameLayout
    private val frmDrives: LinearLayout
    private val frmDefrag: LinearLayout

    private lateinit var drivesListCol: LinearLayout
    private lateinit var entDefragRoot: EditText
    private lateinit var defragListCol: LinearLayout
    private lateinit var lblDefragStatus: TextView
    private lateinit var progDefrag: DesktopUI.CtkProgressBar
    private lateinit var btnOptSel: TextView
    private lateinit var btnOptAll: TextView
    private lateinit var btnHash: TextView

    private var scannedItems = listOf<DefragGameItem>()
    private var selectedGameItem: DefragGameItem? = null

    init {
        orientation = VERTICAL
        addView(
            DesktopUI.pageHeader(context, t("tab_usb"), t("usb_sub")),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 10)
            }
        )

        seg = DesktopUI.CtkSegmentedTabs(context, tabNames) { switchMode(it) }
        addView(seg, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 10)
        })

        body = FrameLayout(context)
        addView(body, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))

        frmDrives = LinearLayout(context).apply { orientation = VERTICAL }
        frmDefrag = LinearLayout(context).apply { orientation = VERTICAL }

        buildDrivesSubpage()
        buildDefragSubpage()
        switchMode(tabNames[0])
    }

    private fun buildDrivesSubpage() {
        val top = LinearLayout(context).apply {
            orientation = HORIZONTAL
            gravity = Gravity.END
        }
        top.addView(DesktopUI.button(context, t("usb_ref"), fgKey = "chip_bg", heightDp = 30, widthDp = 110, hasBorder = true) {
            SoundFx.playClick()
            refresh()
        })
        frmDrives.addView(top, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 6)
        })

        val card = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 8), DesktopUI.dp(context, 8), DesktopUI.dp(context, 8), DesktopUI.dp(context, 8))
        }
        val scroll = ScrollView(context)
        drivesListCol = LinearLayout(context).apply { orientation = VERTICAL }
        scroll.addView(drivesListCol)
        card.addView(scroll, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
        frmDrives.addView(card, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
    }

    private fun buildDefragSubpage() {
        val ctrl = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card", orientation = HORIZONTAL).apply {
            gravity = Gravity.CENTER_VERTICAL
            setPadding(DesktopUI.dp(context, 12), DesktopUI.dp(context, 10), DesktopUI.dp(context, 12), DesktopUI.dp(context, 10))
        }
        ctrl.addView(DesktopUI.label(context, t("opl_target_root"), sizeSp = 11f, typeface = DesktopUI.FONT_BOLD).apply {
            setPadding(0, 0, DesktopUI.dp(context, 8), 0)
        })
        entDefragRoot = DesktopUI.entry(context, initialText = DriveManager.getPreferredOplRoot(), heightDp = 32, bgKey = "bg_main")
        ctrl.addView(entDefragRoot, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 6) })
        ctrl.addView(DesktopUI.button(context, t("btn_browse"), fgKey = "chip_bg", heightDp = 32, widthDp = 86, hasBorder = true) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FOLDER, t("opl_target_root"), initialDir = entDefragRoot.text.toString()) { p ->
                entDefragRoot.setText(p)
                scanFragmentation()
            }
        }, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply { marginEnd = DesktopUI.dp(context, 6) })
        ctrl.addView(DesktopUI.button(context, t("defrag_scan_btn"), fgKey = "accent", heightDp = 32) {
            scanFragmentation()
        })
        frmDefrag.addView(ctrl, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val listCard = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 6), DesktopUI.dp(context, 6), DesktopUI.dp(context, 6), DesktopUI.dp(context, 6))
        }
        val scroll = ScrollView(context)
        defragListCol = LinearLayout(context).apply { orientation = VERTICAL }
        scroll.addView(defragListCol)
        listCard.addView(scroll, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
        frmDefrag.addView(listCard, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val bot = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 14), DesktopUI.dp(context, 10), DesktopUI.dp(context, 14), DesktopUI.dp(context, 10))
        }
        val btnRow = LinearLayout(context).apply { orientation = HORIZONTAL }
        btnOptSel = DesktopUI.button(context, t("defrag_fix_one"), fgKey = "success", heightDp = 34) {
            SoundFx.playClick()
            selectedGameItem?.let { runDefragTargets(listOf(it.path)) }
        }
        btnOptAll = DesktopUI.button(context, t("defrag_fix_all"), fgKey = "warning", textColorHex = "#000000", heightDp = 34) {
            SoundFx.playClick()
            val allPaths = scannedItems.map { it.path }
            if (allPaths.isNotEmpty()) runDefragTargets(allPaths)
        }
        btnHash = DesktopUI.button(context, t("defrag_hash_btn"), fgKey = "accent", heightDp = 34) {
            verifySelectedHash()
        }
        btnRow.addView(btnOptSel, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 5) })
        btnRow.addView(btnOptAll, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 5); marginEnd = DesktopUI.dp(context, 5) })
        btnRow.addView(btnHash, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 5) })
        bot.addView(btnRow, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 6)
        })

        lblDefragStatus = DesktopUI.label(context, t("inst_ready"), sizeSp = 10f, colorKey = "text_muted", typeface = DesktopUI.FONT_MONO)
        bot.addView(lblDefragStatus, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 4)
        })
        progDefrag = DesktopUI.CtkProgressBar(context, colorKey = "highlight", heightDp = 5)
        bot.addView(progDefrag, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        frmDefrag.addView(bot, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
    }

    private fun switchMode(modeLbl: String) {
        body.removeAllViews()
        if (modeLbl == tabNames[0]) {
            body.addView(frmDrives, FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
        } else {
            body.addView(frmDefrag, FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
            if (scannedItems.isEmpty()) renderDefragItems()
        }
    }

    fun switchToDefrag() {
        seg.set(tabNames[1])
        switchMode(tabNames[1])
    }

    override fun refresh() {
        val usbMp = DriveManager.getPrimaryUsbMountpoint(force = true)
        if (!usbMp.isNullOrEmpty()) {
            entDefragRoot.setText(usbMp)
        }
        val removable = DriveManager.getRemovableDrives(force = false)
        val drivesToShow = removable.ifEmpty { DriveManager.getDrives(force = false, includeLocalStorage = true) }

        drivesListCol.removeAllViews()
        for (d in drivesToShow) {
            val mp = d.mountpoint
            val inspection = DriveManager.inspectOplStorage(mp)
            val card = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "card").apply {
                setPadding(DesktopUI.dp(context, 14), DesktopUI.dp(context, 10), DesktopUI.dp(context, 14), DesktopUI.dp(context, 10))
            }
            val topR = LinearLayout(context).apply { orientation = HORIZONTAL }
            topR.addView(
                DesktopUI.label(context, "${d.device} — $mp  [${d.fstype}]", sizeSp = 11.5f, typeface = DesktopUI.FONT_MONO_BOLD, singleLine = true),
                LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f)
            )
            topR.addView(DesktopUI.label(context, "${d.usedStr} / ${d.totalStr} (${d.freeStr} free)", sizeSp = 10f, colorKey = "text_muted", typeface = DesktopUI.FONT_MONO))
            card.addView(topR, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 6)
            })

            val pb = DesktopUI.CtkProgressBar(context, colorKey = "accent", heightDp = 5)
            pb.set((d.percent / 100f).coerceIn(0f, 1f))
            card.addView(pb, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 8)
            })

            val pillsRow = LinearLayout(context).apply {
                orientation = HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
            }
            for ((fName, exists) in inspection.folders) {
                val cnt = inspection.folderCounts[fName] ?: 0
                val lblTxt = if (exists) "[$fName:$cnt]" else fName
                val tv = DesktopUI.label(
                    context,
                    text = lblTxt,
                    sizeSp = 9.5f,
                    colorKey = if (exists) "success" else "text_muted",
                    typeface = if (exists) DesktopUI.FONT_MONO_BOLD else DesktopUI.FONT_MONO
                ).apply {
                    setPadding(0, 0, DesktopUI.dp(context, 8), 0)
                }
                pillsRow.addView(tv)
            }
            if (inspection.ulGamesCount > 0) {
                pillsRow.addView(
                    DesktopUI.label(context, "[UL:${inspection.ulGamesCount}]", sizeSp = 9.5f, colorKey = "highlight", typeface = DesktopUI.FONT_MONO_BOLD).apply {
                        setPadding(0, 0, DesktopUI.dp(context, 8), 0)
                    }
                )
            }
            pillsRow.addView(View(context), LayoutParams(0, 1, 1f))
            pillsRow.addView(DesktopUI.button(context, t("usb_fix_btn"), fgKey = "accent", heightDp = 28, fontSizeSp = 10f) {
                SoundFx.playClick()
                DriveManager.createOplStructure(mp)
                SoundFx.playSuccess()
                app.notifyToast(t("usb_fix_done"), "success")
                refresh()
            })
            card.addView(pillsRow)

            drivesListCol.addView(card, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 6)
            })
        }
    }

    private fun scanFragmentation() {
        SoundFx.playClick()
        val root = entDefragRoot.text.toString().trim()
        if (root.isEmpty() || !File(root).exists()) {
            SoundFx.playError()
            DesktopUI.msgBoxError(context, t("error"), t("batch_err_nodrive"))
            return
        }
        scannedItems = UsbDefragWorker.scanUsbGames(root)
        selectedGameItem = scannedItems.firstOrNull()
        val fragCount = scannedItems.count { it.isFragmented }
        lblDefragStatus.text = "Scanned ${scannedItems.size} file(s) — Fragmented: $fragCount"
        SoundFx.playSuccess()
        renderDefragItems()
    }

    private fun renderDefragItems() {
        defragListCol.removeAllViews()
        if (scannedItems.isEmpty()) {
            defragListCol.addView(
                DesktopUI.label(context, t("defrag_empty"), sizeSp = 11.5f, colorKey = "text_muted").apply {
                    gravity = Gravity.CENTER
                    setPadding(0, DesktopUI.dp(context, 38), 0, DesktopUI.dp(context, 38))
                }
            )
            return
        }
        for (item in scannedItems) {
            val isSel = (selectedGameItem?.path == item.path)
            val isFrag = item.isFragmented
            val statusKey = if (isFrag) "danger" else "success"
            val statusTxt = if (isFrag) t("defrag_bad").replace("{n}", item.fragments.toString()) else t("defrag_ok")

            val row = DesktopUI.cardFrame(
                context,
                bgKey = if (isSel) "card_hover" else "bg_main",
                radiusType = "chip",
                borderKey = if (isSel) "accent" else "border",
                orientation = HORIZONTAL
            ).apply {
                gravity = Gravity.CENTER_VERTICAL
                minimumHeight = DesktopUI.dp(context, 44)
                setOnClickListener {
                    SoundFx.playClick()
                    selectedGameItem = item
                    renderDefragItems()
                }
            }
            val bar = View(context).apply { setBackgroundColor(Cfg.getColorInt(statusKey)) }
            row.addView(bar, LayoutParams(DesktopUI.dp(context, 4), LayoutParams.MATCH_PARENT).apply {
                marginEnd = DesktopUI.dp(context, 10)
            })
            row.addView(DesktopUI.label(context, item.name, sizeSp = 11.5f, typeface = DesktopUI.FONT_BOLD, singleLine = true).apply {
                setPadding(0, 0, DesktopUI.dp(context, 8), 0)
            })
            row.addView(
                DesktopUI.label(context, "[${item.relPath} • ${item.sizeStr}]", sizeSp = 10f, colorKey = "text_muted", typeface = DesktopUI.FONT_MONO, singleLine = true),
                LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f)
            )
            row.addView(
                DesktopUI.label(context, statusTxt, sizeSp = 10.5f, colorKey = statusKey, typeface = DesktopUI.FONT_BOLD).apply {
                    setPadding(DesktopUI.dp(context, 8), 0, DesktopUI.dp(context, 12), 0)
                }
            )
            defragListCol.addView(row, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 3)
            })
        }
    }

    private fun runDefragTargets(paths: List<String>) {
        btnOptSel.isEnabled = false
        btnOptAll.isEnabled = false
        progDefrag.set(0f)
        app.beginTabTask("usb")
        UsbDefragWorker.defragmentFiles(
            fileList = paths,
            onProgress = { progDefrag.set(it) },
            onLog = { lblDefragStatus.text = it },
            onDone = {
                app.endTabTask("usb")
                btnOptSel.isEnabled = true
                btnOptAll.isEnabled = true
                progDefrag.set(1f)
                SoundFx.playSuccess()
                scanFragmentation()
                DesktopUI.msgBoxInfo(context, t("success"), t("defrag_done"))
            },
            onError = { err ->
                app.endTabTask("usb")
                btnOptSel.isEnabled = true
                btnOptAll.isEnabled = true
                SoundFx.playError()
                CrashReporter.handleOperationError(context, "Otimizador USB (Defrag)", err)
            }
        )
    }

    private fun verifySelectedHash() {
        SoundFx.playClick()
        val item = selectedGameItem ?: return
        btnHash.isEnabled = false
        progDefrag.set(0f)
        lblDefragStatus.text = "Calculating CRC32 / MD5 / SHA-1: ${item.filename}..."
        app.beginTabTask("usb")
        UsbDefragWorker.computeHashes(
            filepath = item.path,
            onProgress = { progDefrag.set(it) },
            onDone = { info ->
                app.endTabTask("usb")
                btnHash.isEnabled = true
                lblDefragStatus.text = "MD5: ${info.md5}"
                SoundFx.playSuccess()
                Modals.showHashReport(context, info)
            },
            onError = { err ->
                app.endTabTask("usb")
                btnHash.isEnabled = true
                SoundFx.playError()
                CrashReporter.handleOperationError(context, "Verificar Hash (MD5/SHA-1)", err)
            }
        )
    }
}

class OplConfigPageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    private val entRoot: EditText
    private val cmbPreset: DesktopUI.CtkOptionMenu
    private val cmbGames: DesktopUI.CtkOptionMenu
    private val entId: EditText
    private val entTitle: EditText
    private val modeSwitches = mutableMapOf<Int, Switch>()
    private val swGsm: Switch
    private val cmbGsmMode: DesktopUI.CtkOptionMenu
    private val swFieldFix: Switch
    private val swWide: Switch
    private val cmbDma: DesktopUI.CtkOptionMenu

    init {
        orientation = VERTICAL
        addView(
            DesktopUI.pageHeader(context, t("tab_opl_cfg"), t("opl_cfg_sub")),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 10)
            }
        )

        val topCard = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 14), DesktopUI.dp(context, 10), DesktopUI.dp(context, 14), DesktopUI.dp(context, 10))
        }
        val row1 = LinearLayout(context).apply {
            orientation = HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        row1.addView(DesktopUI.label(context, t("opl_target_root"), sizeSp = 10.5f, typeface = DesktopUI.FONT_BOLD).apply {
            setPadding(0, 0, DesktopUI.dp(context, 6), 0)
        })
        entRoot = DesktopUI.entry(context, initialText = DriveManager.getPreferredOplRoot(), heightDp = 30, bgKey = "bg_main")
        row1.addView(entRoot, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 6) })
        row1.addView(DesktopUI.button(context, t("btn_browse"), fgKey = "chip_bg", heightDp = 30, widthDp = 82, hasBorder = true) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FOLDER, t("opl_target_root"), initialDir = entRoot.text.toString()) { dir ->
                entRoot.setText(dir)
                populateGames()
            }
        }, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply { marginEnd = DesktopUI.dp(context, 10) })

        row1.addView(DesktopUI.label(context, t("opl_preset_lbl"), sizeSp = 10.5f, colorKey = "highlight", typeface = DesktopUI.FONT_BOLD).apply {
            setPadding(0, 0, DesktopUI.dp(context, 6), 0)
        })
        cmbPreset = DesktopUI.CtkOptionMenu(context, OplCfgManager.COMMUNITY_PRESETS.keys.toList(), heightDp = 30) { presetName ->
            applyPreset(presetName)
        }
        row1.addView(cmbPreset, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f))
        topCard.addView(row1, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val row2 = LinearLayout(context).apply {
            orientation = HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        row2.addView(DesktopUI.label(context, t("opl_game_sel"), sizeSp = 10.5f, typeface = DesktopUI.FONT_BOLD).apply {
            setPadding(0, 0, DesktopUI.dp(context, 6), 0)
        })
        cmbGames = DesktopUI.CtkOptionMenu(context, listOf("SLUS_209.46 - God of War II"), heightDp = 30) { picked ->
            onGamePicked(picked)
        }
        row2.addView(cmbGames, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 10) })

        row2.addView(DesktopUI.label(context, "ID:", sizeSp = 11f, colorKey = "accent", typeface = DesktopUI.FONT_MONO_BOLD).apply {
            setPadding(0, 0, DesktopUI.dp(context, 5), 0)
        })
        entId = DesktopUI.entry(context, initialText = "SLUS_209.46", heightDp = 30, bgKey = "bg_main", isMono = true)
        row2.addView(entId, LayoutParams(DesktopUI.dp(context, 118), LayoutParams.WRAP_CONTENT).apply { marginEnd = DesktopUI.dp(context, 6) })
        entTitle = DesktopUI.entry(context, placeholder = "Game Title", initialText = "God of War II", heightDp = 30, bgKey = "bg_main")
        row2.addView(entTitle, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f))
        topCard.addView(row2)
        addView(topCard, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 10)
        })

        val cols = LinearLayout(context).apply { orientation = HORIZONTAL }

        val leftCard = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 14), DesktopUI.dp(context, 12), DesktopUI.dp(context, 14), DesktopUI.dp(context, 12))
        }
        leftCard.addView(DesktopUI.label(context, t("opl_modes_hdr"), sizeSp = 11.5f, colorKey = "accent", typeface = DesktopUI.FONT_BOLD).apply {
            setPadding(0, 0, 0, DesktopUI.dp(context, 6))
        })
        val leftScroll = ScrollView(context)
        val leftInner = LinearLayout(context).apply { orientation = VERTICAL }
        for (m in 1..6) {
            val (r, sw) = DesktopUI.switchRow(context, t("opl_m$m"), false) { SoundFx.playClick() }
            modeSwitches[m] = sw
            leftInner.addView(r)
        }
        leftScroll.addView(leftInner)
        leftCard.addView(leftScroll, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        cols.addView(leftCard, LayoutParams(0, LayoutParams.MATCH_PARENT, 1f).apply { marginEnd = DesktopUI.dp(context, 5) })

        val rightCard = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 14), DesktopUI.dp(context, 12), DesktopUI.dp(context, 14), DesktopUI.dp(context, 12))
        }
        rightCard.addView(DesktopUI.label(context, t("opl_gsm_hdr"), sizeSp = 11.5f, colorKey = "highlight", typeface = DesktopUI.FONT_BOLD).apply {
            setPadding(0, 0, 0, DesktopUI.dp(context, 4))
        })

        val (rGsm, sGsm) = DesktopUI.switchRow(context, t("opl_enable_gsm"), false, isBold = true) { SoundFx.playClick() }
        swGsm = sGsm
        rightCard.addView(rGsm)

        rightCard.addView(DesktopUI.label(context, t("opl_gsm_vmode"), sizeSp = 10.5f).apply {
            setPadding(0, DesktopUI.dp(context, 2), 0, DesktopUI.dp(context, 2))
        })
        cmbGsmMode = DesktopUI.CtkOptionMenu(context, OplCfgManager.GSM_MODES.keys.toList(), "HDTV 480p @60Hz (Progressive)", heightDp = 30)
        rightCard.addView(cmbGsmMode, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 4)
        })

        val (rFf, sFf) = DesktopUI.switchRow(context, t("opl_field_fix"), false) { SoundFx.playClick() }
        swFieldFix = sFf
        rightCard.addView(rFf)

        val (rWide, sWide) = DesktopUI.switchRow(context, t("opl_wide_chk"), false, textColorKey = "highlight", isBold = true) { SoundFx.playClick() }
        swWide = sWide
        rightCard.addView(rWide)

        rightCard.addView(DesktopUI.label(context, t("opl_dma_lbl"), sizeSp = 10.5f).apply {
            setPadding(0, DesktopUI.dp(context, 2), 0, DesktopUI.dp(context, 2))
        })
        cmbDma = DesktopUI.CtkOptionMenu(context, OplCfgManager.DMA_MODES.keys.toList(), "UDMA 4 (Fastest / Default)", heightDp = 30)
        rightCard.addView(cmbDma, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        rightCard.addView(View(context), LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))

        val actRow = LinearLayout(context).apply { orientation = HORIZONTAL }
        actRow.addView(
            DesktopUI.button(context, t("opl_load_btn"), fgKey = "chip_bg", heightDp = 34, hasBorder = true) {
                loadCurrentCfg(silent = false)
            },
            LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 5) }
        )
        actRow.addView(
            DesktopUI.button(context, t("opl_save_btn"), fgKey = "success", heightDp = 34) {
                saveCurrentCfg()
            },
            LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 5) }
        )
        rightCard.addView(actRow, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))

        cols.addView(rightCard, LayoutParams(0, LayoutParams.MATCH_PARENT, 1f).apply { marginStart = DesktopUI.dp(context, 5) })
        addView(cols, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
    }

    fun selectExternalGame(game: GameEntry) {
        if (game.id.isNotEmpty() && game.id != "Unknown") {
            entId.setText(ArtScraperWorker.formatOplId(game.id))
        }
        entTitle.setText(game.name)
        loadCurrentCfg(silent = true)
    }

    override fun refresh() {
        val usbMp = DriveManager.getPrimaryUsbMountpoint()
        if (!usbMp.isNullOrEmpty()) {
            entRoot.setText(usbMp)
        }
        populateGames()
    }

    private fun populateGames() {
        val root = entRoot.text.toString().trim()
        val games = OplCfgManager.discoverGames(root, app.library.games)
        if (games.isNotEmpty()) {
            val labels = games.map { "${it.first} - ${it.second}" }
            cmbGames.setValues(labels)
            onGamePicked(cmbGames.get(), playSnd = false)
        }
    }

    private fun onGamePicked(valStr: String, playSnd: Boolean = true) {
        if (playSnd) SoundFx.playClick()
        if (" - " in valStr) {
            val oid = valStr.substringBefore(" - ").trim()
            val title = valStr.substringAfter(" - ").trim()
            entId.setText(oid)
            entTitle.setText(title)
            loadCurrentCfg(silent = true)
        }
    }

    private fun applyPreset(presetName: String) {
        SoundFx.playClick()
        val preset = OplCfgManager.COMMUNITY_PRESETS[presetName] ?: return
        for (m in 1..6) {
            modeSwitches[m]?.isChecked = (m in preset.modes)
        }
        cmbDma.set(OplCfgManager.INV_DMA_MODES[preset.dma] ?: "UDMA 4 (Fastest / Default)")
        swWide.isChecked = preset.wide
    }

    private fun loadCurrentCfg(silent: Boolean) {
        if (!silent) SoundFx.playClick()
        val root = entRoot.text.toString().trim()
        val gid = entId.text.toString().trim()
        if (root.isEmpty() || gid.isEmpty()) return
        val st = OplCfgManager.loadCfg(root, gid)
        for (m in 1..6) {
            modeSwitches[m]?.isChecked = (st.modes[m] == true)
        }
        cmbDma.set(st.dmaLabel)
        swGsm.isChecked = st.enableGsm
        cmbGsmMode.set(st.gsmModeLabel)
        swFieldFix.isChecked = st.gsmFieldFix
        swWide.isChecked = st.widescreen
        if (st.title.isNotEmpty()) entTitle.setText(st.title)
        if (!silent) {
            app.notifyToast(if (st.exists) "Loaded ${st.oplId}.cfg" else "No existing .cfg (defaults shown)", "info")
        }
    }

    private fun saveCurrentCfg() {
        SoundFx.playClick()
        val root = entRoot.text.toString().trim()
        val gid = entId.text.toString().trim()
        if (root.isEmpty() || gid.isEmpty()) {
            SoundFx.playError()
            DesktopUI.msgBoxError(context, t("error"), t("batch_err_nodrive"))
            return
        }
        try {
            val state = OplCfgState(
                oplId = gid,
                title = entTitle.text.toString().trim(),
                modes = (1..6).associateWith { modeSwitches[it]?.isChecked == true }.toMutableMap(),
                dmaLabel = cmbDma.get(),
                enableGsm = swGsm.isChecked,
                gsmModeLabel = cmbGsmMode.get(),
                gsmFieldFix = swFieldFix.isChecked,
                widescreen = swWide.isChecked
            )
            val savedPath = OplCfgManager.saveCfg(root, gid, state)
            SoundFx.playSuccess()
            app.notifyToast("Saved: ${File(savedPath).name}", "success")
            DesktopUI.msgBoxInfo(context, t("success"), "${t("cfg_succ")}\n$savedPath")
        } catch (e: Exception) {
            SoundFx.playError()
            DesktopUI.msgBoxError(context, t("error"), e.message ?: "Error saving .cfg")
        }
    }
}

class ArtScraperV2PageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    private val entDrv: EditText
    private val slotChecks = mutableMapOf<String, CheckBox>()
    private val btnDl: TextView
    private val prog: DesktopUI.CtkProgressBar
    private val logBox: EditText
    private val cmbPrevId: DesktopUI.CtkOptionMenu
    private val previewTiles = mutableMapOf<String, FrameLayout>()
    private var detectedIds = listOf<String>()

    init {
        orientation = VERTICAL
        addView(
            DesktopUI.pageHeader(context, t("art_title"), t("art_desc")),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 10)
            }
        )

        val cols = LinearLayout(context).apply { orientation = HORIZONTAL }

        val left = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 14), DesktopUI.dp(context, 12), DesktopUI.dp(context, 14), DesktopUI.dp(context, 12))
        }
        val drvRow = LinearLayout(context).apply { orientation = HORIZONTAL }
        entDrv = DesktopUI.entry(context, initialText = DriveManager.getPreferredOplRoot(), heightDp = 31, bgKey = "bg_main")
        drvRow.addView(entDrv, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 6) })
        drvRow.addView(DesktopUI.button(context, t("btn_browse"), fgKey = "chip_bg", heightDp = 31, widthDp = 82, hasBorder = true) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FOLDER, t("art_title"), initialDir = entDrv.text.toString()) { p ->
                entDrv.setText(p)
                scanGames()
            }
        })
        left.addView(drvRow, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val chkBoxCard = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "chip").apply {
            setPadding(DesktopUI.dp(context, 10), DesktopUI.dp(context, 6), DesktopUI.dp(context, 10), DesktopUI.dp(context, 6))
        }
        val slotLabels = listOf(
            "COV" to t("art_cov"), "COV2" to t("art_cov2"),
            "DISC" to t("art_disc"), "BG" to t("art_bg"),
            "SCR" to t("art_scr"), "LGO" to t("art_lgo")
        )
        for (rowIdx in 0..2) {
            val r = LinearLayout(context).apply { orientation = HORIZONTAL }
            for (colIdx in 0..1) {
                val (code, txt) = slotLabels[rowIdx * 2 + colIdx]
                val (cRow, cb) = DesktopUI.checkBoxRow(context, txt, true) {}
                slotChecks[code] = cb
                r.addView(cRow, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f))
            }
            chkBoxCard.addView(r)
        }
        left.addView(chkBoxCard, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val btnRow = LinearLayout(context).apply { orientation = HORIZONTAL }
        btnRow.addView(
            DesktopUI.button(context, t("art_scan"), fgKey = "accent", heightDp = 34) {
                scanGames()
            },
            LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 4) }
        )
        btnDl = DesktopUI.button(context, t("art_dl"), fgKey = "success", heightDp = 34) {
            startDownload()
        }
        btnRow.addView(btnDl, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 4) })
        left.addView(btnRow, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 6)
        })

        prog = DesktopUI.CtkProgressBar(context, colorKey = "highlight", heightDp = 5)
        left.addView(prog, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 6)
        })

        logBox = DesktopUI.textbox(context, initialText = "", heightDp = 80, editable = false, bgKey = "bg_main")
        left.addView(logBox, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        cols.addView(left, LayoutParams(0, LayoutParams.MATCH_PARENT, 5f).apply { marginEnd = DesktopUI.dp(context, 5) })

        val right = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 14), DesktopUI.dp(context, 12), DesktopUI.dp(context, 14), DesktopUI.dp(context, 12))
        }
        val hdrR = LinearLayout(context).apply {
            orientation = HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        hdrR.addView(
            DesktopUI.label(context, t("art_preview_hdr"), sizeSp = 11.5f, colorKey = "highlight", typeface = DesktopUI.FONT_BOLD),
            LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f)
        )
        right.addView(hdrR, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 6)
        })

        cmbPrevId = DesktopUI.CtkOptionMenu(context, listOf("SLUS-20946"), heightDp = 30) {
            renderPreview()
        }
        right.addView(cmbPrevId, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val gridCol = LinearLayout(context).apply { orientation = VERTICAL }
        for (rIdx in 0..1) {
            val gRow = LinearLayout(context).apply { orientation = HORIZONTAL }
            for (cIdx in 0..2) {
                val slotCode = ArtScraperV2Worker.ART_SLOTS[rIdx * 3 + cIdx]
                val tile = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "chip").apply {
                    gravity = Gravity.CENTER_HORIZONTAL
                    setPadding(DesktopUI.dp(context, 4), DesktopUI.dp(context, 4), DesktopUI.dp(context, 4), DesktopUI.dp(context, 4))
                }
                tile.addView(DesktopUI.label(context, slotCode, sizeSp = 9.5f, colorKey = "accent", typeface = DesktopUI.FONT_MONO_BOLD))
                val holder = FrameLayout(context)
                previewTiles[slotCode] = holder
                tile.addView(holder, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
                gRow.addView(tile, LayoutParams(0, LayoutParams.MATCH_PARENT, 1f).apply {
                    marginStart = DesktopUI.dp(context, 3)
                    marginEnd = DesktopUI.dp(context, 3)
                })
            }
            gridCol.addView(gRow, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f).apply {
                topMargin = DesktopUI.dp(context, 3)
                bottomMargin = DesktopUI.dp(context, 3)
            })
        }
        right.addView(gridCol, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        cols.addView(right, LayoutParams(0, LayoutParams.MATCH_PARENT, 6f).apply { marginStart = DesktopUI.dp(context, 5) })
        addView(cols, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        renderPreview()
    }

    override fun refresh() {
        val usbMp = DriveManager.getPrimaryUsbMountpoint()
        if (!usbMp.isNullOrEmpty()) {
            entDrv.setText(usbMp)
            scanGames(playSnd = false)
        }
    }

    private fun appendLog(msg: String) {
        val cur = logBox.text.toString()
        logBox.setText(if (cur.isEmpty()) msg else "$cur\n$msg")
        logBox.setSelection(logBox.text.length)
    }

    private fun scanGames(playSnd: Boolean = true) {
        if (playSnd) SoundFx.playClick()
        val mp = entDrv.text.toString().trim()
        val ids = sortedSetOf<String>()
        if (mp.isNotEmpty() && File(mp).exists()) {
            ids.addAll(ArtScraperWorker.scanForIds(mp))
        }
        for (g in app.library.games) {
            if (g.id != "Unknown") ids.add(g.id)
        }
        detectedIds = ids.toList()
        appendLog("Detected ${detectedIds.size} game ID(s).")
        if (detectedIds.isNotEmpty()) {
            cmbPrevId.setValues(detectedIds, keepCurrentIfValid = false)
            if (playSnd) SoundFx.playSuccess()
            renderPreview()
        }
    }

    private fun renderPreview() {
        val root = entDrv.text.toString().trim()
        val gid = cmbPrevId.get().trim()
        val localMap = if (root.isNotEmpty() && gid.isNotEmpty()) {
            ArtScraperV2Worker.findLocalArts(root, gid)
        } else emptyMap()

        for ((slotCode, holder) in previewTiles) {
            holder.removeAllViews()
            val fp = localMap[slotCode]
            if (fp != null && File(fp).exists()) {
                try {
                    val bmp = BitmapFactory.decodeFile(fp)
                    if (bmp != null) {
                        val iv = ImageView(context).apply {
                            setImageBitmap(bmp)
                            scaleType = ImageView.ScaleType.FIT_CENTER
                        }
                        holder.addView(iv, FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
                        continue
                    }
                } catch (_: Exception) {
                }
            }
            holder.addView(
                DesktopUI.label(context, if (fp != null) "Saved" else t("art_no_img"), sizeSp = 9.5f, colorKey = "text_muted").apply {
                    gravity = Gravity.CENTER
                },
                FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT)
            )
        }
    }

    private fun startDownload() {
        SoundFx.playClick()
        val root = entDrv.text.toString().trim()
        if (root.isEmpty()) {
            SoundFx.playError()
            DesktopUI.msgBoxError(context, t("error"), t("batch_err_nodrive"))
            return
        }
        File(root).mkdirs()
        var ids = detectedIds
        if (ids.isEmpty()) {
            scanGames()
            ids = detectedIds
        }
        if (ids.isEmpty() && cmbPrevId.get().isNotBlank()) {
            ids = listOf(cmbPrevId.get().trim())
        }
        if (ids.isEmpty()) return

        val selectedSlots = slotChecks.filter { it.value.isChecked }.keys.toList()
        btnDl.isEnabled = false
        prog.set(0f)

        ArtScraperV2Worker.downloadFullKit(
            rootPath = root,
            gameIds = ids,
            selectedSlots = selectedSlots,
            overwrite = false,
            onProgress = { prog.set(it) },
            onLog = { appendLog(it) },
            onItemDone = { gid ->
                cmbPrevId.set(gid)
                renderPreview()
            },
            onDone = {
                btnDl.isEnabled = true
                renderPreview()
                SoundFx.playSuccess()
                DesktopUI.msgBoxInfo(context, t("success"), t("art_done"))
            },
            onError = { err ->
                btnDl.isEnabled = true
                SoundFx.playError()
                CrashReporter.handleOperationError(context, "Capas & Artes OPL", err)
            }
        )
    }
}

class MemoryCardPageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    private val tabNames = listOf(t("mc_mode_exp"), t("mc_mode_conv"))
    private val seg: DesktopUI.CtkSegmentedTabs
    private val body: FrameLayout
    private val frmExp: LinearLayout
    private val frmConv: LinearLayout

    private var currentCardPath = ""
    private var selectedSaveDir: String? = null
    private var loadedSaves = listOf<McSaveEntry>()

    private lateinit var lblCardMeta: TextView
    private lateinit var savesListCol: LinearLayout

    private lateinit var entMcSrc: EditText
    private lateinit var cmbConvMode: DesktopUI.CtkOptionMenu
    private lateinit var entMcDst: EditText
    private lateinit var progMc: DesktopUI.CtkProgressBar
    private lateinit var cmbNewType: DesktopUI.CtkOptionMenu
    private lateinit var cmbNewSz: DesktopUI.CtkOptionMenu

    init {
        orientation = VERTICAL
        addView(
            DesktopUI.pageHeader(context, t("tab_mc"), t("mc_sub")),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 10)
            }
        )

        seg = DesktopUI.CtkSegmentedTabs(context, tabNames) { switchMode(it) }
        addView(seg, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 10)
        })

        body = FrameLayout(context)
        addView(body, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))

        frmExp = LinearLayout(context).apply { orientation = VERTICAL }
        frmConv = LinearLayout(context).apply { orientation = HORIZONTAL }

        buildExplorer()
        buildConverter()
        switchMode(tabNames[0])
    }

    private fun buildExplorer() {
        val top = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card", orientation = HORIZONTAL).apply {
            gravity = Gravity.CENTER_VERTICAL
            setPadding(DesktopUI.dp(context, 12), DesktopUI.dp(context, 10), DesktopUI.dp(context, 12), DesktopUI.dp(context, 10))
        }
        top.addView(DesktopUI.button(context, t("mc_open_card"), fgKey = "accent", heightDp = 32) {
            openCardDialog(DriveManager.getPreferredSubfolder("VMC"))
        }, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply { marginEnd = DesktopUI.dp(context, 6) })

        top.addView(DesktopUI.button(context, t("mc_find_pcsx2"), fgKey = "chip_bg", heightDp = 32, hasBorder = true) {
            val vmcDir = File(DriveManager.getPreferredSubfolder("VMC"))
            val firstCard = vmcDir.listFiles()?.firstOrNull {
                it.isFile && (it.name.endsWith(".bin", true) || it.name.endsWith(".ps2", true) || it.name.endsWith(".vmc", true))
            }
            if (firstCard != null) {
                loadCardPath(firstCard.absolutePath)
            } else {
                openCardDialog(vmcDir.absolutePath)
            }
        })

        lblCardMeta = DesktopUI.label(context, "—", sizeSp = 10.5f, colorKey = "highlight", typeface = DesktopUI.FONT_MONO_BOLD, singleLine = true).apply {
            gravity = Gravity.END
        }
        top.addView(lblCardMeta, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 10) })
        frmExp.addView(top, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val listCard = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 6), DesktopUI.dp(context, 6), DesktopUI.dp(context, 6), DesktopUI.dp(context, 6))
        }
        val scroll = ScrollView(context)
        savesListCol = LinearLayout(context).apply { orientation = VERTICAL }
        scroll.addView(savesListCol)
        listCard.addView(scroll, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
        frmExp.addView(listCard, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val act = LinearLayout(context).apply { orientation = HORIZONTAL }
        act.addView(
            DesktopUI.button(context, t("mc_import_psu"), fgKey = "success", heightDp = 36) {
                importPsuSave()
            },
            LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 5) }
        )
        act.addView(
            DesktopUI.button(context, t("mc_export_psu"), fgKey = "accent", heightDp = 36) {
                exportPsuSave()
            },
            LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 5); marginEnd = DesktopUI.dp(context, 5) }
        )
        act.addView(
            DesktopUI.button(context, t("mc_del_save"), fgKey = "danger", heightDp = 36) {
                deleteSelectedSave()
            },
            LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 5) }
        )
        frmExp.addView(act, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        renderSavesList()
    }

    private fun buildConverter() {
        val cLeft = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 16), DesktopUI.dp(context, 14), DesktopUI.dp(context, 16), DesktopUI.dp(context, 14))
        }
        cLeft.addView(DesktopUI.label(context, t("mc_conv_hdr"), sizeSp = 11.5f, colorKey = "accent", typeface = DesktopUI.FONT_BOLD).apply {
            setPadding(0, 0, 0, DesktopUI.dp(context, 10))
        })

        cLeft.addView(DesktopUI.label(context, t("iso_file"), sizeSp = 10.5f, typeface = DesktopUI.FONT_BOLD))
        val r1 = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 10))
        }
        entMcSrc = DesktopUI.entry(context, heightDp = 31, bgKey = "bg_main")
        r1.addView(entMcSrc, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 6) })
        r1.addView(DesktopUI.button(context, t("btn_browse"), heightDp = 31, widthDp = 82) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("mc_open_card"), listOf("ps2", "bin", "vmc"), initialDir = DriveManager.getPreferredSubfolder("VMC")) { fp ->
                entMcSrc.setText(fp)
                val f = File(fp)
                val base = File(f.parentFile, f.nameWithoutExtension).absolutePath
                if (f.extension.equals("ps2", true)) {
                    cmbConvMode.set("OPL VMC (.bin Raw 512B)")
                    entMcDst.setText("${base}_OPL.bin")
                } else {
                    cmbConvMode.set("PCSX2 Card (.ps2 + ECC 528B)")
                    entMcDst.setText("${base}_PCSX2.ps2")
                }
            }
        })
        cLeft.addView(r1)

        cLeft.addView(DesktopUI.label(context, "Target Format:", sizeSp = 10.5f, typeface = DesktopUI.FONT_BOLD))
        cmbConvMode = DesktopUI.CtkOptionMenu(context, listOf("OPL VMC (.bin Raw 512B)", "PCSX2 Card (.ps2 + ECC 528B)"), heightDp = 31)
        cLeft.addView(cmbConvMode, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 4)
            bottomMargin = DesktopUI.dp(context, 10)
        })

        cLeft.addView(DesktopUI.label(context, t("iso_out"), sizeSp = 10.5f, typeface = DesktopUI.FONT_BOLD))
        val r2 = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 14))
        }
        entMcDst = DesktopUI.entry(context, heightDp = 31, bgKey = "bg_main")
        r2.addView(entMcDst, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 6) })
        r2.addView(DesktopUI.button(context, t("btn_browse"), heightDp = 31, widthDp = 82) {
            SoundFx.playClick()
            val wantEcc = ".ps2" in cmbConvMode.get()
            val ext = if (wantEcc) "ps2" else "bin"
            DesktopFileDialog.show(context, FileDialogMode.SAVE_FILE, t("iso_out"), listOf(ext), initialDir = DriveManager.getPreferredSubfolder("VMC"), defaultFileName = "Card_Converted.$ext") { fp ->
                entMcDst.setText(fp)
            }
        })
        cLeft.addView(r2)

        progMc = DesktopUI.CtkProgressBar(context, colorKey = "highlight", heightDp = 5)
        cLeft.addView(progMc, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 10)
        })

        cLeft.addView(DesktopUI.button(context, t("mc_conv_btn"), fgKey = "accent", heightDp = 38) {
            runConversion()
        })
        frmConv.addView(cLeft, LayoutParams(0, LayoutParams.MATCH_PARENT, 1f).apply { marginEnd = DesktopUI.dp(context, 5) })

        val cRight = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 16), DesktopUI.dp(context, 14), DesktopUI.dp(context, 16), DesktopUI.dp(context, 14))
        }
        cRight.addView(DesktopUI.label(context, t("mc_new_hdr"), sizeSp = 11.5f, colorKey = "highlight", typeface = DesktopUI.FONT_BOLD).apply {
            setPadding(0, 0, 0, DesktopUI.dp(context, 10))
        })
        cRight.addView(DesktopUI.label(context, "Card Architecture:", sizeSp = 10.5f, typeface = DesktopUI.FONT_BOLD))
        cmbNewType = DesktopUI.CtkOptionMenu(context, listOf("OPL VMC (.bin Raw)", "PCSX2 Card (.ps2 + ECC)"), heightDp = 31)
        cRight.addView(cmbNewType, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 4)
            bottomMargin = DesktopUI.dp(context, 12)
        })

        cRight.addView(DesktopUI.label(context, "${t("game_size")}:", sizeSp = 10.5f, typeface = DesktopUI.FONT_BOLD))
        cmbNewSz = DesktopUI.CtkOptionMenu(
            context,
            listOf("8 MB (Standard Sony PS2)", "16 MB (OPL Extended)", "32 MB (OPL Large)", "64 MB (OPL Max)"),
            heightDp = 31
        )
        cRight.addView(cmbNewSz, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 4)
            bottomMargin = DesktopUI.dp(context, 22)
        })

        cRight.addView(DesktopUI.button(context, t("mc_new_btn"), fgKey = "success", heightDp = 40) {
            createNewCard()
        })
        frmConv.addView(cRight, LayoutParams(0, LayoutParams.MATCH_PARENT, 1f).apply { marginStart = DesktopUI.dp(context, 5) })
    }

    private fun switchMode(valStr: String) {
        body.removeAllViews()
        if (valStr == tabNames[0]) {
            body.addView(frmExp, FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
        } else {
            body.addView(frmConv, FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
        }
    }

    private fun openCardDialog(initialDir: String? = null) {
        SoundFx.playClick()
        DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("mc_open_card"), listOf("ps2", "bin", "vmc"), initialDir = initialDir) { fp ->
            loadCardPath(fp)
        }
    }

    private fun loadCardPath(fp: String) {
        try {
            val info = MemoryCardManager.inspectCard(fp)
            currentCardPath = fp
            loadedSaves = info.saves
            selectedSaveDir = loadedSaves.firstOrNull()?.dirName
            lblCardMeta.text = "${File(fp).name} • ${info.formatLabel} • Free: ${info.freeStr} / ${info.totalStr}"
            SoundFx.playSuccess()
            renderSavesList()
        } catch (e: Exception) {
            SoundFx.playError()
            DesktopUI.msgBoxError(context, t("error"), e.message ?: "Error reading Memory Card")
        }
    }

    private fun renderSavesList() {
        savesListCol.removeAllViews()
        if (loadedSaves.isEmpty()) {
            savesListCol.addView(
                DesktopUI.label(context, t("mc_empty_card"), sizeSp = 11.5f, colorKey = "text_muted").apply {
                    gravity = Gravity.CENTER
                    setPadding(0, DesktopUI.dp(context, 38), 0, DesktopUI.dp(context, 38))
                }
            )
            return
        }
        for (sv in loadedSaves) {
            val isSel = (selectedSaveDir == sv.dirName)
            val row = DesktopUI.cardFrame(
                context,
                bgKey = if (isSel) "card_hover" else "bg_main",
                radiusType = "chip",
                borderKey = if (isSel) "accent" else "border",
                orientation = HORIZONTAL
            ).apply {
                gravity = Gravity.CENTER_VERTICAL
                minimumHeight = DesktopUI.dp(context, 46)
                setOnClickListener {
                    SoundFx.playClick()
                    selectedSaveDir = sv.dirName
                    renderSavesList()
                }
            }
            val bar = View(context).apply { setBackgroundColor(Cfg.getColorInt("accent")) }
            row.addView(bar, LayoutParams(DesktopUI.dp(context, 4), LayoutParams.MATCH_PARENT).apply {
                marginEnd = DesktopUI.dp(context, 10)
            })
            row.addView(DesktopUI.label(context, sv.title, sizeSp = 11.5f, typeface = DesktopUI.FONT_BOLD, singleLine = true).apply {
                setPadding(0, 0, DesktopUI.dp(context, 10), 0)
            })
            row.addView(
                DesktopUI.label(context, sv.dirName, sizeSp = 10f, colorKey = "highlight", typeface = DesktopUI.FONT_MONO_BOLD, singleLine = true),
                LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f)
            )
            row.addView(
                DesktopUI.label(context, "${sv.filesCount} files • ${sv.sizeStr} • ${sv.modified}", sizeSp = 9.5f, colorKey = "text_muted", typeface = DesktopUI.FONT_MONO).apply {
                    setPadding(DesktopUI.dp(context, 8), 0, DesktopUI.dp(context, 12), 0)
                }
            )
            savesListCol.addView(row, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 3)
            })
        }
    }

    private fun exportPsuSave() {
        SoundFx.playClick()
        val card = currentCardPath
        val dir = selectedSaveDir
        if (card.isEmpty() || dir.isNullOrEmpty()) return
        DesktopFileDialog.show(context, FileDialogMode.SAVE_FILE, t("mc_export_psu"), listOf("psu"), initialDir = DriveManager.getPreferredOplRoot(), defaultFileName = "$dir.psu") { out ->
            try {
                MemoryCardManager.exportPsu(card, dir, out)
                SoundFx.playSuccess()
                app.notifyToast("Exported ${File(out).name}", "success")
            } catch (e: Exception) {
                SoundFx.playError()
                DesktopUI.msgBoxError(context, t("error"), e.message ?: "Export error")
            }
        }
    }

    private fun importPsuSave() {
        SoundFx.playClick()
        if (currentCardPath.isEmpty()) {
            DesktopUI.msgBoxInfo(context, t("warning"), t("mc_open_card"))
            return
        }
        DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("mc_import_psu"), listOf("psu"), initialDir = DriveManager.getPreferredOplRoot()) { psu ->
            try {
                val sname = MemoryCardManager.importPsu(currentCardPath, psu)
                loadCardPath(currentCardPath)
                app.notifyToast("Imported $sname!", "success")
            } catch (e: Exception) {
                SoundFx.playError()
                DesktopUI.msgBoxError(context, t("error"), e.message ?: "Import error")
            }
        }
    }

    private fun deleteSelectedSave() {
        SoundFx.playClick()
        val card = currentCardPath
        val dir = selectedSaveDir
        if (card.isEmpty() || dir.isNullOrEmpty()) return
        DesktopUI.msgBoxConfirm(context, t("confirm"), "Delete save '$dir' from Memory Card?", onYes = {
            try {
                MemoryCardManager.deleteSave(card, dir)
                loadCardPath(card)
            } catch (e: Exception) {
                SoundFx.playError()
                DesktopUI.msgBoxError(context, t("error"), e.message ?: "Delete error")
            }
        })
    }

    private fun runConversion() {
        SoundFx.playClick()
        val src = entMcSrc.text.toString().trim()
        val dst = entMcDst.text.toString().trim()
        if (src.isEmpty() || dst.isEmpty() || !File(src).exists()) {
            SoundFx.playError()
            DesktopUI.msgBoxError(context, t("error"), t("iso_empty"))
            return
        }
        val wantEcc = ".ps2" in cmbConvMode.get()
        progMc.set(0f)
        MemoryCardManager.convertCard(
            srcPath = src,
            dstPath = dst,
            targetWithEcc = wantEcc,
            onProgress = { progMc.set(it) },
            onDone = { p ->
                SoundFx.playSuccess()
                DesktopUI.msgBoxInfo(context, t("success"), "${t("iso_succ")}\n$p")
            },
            onError = { err ->
                SoundFx.playError()
                CrashReporter.handleOperationError(context, "Conversor de Memory Card", err)
            }
        )
    }

    private fun createNewCard() {
        SoundFx.playClick()
        val withEcc = ".ps2" in cmbNewType.get()
        var szMb = cmbNewSz.get().substringBefore(" ").toIntOrNull() ?: 8
        if (withEcc && szMb != 8) szMb = 8
        val ext = if (withEcc) "ps2" else "bin"
        val defName = if (!withEcc) "OPL_VMC_${szMb}MB.$ext" else "Mcd001.$ext"
        DesktopFileDialog.show(context, FileDialogMode.SAVE_FILE, t("mc_new_btn"), listOf(ext), initialDir = DriveManager.getPreferredSubfolder("VMC"), defaultFileName = defName) { out ->
            try {
                MemoryCardManager.createBlankCard(out, sizeMb = szMb, withEcc = withEcc)
                SoundFx.playSuccess()
                seg.set(tabNames[0])
                switchMode(tabNames[0])
                loadCardPath(out)
                app.notifyToast("Created ${File(out).name}", "success")
            } catch (e: Exception) {
                SoundFx.playError()
                DesktopUI.msgBoxError(context, t("error"), e.message ?: "Error creating Memory Card")
            }
        }
    }

    override fun refresh() {
        if (currentCardPath.isEmpty() || !File(currentCardPath).exists()) {
            val usbMp = DriveManager.getPrimaryUsbMountpoint()
            if (!usbMp.isNullOrEmpty()) {
                val vmcDir = File(usbMp, "VMC")
                val card = vmcDir.listFiles()?.firstOrNull {
                    it.isFile && (it.name.endsWith(".bin", true) || it.name.endsWith(".ps2", true) || it.name.endsWith(".vmc", true))
                }
                if (card != null) {
                    try { loadCardPath(card.absolutePath) } catch (_: Exception) {}
                }
            }
        }
    }
}

class EmulatorTestPageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    private val cmbGame: DesktopUI.CtkOptionMenu

    init {
        orientation = VERTICAL
        addView(
            DesktopUI.pageHeader(context, t("tab_emu"), t("emu_info")),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 12)
            }
        )

        val card = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 20), DesktopUI.dp(context, 18), DesktopUI.dp(context, 20), DesktopUI.dp(context, 18))
        }
        card.addView(DesktopUI.label(context, t("emu_sel"), sizeSp = 11.5f, typeface = DesktopUI.FONT_BOLD).apply {
            setPadding(0, 0, 0, DesktopUI.dp(context, 6))
        })
        cmbGame = DesktopUI.CtkOptionMenu(context, listOf("No games in library"), heightDp = 34)
        card.addView(cmbGame, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 18)
        })

        val btnRow = LinearLayout(context).apply { orientation = HORIZONTAL }
        btnRow.addView(
            DesktopUI.button(context, t("emu_btn"), fgKey = "accent", heightDp = 40, fontSizeSp = 12f) {
                SoundFx.playClick()
                val g = app.library.games.firstOrNull { it.name == cmbGame.get() }
                if (g != null) {
                    app.launchEmulatorForIso(g.path)
                } else {
                    DesktopUI.msgBoxInfo(context, t("warning"), t("lib_empty"))
                }
            },
            LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 6) }
        )
        btnRow.addView(
            DesktopUI.button(context, t("emu_browse_iso"), fgKey = "chip_bg", heightDp = 40, fontSizeSp = 12f, hasBorder = true) {
                SoundFx.playClick()
                DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("emu_browse_iso"), listOf("iso", "zso", "bin")) { fp ->
                    app.launchEmulatorForIso(fp)
                }
            },
            LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 6) }
        )
        card.addView(btnRow)
        addView(card, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
    }

    override fun refresh() {
        val vals = app.library.games.map { it.name }.ifEmpty { listOf("No games in library") }
        cmbGame.setValues(vals)
    }
}

class ArchiveInstallPageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    private val entSrc: EditText
    private val cmbDst: DesktopUI.CtkOptionMenu
    private val entName: EditText
    private val chkSplit: CheckBox
    private val chkArt: CheckBox
    private val lblSpace: TextView
    private val lblStatus: TextView
    private val progBar: DesktopUI.CtkProgressBar
    private val btnStart: TextView
    private val btnCancel: TextView
    private var worker: ArchiveInstallWorker? = null
    private val drivesMap = linkedMapOf<String, String>()

    init {
        orientation = VERTICAL
        addView(
            DesktopUI.pageHeader(context, t("arch_title"), t("arch_sub")),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 10)
            }
        )

        val scroll = ScrollView(context).apply { isVerticalScrollBarEnabled = false }
        val card = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 16), DesktopUI.dp(context, 14), DesktopUI.dp(context, 16), DesktopUI.dp(context, 14))
        }

        card.addView(DesktopUI.label(context, t("arch_src_lbl"), sizeSp = 11f, typeface = DesktopUI.FONT_BOLD))
        val rSrc = LinearLayout(context).apply { orientation = HORIZONTAL }
        entSrc = DesktopUI.entry(context, placeholder = "Game.zip ...")
        rSrc.addView(entSrc, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 6) })
        rSrc.addView(DesktopUI.button(context, t("btn_browse"), fgKey = "chip_bg", widthDp = 92, heightDp = 34, hasBorder = true) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FILE, t("arch_src_lbl"), listOf("zip", "7z", "rar")) { fp ->
                entSrc.setText(fp)
                inspectSpace()
            }
        })
        card.addView(rSrc, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 4)
            bottomMargin = DesktopUI.dp(context, 10)
        })

        card.addView(DesktopUI.label(context, t("arch_dst_lbl"), sizeSp = 11f, typeface = DesktopUI.FONT_BOLD))
        val rDst = LinearLayout(context).apply { orientation = HORIZONTAL }
        cmbDst = DesktopUI.CtkOptionMenu(context, listOf(t("inst_err_nodrive")), heightDp = 34)
        rDst.addView(cmbDst, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 6) })
        rDst.addView(DesktopUI.button(context, t("btn_browse"), fgKey = "chip_bg", widthDp = 92, heightDp = 34, hasBorder = true) {
            SoundFx.playClick()
            DesktopFileDialog.show(context, FileDialogMode.OPEN_FOLDER, t("arch_dst_lbl")) { dir ->
                drivesMap[dir] = dir
                cmbDst.setValues(drivesMap.keys.toList())
                cmbDst.set(dir)
                inspectSpace()
            }
        })
        card.addView(rDst, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 4)
            bottomMargin = DesktopUI.dp(context, 10)
        })

        card.addView(DesktopUI.label(context, t("arch_name_lbl"), sizeSp = 10.5f, colorKey = "text_muted"))
        entName = DesktopUI.entry(context)
        card.addView(entName, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 4)
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val (splitRow, cbSplit) = DesktopUI.checkBoxRow(context, t("arch_auto_split"), true) { SoundFx.playClick() }
        val (artRow, cbArt) = DesktopUI.checkBoxRow(context, t("arch_auto_art"), true) { SoundFx.playClick() }
        chkSplit = cbSplit
        chkArt = cbArt
        card.addView(splitRow)
        card.addView(artRow)

        lblSpace = DesktopUI.label(context, "", sizeSp = 10f, colorKey = "highlight", typeface = DesktopUI.FONT_MONO)
        card.addView(lblSpace, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 8)
            bottomMargin = DesktopUI.dp(context, 6)
        })

        lblStatus = DesktopUI.label(context, t("arch_ready"), sizeSp = 10.5f, colorKey = "text_muted")
        card.addView(lblStatus, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 6)
        })

        progBar = DesktopUI.CtkProgressBar(context, colorKey = "accent", heightDp = 8)
        progBar.set(0f)
        card.addView(progBar, LayoutParams(LayoutParams.MATCH_PARENT, DesktopUI.dp(context, 8)).apply {
            bottomMargin = DesktopUI.dp(context, 12)
        })

        val actRow = LinearLayout(context).apply { orientation = HORIZONTAL }
        actRow.addView(DesktopUI.button(context, t("arch_btn_inspect"), fgKey = "chip_bg", widthDp = 128, heightDp = 38, hasBorder = true) {
            SoundFx.playClick()
            inspectSpace()
        }, LayoutParams(DesktopUI.dp(context, 128), LayoutParams.WRAP_CONTENT).apply { marginEnd = DesktopUI.dp(context, 6) })

        btnStart = DesktopUI.button(context, t("arch_btn_start"), fgKey = "accent", heightDp = 38, fontSizeSp = 11.5f) {
            startExtractAndInstall()
        }
        actRow.addView(btnStart, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 6) })

        btnCancel = DesktopUI.button(context, t("arch_btn_cancel"), fgKey = "bg_main", textColorHex = Cfg.getColorHex("danger"), widthDp = 90, heightDp = 38, hasBorder = true) {
            SoundFx.playCancel()
            worker?.cancel()
        }.apply { isEnabled = false }
        actRow.addView(btnCancel)
        card.addView(actRow)

        scroll.addView(card)
        addView(scroll, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        refresh()
    }

    private fun resolveDest(): String {
        val sel = cmbDst.get().trim()
        return drivesMap[sel] ?: if (File(sel).isDirectory) sel else ""
    }

    override fun refresh() {
        drivesMap.clear()
        val drives = DriveManager.getDrives()
        for (d in drives) {
            val lbl = "${d.mountpoint} [${d.fstype} - ${d.freeStr}]"
            drivesMap[lbl] = d.mountpoint
        }
        val vals = drivesMap.keys.toList().ifEmpty { listOf(t("inst_err_nodrive")) }
        cmbDst.setValues(vals)
    }

    private fun inspectSpace() {
        val src = entSrc.text.toString().trim()
        val dst = resolveDest()
        if (src.isBlank()) return
        Thread {
            try {
                val r = ArchiveInstallWorker.inspectArchive(context, src, dst)
                post {
                    lblSpace.text = "${t("arch_space_lbl")}: ${formatSize(r.predictedBytes)} | ${t("arch_temp_lbl")}: ${formatSize(r.tempFreeBytes)} | ${t("arch_dest_lbl")}: ${formatSize(r.destFreeBytes)}"
                    lblStatus.text = "Ready (${r.entriesCount} item(s), ${r.gamesFound} game(s))."
                }
            } catch (ex: Throwable) {
                post { lblStatus.text = ex.message ?: "Error inspecting archive." }
            }
        }.start()
    }

    private fun startExtractAndInstall() {
        SoundFx.playConfirm()
        val src = entSrc.text.toString().trim()
        val dst = resolveDest()
        if (src.isBlank() || dst.isBlank()) {
            SoundFx.playError()
            CrashReporter.handleOperationError(context, t("arch_title"), t("arch_ready"))
            return
        }
        btnStart.isEnabled = false
        btnCancel.isEnabled = true
        progBar.set(0f)
        app.beginTabTask("archive_install")

        val w = ArchiveInstallWorker(
            context = context,
            archivePath = src,
            destPath = dst,
            customName = entName.text.toString().trim(),
            autoSplitFat32 = chkSplit.isChecked,
            autoCover = chkArt.isChecked,
            onProgress = { progBar.set(it) },
            onStatus = { lblStatus.text = it },
            onSpace = { r ->
                val realStr = if (r.realBytes != null) " | Real: ${formatSize(r.realBytes)}" else ""
                lblSpace.text = "${t("arch_space_lbl")}: ${formatSize(r.predictedBytes)}$realStr | ${t("arch_temp_lbl")}: ${formatSize(r.tempFreeBytes)} | ${t("arch_dest_lbl")}: ${formatSize(r.destFreeBytes)}"
            },
            onDone = {
                app.endTabTask("archive_install")
                worker = null
                btnStart.isEnabled = true
                btnCancel.isEnabled = false
                progBar.set(1f)
                lblStatus.text = t("arch_done")
                SoundFx.playSuccess()
                app.notifyToast(t("arch_done"), "success")
                app.refreshAllPages()
            },
            onError = { ex ->
                app.endTabTask("archive_install")
                worker = null
                btnStart.isEnabled = true
                btnCancel.isEnabled = false
                lblStatus.text = ex.message ?: "Erro"
                SoundFx.playError()
                CrashReporter.handleOperationError(context, t("arch_title"), ex.message ?: "Erro", ex)
            }
        )
        worker = w
        w.start()
    }
}
