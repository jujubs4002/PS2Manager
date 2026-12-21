package com.ps2manager.app.ui

import android.app.Dialog
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.Window
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Switch
import android.widget.TextView
import com.ps2manager.app.MainActivity
import com.ps2manager.app.core.APP_VERSION
import com.ps2manager.app.core.Cfg
import com.ps2manager.app.core.DataManager
import com.ps2manager.app.core.RemoteControlManager
import com.ps2manager.app.core.SoundFx
import com.ps2manager.app.core.SysLogger
import com.ps2manager.app.core.TransferLockManager
import com.ps2manager.app.core.formatSize
import com.ps2manager.app.core.t
import com.ps2manager.app.workers.DriveManager
import java.io.File
import kotlin.math.roundToInt

object BetaOptionsDialog {
    fun show(context: Context, app: MainActivity) {
        val dlg = Dialog(context)
        dlg.requestWindowFeature(Window.FEATURE_NO_TITLE)

        val root = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 18), DesktopUI.dp(context, 16), DesktopUI.dp(context, 18), DesktopUI.dp(context, 16))
        }

        val hdr = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val hdrLeft = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
        hdrLeft.addView(DesktopUI.label(context, t("beta_title"), sizeSp = 15.5f, colorKey = "text_main", typeface = DesktopUI.FONT_BOLD))
        hdrLeft.addView(DesktopUI.label(context, t("beta_sub"), sizeSp = 10f, colorKey = "text_muted"))
        hdr.addView(hdrLeft, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        hdr.addView(DesktopUI.button(context, "✕", fgKey = "danger", heightDp = 28, widthDp = 34) {
            SoundFx.playClose()
            dlg.dismiss()
        })
        root.addView(hdr, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 10)
        })

        var vStudio = Cfg.isBetaStudioUi()
        var vCompact = Cfg.isBetaCompact()
        var vPatchPanel = Cfg.betaShowPatchPanel()

        lateinit var swStudio: Switch
        lateinit var swCompact: Switch
        lateinit var swPatch: Switch

        fun addBetaCard(title: String, desc: String, initial: Boolean, onChanged: (Boolean) -> Unit): Switch {
            val box = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "chip").apply {
                setPadding(DesktopUI.dp(context, 12), DesktopUI.dp(context, 8), DesktopUI.dp(context, 12), DesktopUI.dp(context, 8))
            }
            val (r, sw) = DesktopUI.switchRow(context, title, initial, textColorKey = "text_main", isBold = true) { checked ->
                SoundFx.playClick()
                onChanged(checked)
            }
            box.addView(r)
            box.addView(DesktopUI.label(context, desc, sizeSp = 9.5f, colorKey = "text_muted").apply {
                setPadding(DesktopUI.dp(context, 4), DesktopUI.dp(context, 2), DesktopUI.dp(context, 4), 0)
            })
            root.addView(box, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 7)
            })
            return sw
        }

        swStudio = addBetaCard(t("beta_studio_t"), t("beta_studio_d"), vStudio) { vStudio = it }
        swCompact = addBetaCard(t("beta_compact_t"), t("beta_compact_d"), vCompact) { vCompact = it }
        swPatch = addBetaCard(t("beta_patch_panel_t"), t("beta_patch_panel_d"), vPatchPanel) { vPatchPanel = it }

        val btnRow = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
        btnRow.addView(
            DesktopUI.button(context, t("beta_reset_btn"), fgKey = "chip_bg", textColorHex = Cfg.getColorHex("text_main"), heightDp = 36, fontSizeSp = 10.5f, hasBorder = true) {
                SoundFx.playClick()
                vStudio = false
                vCompact = false
                vPatchPanel = true
                swStudio.isChecked = false
                swCompact.isChecked = false
                swPatch.isChecked = true
            },
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 6) }
        )
        btnRow.addView(
            DesktopUI.button(context, t("beta_apply_btn"), fgKey = "accent", heightDp = 36, fontSizeSp = 11f) {
                SoundFx.playConfirm()
                Cfg.data["beta_studio_ui"] = vStudio
                Cfg.data["beta_compact_density"] = vCompact
                Cfg.data["beta_show_patch_panel"] = vPatchPanel
                Cfg.save()
                dlg.dismiss()
                app.rebuildFullUi()
            },
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 6) }
        )
        root.addView(btnRow, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 6)
        })

        val w = (context.resources.displayMetrics.widthPixels * 0.78f).roundToInt().coerceAtMost(DesktopUI.dp(context, 560))
        val scroll = ScrollView(context).apply { addView(root) }
        dlg.setContentView(scroll, ViewGroup.LayoutParams(w, ViewGroup.LayoutParams.WRAP_CONTENT))
        dlg.window?.setLayout(w, ViewGroup.LayoutParams.WRAP_CONTENT)
        dlg.window?.setBackgroundDrawableResource(android.R.color.transparent)
        dlg.show()
    }
}

