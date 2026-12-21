package com.ps2manager.app.ui

import android.app.Dialog
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.view.Gravity
import android.view.ViewGroup
import android.view.Window
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.core.content.FileProvider
import com.ps2manager.app.MainActivity
import com.ps2manager.app.core.APP_VERSION
import com.ps2manager.app.core.Cfg
import com.ps2manager.app.core.CrashReporter
import com.ps2manager.app.core.DataManager
import com.ps2manager.app.core.MyFeedbackItem
import com.ps2manager.app.core.RemoteControlManager
import com.ps2manager.app.core.RemotePatchMeta
import com.ps2manager.app.core.SoundFx
import com.ps2manager.app.core.t
import java.io.File
import kotlin.math.roundToInt

/**
 * Full-screen non-dismissible remote block screen.
 * Contains ONLY ONE button: "Fechar App".
 */
class AppBlockedOverlayView(
    context: Context,
    private val app: MainActivity,
    initialMessage: String
) : FrameLayout(context) {
    private val lblMsg: TextView

    init {
        setBackgroundColor(Color.parseColor("#E607090F"))
        isClickable = true
        isFocusable = true

        val card = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            background = DesktopUI.roundedBg(
                context,
                fillColor = Cfg.getColorInt("card_base"),
                radiusDp = 14f,
                strokeWidthDp = 2,
                strokeColor = Cfg.getColorInt("danger")
            )
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(DesktopUI.dp(context, 24), DesktopUI.dp(context, 20), DesktopUI.dp(context, 24), DesktopUI.dp(context, 20))
        }

        card.addView(DesktopUI.label(context, "BLOCKED", sizeSp = 10f, colorKey = "danger", typeface = DesktopUI.FONT_MONO_BOLD).apply { gravity = Gravity.CENTER })
        card.addView(DesktopUI.label(context, t("blk_title"), sizeSp = 18f, colorKey = "text_main", typeface = DesktopUI.FONT_BOLD).apply {
            gravity = Gravity.CENTER
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 10))
        })

        val msgBox = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "chip").apply {
            setPadding(DesktopUI.dp(context, 14), DesktopUI.dp(context, 12), DesktopUI.dp(context, 14), DesktopUI.dp(context, 12))
        }
        lblMsg = DesktopUI.label(context, initialMessage, sizeSp = 12f, colorKey = "text_main").apply {
            gravity = Gravity.CENTER
        }
        msgBox.addView(lblMsg)
        card.addView(msgBox, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 16)
        })

        card.addView(
            DesktopUI.button(context, t("blk_btn_close"), fgKey = "danger", heightDp = 40, widthDp = 220, fontSizeSp = 12.5f) {
                SoundFx.playClose()
                app.forceCloseApp()
            }
        )

        val w = (context.resources.displayMetrics.widthPixels * 0.68f).roundToInt().coerceAtMost(DesktopUI.dp(context, 480))
        addView(card, LayoutParams(w, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER))
    }

    fun updateMessage(message: String) {
        lblMsg.text = message
    }
}

/**
 * Reliable Android relaunch / APK install helper after applying a patch.
 * Fixes FileUriExposedException on Android 7+ (uses FileProvider) and avoids calling
 * exitProcess(0) synchronously before ActivityManager finishes launching the new activity.
 */
object MobilePatchRelauncher {
    /**
     * Launches Android PackageInstaller (with Android 8+ unknown-sources permission check!)
     * when the patch contains an APK, or performs a clean relaunch for JSON hotfixes.
     * Returns true if install/relaunch intent started cleanly; false if user must grant permission first.
     */
    fun relaunchOrInstallApk(app: MainActivity, apkFile: File?): Boolean {
        if (apkFile != null && apkFile.exists()) {
            try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !app.packageManager.canRequestPackageInstalls()) {
                    Toast.makeText(
                        app,
                        "Permita 'Instalar apps desconhecidos' para o PS2Manager e volte para concluir o patch.",
                        Toast.LENGTH_LONG
                    ).show()
                    val permIntent = Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES).apply {
                        data = Uri.parse("package:${app.packageName}")
                        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    }
                    app.startActivity(permIntent)
                    return false
                }
                val uri: Uri = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
                    FileProvider.getUriForFile(app, "${app.packageName}.fileprovider", apkFile)
                } else {
                    Uri.fromFile(apkFile)
                }
                val i = Intent(Intent.ACTION_VIEW).apply {
                    setDataAndType(uri, "application/vnd.android.package-archive")
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_GRANT_READ_URI_PERMISSION)
                }
                app.startActivity(i)
                return true
            } catch (ex: Exception) {
                Toast.makeText(app, "Erro ao abrir instalador do patch: ${ex.message}", Toast.LENGTH_LONG).show()
                return false
            }
        }
        try {
            RemoteControlManager.stop()
            DataManager.loadMobileHotfix()
            val launch = app.packageManager.getLaunchIntentForPackage(app.packageName)
            val cn = launch?.component
            if (cn != null) {
                val restart = Intent.makeRestartActivityTask(cn)
                app.startActivity(restart)
                app.finish()
            } else {
                app.recreate()
            }
            return true
        } catch (_: Exception) {
            try { app.recreate() } catch (_: Exception) {}
            return true
        }
    }
}

/**
 * First-run & version-upgrade mini window ("Atualizando...") shown BEFORE SetupView / MainUI.
 */
