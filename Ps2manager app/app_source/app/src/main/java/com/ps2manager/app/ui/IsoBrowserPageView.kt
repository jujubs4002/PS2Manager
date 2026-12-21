package com.ps2manager.app.ui

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.net.Uri
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.View
import android.view.inputmethod.EditorInfo
import android.webkit.CookieManager
import android.webkit.URLUtil
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import com.ps2manager.app.MainActivity
import com.ps2manager.app.core.Cfg
import com.ps2manager.app.core.SoundFx
import com.ps2manager.app.core.formatSize
import com.ps2manager.app.core.t
import com.ps2manager.app.workers.DriveManager
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger

@SuppressLint("SetJavaScriptEnabled")
class IsoBrowserPageView(context: Context, private val app: MainActivity) : LinearLayout(context), RefreshablePage {
    companion object {
        const val ROMSFUN_HOME = "https://romsfun.com/roms/playstation-2/"
        const val ROMSFUN_PREFIX = "https://romsfun.com"
        const val ROMSFUN_WWW_PREFIX = "https://www.romsfun.com"
        private val ARCHIVE_EXTS = listOf(".zip", ".7z", ".rar", ".iso", ".zso", ".chd", ".bin", ".cue", ".gz", ".xz")

        fun isAllowedRomsfunUrl(url: String?): Boolean {
            val u = (url ?: "").trim()
            if (u.isEmpty()) return false
            val low = u.lowercase(Locale.US)
            return low == ROMSFUN_PREFIX
                || low.startsWith("$ROMSFUN_PREFIX/")
                || low.startsWith("$ROMSFUN_PREFIX?")
                || low == ROMSFUN_WWW_PREFIX
                || low.startsWith("$ROMSFUN_WWW_PREFIX/")
                || low.startsWith("$ROMSFUN_WWW_PREFIX?")
        }

        fun isDownloadFileUrl(url: String?): Boolean {
            val u = (url ?: "").trim().lowercase(Locale.US)
            if (!u.startsWith("http://") && !u.startsWith("https://")) return false
            val parsed = try { Uri.parse(u) } catch (_: Exception) { null }
            val host = (parsed?.host ?: "").lowercase(Locale.US)
            val path = (parsed?.path ?: "").lowercase(Locale.US)
            if (ARCHIVE_EXTS.any { path.endsWith(it) }) return true
            if (host.endsWith(".romsfun.com") || host == "romsfun.com") return true
            return false
        }
    }

    private data class ActiveDl(
        val id: Int,
        val filename: String,
        val cancelFlag: AtomicBoolean,
        @Volatile var recv: Long = 0L,
        @Volatile var total: Long = 0L
    )

    private data class DlRowUi(
        val container: LinearLayout,
        val lblInfo: TextView,
        val lblStats: TextView,
        val prog: DesktopUI.CtkProgressBar
    )

    private val mainHandler = Handler(Looper.getMainLooper())
    private val entUrl: EditText
    private val progLoad: DesktopUI.CtkProgressBar
    private val webView: WebView
    private lateinit var errorOverlay: LinearLayout
    private lateinit var lblErrorMsg: TextView
    private val guardOverlay: FrameLayout
    private val lblGuard: TextView
    private val dlBar: LinearLayout
    private val dlListCol: LinearLayout

    private var guardActive = false
    private var guardRunnable: Runnable? = null
    private var initialized = false
    private val dlSeq = AtomicInteger(0)
    private val activeDls = ConcurrentHashMap<Int, ActiveDl>()
    private val dlRows = LinkedHashMap<Int, DlRowUi>()