object DebugConsoleDialog {
    fun show(context: Context, app: MainActivity) {
        val mainHandler = Handler(Looper.getMainLooper())
        val dlg = Dialog(context)
        dlg.requestWindowFeature(Window.FEATURE_NO_TITLE)

        val root = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 16), DesktopUI.dp(context, 14), DesktopUI.dp(context, 16), DesktopUI.dp(context, 14))
        }

        val hdr = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        hdr.addView(
            DesktopUI.label(context, t("debug_title"), sizeSp = 15f, colorKey = "warning", typeface = DesktopUI.FONT_BOLD),
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        )
        hdr.addView(DesktopUI.button(context, "✕", fgKey = "danger", heightDp = 28, widthDp = 34) {
            SoundFx.playClose()
            dlg.dismiss()
        })
        root.addView(hdr, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val tabs = listOf(t("dbg_tab_user"), t("dbg_tab_sys"), t("dbg_tab_patch"), t("dbg_tab_logs"))
        val bodyHost = FrameLayout(context)
        val lblFeedback = DesktopUI.label(context, "", sizeSp = 9.5f, colorKey = "success", typeface = DesktopUI.FONT_MONO)

        fun setStatus(msg: String, err: Boolean = false) {
            lblFeedback.text = msg
            lblFeedback.setTextColor(Cfg.getColorInt(if (err) "danger" else "success"))
        }

        fun buildUserdataTab(): View {
            val col = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
            fun addAction(label: String, fgKey: String, border: Boolean = false, onClick: () -> Unit) {
                col.addView(
                    DesktopUI.button(
                        context,
                        text = label,
                        fgKey = fgKey,
                        textColorHex = if (fgKey == "chip_bg") Cfg.getColorHex("text_main") else "#FFFFFF",
                        heightDp = 34,
                        fontSizeSp = 10.5f,
                        hasBorder = border,
                        onClick = onClick
                    ),
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        bottomMargin = DesktopUI.dp(context, 6)
                    }
                )
            }

            addAction(t("dbg_reset_setup"), "accent") {
                SoundFx.playClick()
                Cfg.data["setup_done"] = false
                Cfg.save()
                dlg.dismiss()
                app.reopenSetupWizard()
            }
            addAction(t("dbg_clear_lib"), "chip_bg", border = true) {
                SoundFx.playClick()
                DataManager.library.clear()
                DataManager.save()
                app.refreshAllPages()
                setStatus("Game library cleared (${DataManager.library.size} items).")
            }
            addAction(t("dbg_clear_cache"), "chip_bg", border = true) {
                SoundFx.playClick()
                TransferLockManager.clearLock()
                try {
                    File(DataManager.appDataDir, "patches").deleteRecursively()
                    context.cacheDir.listFiles()?.forEach { it.deleteRecursively() }
                } catch (_: Exception) {}
                setStatus("Transfer lock & temporary caches cleared.")
            }
            addAction(t("dbg_clear_lp"), "chip_bg", border = true) {
                SoundFx.playClick()
                try {
                    File(DataManager.appDataDir, "live_patch").deleteRecursively()
                    DataManager.loadMobileHotfix()
                    setStatus("live_patch folder cleared.")
                } catch (ex: Exception) {
                    setStatus("Error: ${ex.message}", err = true)
                }
            }
            addAction(t("dbg_del_data"), "danger") {
                DesktopUI.msgBoxConfirm(context, t("confirm"), "${t("dbg_del_data")}?", onYes = {
                    try {
                        File(DataManager.appDataDir, "data.json").delete()
                        DataManager.library.clear()
                        Cfg.data["setup_done"] = false
                        Cfg.data["language"] = "EN"
                        Cfg.data["christmas_mode"] = true
                        Cfg.data["beta_studio_ui"] = false
                        Cfg.save()
                        dlg.dismiss()
                        app.reopenSetupWizard()
                    } catch (ex: Exception) {
                        setStatus("Error: ${ex.message}", err = true)
                    }
                })
            }
            addAction(t("dbg_wipe_all"), "danger") {
                DesktopUI.msgBoxConfirm(context, t("confirm"), "${t("dbg_wipe_all")}?", onYes = {
                    try {
                        TransferLockManager.clearLock()
                        DataManager.appDataDir.listFiles()?.forEach { it.deleteRecursively() }
                        DataManager.appDataDir.mkdirs()
                        DataManager.library.clear()
                        Cfg.data["setup_done"] = false
                        Cfg.data["language"] = "EN"
                        Cfg.data["christmas_mode"] = true
                        Cfg.data["beta_studio_ui"] = false
                        Cfg.save()
                        dlg.dismiss()
                        app.reopenSetupWizard()
                    } catch (ex: Exception) {
                        setStatus("Error: ${ex.message}", err = true)
                    }
                })
            }
            return col
        }

        fun buildSystemTab(): View {
            val col = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
            val rt = Runtime.getRuntime()
            val usedMb = (rt.totalMemory() - rt.freeMemory()) / (1024 * 1024)
            val maxMb = rt.maxMemory() / (1024 * 1024)
            val drives = DriveManager.getDrives()
            val info = buildString {
                appendLine("App Version : PS2Manager Mobile $APP_VERSION")
                appendLine("Android OS  : Android ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})")
                appendLine("Device      : ${Build.MANUFACTURER} ${Build.MODEL}")
                appendLine("ABIs        : ${Build.SUPPORTED_ABIS?.joinToString(", ") ?: "-"}")
                appendLine("Display DPI : ${DesktopUI.deviceProfileLabel} (scale=${"%.2f".format(DesktopUI.uiScale)})")
                appendLine("JVM Heap    : ${usedMb} MB / ${maxMb} MB")
                appendLine("AppData Dir : ${DataManager.appDataDir.absolutePath}")
                appendLine("Language    : ${Cfg.getString("language", "EN")}")
                appendLine("Theme/Xmas  : ${Cfg.getString("theme", "Midnight Neon")} | Christmas=${Cfg.isChristmasMode()} | StudioBeta=${Cfg.isBetaStudioUi()}")
                appendLine("Library     : ${DataManager.library.size} games")
                appendLine("USB Drives  : ${drives.size} detected")
                for (d in drives) {
                    appendLine("  • ${d.mountpoint} [${d.fstype}] free=${d.freeStr}")
                }
            }
            val tb = DesktopUI.textbox(context, initialText = info, heightDp = 170, editable = false, bgKey = "card_base")
            col.addView(tb, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, DesktopUI.dp(context, 170)).apply {
                bottomMargin = DesktopUI.dp(context, 8)
            })
            val r = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
            r.addView(DesktopUI.button(context, t("dbg_rescan_usb"), fgKey = "accent", heightDp = 34) {
                SoundFx.playClick()
                val c = DriveManager.getRemovableCount(force = true)
                app.updateSidebarStatus(c)
                app.library.syncDrives(force = true)
                app.refreshAllPages()
                setStatus("USB rescan finished: $c removable drive(s).")
            }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 5) })
            r.addView(DesktopUI.button(context, t("dbg_test_snd"), fgKey = "chip_bg", textColorHex = Cfg.getColorHex("text_main"), heightDp = 34, hasBorder = true) {
                SoundFx.playSuccess()
                setStatus("Played PS2 system test sound.")
            }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 5) })
            col.addView(r)
            return col
        }

        fun buildPatchTab(): View {
            val col = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
            val st = RemoteControlManager.getPatchStatusSummary()
            val lpDir = File(DataManager.appDataDir, "live_patch")
            val files = DataManager.appDataDir.listFiles()?.sortedBy { it.name } ?: emptyList()
            val summary = buildString {
                appendLine("Current Patch   : ${if (st.current > 0) "Patch ${st.current}" else "Base"}")
                appendLine("Downloaded      : ${if (st.downloaded.isNotEmpty()) st.downloaded.joinToString(", ") { "P$it" } else "None"}")
                appendLine("Pending Patch   : ${if (st.pending > 0) "Patch ${st.pending} (id=${st.pendingId})" else "None"}")
                appendLine("Pending APK     : ${st.pendingApkFile?.absolutePath ?: "None"}")
                appendLine("Hotfix Strings  : ${DataManager.hotfixStrings.size} | Flags: ${DataManager.hotfixFlags.size}")
                appendLine("AppData Entries : ${files.size}")
                for (f in files.take(16)) {
                    val sz = if (f.isFile) formatSize(f.length()) else "<DIR>"
                    appendLine("  • ${f.name} ($sz)")
                }
                if (lpDir.isDirectory) {
                    val lpFiles = lpDir.listFiles()?.sortedBy { it.name } ?: emptyList()
                    appendLine("live_patch/ (${lpFiles.size}):")
                    for (lf in lpFiles.take(12)) {
                        appendLine("  - ${lf.name}")
                    }
                }
            }
            val tb = DesktopUI.textbox(context, initialText = summary, heightDp = 170, editable = false, bgKey = "card_base")
            col.addView(tb, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, DesktopUI.dp(context, 170)).apply {
                bottomMargin = DesktopUI.dp(context, 8)
            })
            col.addView(DesktopUI.button(context, t("fb_refresh"), fgKey = "accent", heightDp = 34) {
                SoundFx.playClick()
                setStatus("Checking patch server...")
                Thread {
                    val (ok, pm) = RemoteControlManager.fetchLatestPatchForVersionSync(timeoutMs = 6000)
                    mainHandler.post {
                        setStatus(
                            if (!ok) "Patch server unreachable."
                            else if (pm != null) "Pending Patch ${pm.patchVersion} (id=${pm.id}) found!"
                            else "Up to date (no pending patch for $APP_VERSION).",
                            err = !ok
                        )
                    }
                }.start()
            })
            return col
        }

        fun buildLogsTab(): View {
            val col = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
            var showingJson = false
            val tb = DesktopUI.textbox(context, initialText = SysLogger.getFullLogText().takeLast(14000), heightDp = 175, editable = false, bgKey = "card_base")
            col.addView(tb, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, DesktopUI.dp(context, 175)).apply {
                bottomMargin = DesktopUI.dp(context, 8)
            })
            val r = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
            r.addView(DesktopUI.button(context, "data.json / Log", fgKey = "chip_bg", textColorHex = Cfg.getColorHex("text_main"), heightDp = 34, fontSizeSp = 10f, hasBorder = true) {
                SoundFx.playClick()
                showingJson = !showingJson
                if (showingJson) {
                    val df = File(DataManager.appDataDir, "data.json")
                    tb.setText(if (df.exists()) df.readText(Charsets.UTF_8).take(14000) else "{}")
                } else {
                    tb.setText(SysLogger.getFullLogText().takeLast(14000))
                }
            }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 4) })

            r.addView(DesktopUI.button(context, t("dbg_copy_log"), fgKey = "accent", heightDp = 34, fontSizeSp = 10f) {
                val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
                cm?.setPrimaryClip(ClipData.newPlainText("PS2Manager Debug", tb.text.toString()))
                SoundFx.playSuccess()
                setStatus("Copied to clipboard.")
            }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 4); marginEnd = DesktopUI.dp(context, 4) })

            r.addView(DesktopUI.button(context, t("dbg_export_log"), fgKey = "success", heightDp = 34, fontSizeSp = 10f) {
                val p = SysLogger.export(context)
                if (p != null) {
                    SoundFx.playSuccess()
                    setStatus("Exported: $p")
                } else {
                    SoundFx.playError()
                    setStatus("Failed to export log.", err = true)
                }
            }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 4) })
            col.addView(r)
            return col
        }

        fun switchTab(tabLabel: String) {
            bodyHost.removeAllViews()
            val idx = tabs.indexOf(tabLabel).coerceAtLeast(0)
            val content = when (idx) {
                0 -> buildUserdataTab()
                1 -> buildSystemTab()
                2 -> buildPatchTab()
                else -> buildLogsTab()
            }
            bodyHost.addView(content, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        }

        val seg = DesktopUI.CtkSegmentedTabs(context, tabs) { switchTab(it) }
        root.addView(seg, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 10)
        })
        root.addView(bodyHost, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })
        root.addView(lblFeedback)
        switchTab(tabs[0])

        val w = (context.resources.displayMetrics.widthPixels * 0.84f).roundToInt().coerceAtMost(DesktopUI.dp(context, 620))
        val scroll = ScrollView(context).apply { addView(root) }
        dlg.setContentView(scroll, ViewGroup.LayoutParams(w, ViewGroup.LayoutParams.WRAP_CONTENT))
        dlg.window?.setLayout(w, ViewGroup.LayoutParams.WRAP_CONTENT)
        dlg.window?.setBackgroundDrawableResource(android.R.color.transparent)
        dlg.show()
    }
}