class BootstrapPatchMiniOverlay(
    context: Context,
    private val app: MainActivity,
    private val onContinueNoPatch: () -> Unit
) : FrameLayout(context) {
    private val mainHandler = Handler(Looper.getMainLooper())
    private val lblStatus: TextView
    private val progBar: DesktopUI.CtkProgressBar
    private val btnRetryInstall: TextView
    private val btnContinueBoot: TextView
    private var readyApkFile: File? = null

    init {
        // Solid opaque backdrop so ONLY this 1 clean standalone update window is visible (NO Setup / Main UI behind!)
        setBackgroundColor(Cfg.getColorInt("bg_main"))
        isClickable = true
        isFocusable = true

        val card = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            background = DesktopUI.roundedBg(
                context,
                fillColor = Cfg.getColorInt("card_base"),
                radiusDp = 14f,
                strokeWidthDp = 2,
                strokeColor = Cfg.getColorInt("accent")
            )
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(DesktopUI.dp(context, 24), DesktopUI.dp(context, 20), DesktopUI.dp(context, 24), DesktopUI.dp(context, 20))
        }

        card.addView(DesktopUI.label(context, t("patch_boot_updating"), sizeSp = 17f, colorKey = "text_main", typeface = DesktopUI.FONT_BOLD).apply {
            gravity = Gravity.CENTER
            setPadding(0, 0, 0, DesktopUI.dp(context, 4))
        })

        lblStatus = DesktopUI.label(context, t("patch_boot_checking"), sizeSp = 11f, colorKey = "text_muted").apply {
            gravity = Gravity.CENTER
        }
        card.addView(lblStatus, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 12)
        })

        progBar = DesktopUI.CtkProgressBar(context, colorKey = "accent", heightDp = 8)
        progBar.set(0.15f)
        card.addView(progBar, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, DesktopUI.dp(context, 8)).apply {
            bottomMargin = DesktopUI.dp(context, 10)
        })

        btnRetryInstall = DesktopUI.button(context, t("patch_st_install_now"), fgKey = "accent", heightDp = 36, fontSizeSp = 11f) {
            readyApkFile?.let { MobilePatchRelauncher.relaunchOrInstallApk(app, it) }
        }.apply { visibility = GONE }
        card.addView(btnRetryInstall, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 6)
        })

        btnContinueBoot = DesktopUI.button(
            context,
            text = t("patch_btn_later"),
            fgKey = "bg_main",
            textColorHex = Cfg.getColorHex("text_muted"),
            heightDp = 34,
            fontSizeSp = 10.5f,
            hasBorder = true
        ) {
            if (!app.isFinishing && !app.isDestroyed) onContinueNoPatch()
        }.apply { visibility = GONE }
        card.addView(btnContinueBoot, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))

        val w = (context.resources.displayMetrics.widthPixels * 0.52f).roundToInt().coerceAtMost(DesktopUI.dp(context, 380))
        addView(card, LayoutParams(w, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER))

        startCheck()
    }

    private fun startCheck() {
        Thread({
            val (onlineOk, patchMeta) = RemoteControlManager.fetchLatestPatchForVersionSync(timeoutMs = 6000)
            if (patchMeta == null) {
                if (onlineOk) {
                    Cfg.data["boot_patch_checked_version"] = APP_VERSION
                    Cfg.data["boot_patch_verified_clean"] = true
                    Cfg.save()
                }
                mainHandler.post {
                    if (!app.isFinishing && !app.isDestroyed) onContinueNoPatch()
                }
                return@Thread
            }
            if (patchMeta.patchVersion > 0) {
                mainHandler.post { lblStatus.text = "${t("patch_boot_installing")} (Patch ${patchMeta.patchVersion})" }
            } else {
                mainHandler.post { lblStatus.text = t("patch_boot_installing") }
            }
            RemoteControlManager.downloadAndApplyPatch(
                meta = patchMeta,
                onProg = { p -> mainHandler.post { progBar.set(p.coerceIn(0.05f, 1f)) } },
                onStatus = { s -> mainHandler.post { lblStatus.text = s } },
                onDone = { apkFile ->
                    mainHandler.post {
                        SoundFx.playSuccess()
                        readyApkFile = apkFile
                        lblStatus.text = if (apkFile != null) "Patch ready! Confirm update in Android installer." else t("patch_restarting")
                        mainHandler.postDelayed({
                            val ok = MobilePatchRelauncher.relaunchOrInstallApk(app, apkFile)
                            if (apkFile != null && !app.isFinishing && !app.isDestroyed) {
                                // Show retry & continue buttons so if user cancels PackageInstaller, they are NEVER stuck!
                                btnRetryInstall.visibility = VISIBLE
                                btnContinueBoot.visibility = VISIBLE
                                if (!ok) {
                                    lblStatus.text = "Grant 'Install unknown apps' permission, then tap Install or Close."
                                }
                            }
                        }, 350L)
                    }
                },
                onErr = { _ ->
                    mainHandler.post {
                        if (!app.isFinishing && !app.isDestroyed) onContinueNoPatch()
                    }
                }
            )
        }, "PS2Manager-BootAutoPatch").start()
    }
}