    init {
        orientation = VERTICAL

        addView(
            DesktopUI.pageHeader(context, t("tab_iso_dl"), t("dl_sub"), badgeText = "romsfun.com"),
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 6)
            }
        )

        // Browser toolbar: <  >  ↻  ⌂  [ URL ]  Go
        val navBar = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card", orientation = HORIZONTAL).apply {
            gravity = Gravity.CENTER_VERTICAL
            setPadding(DesktopUI.dp(context, 6), DesktopUI.dp(context, 5), DesktopUI.dp(context, 6), DesktopUI.dp(context, 5))
        }

        fun navBtn(sym: String, accent: Boolean = false, onClick: () -> Unit): TextView {
            return DesktopUI.button(
                context,
                text = sym,
                fgKey = if (accent) "accent" else "bg_main",
                textColorHex = if (accent) "#FFFFFF" else Cfg.getColorHex("text_main"),
                heightDp = 28,
                widthDp = 32,
                fontSizeSp = 12f,
                hasBorder = !accent,
                onClick = onClick
            )
        }

        navBar.addView(navBtn("<") { goBack() }, LayoutParams(DesktopUI.dp(context, 32), LayoutParams.WRAP_CONTENT).apply { marginEnd = DesktopUI.dp(context, 3) })
        navBar.addView(navBtn(">") { goForward() }, LayoutParams(DesktopUI.dp(context, 32), LayoutParams.WRAP_CONTENT).apply { marginEnd = DesktopUI.dp(context, 3) })
        navBar.addView(navBtn("↻") { reloadPage() }, LayoutParams(DesktopUI.dp(context, 32), LayoutParams.WRAP_CONTENT).apply { marginEnd = DesktopUI.dp(context, 3) })
        navBar.addView(navBtn("⌂", accent = true) { goHome() }, LayoutParams(DesktopUI.dp(context, 34), LayoutParams.WRAP_CONTENT).apply { marginEnd = DesktopUI.dp(context, 6) })

        entUrl = DesktopUI.entry(context, initialText = ROMSFUN_HOME, heightDp = 28, bgKey = "bg_main", isMono = true).apply {
            imeOptions = EditorInfo.IME_ACTION_GO
            setOnEditorActionListener { _, actionId, _ ->
                if (actionId == EditorInfo.IME_ACTION_GO || actionId == EditorInfo.IME_ACTION_DONE) {
                    navigateFromBar()
                    true
                } else false
            }
        }
        navBar.addView(entUrl, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 6) })

        navBar.addView(
            DesktopUI.button(context, t("dl_go"), fgKey = "accent", heightDp = 28, widthDp = 46, fontSizeSp = 10.5f) {
                navigateFromBar()
            }
        )

        addView(navBar, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 6)
        })

        // Viewport container with Top Progress Bar + WebView + Error Overlay + Guard Overlay
        val viewShell = LinearLayout(context).apply {
            orientation = VERTICAL
            background = DesktopUI.roundedBg(context, Cfg.getColorInt("card_base"), radiusDp = Cfg.getRadiusDp("card"), strokeWidthDp = Cfg.getBorderWidthDp(), strokeColor = Cfg.getColorInt("border"))
            setPadding(DesktopUI.dp(context, 2), DesktopUI.dp(context, 2), DesktopUI.dp(context, 2), DesktopUI.dp(context, 2))
        }

        progLoad = DesktopUI.CtkProgressBar(context, colorKey = "accent", heightDp = 3).apply {
            visibility = View.GONE
        }
        viewShell.addView(progLoad, LayoutParams(LayoutParams.MATCH_PARENT, DesktopUI.dp(context, 3)))

        val viewFrame = FrameLayout(context)

        webView = WebView(context).apply {
            setBackgroundColor(Cfg.getColorInt("bg_main"))
            isFocusable = true
            isFocusableInTouchMode = true
            settings.apply {
                javaScriptEnabled = true
                domStorageEnabled = true
                databaseEnabled = true
                cacheMode = WebSettings.LOAD_DEFAULT
                allowFileAccess = true
                allowContentAccess = true
                loadWithOverviewMode = true
                useWideViewPort = true
                builtInZoomControls = true
                displayZoomControls = false
                setSupportMultipleWindows(false)
                javaScriptCanOpenWindowsAutomatically = false
                mediaPlaybackRequiresUserGesture = false
                mixedContentMode = WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE
                // Strip "; wv)" token so CDNs/sites treat this as a standard modern Chrome browser
                val defaultUa = userAgentString ?: ""
                val cleanUa = defaultUa
                    .replace("; wv)", ")")
                    .replace("Version/4.0 ", "")
                    .ifBlank {
                        "Mozilla/5.0 (Linux; Android 13; Mobile) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36"
                    }
                userAgentString = cleanUa
            }
            try {
                val cm = CookieManager.getInstance()
                cm.setAcceptCookie(true)
                cm.setAcceptThirdPartyCookies(this, true)
            } catch (_: Exception) {
            }
            webChromeClient = object : WebChromeClient() {
                override fun onProgressChanged(view: WebView?, newProgress: Int) {
                    mainHandler.post {
                        if (newProgress in 1..99) {
                            progLoad.visibility = View.VISIBLE
                            progLoad.set(newProgress / 100f)
                        } else {
                            progLoad.set(1f)
                            progLoad.visibility = View.GONE
                        }
                    }
                }
            }
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                    val u = request?.url?.toString() ?: return false
                    // Only enforce the domain guard on main-frame navigations; silently block third-party ad iframes
                    if (request.isForMainFrame == false) {
                        return !isAllowedRomsfunUrl(u)
                    }
                    return interceptMainFrameUrl(u)
                }

                @Deprecated("Deprecated in Java")
                override fun shouldOverrideUrlLoading(view: WebView?, url: String?): Boolean {
                    return interceptMainFrameUrl(url ?: "")
                }

                override fun onPageStarted(view: WebView?, url: String?, favicon: Bitmap?) {
                    val u = url ?: return
                    if (u == "about:blank" || u.startsWith("data:")) return
                    if (isAllowedRomsfunUrl(u)) {
                        if (::errorOverlay.isInitialized) errorOverlay.visibility = View.GONE
                        updateUrlBar(u)
                    } else if (!isDownloadFileUrl(u)) {
                        view?.stopLoading()
                        triggerSmartGuard()
                    }
                }

                override fun onPageFinished(view: WebView?, url: String?) {
                    mainHandler.post {
                        progLoad.visibility = View.GONE
                    }
                }

                override fun onReceivedError(view: WebView?, request: WebResourceRequest?, error: WebResourceError?) {
                    if (request?.isForMainFrame == true && !guardActive) {
                        val desc = try { error?.description?.toString() ?: "Network error" } catch (_: Exception) { "Network error" }
                        mainHandler.post {
                            progLoad.visibility = View.GONE
                            if (::lblErrorMsg.isInitialized) lblErrorMsg.text = "Erro ao carregar romsfun.com ($desc)"
                            if (::errorOverlay.isInitialized) errorOverlay.visibility = View.VISIBLE
                        }
                    }
                }
            }
            setDownloadListener { url, userAgent, contentDisposition, mimeType, contentLength ->
                startIntegratedDownload(url, userAgent, contentDisposition, mimeType, contentLength)
            }
        }
        viewFrame.addView(webView, FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))

        // Clean error/retry overlay (only shown if offline / DNS error)
        errorOverlay = LinearLayout(context).apply {
            orientation = VERTICAL
            gravity = Gravity.CENTER
            setBackgroundColor(Cfg.getColorInt("bg_main"))
            visibility = View.GONE
            setPadding(DesktopUI.dp(context, 24), DesktopUI.dp(context, 24), DesktopUI.dp(context, 24), DesktopUI.dp(context, 24))
        }
        lblErrorMsg = DesktopUI.label(context, "", sizeSp = 12f, colorKey = "text_muted").apply {
            gravity = Gravity.CENTER
        }
        errorOverlay.addView(lblErrorMsg, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 12)
        })
        errorOverlay.addView(
            DesktopUI.button(context, "↻  ${t("btn_refresh")}", fgKey = "accent", heightDp = 34, widthDp = 150) {
                SoundFx.playClick()
                errorOverlay.visibility = View.GONE
                webView.loadUrl(ROMSFUN_HOME)
            }
        )
        viewFrame.addView(errorOverlay, FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))

        // Guard Overlay: displays ONLY the localized "Você se acha esperto né?" message
        guardOverlay = FrameLayout(context).apply {
            setBackgroundColor(Cfg.getColorInt("bg_main"))
            visibility = View.GONE
            isClickable = true
        }
        lblGuard = DesktopUI.label(context, t("dl_smart_msg"), sizeSp = 20f, colorKey = "text_main", typeface = DesktopUI.FONT_SEMIBOLD).apply {
            gravity = Gravity.CENTER
            setPadding(DesktopUI.dp(context, 24), 0, DesktopUI.dp(context, 24), 0)
        }
        guardOverlay.addView(lblGuard, FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            gravity = Gravity.CENTER
        })
        viewFrame.addView(guardOverlay, FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))

        viewShell.addView(viewFrame, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        addView(viewShell, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))

        // Integrated bottom multi-download progress panel (hidden until a download starts)
        dlBar = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 10), DesktopUI.dp(context, 6), DesktopUI.dp(context, 10), DesktopUI.dp(context, 6))
            visibility = View.GONE
        }
        val dlScroll = ScrollView(context).apply {
            isVerticalScrollBarEnabled = true
        }
        dlListCol = LinearLayout(context).apply { orientation = VERTICAL }
        dlScroll.addView(dlListCol, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        dlBar.addView(dlScroll, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        addView(dlBar, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 6)
        })
    }

    override fun onAttachedToWindow() {
        super.onAttachedToWindow()
        webView.onResume()
        webView.resumeTimers()
        if (!initialized) {
            initialized = true
            webView.post {
                errorOverlay.visibility = View.GONE
                webView.loadUrl(ROMSFUN_HOME)
            }
        }
    }

    private fun interceptMainFrameUrl(u: String): Boolean {
        if (u.isEmpty() || u == "about:blank" || u.startsWith("data:")) return false
        if (isAllowedRomsfunUrl(u)) {
            errorOverlay.visibility = View.GONE
            updateUrlBar(u)
            return false
        }
        if (isDownloadFileUrl(u)) {
            return false
        }
        triggerSmartGuard()
        return true
    }

    private fun updateUrlBar(url: String) {
        mainHandler.post {
            if (!entUrl.hasFocus() && entUrl.text.toString() != url) {
                entUrl.setText(url)
            }
        }
    }

    private fun normalizeTypedUrl(raw: String): String {
        val s = raw.trim()
        if (s.isEmpty()) return ROMSFUN_HOME
        return if ("://" !in s) "https://$s" else s
    }

    private fun navigateFromBar() {
        SoundFx.playClick()
        entUrl.clearFocus()
        val u = normalizeTypedUrl(entUrl.text.toString())
        if (!isAllowedRomsfunUrl(u)) {
            triggerSmartGuard()
            return
        }
        cancelGuardIfAny()
        errorOverlay.visibility = View.GONE
        entUrl.setText(u)
        webView.loadUrl(u)
    }

    private fun goBack() {
        SoundFx.playClick()
        if (!guardActive && webView.canGoBack()) {
            errorOverlay.visibility = View.GONE
            webView.goBack()
        }
    }

    private fun goForward() {
        SoundFx.playClick()
        if (!guardActive && webView.canGoForward()) {
            errorOverlay.visibility = View.GONE
            webView.goForward()
        }
    }

    private fun reloadPage() {
        SoundFx.playClick()
        if (!guardActive) {
            errorOverlay.visibility = View.GONE
            if (webView.url.isNullOrBlank() || webView.url == "about:blank") {
                webView.loadUrl(ROMSFUN_HOME)
            } else {
                webView.reload()
            }
        }
    }

    private fun goHome() {
        SoundFx.playClick()
        cancelGuardIfAny()
        errorOverlay.visibility = View.GONE
        entUrl.setText(ROMSFUN_HOME)
        webView.loadUrl(ROMSFUN_HOME)
    }

    private fun cancelGuardIfAny() {
        guardRunnable?.let { mainHandler.removeCallbacks(it) }
        guardRunnable = null
        guardActive = false
        guardOverlay.visibility = View.GONE
        webView.visibility = View.VISIBLE
    }

    private fun triggerSmartGuard() {
        if (guardActive) return
        guardActive = true
        SoundFx.playWarning()
        mainHandler.post {
            webView.stopLoading()
            webView.loadUrl("about:blank")
            webView.visibility = View.INVISIBLE
            errorOverlay.visibility = View.GONE
            progLoad.visibility = View.GONE
            lblGuard.text = t("dl_smart_msg")
            guardOverlay.visibility = View.VISIBLE
            guardOverlay.bringToFront()
        }
        guardRunnable?.let { mainHandler.removeCallbacks(it) }
        val r = Runnable {
            guardActive = false
            guardOverlay.visibility = View.GONE
            webView.visibility = View.VISIBLE
            entUrl.setText(ROMSFUN_HOME)
            webView.loadUrl(ROMSFUN_HOME)
        }
        guardRunnable = r
        mainHandler.postDelayed(r, 3400L)
    }

    private fun resolveUniqueFile(dir: File, rawName: String): File {
        val candidate = File(dir, rawName)
        val inUse = activeDls.values.any { it.filename.equals(rawName, ignoreCase = true) }
        if (!candidate.exists() && !inUse) return candidate
        val dot = rawName.lastIndexOf('.')
        val stem = if (dot > 0) rawName.substring(0, dot) else rawName
        val ext = if (dot > 0) rawName.substring(dot) else ""
        for (i in 2..999) {
            val altName = "$stem ($i)$ext"
            val alt = File(dir, altName)
            val altBusy = activeDls.values.any { it.filename.equals(altName, ignoreCase = true) }
            if (!alt.exists() && !altBusy) return alt
        }
        return File(dir, "${stem}_${System.currentTimeMillis()}$ext")
    }

    private fun syncMultiDownloadUi() {
        val count = activeDls.size
        app.activeDownloads = count
        if (count == 0) {
            dlRows.clear()
            dlListCol.removeAllViews()
            dlBar.visibility = View.GONE
            app.onTabIdleCheck("iso_dl")
            return
        }
        // Remove finished rows
        val staleIds = dlRows.keys.filter { !activeDls.containsKey(it) }
        for (sid in staleIds) {
            dlRows.remove(sid)?.let { dlListCol.removeView(it.container) }
        }
        // Create or update active rows
        for (dl in activeDls.values.sortedBy { it.id }) {
            val row = dlRows.getOrPut(dl.id) {
                val wrap = LinearLayout(context).apply {
                    orientation = VERTICAL
                    setPadding(0, DesktopUI.dp(context, 2), 0, DesktopUI.dp(context, 4))
                }
                val top = LinearLayout(context).apply {
                    orientation = HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                }
                val info = DesktopUI.label(context, "${t("dl_downloading")} ${dl.filename}", sizeSp = 10f, colorKey = "text_main", typeface = DesktopUI.FONT_BOLD, singleLine = true)
                top.addView(info, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f))
                val stats = DesktopUI.label(context, "0 B", sizeSp = 9.5f, colorKey = "highlight", typeface = DesktopUI.FONT_MONO_BOLD, singleLine = true)
                top.addView(stats, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply {
                    marginStart = DesktopUI.dp(context, 6)
                    marginEnd = DesktopUI.dp(context, 6)
                })
                top.addView(
                    DesktopUI.button(context, "✕", fgKey = "danger", heightDp = 22, widthDp = 26, fontSizeSp = 10f) {
                        SoundFx.playClick()
                        dl.cancelFlag.set(true)
                    }
                )
                wrap.addView(top, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply {
                    bottomMargin = DesktopUI.dp(context, 3)
                })
                val pb = DesktopUI.CtkProgressBar(context, colorKey = "accent", heightDp = 5)
                wrap.addView(pb, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
                dlListCol.addView(wrap, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
                DlRowUi(wrap, info, stats, pb)
            }
            val recv = dl.recv
            val total = dl.total
            if (total > 0L) {
                val pct = (recv.toFloat() / total.toFloat()).coerceIn(0f, 1f)
                row.prog.set(pct)
                row.lblStats.text = "${formatSize(recv)} / ${formatSize(total)} (${(pct * 100).toInt()}%)"
            } else {
                row.prog.set(0.15f)
                row.lblStats.text = formatSize(recv)
            }
        }
        val maxH = DesktopUI.dp(context, 138)
        val lp = dlBar.layoutParams
        if (lp != null) {
            lp.height = if (count >= 3) maxH else LayoutParams.WRAP_CONTENT
            dlBar.layoutParams = lp
        }
        dlBar.visibility = View.VISIBLE
    }

    private fun startIntegratedDownload(
        dlUrl: String,
        userAgent: String?,
        contentDisposition: String?,
        mimeType: String?,
        contentLength: Long
    ) {
        val guessed = URLUtil.guessFileName(dlUrl, contentDisposition, mimeType)
            .replace(Regex("[<>:\"/\\\\|?*]"), "_")
            .ifBlank { "ps2_game_${System.currentTimeMillis()}.zip" }

        // Save directly to connected Pendrive (DVD folder for .iso/.zso or root) or Downloads folder
        val usbMp = DriveManager.getPrimaryUsbMountpoint()
        val destDir = if (!usbMp.isNullOrEmpty()) {
            val low = guessed.lowercase(Locale.US)
            if (low.endsWith(".iso") || low.endsWith(".zso")) {
                File(usbMp, "DVD").apply { mkdirs() }
            } else {
                File(usbMp).apply { mkdirs() }
            }
        } else {
            Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS).apply { mkdirs() }
        }
        val outFile = resolveUniqueFile(destDir, guessed)
        val finalName = outFile.name
        val dlId = dlSeq.incrementAndGet()
        val cancelFlag = AtomicBoolean(false)
        val dlEntry = ActiveDl(id = dlId, filename = finalName, cancelFlag = cancelFlag, recv = 0L, total = contentLength.coerceAtLeast(0L))
        activeDls[dlId] = dlEntry

        mainHandler.post { syncMultiDownloadUi() }

        val cookies = try { CookieManager.getInstance().getCookie(dlUrl) } catch (_: Exception) { null }

        Thread({
            var ok = false
            var conn: HttpURLConnection? = null
            try {
                conn = (URL(dlUrl).openConnection() as HttpURLConnection).apply {
                    instanceFollowRedirects = true
                    connectTimeout = 15000
                    readTimeout = 20000
                    if (!userAgent.isNullOrBlank()) setRequestProperty("User-Agent", userAgent)
                    if (!cookies.isNullOrBlank()) setRequestProperty("Cookie", cookies)
                    setRequestProperty("Referer", ROMSFUN_HOME)
                }
                val total = if (conn.contentLengthLong > 0L) conn.contentLengthLong else contentLength
                if (total > 0L) dlEntry.total = total
                val buf = ByteArray(256 * 1024)
                var recv = 0L
                var lastUi = 0L
                conn.inputStream.use { inp ->
                    FileOutputStream(outFile).use { out ->
                        while (!cancelFlag.get()) {
                            val r = inp.read(buf)
                            if (r == -1) {
                                ok = true
                                break
                            }
                            out.write(buf, 0, r)
                            recv += r
                            dlEntry.recv = recv
                            val now = System.currentTimeMillis()
                            if (now - lastUi >= 200L) {
                                lastUi = now
                                mainHandler.post { syncMultiDownloadUi() }
                            }
                        }
                    }
                }
            } catch (_: Exception) {
                ok = false
            } finally {
                try { conn?.disconnect() } catch (_: Exception) {}
                if (!ok && outFile.exists()) {
                    try { outFile.delete() } catch (_: Exception) {}
                }
                activeDls.remove(dlId)
                mainHandler.post {
                    syncMultiDownloadUi()
                    if (ok) {
                        SoundFx.playSuccess()
                        app.notifyToast("${t("dl_finished")} $finalName", "success")
                        app.library.syncDrives(force = true)
                    } else if (!cancelFlag.get()) {
                        SoundFx.playError()
                    }
                }
            }
        }, "PS2Manager-IsoDownload-$dlId").start()
    }

    override fun refresh() {
        lblGuard.text = t("dl_smart_msg")
        webView.onResume()
        webView.resumeTimers()
        if (!initialized) {
            initialized = true
            webView.post {
                errorOverlay.visibility = View.GONE
                webView.loadUrl(ROMSFUN_HOME)
            }
        }
    }
}
