package com.ps2manager.app

import android.Manifest
import android.app.Activity
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.RenderEffect
import android.graphics.Shader
import android.hardware.usb.UsbManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.provider.DocumentsContract
import android.provider.Settings
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import com.ps2manager.app.core.APP_VERSION
import com.ps2manager.app.core.Cfg
import com.ps2manager.app.core.CrashReporter
import com.ps2manager.app.core.DataManager
import com.ps2manager.app.core.EffectiveRemoteState
import com.ps2manager.app.core.GameAnalyzer
import com.ps2manager.app.core.LibraryManager
import com.ps2manager.app.core.RemoteControlManager
import com.ps2manager.app.core.RemoteNotice
import com.ps2manager.app.core.RemoteNoticeClient
import com.ps2manager.app.core.RemotePatchMeta
import com.ps2manager.app.core.SoundFx
import com.ps2manager.app.core.StorageUriResolver
import com.ps2manager.app.core.SysLogger
import com.ps2manager.app.core.TelemetryManager
import com.ps2manager.app.core.TransferLockManager
import com.ps2manager.app.core.t
import com.ps2manager.app.ui.ApaPageView
import com.ps2manager.app.ui.AppBlockedOverlayView
import com.ps2manager.app.ui.AppsManagerPageView
import com.ps2manager.app.ui.ArchiveInstallPageView
import com.ps2manager.app.ui.ArtScraperV2PageView
import com.ps2manager.app.ui.BetaOptionsDialog
import com.ps2manager.app.ui.BootstrapPatchMiniOverlay
import com.ps2manager.app.ui.CheatManagerPageView
import com.ps2manager.app.ui.ChristmasSnowView
import com.ps2manager.app.ui.DashboardPageView
import com.ps2manager.app.ui.DesktopUI
import com.ps2manager.app.ui.DiskOpsPageView
import com.ps2manager.app.ui.DvdBurnerPageView
import com.ps2manager.app.ui.EmulatorTestPageView
import com.ps2manager.app.ui.FileDialogMode
import com.ps2manager.app.ui.GamesPageView
import com.ps2manager.app.ui.IsoBrowserPageView
import com.ps2manager.app.ui.IsoPatcherV2PageView
import com.ps2manager.app.ui.IsoStudioPageView
import com.ps2manager.app.ui.MandatoryPatchOverlayView
import com.ps2manager.app.ui.MemoryCardPageView
import com.ps2manager.app.ui.NewsOverlayView
import com.ps2manager.app.ui.OplConfigPageView
import com.ps2manager.app.ui.OpticalDiscPageView
import com.ps2manager.app.ui.PopStarterPageView
import com.ps2manager.app.ui.RefreshablePage
import com.ps2manager.app.ui.SettingsPageView
import com.ps2manager.app.ui.SetupView
import com.ps2manager.app.ui.TabMaintenanceOverlayView
import com.ps2manager.app.ui.UnifiedInstallPageView
import com.ps2manager.app.ui.UsbOptimizerPageView
import com.ps2manager.app.workers.DriveManager
import java.io.File
import java.util.Locale
import kotlin.math.max

class MainActivity : AppCompatActivity() {
    lateinit var library: LibraryManager
        private set

    private lateinit var rootStack: FrameLayout
    private lateinit var bgWallpaperView: ImageView
    private lateinit var mainWindowRow: LinearLayout
    private lateinit var sidebarContainer: LinearLayout
    private lateinit var contentWrapper: FrameLayout
    private lateinit var contentHost: FrameLayout
    private lateinit var btnExpandArrow: TextView

    private var setupView: SetupView? = null
    private var snowOverlay: ChristmasSnowView? = null
    private var bootPatchOverlay: BootstrapPatchMiniOverlay? = null
    private var newsOverlay: NewsOverlayView? = null
    private var blockOverlay: AppBlockedOverlayView? = null
    private var patchOverlay: MandatoryPatchOverlayView? = null
    private var maintView: TabMaintenanceOverlayView? = null
    private var showingMaint = false
    private var disabledTabs: Set<String> = emptySet()
    private val tabBusyCounts = mutableMapOf<String, Int>()
    private val tabGraceSet = mutableSetOf<String>()
    private var activeNavKey: String? = null
    @Volatile
    private var libSyncing = false
    private var newsChecked = false
    private var sidebarCollapsed = false
    private var inMoreTools = false
    private var curKey: String = "dash"
    private var curPageView: View? = null
    private var lastUsbCount = -1
    @Volatile
    var activeDownloads: Int = 0

    private val navBtns = mutableMapOf<String, TextView>()
    private val navMainKeys = listOf(
        "dash", "games", "iso_dl", "install", "archive_install", "usb",
        "opl_cfg", "art", "mc", "cheats", "apps", "test",
        "iso", "patcher", "pops", "burn", "rip_disc", "disk_ops", "apa"
    )
    private val navMoreKeys = emptyList<String>()
    private val pageCache = mutableMapOf<String, View>()

    private var lblSecHeader: TextView? = null
    private var navItemsCol: LinearLayout? = null
    private var btnEnterMore: TextView? = null
    private var btnBackMore: TextView? = null
    private var sbUsbLbl: TextView? = null
    private var sbDpiLbl: TextView? = null

    private var pendingStorageMode: FileDialogMode = FileDialogMode.OPEN_FILE
    private var pendingStorageExts: List<String> = emptyList()
    private var pendingStorageInitialDir: String = ""
    private var pendingStorageDefaultName: String = ""
    private var pendingStorageCallback: ((String) -> Unit)? = null
    private var receiversRegistered = false

    companion object {
        private const val REQ_SYS_OPEN_FILE = 4101
        private const val REQ_SYS_OPEN_FOLDER = 4102
        private const val REQ_SYS_SAVE_FILE = 4103
    }

    private val mainHandler = Handler(Looper.getMainLooper())
    private val usbMonitorRunnable = object : Runnable {
        override fun run() {
            if (!TransferLockManager.isBusy()) {
                Thread {
                    val cnt = DriveManager.getRemovableCount(force = true)
                    mainHandler.post { applyUsbCount(cnt) }
                }.start()
            }
            val interval = if (Cfg.isPotato()) 5000L else 2200L
            mainHandler.postDelayed(this, interval)
        }
    }

    private val usbHardwareReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            // Poll at 400ms, 1500ms, and 3000ms so Android vold finishes mounting the USB OTG volume
            for (delayMs in listOf(400L, 1500L, 3000L)) {
                mainHandler.postDelayed({
                    if (!TransferLockManager.isBusy()) {
                        Thread {
                            val cnt = DriveManager.getRemovableCount(force = true)
                            mainHandler.post { applyUsbCount(cnt) }
                        }.start()
                    }
                }, delayMs)
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        DataManager.init(this)
        SysLogger.init(this)
        CrashReporter.installGlobalHandler(this)
        DriveManager.init(this)
        DesktopUI.calibrate(this)
        SoundFx.init(this)
        library = LibraryManager()
        registerUsbReceivers()
        TelemetryManager.initAndStart(this)

        rootStack = FrameLayout(this).apply {
            setBackgroundColor(Cfg.getColorInt("bg_main"))
        }
        bgWallpaperView = ImageView(this).apply {
            scaleType = ImageView.ScaleType.CENTER_CROP
            visibility = View.GONE
        }
        rootStack.addView(bgWallpaperView, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))

        mainWindowRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
        }
        rootStack.addView(mainWindowRow, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))

        val snow = ChristmasSnowView(this)
        snowOverlay = snow
        rootStack.addView(snow, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))

        setContentView(rootStack)
        hideSystemBars()
        ensureStoragePermissions()

        if (RemoteControlManager.needsStartupAutoPatch()) {
            val bootOv = BootstrapPatchMiniOverlay(this, this) {
                bootPatchOverlay?.let { rootStack.removeView(it) }
                bootPatchOverlay = null
                finishInitialBootFlow()
            }
            bootPatchOverlay = bootOv
            rootStack.addView(bootOv, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
            bootOv.bringToFront()
        } else {
            finishInitialBootFlow()
        }

        mainHandler.postDelayed({ CrashReporter.checkPendingCrashOnStartup(this) }, 450L)
        mainHandler.postDelayed(usbMonitorRunnable, 2000L)
    }

    private fun finishInitialBootFlow() {
        RemoteControlManager.start { st -> applyRemoteState(st) }
        if (!Cfg.getBoolean("setup_done", false)) {
            SysLogger.setActiveTab("setup")
            showSetupWizard()
            mainHandler.postDelayed({ applyWindowEffects(liveAlphaOnly = false) }, 60L)
        } else {
            buildMainUi()
            mainHandler.postDelayed({ applyWindowEffects(liveAlphaOnly = false) }, 60L)
            mainHandler.postDelayed({ checkInterruptedTransfer() }, 500L)
            mainHandler.postDelayed({ checkRemoteNews() }, 250L)
        }
    }

    private fun hideSystemBars() {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                window.insetsController?.let { controller ->
                    controller.hide(WindowInsets.Type.statusBars() or WindowInsets.Type.navigationBars())
                    controller.systemBarsBehavior = WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
                }
            } else {
                @Suppress("DEPRECATION")
                window.decorView.systemUiVisibility = (
                    View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                        or View.SYSTEM_UI_FLAG_FULLSCREEN
                        or View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                        or View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                        or View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                        or View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                    )
            }
        } catch (_: Exception) {
        }
    }

    fun ensureStoragePermissions() {
        try {
            val perms = arrayOf(
                Manifest.permission.READ_EXTERNAL_STORAGE,
                Manifest.permission.WRITE_EXTERNAL_STORAGE
            )
            val missing = perms.any { ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED }
            if (missing) {
                ActivityCompat.requestPermissions(this, perms, 1001)
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                if (!Environment.isExternalStorageManager()) {
                    val intent = Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION).apply {
                        data = Uri.parse("package:$packageName")
                    }
                    startActivity(intent)
                }
            }
        } catch (_: Exception) {
        }
    }

    private fun showSetupWizard() {
        mainWindowRow.removeAllViews()
        snowOverlay?.setPaused(true)
        val sv = SetupView(this) {
            setupView?.let { rootStack.removeView(it) }
            setupView = null
            buildMainUi()
            mainHandler.postDelayed({ checkRemoteNews() }, 3500L)
        }
        setupView = sv
        rootStack.addView(sv, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
    }

    fun reopenSetupWizard() {
        setupView?.let { rootStack.removeView(it) }
        setupView = null
        pageCache.clear()
        navBtns.clear()
        curPageView = null
        activeNavKey = null
        showSetupWizard()
    }

    private fun syncSnowOverlayState() {
        val snow = snowOverlay ?: return
        val blocked = (setupView != null || bootPatchOverlay != null || blockOverlay != null || patchOverlay != null || curKey == "iso_dl")
        snow.syncFromConfig()
        snow.setPaused(blocked)
        if (!blocked) {
            snow.bringToFront()
            newsOverlay?.bringToFront()
            patchOverlay?.bringToFront()
            blockOverlay?.bringToFront()
        }
    }

    fun applyWindowEffects(liveAlphaOnly: Boolean = false) {
        val transp = Cfg.getInt("bg_transparency", 0).coerceIn(0, 100)
        val alphaVal = if (transp <= 0) 1.0f else (1.0f - (transp / 100f) * 0.45f).coerceIn(0.45f, 1.0f)
        if (::contentHost.isInitialized) {
            contentHost.alpha = alphaVal
        }
        if (liveAlphaOnly) return

        rootStack.setBackgroundColor(Cfg.getColorInt("bg_main"))
        val cImg = Cfg.getString("custom_bg_image", "").trim()
        if (cImg.isEmpty() || !File(cImg).exists()) {
            bgWallpaperView.visibility = View.GONE
            return
        }

        try {
            val rawBmp = BitmapFactory.decodeFile(cImg)
            if (rawBmp == null) {
                bgWallpaperView.visibility = View.GONE
                return
            }
            val blurPct = Cfg.getInt("bg_blur", 0).coerceIn(0, 100)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                bgWallpaperView.setImageBitmap(rawBmp)
                if (blurPct > 0) {
                    val radius = (blurPct * 0.45f).coerceAtLeast(1f)
                    bgWallpaperView.setRenderEffect(RenderEffect.createBlurEffect(radius, radius, Shader.TileMode.CLAMP))
                } else {
                    bgWallpaperView.setRenderEffect(null)
                }
            } else {
                // Fast software downscale/upscale blur for Android 7-11
                val displayBmp = if (blurPct > 0) {
                    val factor = max(2, (blurPct / 6) + 2)
                    val sw = max(16, rawBmp.width / factor)
                    val sh = max(16, rawBmp.height / factor)
                    val small = Bitmap.createScaledBitmap(rawBmp, sw, sh, true)
                    Bitmap.createScaledBitmap(small, max(320, rawBmp.width / 2), max(240, rawBmp.height / 2), true)
                } else rawBmp
                bgWallpaperView.setImageBitmap(displayBmp)
            }
            bgWallpaperView.clearColorFilter()
            bgWallpaperView.alpha = 0.55f
            bgWallpaperView.visibility = View.VISIBLE
        } catch (_: Exception) {
            bgWallpaperView.visibility = View.GONE
        }
    }

    fun rebuildFullUi() {
        DesktopUI.calibrate(this)
        Cfg.invalidatePalette()
        buildMainUi()
    }

    fun buildMainUi() {
        val oldKey = curKey
        pageCache.clear()
        navBtns.clear()
        curPageView = null
        activeNavKey = null
        maintView = null
        showingMaint = false
        mainWindowRow.removeAllViews()

        SoundFx.syncFromConfig()
        mainHandler.postDelayed({ SoundFx.playStartup() }, 180L)
        rootStack.setBackgroundColor(Cfg.getColorInt("bg_main"))
        applyWindowEffects(liveAlphaOnly = false)

        val isStudio = Cfg.isBetaStudioUi()
        val isCompact = Cfg.isBetaCompact()

        // Left Sidebar (224dp classic, 206dp compact)
        sidebarContainer = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Cfg.getColorInt("bg_sidebar", applyTransparency = true))
            visibility = if (sidebarCollapsed) View.GONE else View.VISIBLE
        }
        mainWindowRow.addView(
            sidebarContainer,
            LinearLayout.LayoutParams(DesktopUI.dp(this, if (isCompact) 206 else 224), ViewGroup.LayoutParams.MATCH_PARENT)
        )

        // Brand Row: [PS2] Manager   0.3 Beta
        val brandRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(DesktopUI.dp(this@MainActivity, 14), DesktopUI.dp(this@MainActivity, if (isCompact) 10 else 14), DesktopUI.dp(this@MainActivity, 14), DesktopUI.dp(this@MainActivity, 10))
        }
        val tag = TextView(this).apply {
            text = "PS2"
            DesktopUI.applyCalibratedTextSize(this, 11f)
            setTextColor(Color.WHITE)
            typeface = DesktopUI.FONT_MONO_BOLD
            setPadding(DesktopUI.dp(this@MainActivity, 6), DesktopUI.dp(this@MainActivity, 2), DesktopUI.dp(this@MainActivity, 6), DesktopUI.dp(this@MainActivity, 2))
            background = DesktopUI.roundedBg(this@MainActivity, Cfg.getColorInt("accent"), radiusDp = 4f)
        }
        brandRow.addView(tag)
        brandRow.addView(
            DesktopUI.label(this, if (isStudio) "Studio" else "Manager", sizeSp = 15f, colorKey = "text_main", typeface = DesktopUI.FONT_SEMIBOLD).apply {
                setPadding(DesktopUI.dp(this@MainActivity, 8), 0, DesktopUI.dp(this@MainActivity, 6), 0)
            },
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        )
        brandRow.addView(
            DesktopUI.label(this, APP_VERSION, sizeSp = 9.5f, colorKey = "highlight", typeface = DesktopUI.FONT_MONO_BOLD)
        )
        sidebarContainer.addView(brandRow)

        // 1dp divider
        val div = View(this).apply { setBackgroundColor(Cfg.getColorInt("border")) }
        sidebarContainer.addView(div, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, DesktopUI.dp(this, 1)).apply {
            marginStart = DesktopUI.dp(this@MainActivity, 12)
            marginEnd = DesktopUI.dp(this@MainActivity, 12)
            bottomMargin = DesktopUI.dp(this@MainActivity, 6)
        })

        lblSecHeader = DesktopUI.label(
            this,
            text = if (inMoreTools) t("nav_sec_tools") else t("nav_sec_main"),
            sizeSp = 10f,
            colorKey = "text_muted",
            typeface = DesktopUI.FONT_SEMIBOLD
        ).apply {
            setPadding(DesktopUI.dp(this@MainActivity, 14), DesktopUI.dp(this@MainActivity, 2), DesktopUI.dp(this@MainActivity, 14), DesktopUI.dp(this@MainActivity, 4))
        }
        sidebarContainer.addView(lblSecHeader)

        // Scrollable nav buttons area so every button fits on any screen aspect ratio
        val navScroll = ScrollView(this).apply { isVerticalScrollBarEnabled = false }
        val navCol = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(DesktopUI.dp(this@MainActivity, 10), 0, DesktopUI.dp(this@MainActivity, 10), 0)
        }
        navItemsCol = navCol
        navScroll.addView(navCol)
        sidebarContainer.addView(navScroll, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))

        fun makeNavBtn(key: String, txt: String) {
            val b = DesktopUI.button(
                this,
                text = "  $txt",
                fgKey = "transparent",
                textColorHex = Cfg.getColorHex("text_muted"),
                heightDp = 31,
                fontSizeSp = 11f,
                alignLeft = true
            ) {
                showPage(key)
            }
            navBtns[key] = b
        }

        makeNavBtn("dash", t("tab_dash"))
        makeNavBtn("games", t("tab_lib"))
        makeNavBtn("iso_dl", t("tab_iso_dl"))
        makeNavBtn("install", t("tab_install"))
        makeNavBtn("archive_install", t("tab_archive_inst"))
        makeNavBtn("usb", t("tab_usb"))
        makeNavBtn("opl_cfg", t("tab_opl_cfg"))
        makeNavBtn("art", t("tab_art"))
        makeNavBtn("mc", t("tab_mc"))
        makeNavBtn("test", t("tab_emu"))

        makeNavBtn("iso", t("tab_iso"))
        makeNavBtn("patcher", t("tab_patcher"))
        makeNavBtn("pops", t("tab_pops"))
        makeNavBtn("burn", t("tab_burn"))
        makeNavBtn("rip_disc", t("tab_rip"))
        makeNavBtn("disk_ops", t("tab_mig"))
        makeNavBtn("cheats", t("tab_cht"))
        makeNavBtn("apps", t("tab_apps"))
        makeNavBtn("apa", t("apa_title"))

        btnEnterMore = DesktopUI.button(
            this,
            text = "  ${t("tab_more")}",
            fgKey = "card_base",
            textColorHex = Cfg.getColorHex("text_main"),
            heightDp = 31,
            fontSizeSp = 11f,
            hasBorder = true,
            alignLeft = true
        ) {
            enterMoreTools(playSnd = true)
        }

        btnBackMore = DesktopUI.button(
            this,
            text = "  ${t("btn_back")}",
            fgKey = "card_base",
            textColorHex = Cfg.getColorHex("text_main"),
            heightDp = 31,
            fontSizeSp = 11f,
            hasBorder = true,
            alignLeft = true
        ) {
            exitMoreTools()
        }

        // Bottom hardware status card (PS2 Model + Device DPI Profile + USB Pendrive status)
        val hwCard = DesktopUI.cardFrame(this, bgKey = "card_base", radiusType = "chip").apply {
            setPadding(DesktopUI.dp(this@MainActivity, 10), DesktopUI.dp(this@MainActivity, 6), DesktopUI.dp(this@MainActivity, 10), DesktopUI.dp(this@MainActivity, 6))
        }
        val ps2Lbl = "PS2 ${Cfg.getString("ps2_type", "SLIM")} • ${Cfg.getString("ps2_model", "SCPH-9000x")}"
        hwCard.addView(DesktopUI.label(this, ps2Lbl, sizeSp = 9.5f, colorKey = "text_main", typeface = DesktopUI.FONT_MONO_BOLD, singleLine = true))
        val dpiLbl = DesktopUI.label(this, DesktopUI.deviceProfileLabel, sizeSp = 8.5f, colorKey = "text_muted", typeface = DesktopUI.FONT_SANS, singleLine = true)
        sbDpiLbl = dpiLbl
        hwCard.addView(dpiLbl)
        val usbCountNow = DriveManager.getRemovableCount()
        val usbLbl = DesktopUI.label(
            this,
            if (usbCountNow > 0) "● USB: $usbCountNow online" else "○ USB: offline",
            sizeSp = 9f,
            colorKey = if (usbCountNow > 0) "success" else "text_muted",
            typeface = DesktopUI.FONT_MONO,
            singleLine = true
        )
        sbUsbLbl = usbLbl
        hwCard.addView(usbLbl)
        sidebarContainer.addView(hwCard, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            marginStart = DesktopUI.dp(this@MainActivity, 10)
            marginEnd = DesktopUI.dp(this@MainActivity, 10)
            topMargin = DesktopUI.dp(this@MainActivity, 6)
            bottomMargin = DesktopUI.dp(this@MainActivity, 6)
        })

        if (Cfg.isPotato()) {
            val pBadge = DesktopUI.cardFrame(this, bgKey = "card_base", radiusType = "default").apply {
                gravity = Gravity.CENTER
                setPadding(0, DesktopUI.dp(this@MainActivity, 3), 0, DesktopUI.dp(this@MainActivity, 3))
            }
            pBadge.addView(DesktopUI.label(this, t("set_potato_badge"), sizeSp = 9.5f, colorKey = "warning", typeface = DesktopUI.FONT_MONO_BOLD))
            sidebarContainer.addView(pBadge, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                marginStart = DesktopUI.dp(this@MainActivity, 10)
                marginEnd = DesktopUI.dp(this@MainActivity, 10)
                bottomMargin = DesktopUI.dp(this@MainActivity, 4)
            })
        }

        val btnSettings = DesktopUI.button(
            this,
            text = "  ${t("tab_set")}",
            fgKey = "transparent",
            textColorHex = Cfg.getColorHex("text_muted"),
            heightDp = 31,
            fontSizeSp = 11f,
            alignLeft = true
        ) {
            showPage("settings")
        }
        navBtns["settings"] = btnSettings
        sidebarContainer.addView(btnSettings, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            marginStart = DesktopUI.dp(this@MainActivity, 10)
            marginEnd = DesktopUI.dp(this@MainActivity, 10)
            bottomMargin = DesktopUI.dp(this@MainActivity, 10)
        })

        // Right Content Area (with optional PS2 Hardware Studio top bar when Studio Beta UI is active)
        val rightColumn = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        if (isStudio) {
            val studioBar = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setBackgroundColor(Cfg.getColorInt("bg_sidebar", applyTransparency = true))
                setPadding(DesktopUI.dp(this@MainActivity, 14), DesktopUI.dp(this@MainActivity, 5), DesktopUI.dp(this@MainActivity, 14), DesktopUI.dp(this@MainActivity, 5))
            }
            studioBar.addView(
                DesktopUI.label(this, "PS2 Manager · ${Cfg.getString("ps2_type", "SLIM")} ${Cfg.getString("ps2_model", "SCPH-9000x")}", sizeSp = 10f, colorKey = "text_muted", typeface = DesktopUI.FONT_SEMIBOLD, singleLine = true),
                LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            )
            studioBar.addView(
                DesktopUI.button(this, "Beta", fgKey = "card_base", textColorHex = Cfg.getColorHex("text_main"), heightDp = 24, widthDp = 56, fontSizeSp = 9.5f, hasBorder = true) {
                    SoundFx.playClick()
                    BetaOptionsDialog.show(this, this)
                }
            )
            rightColumn.addView(studioBar, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
            val topSep = View(this).apply { setBackgroundColor(Cfg.getColorInt("border")) }
            rightColumn.addView(topSep, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, DesktopUI.dp(this, 1)))
        }

        contentWrapper = FrameLayout(this)
        val padH = if (isCompact) 14 else 20
        val padV = if (isCompact) 10 else 14
        contentHost = FrameLayout(this).apply {
            setPadding(DesktopUI.dp(this@MainActivity, padH), DesktopUI.dp(this@MainActivity, padV), DesktopUI.dp(this@MainActivity, padH), DesktopUI.dp(this@MainActivity, padV))
        }
        contentWrapper.addView(contentHost, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))

        // Small, slightly invisible white arrow ("setinha pequena e um pouco invisivel branca")
        // Clicking it expands the selected tool tab across the entire screen; clicking again restores the left sidebar.
        btnExpandArrow = TextView(this).apply {
            text = if (sidebarCollapsed) "›" else "‹"
            DesktopUI.applyCalibratedTextSize(this, 13f)
            setTextColor(Color.argb(105, 255, 255, 255)) // subtle semi-transparent white
            typeface = DesktopUI.FONT_BOLD
            gravity = Gravity.CENTER
            background = DesktopUI.roundedBg(
                this@MainActivity,
                fillColor = Color.argb(28, 255, 255, 255),
                radiusDp = 6f,
                strokeWidthDp = 1,
                strokeColor = Color.argb(42, 255, 255, 255)
            )
            setOnClickListener {
                SoundFx.playClick()
                toggleSidebarExpand()
            }
        }
        val arrowLp = FrameLayout.LayoutParams(DesktopUI.dp(this, 18), DesktopUI.dp(this, 36)).apply {
            gravity = Gravity.START or Gravity.CENTER_VERTICAL
            marginStart = DesktopUI.dp(this@MainActivity, 2)
        }
        contentWrapper.addView(btnExpandArrow, arrowLp)

        rightColumn.addView(contentWrapper, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        mainWindowRow.addView(rightColumn, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 1f))

        if (oldKey in navMoreKeys) {
            enterMoreTools(playSnd = false)
            showPage(oldKey, playSnd = false)
        } else {
            populateNavColumn(more = false)
            showPage(if (oldKey == "settings" || oldKey in navMainKeys) oldKey else "dash", playSnd = false)
        }

        syncSnowOverlayState()
        newsOverlay?.bringToFront()
        patchOverlay?.bringToFront()
        blockOverlay?.bringToFront()
    }

    private fun toggleSidebarExpand() {
        sidebarCollapsed = !sidebarCollapsed
        sidebarContainer.visibility = if (sidebarCollapsed) View.GONE else View.VISIBLE
        btnExpandArrow.text = if (sidebarCollapsed) "›" else "‹"
        btnExpandArrow.setTextColor(Color.argb(if (sidebarCollapsed) 140 else 105, 255, 255, 255))
    }

    private fun populateNavColumn(more: Boolean) {
        inMoreTools = false
        val col = navItemsCol ?: return
        col.removeAllViews()
        lblSecHeader?.visibility = View.GONE

        val groups = listOf(
            t("nav_sec_main") to listOf("dash", "games", "iso_dl"),
            t("nav_sec_install") to listOf("install", "archive_install", "usb"),
            t("nav_sec_media") to listOf("opl_cfg", "art", "mc", "cheats", "apps"),
            t("nav_sec_disk") to listOf("test", "iso", "patcher", "pops", "burn", "rip_disc", "disk_ops", "apa")
        )
        for ((gIdx, pair) in groups.withIndex()) {
            val (secLbl, keys) = pair
            col.addView(
                DesktopUI.label(this, secLbl, sizeSp = 9.5f, colorKey = "text_muted", typeface = DesktopUI.FONT_SEMIBOLD).apply {
                    setPadding(
                        DesktopUI.dp(this@MainActivity, 6),
                        DesktopUI.dp(this@MainActivity, if (gIdx > 0) 8 else 2),
                        DesktopUI.dp(this@MainActivity, 6),
                        DesktopUI.dp(this@MainActivity, 3)
                    )
                }
            )
            for (k in keys) {
                navBtns[k]?.let { b ->
                    col.addView(b, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        bottomMargin = DesktopUI.dp(this@MainActivity, 2)
                    })
                }
            }
        }
    }

    private fun enterMoreTools(playSnd: Boolean = true) {
        if (playSnd) SoundFx.playTab()
        populateNavColumn(more = true)
        if (playSnd) {
            showPage(navMoreKeys.first(), playSnd = false)
        }
    }

    private fun exitMoreTools() {
        SoundFx.playTab()
        populateNavColumn(more = false)
        showPage("dash", playSnd = false)
    }

    private fun getOrCreatePage(key: String): View {
        val resolved = if (key == "single_install") "install" else key
        return pageCache.getOrPut(resolved) {
            when (resolved) {
                "dash" -> DashboardPageView(this, this)
                "games" -> GamesPageView(this, this)
                "iso_dl" -> IsoBrowserPageView(this, this)
                "install" -> UnifiedInstallPageView(this, this)
                "archive_install" -> ArchiveInstallPageView(this, this)
                "usb" -> UsbOptimizerPageView(this, this)
                "opl_cfg" -> OplConfigPageView(this, this)
                "art" -> ArtScraperV2PageView(this, this)
                "mc" -> MemoryCardPageView(this, this)
                "test" -> EmulatorTestPageView(this, this)
                "iso" -> IsoStudioPageView(this, this)
                "patcher" -> IsoPatcherV2PageView(this, this)
                "pops" -> PopStarterPageView(this, this)
                "burn" -> DvdBurnerPageView(this, this)
                "rip_disc" -> OpticalDiscPageView(this, this)
                "disk_ops" -> DiskOpsPageView(this, this)
                "cheats" -> CheatManagerPageView(this, this)
                "apps" -> AppsManagerPageView(this, this)
                "apa" -> ApaPageView(this, this)
                "settings" -> SettingsPageView(this, this)
                else -> DashboardPageView(this, this)
            }
        }
    }

    fun getInstantiatedPage(key: String): View? = pageCache[key]

    fun beginTabTask(tabKey: String) {
        if (tabKey.isBlank()) return
        synchronized(tabBusyCounts) {
            tabBusyCounts[tabKey] = (tabBusyCounts[tabKey] ?: 0) + 1
        }
    }

    fun endTabTask(tabKey: String) {
        if (tabKey.isBlank()) return
        val rem: Int
        synchronized(tabBusyCounts) {
            rem = ((tabBusyCounts[tabKey] ?: 0) - 1).coerceAtLeast(0)
            tabBusyCounts[tabKey] = rem
        }
        if (rem == 0) {
            mainHandler.postDelayed({ onTabIdleCheck(tabKey) }, 120L)
        }
    }

    fun isTabBusy(tabKey: String): Boolean {
        if (tabKey.isBlank()) return false
        synchronized(tabBusyCounts) {
            if ((tabBusyCounts[tabKey] ?: 0) > 0) return true
        }
        if (tabKey == "iso_dl" && activeDownloads > 0) return true
        if ((tabKey == "install" || tabKey == "archive_install") && TransferLockManager.isBusy()) return true
        return false
    }

    fun onTabIdleCheck(tabKey: String) {
        if (isFinishing || isDestroyed) return
        if (isTabBusy(tabKey)) return
        if (disabledTabs.contains(tabKey)) {
            tabGraceSet.remove(tabKey)
            if (curKey == tabKey && !showingMaint) {
                refreshCurrentTabMaintenance()
            }
        }
    }

    private fun shouldShowMaintenance(navKey: String): Boolean {
        if (navKey.isBlank() || !disabledTabs.contains(navKey)) return false
        if (isTabBusy(navKey)) return false
        if (tabGraceSet.contains(navKey)) return false
        return true
    }

    private fun ensureMaintView(): TabMaintenanceOverlayView {
        val cur = maintView
        if (cur != null) return cur
        val created = TabMaintenanceOverlayView(this)
        maintView = created
        return created
    }

    private fun refreshCurrentTabMaintenance() {
        if (!::contentHost.isInitialized || curKey.isBlank()) return
        val want = shouldShowMaintenance(curKey)
        if (want && !showingMaint) {
            contentHost.removeAllViews()
            curPageView = null
            showingMaint = true
            val mv = ensureMaintView()
            val lbl = navBtns[curKey]?.text?.toString()?.trim() ?: curKey
            mv.setTabTitle(lbl)
            contentHost.addView(mv, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        } else if (!want && showingMaint) {
            contentHost.removeAllViews()
            showingMaint = false
            val targetView = getOrCreatePage(curKey)
            curPageView = targetView
            contentHost.addView(targetView, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
            (targetView as? RefreshablePage)?.refresh()
        }
    }

    private fun syncLibraryAsync() {
        if (libSyncing) return
        libSyncing = true
        Thread({
            try {
                val before = library.games.size
                library.syncDrives(force = false)
                if (library.games.size != before) {
                    mainHandler.post { if (!isFinishing && !isDestroyed) refreshAllPages() }
                }
            } catch (_: Exception) {
            } finally {
                libSyncing = false
            }
        }, "PS2Manager-LibSync").start()
    }

    fun showPage(key: String, playSnd: Boolean = true) {
        val navKey = if (key == "single_install") "install" else key

        if (curKey.isNotEmpty() && curKey != navKey) {
            tabGraceSet.remove(curKey)
        }

        val wantMaint = shouldShowMaintenance(navKey)
        val targetView = if (!wantMaint) {
            val v = getOrCreatePage(navKey)
            if (curPageView === v && !showingMaint) return
            v
        } else {
            if (curKey == navKey && showingMaint) return
            null
        }

        if (playSnd) SoundFx.playTab()
        syncLibraryAsync()

        // Smoothness optimization: update ONLY the previous and new active nav buttons
        val prevNav = activeNavKey
        if (prevNav != null && prevNav != navKey) {
            navBtns[prevNav]?.let { oldBtn ->
                oldBtn.setTextColor(Cfg.getColorInt("text_muted"))
                oldBtn.background = DesktopUI.roundedBg(this, fillColor = Color.TRANSPARENT, radiusDp = Cfg.getRadiusDp("button"))
            }
        }
        navBtns[navKey]?.let { newBtn ->
            newBtn.setTextColor(Color.WHITE)
            newBtn.background = DesktopUI.roundedBg(this, fillColor = Cfg.getColorInt("accent"), radiusDp = Cfg.getRadiusDp("button"))
        }
        activeNavKey = navKey

        curKey = navKey
        SysLogger.setActiveTab(navKey)
        TelemetryManager.onTabChange(navKey)
        syncSnowOverlayState()

        contentHost.removeAllViews()
        if (wantMaint || targetView == null) {
            curPageView = null
            showingMaint = true
            val mv = ensureMaintView()
            val lbl = navBtns[navKey]?.text?.toString()?.trim() ?: navKey
            mv.setTabTitle(lbl)
            contentHost.addView(mv, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
            return
        }

        showingMaint = false
        curPageView = targetView
        (targetView as? RefreshablePage)?.refresh()
        contentHost.addView(targetView, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))

        if (!Cfg.isPotato() && Cfg.getBoolean("animations", true) && targetView !is IsoBrowserPageView) {
            val style = Cfg.getString("anim_style", "Slide")
            targetView.alpha = 0.85f
            when (style) {
                "Slide" -> {
                    targetView.translationX = DesktopUI.dpF(this, 22f)
                    targetView.translationY = 0f
                    targetView.scaleX = 1f
                    targetView.scaleY = 1f
                    targetView.animate().translationX(0f).alpha(1f).setDuration(110L).start()
                }
                "Rise" -> {
                    targetView.translationX = 0f
                    targetView.translationY = DesktopUI.dpF(this, 18f)
                    targetView.scaleX = 1f
                    targetView.scaleY = 1f
                    targetView.animate().translationY(0f).alpha(1f).setDuration(110L).start()
                }
                "Zoom" -> {
                    targetView.translationX = 0f
                    targetView.translationY = 0f
                    targetView.scaleX = 0.96f
                    targetView.scaleY = 0.96f
                    targetView.animate().scaleX(1f).scaleY(1f).alpha(1f).setDuration(110L).start()
                }
                else -> {
                    targetView.translationX = DesktopUI.dpF(this, 10f)
                    targetView.animate().translationX(0f).alpha(1f).setDuration(55L).start()
                }
            }
        }
    }

    fun updateSidebarStatus(usbCount: Int) {
        val lbl = sbUsbLbl ?: return
        lbl.setTextColor(Cfg.getColorInt(if (usbCount > 0) "success" else "text_muted"))
        if (usbCount > 0) {
            val mp = DriveManager.getPrimaryUsbMountpoint()
            val tag = if (!mp.isNullOrEmpty()) " (${File(mp).name})" else ""
            lbl.text = "● USB: $usbCount online$tag"
        } else {
            lbl.text = "○ USB: offline"
        }
        sbDpiLbl?.text = "◈ ${DesktopUI.deviceProfileLabel}"
    }

    fun refreshAllPages() {
        for (v in pageCache.values) {
            (v as? RefreshablePage)?.refresh()
        }
    }

    fun notifyToast(message: String, kind: String = "info") {
        DesktopUI.showNotification(rootStack, message, kind)
    }

    private fun applyUsbCount(c: Int) {
        updateSidebarStatus(c)
        if (lastUsbCount != -1 && c != lastUsbCount) {
            SoundFx.playUsb(connected = (c > lastUsbCount))
            if (c > lastUsbCount) {
                val usbMp = DriveManager.getPrimaryUsbMountpoint()
                if (!usbMp.isNullOrEmpty()) {
                    // Prepare & read standard OPL folders directly on the Pendrive
                    for (sub in listOf("DVD", "CD", "ART", "CFG", "VMC", "CHT", "APPS", "THM", "POPS")) {
                        try { File(usbMp, sub).mkdirs() } catch (_: Exception) {}
                    }
                    val st = DriveManager.inspectOplStorage(usbMp)
                    val dvdCnt = st.folderCounts["DVD"] ?: 0
                    val cdCnt = st.folderCounts["CD"] ?: 0
                    val cfgCnt = st.folderCounts["CFG"] ?: 0
                    notifyToast(
                        "${t("notif_usb_connected")} (${File(usbMp).name} • DVD:$dvdCnt CD:$cdCnt CFG:$cfgCnt)",
                        "success"
                    )
                } else {
                    notifyToast(t("notif_usb_connected"), "info")
                }
            }
            library.syncDrives(force = true)
            refreshAllPages()
        } else if (lastUsbCount == -1 && c > 0) {
            val usbMp = DriveManager.getPrimaryUsbMountpoint()
            if (!usbMp.isNullOrEmpty()) {
                for (sub in listOf("DVD", "CD", "ART", "CFG", "VMC", "CHT", "APPS", "THM", "POPS")) {
                    try { File(usbMp, sub).mkdirs() } catch (_: Exception) {}
                }
            }
            library.syncDrives(force = true)
            refreshAllPages()
        }
        lastUsbCount = c
    }

    private fun registerUsbReceivers() {
        if (receiversRegistered) return
        try {
            val usbFilter = IntentFilter().apply {
                addAction(UsbManager.ACTION_USB_DEVICE_ATTACHED)
                addAction(UsbManager.ACTION_USB_DEVICE_DETACHED)
            }
            val mediaFilter = IntentFilter().apply {
                addAction(Intent.ACTION_MEDIA_MOUNTED)
                addAction(Intent.ACTION_MEDIA_UNMOUNTED)
                addAction(Intent.ACTION_MEDIA_EJECT)
                addAction(Intent.ACTION_MEDIA_REMOVED)
                addDataScheme("file")
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                registerReceiver(usbHardwareReceiver, usbFilter, Context.RECEIVER_NOT_EXPORTED)
                registerReceiver(usbHardwareReceiver, mediaFilter, Context.RECEIVER_NOT_EXPORTED)
            } else {
                registerReceiver(usbHardwareReceiver, usbFilter)
                registerReceiver(usbHardwareReceiver, mediaFilter)
            }
            receiversRegistered = true
        } catch (_: Exception) {
        }
    }

    fun launchSystemStoragePicker(
        mode: FileDialogMode,
        title: String,
        extensions: List<String> = emptyList(),
        initialDir: String? = null,
        defaultFileName: String = "",
        onPicked: (String) -> Unit
    ) {
        pendingStorageMode = mode
        pendingStorageExts = extensions.map { it.lowercase(Locale.US).trimStart('.') }
        pendingStorageInitialDir = (initialDir ?: "").ifEmpty { DriveManager.getPreferredOplRoot() }
        pendingStorageDefaultName = defaultFileName
        pendingStorageCallback = onPicked

        try {
            when (mode) {
                FileDialogMode.OPEN_FOLDER -> {
                    val intent = Intent(Intent.ACTION_OPEN_DOCUMENT_TREE).apply {
                        addFlags(
                            Intent.FLAG_GRANT_READ_URI_PERMISSION
                                or Intent.FLAG_GRANT_WRITE_URI_PERMISSION
                                or Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION
                                or Intent.FLAG_GRANT_PREFIX_URI_PERMISSION
                        )
                        applyInitialUriHint(this, pendingStorageInitialDir)
                    }
                    @Suppress("DEPRECATION")
                    startActivityForResult(Intent.createChooser(intent, title), REQ_SYS_OPEN_FOLDER)
                }
                FileDialogMode.SAVE_FILE -> {
                    val defName = defaultFileName.ifEmpty {
                        val ext = pendingStorageExts.firstOrNull() ?: "iso"
                        "output.$ext"
                    }
                    val intent = Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
                        addCategory(Intent.CATEGORY_OPENABLE)
                        type = resolveMimeForExtensions(pendingStorageExts)
                        putExtra(Intent.EXTRA_TITLE, defName)
                        applyInitialUriHint(this, pendingStorageInitialDir)
                    }
                    @Suppress("DEPRECATION")
                    startActivityForResult(Intent.createChooser(intent, title), REQ_SYS_SAVE_FILE)
                }
                FileDialogMode.OPEN_FILE -> {
                    val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                        addCategory(Intent.CATEGORY_OPENABLE)
                        type = "*/*"
                        applyInitialUriHint(this, pendingStorageInitialDir)
                    }
                    val getContentAlt = Intent(Intent.ACTION_GET_CONTENT).apply {
                        addCategory(Intent.CATEGORY_OPENABLE)
                        type = "*/*"
                    }
                    val chooser = Intent.createChooser(intent, title).apply {
                        putExtra(Intent.EXTRA_INITIAL_INTENTS, arrayOf(getContentAlt))
                    }
                    @Suppress("DEPRECATION")
                    startActivityForResult(chooser, REQ_SYS_OPEN_FILE)
                }
            }
        } catch (e: Exception) {
            // Fallback to basic ACTION_GET_CONTENT if a customized Android ROM lacks DocumentsUI
            try {
                val fallback = Intent(Intent.ACTION_GET_CONTENT).apply {
                    addCategory(Intent.CATEGORY_OPENABLE)
                    type = "*/*"
                }
                @Suppress("DEPRECATION")
                startActivityForResult(
                    Intent.createChooser(fallback, title),
                    if (mode == FileDialogMode.OPEN_FOLDER) REQ_SYS_OPEN_FOLDER else REQ_SYS_OPEN_FILE
                )
            } catch (_: Exception) {
                SoundFx.playError()
            }
        }
    }

    private fun applyInitialUriHint(intent: Intent, dirPath: String) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O || dirPath.isEmpty()) return
        try {
            val clean = dirPath.trimEnd('/')
            val usbMp = DriveManager.getPrimaryUsbMountpoint()
            val docId = if (!usbMp.isNullOrEmpty() && clean.startsWith(usbMp)) {
                val uuid = File(usbMp).name
                val rel = clean.removePrefix(usbMp).trimStart('/')
                if (rel.isEmpty()) "$uuid:" else "$uuid:$rel"
            } else {
                val extRoot = Environment.getExternalStorageDirectory().absolutePath.trimEnd('/')
                if (clean.startsWith(extRoot)) {
                    val rel = clean.removePrefix(extRoot).trimStart('/')
                    if (rel.isEmpty()) "primary:" else "primary:$rel"
                } else return
            }
            val initUri = DocumentsContract.buildDocumentUri("com.android.externalstorage.documents", docId)
            intent.putExtra(DocumentsContract.EXTRA_INITIAL_URI, initUri)
        } catch (_: Exception) {
        }
    }

    private fun resolveMimeForExtensions(exts: List<String>): String {
        val first = exts.firstOrNull()?.lowercase(Locale.US) ?: return "application/octet-stream"
        return when (first) {
            "png" -> "image/png"
            "jpg", "jpeg" -> "image/jpeg"
            "cfg", "cht", "txt", "log" -> "text/plain"
            else -> "application/octet-stream"
        }
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        @Suppress("DEPRECATION")
        super.onActivityResult(requestCode, resultCode, data)
        if (resultCode != Activity.RESULT_OK || data == null) return
        val uri = data.data ?: return
        val cb = pendingStorageCallback ?: return
        pendingStorageCallback = null

        try {
            val takeFlags = data.flags and (Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
            if (takeFlags != 0) {
                contentResolver.takePersistableUriPermission(uri, takeFlags)
            }
        } catch (_: Exception) {
        }

        when (requestCode) {
            REQ_SYS_OPEN_FOLDER -> {
                val path = StorageUriResolver.resolveTreeUriToPath(this, uri)
                    ?: StorageUriResolver.resolveFileUriToPath(this, uri, copyFallbackForRead = false)
                    ?: pendingStorageInitialDir.ifEmpty { DriveManager.getPreferredOplRoot() }
                SoundFx.playSuccess()
                cb(path)
            }
            REQ_SYS_SAVE_FILE -> {
                val defName = pendingStorageDefaultName.ifEmpty { "output.iso" }
                val baseDir = pendingStorageInitialDir.ifEmpty { DriveManager.getPreferredOplRoot() }
                val path = StorageUriResolver.resolveFileUriToPath(this, uri, copyFallbackForRead = false)
                    ?: File(baseDir, defName).absolutePath
                SoundFx.playSuccess()
                cb(path)
            }
            REQ_SYS_OPEN_FILE -> {
                val path = StorageUriResolver.resolveFileUriToPath(this, uri, copyFallbackForRead = true) ?: return
                if (pendingStorageMode == FileDialogMode.OPEN_FOLDER) {
                    val fObj = File(path)
                    val dir = if (fObj.isDirectory) fObj.absolutePath else (fObj.parent ?: path)
                    SoundFx.playSuccess()
                    cb(dir)
                } else {
                    SoundFx.playSuccess()
                    cb(path)
                }
            }
        }
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        DesktopUI.calibrate(this)
        hideSystemBars()
        if (setupView == null && bootPatchOverlay == null) {
            rebuildFullUi()
        }
    }

    fun showPatchOverlayNow(pMeta: RemotePatchMeta) {
        if (isFinishing || isDestroyed || !::rootStack.isInitialized) return
        val existing = patchOverlay
        if (existing != null && existing.isDownloading) {
            existing.bringToFront()
            return
        }
        if (existing != null) {
            rootStack.removeView(existing)
            patchOverlay = null
        }
        val dismissCb = {
            patchOverlay?.let { rootStack.removeView(it) }
            patchOverlay = null
        }
        SoundFx.playWarning()
        val ov = MandatoryPatchOverlayView(this, this, pMeta, onDeclinedForSession = dismissCb)
        patchOverlay = ov
        rootStack.addView(ov, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        ov.bringToFront()
        blockOverlay?.bringToFront()
    }

    fun forceCloseApp() {
        RemoteControlManager.stop()
        TelemetryManager.shutdown()
        mainHandler.postDelayed({
            try {
                finishAffinity()
            } catch (_: Exception) {
                finish()
            }
        }, 280L)
    }

    private fun applyRemoteState(state: EffectiveRemoteState) {
        if (isFinishing || isDestroyed || !::rootStack.isInitialized) return

        // 1. App Block (highest priority)
        val blk = state.block
        if (blk != null) {
            newsOverlay?.let { rootStack.removeView(it); newsOverlay = null }
            val existing = blockOverlay
            if (existing == null) {
                SoundFx.playError()
                val ov = AppBlockedOverlayView(this, this, blk.message)
                blockOverlay = ov
                rootStack.addView(ov, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
                ov.bringToFront()
            } else {
                existing.updateMessage(blk.message)
                existing.bringToFront()
            }
        } else {
            blockOverlay?.let { rootStack.removeView(it); blockOverlay = null }
        }

        // 2. Patch Prompt (transparent glass backdrop, optional with critical-fix confirm; skipped while boot auto-patch or Setup runs)
        val pMeta = state.patch
        if (pMeta != null && pMeta.id > 0 && bootPatchOverlay == null && setupView == null) {
            newsOverlay?.let { rootStack.removeView(it); newsOverlay = null }
            val existing = patchOverlay
            val dismissCb = {
                patchOverlay?.let { rootStack.removeView(it) }
                patchOverlay = null
            }
            if (existing == null) {
                SoundFx.playWarning()
                val ov = MandatoryPatchOverlayView(this, this, pMeta, onDeclinedForSession = dismissCb)
                patchOverlay = ov
                rootStack.addView(ov, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
                ov.bringToFront()
            } else if (existing.patchMeta.id != pMeta.id && !existing.isDownloading) {
                rootStack.removeView(existing)
                val ov = MandatoryPatchOverlayView(this, this, pMeta, onDeclinedForSession = dismissCb)
                patchOverlay = ov
                rootStack.addView(ov, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
                ov.bringToFront()
            }
            blockOverlay?.bringToFront()
        } else {
            val existing = patchOverlay
            if (existing != null && !existing.isDownloading) {
                rootStack.removeView(existing)
                patchOverlay = null
            }
        }

        // 3. Notices (instant show & instant dismiss when cleared remotely)
        val notice = state.notice
        if (notice == null) {
            newsOverlay?.let { rootStack.removeView(it); newsOverlay = null }
        } else if (setupView == null && blockOverlay == null && patchOverlay == null) {
            if (RemoteNoticeClient.claimDispatch(notice)) {
                showRemoteNews(notice)
            }
        }

        // 4. Per-Tab Maintenance (never kicks user out of active or busy tab!)
        val newDisabled = state.disabledTabs
        val newlyDisabled = newDisabled - disabledTabs
        val reEnabled = disabledTabs - newDisabled
        for (tk in reEnabled) tabGraceSet.remove(tk)
        if (curKey.isNotEmpty() && newlyDisabled.contains(curKey) && !showingMaint) {
            tabGraceSet.add(curKey)
        }
        disabledTabs = newDisabled
        refreshCurrentTabMaintenance()
        syncSnowOverlayState()
    }

    override fun onDestroy() {
        super.onDestroy()
        snowOverlay?.stop()
        mainHandler.removeCallbacksAndMessages(null)
        RemoteControlManager.stop()
        TelemetryManager.shutdown()
        if (receiversRegistered) {
            try { unregisterReceiver(usbHardwareReceiver) } catch (_: Exception) {}
            receiversRegistered = false
        }
    }

    private fun checkInterruptedTransfer() {
        if (TransferLockManager.hasInterruptedLock()) {
            SoundFx.playWarning()
            DesktopUI.msgBoxConfirm(
                this,
                t("recovery_title"),
                t("recovery_msg"),
                onYes = {
                    TransferLockManager.clearLock()
                    showPage("install")
                },
                onNo = {
                    TransferLockManager.clearLock()
                }
            )
        }
    }

    private fun checkRemoteNews() {
        if (setupView != null) return
        RemoteControlManager.latestState?.let { applyRemoteState(it) }
        if (!newsChecked) {
            newsChecked = true
            RemoteNoticeClient.fetchAsync { notice -> showRemoteNews(notice) }
        }
    }

    private fun showRemoteNews(notice: RemoteNotice) {
        if (setupView != null) return
        val existing = newsOverlay
        if (existing != null) {
            if (existing.newsId == notice.id) return
            rootStack.removeView(existing)
            newsOverlay = null
        }
        val modal = NewsOverlayView(this, notice) {
            newsOverlay?.let { rootStack.removeView(it) }
            newsOverlay = null
        }
        newsOverlay = modal
        rootStack.addView(modal, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        modal.bringToFront()
    }

    fun launchEmulatorForIso(isoPath: String) {
        val f = File(isoPath)
        if (!f.exists()) {
            SoundFx.playError()
            DesktopUI.msgBoxError(this, t("error"), "Game ISO file not found:\n$isoPath")
            return
        }
        val knownPackages = listOf(
            "xyz.aethersx2.android",
            "xyz.aethersx2.custom",
            "com.virtualapplications.play",
            "org.purei.play"
        )
        for (pkg in knownPackages) {
            val launchIntent = packageManager.getLaunchIntentForPackage(pkg)
            if (launchIntent != null) {
                try {
                    startActivity(launchIntent)
                    notifyToast("Launched PS2 Emulator ($pkg)", "success")
                    return
                } catch (_: Exception) {
                }
            }
        }
        DesktopUI.msgBoxInfo(
            this,
            "PS2 Emulator",
            "ISO verified ready:\n${f.name} (${GameAnalyzer.extractGameId(isoPath)})\n\nInstall AetherSX2 or NetherSX2 on your Android device to boot this ISO directly."
        )
    }

    override fun onResume() {
        super.onResume()
        DesktopUI.calibrate(this)
        sbDpiLbl?.text = "◈ ${DesktopUI.deviceProfileLabel}"
        hideSystemBars()
        SoundFx.syncFromConfig()
        mainHandler.postDelayed({ SoundFx.playStartup() }, 180L)
        TelemetryManager.onAppResume()
        syncSnowOverlayState()
        if (!TransferLockManager.isBusy()) {
            Thread {
                val cnt = DriveManager.getRemovableCount(force = true)
                mainHandler.post { applyUsbCount(cnt) }
            }.start()
        }
    }

    override fun onPause() {
        super.onPause()
        snowOverlay?.setPaused(true)
        SoundFx.pauseBgm()
        TelemetryManager.onAppPauseOrStop()
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        if (blockOverlay != null) {
            forceCloseApp()
            return
        }
        if (patchOverlay != null) {
            if (patchOverlay?.isDownloading == true) {
                SoundFx.playError()
                DesktopUI.msgBoxInfo(this, t("warning"), t("msg_download_warn"))
            }
            return
        }
        if (activeDownloads > 0) {
            SoundFx.playError()
            DesktopUI.msgBoxInfo(this, t("warning"), t("msg_download_warn"))
            return
        }
        if (TransferLockManager.isBusy()) {
            SoundFx.playError()
            DesktopUI.msgBoxInfo(this, t("warning"), t("msg_corruption_warn"))
            return
        }
        if (sidebarCollapsed) {
            toggleSidebarExpand()
            return
        }
        if (inMoreTools) {
            exitMoreTools()
            return
        }
        SoundFx.playClose()
        @Suppress("DEPRECATION")
        super.onBackPressed()
    }
}