/**
 * Transparent-backdrop floating Patch overlay:
 * - Translucent backdrop (#66000000) so the UI behind stays visible instead of solid black.
 * - Never displays filename or file size.
 * - Shows "Patch disponível!" + "Você quer atualizar?" with "Sim, eu quero atualizar" and
 *   "Não, mesmo tendo erros críticos eu não quero atualizar".
 * - Declining opens confirmation popup ("Você tem certeza?...") with "Sim, eu quero atualizar"
 *   and "Do mesmo jeito, eu não quero" (dismisses for this session ONLY; reappears next launch!).
 */
class MandatoryPatchOverlayView(
    context: Context,
    private val app: MainActivity,
    val patchMeta: RemotePatchMeta,
    private val onDeclinedForSession: () -> Unit = {}
) : FrameLayout(context) {
    private val mainHandler = Handler(Looper.getMainLooper())
    private val card: LinearLayout
    private var lblStatus: TextView? = null
    private var progBar: DesktopUI.CtkProgressBar? = null
    private var btnRetry: TextView? = null
    private var btnLater: TextView? = null
    private var downloadedApkReady: File? = null
    @Volatile
    var isDownloading: Boolean = false
        private set

    init {
        // Transparent dimmed veil so PS2Manager remains visible around the centered card
        setBackgroundColor(Color.parseColor("#66000000"))
        isClickable = true
        isFocusable = true

        card = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(DesktopUI.dp(context, 22), DesktopUI.dp(context, 18), DesktopUI.dp(context, 22), DesktopUI.dp(context, 18))
        }

        val w = (context.resources.displayMetrics.widthPixels * 0.68f).roundToInt().coerceAtMost(DesktopUI.dp(context, 480))
        val scroll = ScrollView(context).apply {
            isFillViewport = false
            addView(card, LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        }
        addView(scroll, LayoutParams(w, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER))

        renderPromptStep()
    }

    private fun applyCardBorder(colorKey: String) {
        card.background = DesktopUI.roundedBg(
            context,
            fillColor = Cfg.getColorInt("card_base"),
            radiusDp = 14f,
            strokeWidthDp = 2,
            strokeColor = Cfg.getColorInt(colorKey)
        )
    }

    private fun renderPromptStep() {
        card.removeAllViews()
        applyCardBorder("accent")

        card.addView(DesktopUI.label(context, "UPDATE", sizeSp = 10f, colorKey = "highlight", typeface = DesktopUI.FONT_MONO_BOLD).apply { gravity = Gravity.CENTER })
        card.addView(DesktopUI.label(context, t("patch_avail_title"), sizeSp = 18.5f, colorKey = "text_main", typeface = DesktopUI.FONT_BOLD).apply {
            gravity = Gravity.CENTER
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 2))
        })
        card.addView(DesktopUI.label(context, t("patch_ask_sub"), sizeSp = 12.5f, colorKey = "text_muted").apply {
            gravity = Gravity.CENTER
            setPadding(0, 0, 0, DesktopUI.dp(context, 12))
        })

        if (patchMeta.notes.isNotBlank()) {
            val nBox = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "chip").apply {
                setPadding(DesktopUI.dp(context, 12), DesktopUI.dp(context, 8), DesktopUI.dp(context, 12), DesktopUI.dp(context, 8))
            }
            nBox.addView(DesktopUI.label(context, patchMeta.notes, sizeSp = 11f, colorKey = "text_main").apply { gravity = Gravity.CENTER })
            card.addView(nBox, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 12)
            })
        }

        val btnYes = DesktopUI.button(context, t("patch_btn_yes"), fgKey = "accent", heightDp = 40, fontSizeSp = 12.5f) {
            startDownload()
        }
        card.addView(btnYes, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val btnNo = DesktopUI.button(
            context,
            text = t("patch_btn_no_crit"),
            fgKey = "bg_main",
            textColorHex = Cfg.getColorHex("text_muted"),
            heightDp = 38,
            fontSizeSp = 10.5f,
            hasBorder = true
        ) {
            showConfirmDeclineStep()
        }
        card.addView(btnNo, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
    }

    private fun showConfirmDeclineStep() {
        if (isDownloading) return
        SoundFx.playWarning()
        card.removeAllViews()
        applyCardBorder("warning")

        card.addView(DesktopUI.label(context, "WARNING", sizeSp = 10f, colorKey = "warning", typeface = DesktopUI.FONT_MONO_BOLD).apply { gravity = Gravity.CENTER })
        card.addView(DesktopUI.label(context, t("patch_confirm_body"), sizeSp = 12f, colorKey = "text_main", typeface = DesktopUI.FONT_BOLD).apply {
            gravity = Gravity.CENTER
            setPadding(0, DesktopUI.dp(context, 6), 0, DesktopUI.dp(context, 14))
        })

        val btnYes = DesktopUI.button(context, t("patch_btn_yes"), fgKey = "success", heightDp = 40, fontSizeSp = 12.5f) {
            startDownload()
        }
        card.addView(btnYes, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val btnStillNo = DesktopUI.button(
            context,
            text = t("patch_btn_still_no"),
            fgKey = "bg_main",
            textColorHex = Cfg.getColorHex("danger"),
            heightDp = 36,
            fontSizeSp = 11.5f,
            hasBorder = true
        ) {
            if (!isDownloading) {
                SoundFx.playClick()
                RemoteControlManager.markPatchDeclinedForSession(patchMeta.id)
                onDeclinedForSession()
            }
        }
        card.addView(btnStillNo, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
    }

    private fun renderDownloadingStep() {
        card.removeAllViews()
        applyCardBorder("accent")

        card.addView(DesktopUI.label(context, "UPDATE", sizeSp = 10f, colorKey = "highlight", typeface = DesktopUI.FONT_MONO_BOLD).apply { gravity = Gravity.CENTER })
        card.addView(DesktopUI.label(context, t("patch_boot_updating"), sizeSp = 17.5f, colorKey = "text_main", typeface = DesktopUI.FONT_BOLD).apply {
            gravity = Gravity.CENTER
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 6))
        })

        val stLbl = DesktopUI.label(context, t("patch_downloading"), sizeSp = 11f, colorKey = "highlight").apply {
            gravity = Gravity.CENTER
        }
        lblStatus = stLbl
        card.addView(stLbl, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 12)
        })

        val pb = DesktopUI.CtkProgressBar(context, colorKey = "accent", heightDp = 8)
        pb.set(0.03f)
        progBar = pb
        card.addView(pb, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, DesktopUI.dp(context, 8)).apply {
            bottomMargin = DesktopUI.dp(context, 12)
        })

        val retry = DesktopUI.button(context, t("patch_btn_yes"), fgKey = "accent", heightDp = 38, fontSizeSp = 12f) {
            val readyApk = downloadedApkReady
            if (readyApk != null && readyApk.exists()) {
                MobilePatchRelauncher.relaunchOrInstallApk(app, readyApk)
            } else {
                startDownload()
            }
        }.apply { visibility = GONE }
        btnRetry = retry
        card.addView(retry, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 6)
        })

        val later = DesktopUI.button(
            context,
            text = t("patch_btn_later"),
            fgKey = "bg_main",
            textColorHex = Cfg.getColorHex("text_muted"),
            heightDp = 34,
            fontSizeSp = 11f,
            hasBorder = true
        ) {
            if (!isDownloading) {
                SoundFx.playClick()
                RemoteControlManager.markPatchDeclinedForSession(patchMeta.id)
                onDeclinedForSession()
            }
        }.apply { visibility = GONE }
        btnLater = later
        card.addView(later, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
    }

    private fun startDownload() {
        if (isDownloading) return
        val cachedApk = RemoteControlManager.getReadyDownloadedApkForPatch(patchMeta.patchVersion)
        if (cachedApk != null && cachedApk.exists()) {
            downloadedApkReady = cachedApk
            renderDownloadingStep()
            progBar?.set(1f)
            lblStatus?.text = "Patch baixado! Abrindo instalador..."
            btnRetry?.text = "Abrir Instalador Novamente"
            btnRetry?.visibility = VISIBLE
            btnLater?.visibility = VISIBLE
            MobilePatchRelauncher.relaunchOrInstallApk(app, cachedApk)
            return
        }
        isDownloading = true
        SoundFx.playClick()
        renderDownloadingStep()

        RemoteControlManager.downloadAndApplyPatch(
            meta = patchMeta,
            onProg = { p -> mainHandler.post { progBar?.set(p.coerceIn(0f, 1f)) } },
            onStatus = { s ->
                mainHandler.post {
                    lblStatus?.text = s
                    lblStatus?.setTextColor(Cfg.getColorInt("highlight"))
                }
            },
            onDone = { apkFile ->
                mainHandler.post {
                    isDownloading = false
                    downloadedApkReady = apkFile
                    SoundFx.playSuccess()
                    lblStatus?.text = if (apkFile != null) "Patch baixado! Confirme a atualização do app." else t("patch_restarting")
                    mainHandler.postDelayed({
                        val ok = MobilePatchRelauncher.relaunchOrInstallApk(app, apkFile)
                        if (apkFile != null) {
                            btnRetry?.text = if (ok) "Abrir Instalador Novamente" else "Concedi Permissão — Instalar Agora"
                            btnRetry?.visibility = VISIBLE
                            btnLater?.visibility = VISIBLE
                        }
                    }, 350L)
                }
            },
            onErr = { err ->
                mainHandler.post {
                    isDownloading = false
                    SoundFx.playError()
                    btnRetry?.text = t("patch_btn_yes")
                    btnRetry?.visibility = VISIBLE
                    btnLater?.visibility = VISIBLE
                    lblStatus?.text = "${t("error")}: $err"
                    lblStatus?.setTextColor(Cfg.getColorInt("danger"))
                }
            }
        )
    }
}

/**
 * Shown inside the content pane when a tab is remotely placed under maintenance.
 */
class TabMaintenanceOverlayView(context: Context) : FrameLayout(context) {
    private val lblMsg: TextView
    private val lblTab: TextView

    init {
        val card = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            background = DesktopUI.roundedBg(
                context,
                fillColor = Cfg.getColorInt("card_base"),
                radiusDp = 14f,
                strokeWidthDp = 1,
                strokeColor = Cfg.getColorInt("warning")
            )
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(DesktopUI.dp(context, 24), DesktopUI.dp(context, 22), DesktopUI.dp(context, 24), DesktopUI.dp(context, 22))
        }

        card.addView(DesktopUI.label(context, "MAINTENANCE", sizeSp = 10f, colorKey = "warning", typeface = DesktopUI.FONT_MONO_BOLD).apply { gravity = Gravity.CENTER })
        lblMsg = DesktopUI.label(context, t("tab_maint_msg"), sizeSp = 15.5f, colorKey = "text_main", typeface = DesktopUI.FONT_BOLD).apply {
            gravity = Gravity.CENTER
            setPadding(0, DesktopUI.dp(context, 8), 0, DesktopUI.dp(context, 6))
        }
        card.addView(lblMsg)
        lblTab = DesktopUI.label(context, "", sizeSp = 10.5f, colorKey = "text_muted", typeface = DesktopUI.FONT_MONO).apply {
            gravity = Gravity.CENTER
        }
        card.addView(lblTab)

        val w = (context.resources.displayMetrics.widthPixels * 0.56f).roundToInt().coerceAtMost(DesktopUI.dp(context, 440))
        addView(card, LayoutParams(w, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER))
    }

    fun setTabTitle(tabTitle: String) {
        lblMsg.text = t("tab_maint_msg")
        lblTab.text = tabTitle
    }
}

object FeedbackModalDialog {
    fun show(context: Context, app: MainActivity, onSent: (() -> Unit)? = null) {
        val mainHandler = Handler(Looper.getMainLooper())
        val dlg = Dialog(context)
        dlg.requestWindowFeature(Window.FEATURE_NO_TITLE)

        val root = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 20), DesktopUI.dp(context, 16), DesktopUI.dp(context, 20), DesktopUI.dp(context, 16))
        }

        root.addView(DesktopUI.label(context, t("fb_title"), sizeSp = 15.5f, colorKey = "text_main", typeface = DesktopUI.FONT_BOLD))
        root.addView(DesktopUI.label(context, t("fb_sub"), sizeSp = 10.5f, colorKey = "text_muted").apply {
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 10))
        })

        val txtMsg = DesktopUI.textbox(context, initialText = "", heightDp = 120, editable = true, bgKey = "bg_main")
        root.addView(txtMsg, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, DesktopUI.dp(context, 120)).apply {
            bottomMargin = DesktopUI.dp(context, 6)
        })

        val lblErr = DesktopUI.label(context, "", sizeSp = 10f, colorKey = "danger", typeface = DesktopUI.FONT_BOLD)
        root.addView(lblErr, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val btnRow = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
        val btnCancel = DesktopUI.button(context, t("btn_cancel"), fgKey = "chip_bg", textColorHex = Cfg.getColorHex("text_main"), heightDp = 34, hasBorder = true) {
            SoundFx.playClick()
            dlg.dismiss()
        }
        lateinit var btnSend: TextView
        btnSend = DesktopUI.button(context, t("fb_send_btn"), fgKey = "accent", heightDp = 34) {
            val text = txtMsg.text.toString().trim()
            if (text.isEmpty()) {
                SoundFx.playWarning()
                lblErr.text = t("fb_empty_err")
                return@button
            }
            SoundFx.playClick()
            btnSend.isEnabled = false
            btnSend.text = t("fb_sending")
            lblErr.text = ""
            RemoteControlManager.sendFeedbackAsync(text) { ok, err ->
                mainHandler.post {
                    if (!dlg.isShowing) return@post
                    if (ok) {
                        SoundFx.playSuccess()
                        onSent?.invoke()
                        dlg.dismiss()
                        app.notifyToast(t("fb_sent_ok"), "success")
                    } else {
                        SoundFx.playError()
                        btnSend.isEnabled = true
                        btnSend.text = t("fb_send_btn")
                        lblErr.text = "${t("fb_send_err")} ($err)"
                    }
                }
            }
        }

        btnRow.addView(btnCancel, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 6) })
        btnRow.addView(btnSend, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 2f).apply { marginStart = DesktopUI.dp(context, 6) })
        root.addView(btnRow)

        val w = (context.resources.displayMetrics.widthPixels * 0.72f).roundToInt().coerceAtMost(DesktopUI.dp(context, 500))
        dlg.setContentView(ScrollView(context).apply { addView(root) }, ViewGroup.LayoutParams(w, ViewGroup.LayoutParams.WRAP_CONTENT))
        dlg.window?.setLayout(w, ViewGroup.LayoutParams.WRAP_CONTENT)
        dlg.window?.setBackgroundDrawableResource(android.R.color.transparent)
        dlg.show()
    }
}

class PatchStatusPanelView(context: Context, private val app: MainActivity) : LinearLayout(context) {
    private val mainHandler = Handler(Looper.getMainLooper())
    private val lblCurrent: TextView
    private val lblDownloaded: TextView
    private val lblPending: TextView
    private val btnRef: TextView
    private val btnInstall: TextView
    private var checking = false
    private var pendingMeta: RemotePatchMeta? = null
    private var pendingApk: File? = null

    init {
        orientation = VERTICAL
        background = DesktopUI.roundedBg(
            context,
            fillColor = Cfg.getColorInt("bg_main"),
            radiusDp = 8f,
            strokeWidthDp = 1,
            strokeColor = Cfg.getColorInt("border")
        )
        setPadding(DesktopUI.dp(context, 10), DesktopUI.dp(context, 8), DesktopUI.dp(context, 10), DesktopUI.dp(context, 8))

        val hdr = LinearLayout(context).apply {
            orientation = HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        hdr.addView(
            DesktopUI.label(context, t("patch_st_title"), sizeSp = 10.5f, colorKey = "highlight", typeface = DesktopUI.FONT_BOLD),
            LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f)
        )
        btnRef = DesktopUI.button(context, t("fb_refresh"), fgKey = "chip_bg", textColorHex = Cfg.getColorHex("text_main"), heightDp = 24, widthDp = 74, fontSizeSp = 9.5f, hasBorder = true) {
            SoundFx.playClick()
            refreshAsync()
        }
        hdr.addView(btnRef)
        addView(hdr, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 6)
        })

        fun addRow(k: String): TextView {
            val r = LinearLayout(context).apply {
                orientation = HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
            }
            r.addView(
                DesktopUI.label(context, k, sizeSp = 9.5f, colorKey = "text_muted", typeface = DesktopUI.FONT_BOLD),
                LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f)
            )
            val v = DesktopUI.label(context, "-", sizeSp = 9.5f, colorKey = "text_main", typeface = DesktopUI.FONT_MONO_BOLD)
            r.addView(v)
            addView(r, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 3)
            })
            return v
        }

        lblCurrent = addRow(t("patch_st_current"))
        lblDownloaded = addRow(t("patch_st_downloaded"))
        lblPending = addRow(t("patch_st_pending"))

        btnInstall = DesktopUI.button(context, t("patch_st_install_now"), fgKey = "accent", heightDp = 30, fontSizeSp = 10f) {
            SoundFx.playClick()
            val readyApk = pendingApk
            val pm = pendingMeta
            if (readyApk != null && readyApk.exists()) {
                MobilePatchRelauncher.relaunchOrInstallApk(app, readyApk)
            } else if (pm != null) {
                RemoteControlManager.clearDeclinedForSession(pm.id)
                app.showPatchOverlayNow(pm)
            }
        }.apply { visibility = GONE }
        addView(btnInstall, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 5)
        })

        renderLocal()
        mainHandler.postDelayed({ refreshAsync() }, 200L)
    }

    fun renderLocal() {
        val st = RemoteControlManager.getPatchStatusSummary()
        pendingMeta = st.pendingMeta
        pendingApk = st.pendingApkFile

        lblCurrent.text = if (st.current > 0) "Patch ${st.current}" else t("patch_st_base")
        lblCurrent.setTextColor(Cfg.getColorInt(if (st.current > 0) "success" else "text_main"))

        lblDownloaded.text = if (st.downloaded.isNotEmpty()) st.downloaded.joinToString(", ") { "P$it" } else t("patch_st_none")
        lblDownloaded.setTextColor(Cfg.getColorInt(if (st.downloaded.isNotEmpty()) "highlight" else "text_muted"))

        if (st.pending > 0) {
            lblPending.text = if (st.pendingApkFile != null) "Patch ${st.pending} (APK pronto)" else "Patch ${st.pending}"
            lblPending.setTextColor(Cfg.getColorInt("warning"))
            btnInstall.text = if (st.pendingApkFile != null) "Instalar APK Baixado (Patch ${st.pending})" else "${t("patch_st_install_now")} (Patch ${st.pending})"
            btnInstall.visibility = if (st.pendingApkFile != null || st.pendingMeta != null) VISIBLE else GONE
        } else {
            lblPending.text = t("patch_st_uptodate")
            lblPending.setTextColor(Cfg.getColorInt("success"))
            btnInstall.visibility = GONE
        }
    }

    fun refreshAsync() {
        if (checking) return
        checking = true
        btnRef.isEnabled = false
        Thread {
            try {
                RemoteControlManager.fetchLatestPatchForVersionSync(timeoutMs = 6000)
            } catch (_: Exception) {
            }
            mainHandler.post {
                checking = false
                if (app.isFinishing || app.isDestroyed) return@post
                btnRef.isEnabled = true
                renderLocal()
            }
        }.start()
    }
}

class MyFeedbacksPanelView(context: Context, private val app: MainActivity) : LinearLayout(context) {
    private val mainHandler = Handler(Looper.getMainLooper())
    private val lblState: TextView
    private val btnRef: TextView
    private val listCol: LinearLayout
    private var loading = false

    init {
        orientation = VERTICAL
        background = DesktopUI.roundedBg(
            context,
            fillColor = Cfg.getColorInt("bg_main"),
            radiusDp = 8f,
            strokeWidthDp = 1,
            strokeColor = Cfg.getColorInt("border")
        )
        setPadding(DesktopUI.dp(context, 10), DesktopUI.dp(context, 8), DesktopUI.dp(context, 10), DesktopUI.dp(context, 8))

        val hdr = LinearLayout(context).apply {
            orientation = HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        hdr.addView(
            DesktopUI.label(context, t("fb_my_title"), sizeSp = 10.5f, colorKey = "text_main", typeface = DesktopUI.FONT_BOLD),
            LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f)
        )
        btnRef = DesktopUI.button(context, t("fb_refresh"), fgKey = "chip_bg", textColorHex = Cfg.getColorHex("text_main"), heightDp = 24, widthDp = 74, fontSizeSp = 9.5f, hasBorder = true) {
            SoundFx.playClick()
            refreshAsync()
        }
        hdr.addView(btnRef)
        addView(hdr)

        lblState = DesktopUI.label(context, "", sizeSp = 9.5f, colorKey = "text_muted")
        addView(lblState, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 2)
            bottomMargin = DesktopUI.dp(context, 6)
        })

        listCol = LinearLayout(context).apply { orientation = VERTICAL }
        addView(listCol, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))

        renderItems(RemoteControlManager.loadLocalFeedbacks())
        mainHandler.postDelayed({ refreshAsync() }, 150L)
    }

    private fun renderItems(items: List<MyFeedbackItem>) {
        listCol.removeAllViews()
        if (items.isEmpty()) {
            listCol.addView(
                DesktopUI.label(context, t("fb_my_empty"), sizeSp = 10f, colorKey = "text_muted").apply {
                    gravity = Gravity.CENTER
                    setPadding(DesktopUI.dp(context, 6), DesktopUI.dp(context, 12), DesktopUI.dp(context, 6), DesktopUI.dp(context, 12))
                }
            )
            return
        }
        for (fb in items) {
            val hasReply = fb.reply.isNotBlank()
            val card = LinearLayout(context).apply {
                orientation = VERTICAL
                background = DesktopUI.roundedBg(
                    context,
                    fillColor = Cfg.getColorInt("card_base"),
                    radiusDp = 7f,
                    strokeWidthDp = 1,
                    strokeColor = Cfg.getColorInt(if (hasReply) "success" else "border")
                )
                setPadding(DesktopUI.dp(context, 9), DesktopUI.dp(context, 7), DesktopUI.dp(context, 9), DesktopUI.dp(context, 7))
            }

            val topRow = LinearLayout(context).apply {
                orientation = HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
            }
            val badgeTxt = if (hasReply) t("fb_status_replied") else t("fb_status_wait")
            topRow.addView(
                DesktopUI.label(context, badgeTxt, sizeSp = 9.5f, colorKey = if (hasReply) "success" else "warning", typeface = DesktopUI.FONT_BOLD),
                LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f)
            )
            if (fb.dateStr.isNotBlank()) {
                topRow.addView(DesktopUI.label(context, fb.dateStr.take(16), sizeSp = 8.5f, colorKey = "text_muted", typeface = DesktopUI.FONT_MONO))
            }
            card.addView(topRow)

            card.addView(
                DesktopUI.label(context, fb.message, sizeSp = 10f, colorKey = "text_main").apply {
                    setPadding(0, DesktopUI.dp(context, 4), 0, if (hasReply) DesktopUI.dp(context, 6) else DesktopUI.dp(context, 2))
                }
            )

            if (hasReply) {
                val repBox = LinearLayout(context).apply {
                    orientation = VERTICAL
                    background = DesktopUI.roundedBg(
                        context,
                        fillColor = Cfg.getColorInt("bg_main"),
                        radiusDp = 6f,
                        strokeWidthDp = 1,
                        strokeColor = Cfg.getColorInt("accent")
                    )
                    setPadding(DesktopUI.dp(context, 8), DesktopUI.dp(context, 6), DesktopUI.dp(context, 8), DesktopUI.dp(context, 6))
                }
                val rHdr = LinearLayout(context).apply { orientation = HORIZONTAL }
                rHdr.addView(
                    DesktopUI.label(context, t("fb_dev_reply"), sizeSp = 9.5f, colorKey = "highlight", typeface = DesktopUI.FONT_BOLD),
                    LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f)
                )
                if (fb.replyDate.isNotBlank()) {
                    rHdr.addView(DesktopUI.label(context, fb.replyDate.take(16), sizeSp = 8.5f, colorKey = "text_muted", typeface = DesktopUI.FONT_MONO))
                }
                repBox.addView(rHdr)
                repBox.addView(
                    DesktopUI.label(context, fb.reply, sizeSp = 10f, colorKey = "text_main").apply {
                        setPadding(0, DesktopUI.dp(context, 3), 0, 0)
                    }
                )
                card.addView(repBox)
            }

            listCol.addView(card, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 6)
            })
        }
    }

    fun refreshAsync() {
        if (loading) return
        loading = true
        lblState.text = t("fb_my_loading")
        btnRef.isEnabled = false
        RemoteControlManager.fetchMyFeedbacksAsync { items, _ ->
            mainHandler.post {
                loading = false
                if (app.isFinishing || app.isDestroyed) return@post
                btnRef.isEnabled = true
                val repliedCnt = items.count { it.reply.isNotBlank() }
                lblState.text = if (items.isNotEmpty()) "${items.size} enviado(s) • $repliedCnt respondido(s)" else ""
                renderItems(items)
            }
        }
    }
}

object NormalErrorModal {
    fun show(context: Context, source: String, message: String) {
        val dlg = Dialog(context)
        dlg.requestWindowFeature(Window.FEATURE_NO_TITLE)
        dlg.setCancelable(true)

        val root = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            background = DesktopUI.roundedBg(
                context,
                fillColor = Cfg.getColorInt("card_base"),
                radiusDp = 12f,
                strokeWidthDp = 2,
                strokeColor = Cfg.getColorInt("warning")
            )
            setPadding(DesktopUI.dp(context, 20), DesktopUI.dp(context, 16), DesktopUI.dp(context, 20), DesktopUI.dp(context, 16))
        }

        root.addView(DesktopUI.label(context, t("norm_err_title"), sizeSp = 14.5f, colorKey = "text_main", typeface = DesktopUI.FONT_BOLD))
        if (source.isNotBlank()) {
            root.addView(DesktopUI.label(context, source, sizeSp = 9.5f, colorKey = "text_muted", typeface = DesktopUI.FONT_MONO).apply {
                setPadding(0, DesktopUI.dp(context, 2), 0, DesktopUI.dp(context, 8))
            })
        }

        val box = DesktopUI.textbox(context, initialText = message.take(2000), heightDp = 96, editable = false, bgKey = "bg_main")
        root.addView(box, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, DesktopUI.dp(context, 96)).apply {
            bottomMargin = DesktopUI.dp(context, 12)
        })

        val btnClose = DesktopUI.button(context, t("btn_close"), fgKey = "accent", heightDp = 36, fontSizeSp = 12f) {
            SoundFx.playClick()
            dlg.dismiss()
        }
        root.addView(btnClose, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))

        val w = (context.resources.displayMetrics.widthPixels * 0.68f).roundToInt().coerceAtMost(DesktopUI.dp(context, 470))
        dlg.setContentView(ScrollView(context).apply { addView(root) }, ViewGroup.LayoutParams(w, ViewGroup.LayoutParams.WRAP_CONTENT))
        dlg.window?.setLayout(w, ViewGroup.LayoutParams.WRAP_CONTENT)
        dlg.window?.setBackgroundDrawableResource(android.R.color.transparent)
        dlg.show()
    }
}

object CriticalErrorReportModal {
    fun show(
        context: Context,
        source: String,
        summary: String,
        fullLog: String,
        isFatal: Boolean,
        onClosed: () -> Unit
    ) {
        val mainHandler = Handler(Looper.getMainLooper())
        val dlg = Dialog(context)
        dlg.requestWindowFeature(Window.FEATURE_NO_TITLE)
        dlg.setCancelable(false)
        var sending = false

        val root = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            background = DesktopUI.roundedBg(
                context,
                fillColor = Cfg.getColorInt("card_base"),
                radiusDp = 12f,
                strokeWidthDp = 2,
                strokeColor = Cfg.getColorInt("danger")
            )
            setPadding(DesktopUI.dp(context, 20), DesktopUI.dp(context, 16), DesktopUI.dp(context, 20), DesktopUI.dp(context, 16))
        }

        SoundFx.playCriticalError()
        root.addView(DesktopUI.label(context, t("crash_prompt_q"), sizeSp = 15f, colorKey = "text_main", typeface = DesktopUI.FONT_BOLD))
        root.addView(DesktopUI.label(context, t("crash_prompt_sub"), sizeSp = 10.5f, colorKey = "text_muted").apply {
            setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 10))
        })

        val preview = DesktopUI.textbox(context, initialText = "[$source]\n${summary.take(700)}", heightDp = 84, editable = false, bgKey = "bg_main")
        preview.setTextColor(Cfg.getColorInt("danger"))
        root.addView(preview, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, DesktopUI.dp(context, 84)).apply {
            bottomMargin = DesktopUI.dp(context, 6)
        })

        val lblStatus = DesktopUI.label(context, "", sizeSp = 10f, colorKey = "highlight", typeface = DesktopUI.FONT_BOLD)
        root.addView(lblStatus, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val btnRow = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
        val btnNo = DesktopUI.button(context, t("btn_no"), fgKey = "chip_bg", textColorHex = Cfg.getColorHex("text_main"), heightDp = 36, hasBorder = true) {
            if (!sending) {
                SoundFx.playClick()
                dlg.dismiss()
            }
        }
        lateinit var btnYes: TextView
        btnYes = DesktopUI.button(context, t("btn_yes"), fgKey = "danger", heightDp = 36) {
            if (sending) return@button
            sending = true
            SoundFx.playClick()
            btnYes.isEnabled = false
            btnNo.isEnabled = false
            btnYes.text = t("crash_sending")
            lblStatus.text = t("crash_sending")
            RemoteControlManager.sendCrashReportAsync(
                source = source,
                summary = summary,
                fullLog = fullLog,
                errorType = if (isFatal) "app_crash" else "critical_function"
            ) { ok, err ->
                mainHandler.post {
                    if (!dlg.isShowing) return@post
                    if (ok) {
                        SoundFx.playSuccess()
                        dlg.dismiss()
                        (context as? MainActivity)?.notifyToast(t("crash_sent_ok"), "success")
                    } else {
                        sending = false
                        SoundFx.playError()
                        btnYes.isEnabled = true
                        btnNo.isEnabled = true
                        btnYes.text = t("btn_yes")
                        lblStatus.text = "${t("crash_sent_err")} ($err)"
                        lblStatus.setTextColor(Cfg.getColorInt("danger"))
                    }
                }
            }
        }

        btnRow.addView(btnNo, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 6) })
        btnRow.addView(btnYes, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 6) })
        root.addView(btnRow)

        dlg.setOnDismissListener { onClosed() }

        val w = (context.resources.displayMetrics.widthPixels * 0.72f).roundToInt().coerceAtMost(DesktopUI.dp(context, 500))
        dlg.setContentView(ScrollView(context).apply { addView(root) }, ViewGroup.LayoutParams(w, ViewGroup.LayoutParams.WRAP_CONTENT))
        dlg.window?.setLayout(w, ViewGroup.LayoutParams.WRAP_CONTENT)
        dlg.window?.setBackgroundDrawableResource(android.R.color.transparent)
        dlg.show()
    }
}
