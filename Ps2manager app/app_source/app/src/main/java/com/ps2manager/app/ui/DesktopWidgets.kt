package com.ps2manager.app.ui

import android.app.AlertDialog
import android.app.Dialog
import android.content.Context
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.ClipDrawable
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.LayerDrawable
import android.text.Editable
import android.text.InputType
import android.text.TextUtils
import android.text.TextWatcher
import android.util.DisplayMetrics
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.Window
import android.view.WindowManager
import android.widget.CheckBox
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.ScrollView
import android.widget.Switch
import android.widget.TextView
import com.ps2manager.app.MainActivity
import com.ps2manager.app.core.Cfg
import com.ps2manager.app.core.SoundFx
import com.ps2manager.app.core.t
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sqrt

object DesktopUI {
    var uiScale: Float = 0.85f
        private set
    var isTabletDevice: Boolean = false
        private set
    var densityDpi: Int = 420
        private set
    var currentSwDpi: Int = 411
        private set
    var deviceProfileLabel: String = "Mobile • 411 DPI"
        private set

    val FONT_SANS: Typeface = Typeface.create("sans-serif", Typeface.NORMAL)
    val FONT_SEMIBOLD: Typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
    val FONT_BOLD: Typeface = Typeface.create("sans-serif", Typeface.BOLD)
    val FONT_MONO: Typeface = Typeface.MONOSPACE
    val FONT_MONO_BOLD: Typeface = Typeface.create(Typeface.MONOSPACE, Typeface.BOLD)

    /**
     * Reads the user's real Android DPI ("Menor largura" / Smallest Width in Developer Options, e.g. 500 DPI)
     * plus physical panel PPI (xdpi/ydpi) and aspect ratio to distinguish Celular vs Tablet
     * and scale texts, buttons, and cards accurately for the user's configured DPI.
     */
    fun calibrate(context: Context) {
        val dm = context.resources.displayMetrics
        val cfg = context.resources.configuration
        val realDm = DisplayMetrics()
        try {
            val wm = context.getSystemService(Context.WINDOW_SERVICE) as? WindowManager
            @Suppress("DEPRECATION")
            wm?.defaultDisplay?.getRealMetrics(realDm)
        } catch (_: Exception) {
        }

        val rawW = if (realDm.widthPixels > 0) realDm.widthPixels else dm.widthPixels
        val rawH = if (realDm.heightPixels > 0) realDm.heightPixels else dm.heightPixels
        val longPx = max(rawW, rawH).toFloat()
        val shortPx = min(rawW, rawH).toFloat()

        val density = dm.density.coerceAtLeast(0.75f)
        densityDpi = dm.densityDpi

        // Android "Menor largura" (Smallest Width DPI configured in Developer Options, e.g. 360, 411, 500, 600)
        val swFromMetrics = (shortPx / density).roundToInt()
        val swFromCfg = cfg.smallestScreenWidthDp
        currentSwDpi = if (swFromCfg > 0 && abs(swFromCfg - swFromMetrics) <= 14) {
            swFromCfg
        } else {
            swFromMetrics
        }

        // Physical screen size & aspect ratio using hardware panel PPI (xdpi/ydpi stay constant even if user changes Developer Options DPI)
        val physXDpi = when {
            realDm.xdpi in 90f..750f -> realDm.xdpi
            dm.xdpi in 90f..750f -> dm.xdpi
            else -> 400f
        }
        val physYDpi = when {
            realDm.ydpi in 90f..750f -> realDm.ydpi
            dm.ydpi in 90f..750f -> dm.ydpi
            else -> 400f
        }
        val wInches = longPx / physXDpi
        val hInches = shortPx / physYDpi
        val diagonalInches = sqrt(wInches * wInches + hInches * hInches)
        val aspectRatio = longPx / shortPx.coerceAtLeast(1f)

        // Phones have <7.3" diagonal or elongated >=1.86 aspect ratio (18.5:9, 19.5:9, 20:9, 21:9);
        // Tablets have >=7.35" diagonal and 4:3 / 16:10 / 16:9 aspect ratio (<= 1.85).
        isTabletDevice = (diagonalInches >= 7.35f && aspectRatio <= 1.85f)

        // Importantly, dm.density = shortPx / currentSwDpi already scales inversely with currentSwDpi!
        // We do NOT multiply by currentSwDpi here, so changing the phone's DPI (e.g. 390 -> 500) genuinely scales all texts & GUIs.
        uiScale = if (isTabletDevice) {
            if (currentSwDpi < 600) (currentSwDpi / 600f).coerceIn(0.85f, 1.0f) else 1.00f
        } else {
            when {
                currentSwDpi < 395 -> (currentSwDpi / 462f).coerceIn(0.68f, 0.85f)
                else -> 0.85f
            }
        }

        val lang = Cfg.getString("language", "EN")
        val kindStr = if (isTabletDevice) {
            "Tablet"
        } else {
            when (lang) {
                "PT_BR", "PT" -> "Celular"
                "ES" -> "Móvil"
                else -> "Mobile"
            }
        }
        deviceProfileLabel = "$kindStr • $currentSwDpi DPI"
    }

    fun dp(context: Context, value: Int): Int {
        if (value == 0) return 0
        val density = context.resources.displayMetrics.density
        return (value * uiScale * density).roundToInt().coerceAtLeast(1)
    }

    fun dpF(context: Context, value: Float): Float {
        val density = context.resources.displayMetrics.density
        return value * uiScale * density
    }

    /**
     * Applies DPI-calibrated text size in exact pixels so Android system font-scale
     * inflation never clips or distorts desktop buttons/cards.
     */
    fun applyCalibratedTextSize(tv: TextView, sizeSp: Float) {
        val density = tv.context.resources.displayMetrics.density
        val px = sizeSp * uiScale * density
        tv.setTextSize(TypedValue.COMPLEX_UNIT_PX, px)
    }

    fun sp(value: Float): Float = value * uiScale

    fun roundedBg(
        context: Context,
        fillColor: Int,
        radiusDp: Float = Cfg.getRadiusDp("default"),
        strokeWidthDp: Int = 0,
        strokeColor: Int = Color.TRANSPARENT
    ): GradientDrawable {
        return GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = dpF(context, radiusDp)
            setColor(fillColor)
            if (strokeWidthDp > 0) {
                setStroke(dp(context, strokeWidthDp), strokeColor)
            }
        }
    }

    fun cardFrame(
        context: Context,
        bgKey: String = "card_base",
        radiusType: String = "card",
        borderKey: String = "border",
        orientation: Int = LinearLayout.VERTICAL
    ): LinearLayout {
        return LinearLayout(context).apply {
            this.orientation = orientation
            background = roundedBg(
                context,
                fillColor = Cfg.getColorInt(bgKey, applyTransparency = true),
                radiusDp = Cfg.getRadiusDp(radiusType),
                strokeWidthDp = Cfg.getBorderWidthDp(),
                strokeColor = Cfg.getColorInt(borderKey)
            )
        }
    }

    fun label(
        context: Context,
        text: String,
        sizeSp: Float = 11f,
        colorKey: String = "text_main",
        typeface: Typeface = FONT_SANS,
        singleLine: Boolean = false
    ): TextView {
        return TextView(context).apply {
            this.text = text
            applyCalibratedTextSize(this, sizeSp)
            setTextColor(Cfg.getColorInt(colorKey))
            this.typeface = typeface
            if (singleLine) {
                maxLines = 1
                ellipsize = TextUtils.TruncateAt.END
            }
        }
    }

    fun button(
        context: Context,
        text: String,
        fgKey: String = "accent",
        textColorHex: String? = "#FFFFFF",
        heightDp: Int = 34,
        widthDp: Int = 0,
        fontSizeSp: Float = 11f,
        hasBorder: Boolean = false,
        alignLeft: Boolean = false,
        onClick: () -> Unit
    ): TextView {
        val fillCol = if (fgKey == "transparent") Color.TRANSPARENT else Cfg.getColorInt(fgKey)
        val txtCol = if (textColorHex != null) Color.parseColor(textColorHex) else Cfg.getColorInt("text_main")
        return TextView(context).apply {
            this.text = text
            applyCalibratedTextSize(this, fontSizeSp)
            setTextColor(txtCol)
            typeface = FONT_SEMIBOLD
            gravity = if (alignLeft) (Gravity.CENTER_VERTICAL or Gravity.START) else Gravity.CENTER
            setPadding(dp(context, 12), 0, dp(context, 12), 0)
            minHeight = dp(context, heightDp)
            if (widthDp > 0) {
                minWidth = dp(context, widthDp)
            }
            background = roundedBg(
                context,
                fillColor = fillCol,
                radiusDp = Cfg.getRadiusDp("button"),
                strokeWidthDp = if (hasBorder) Cfg.getBorderWidthDp() else 0,
                strokeColor = Cfg.getColorInt("border")
            )
            isClickable = true
            isFocusable = true
            setOnClickListener { onClick() }
        }
    }

    fun entry(
        context: Context,
        placeholder: String = "",
        initialText: String = "",
        heightDp: Int = 34,
        bgKey: String = "bg_main",
        isMono: Boolean = false,
        onTextChanged: ((String) -> Unit)? = null
    ): EditText {
        return EditText(context).apply {
            setText(initialText)
            hint = placeholder
            applyCalibratedTextSize(this, 11.5f)
            setTextColor(Cfg.getColorInt("text_main"))
            setHintTextColor(Cfg.getColorInt("text_muted"))
            typeface = if (isMono) FONT_MONO else FONT_SANS
            isSingleLine = true
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
            gravity = Gravity.CENTER_VERTICAL or Gravity.START
            setPadding(dp(context, 10), dp(context, 4), dp(context, 10), dp(context, 4))
            minHeight = dp(context, heightDp)
            background = roundedBg(
                context,
                fillColor = Cfg.getColorInt(bgKey),
                radiusDp = Cfg.getRadiusDp("entry"),
                strokeWidthDp = Cfg.getBorderWidthDp().coerceAtLeast(1),
                strokeColor = Cfg.getColorInt("border")
            )
            if (onTextChanged != null) {
                addTextChangedListener(object : TextWatcher {
                    override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
                    override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {}
                    override fun afterTextChanged(s: Editable?) {
                        onTextChanged(s?.toString() ?: "")
                    }
                })
            }
        }
    }

    fun textbox(
        context: Context,
        initialText: String = "",
        heightDp: Int = 140,
        editable: Boolean = false,
        bgKey: String = "bg_main"
    ): EditText {
        return EditText(context).apply {
            setText(initialText)
            applyCalibratedTextSize(this, 10.5f)
            setTextColor(Cfg.getColorInt("text_main"))
            typeface = FONT_MONO
            gravity = Gravity.TOP or Gravity.START
            setPadding(dp(context, 10), dp(context, 8), dp(context, 10), dp(context, 8))
            if (heightDp > 0) {
                minHeight = dp(context, heightDp)
            }
            isFocusable = editable
            isFocusableInTouchMode = editable
            isCursorVisible = editable
            isSingleLine = false
            background = roundedBg(
                context,
                fillColor = Cfg.getColorInt(bgKey),
                radiusDp = Cfg.getRadiusDp("entry"),
                strokeWidthDp = Cfg.getBorderWidthDp().coerceAtLeast(1),
                strokeColor = Cfg.getColorInt("border")
            )
        }
    }

    class CtkOptionMenu(
        context: Context,
        values: List<String>,
        initialValue: String? = null,
        heightDp: Int = 33,
        private val onSelect: ((String) -> Unit)? = null
    ) : LinearLayout(context) {
        private var items: List<String> = values.ifEmpty { listOf("—") }
        private var currentVal: String = initialValue ?: items.first()
        private val lblText: TextView

        init {
            orientation = HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            minimumHeight = dp(context, heightDp)
            setPadding(dp(context, 12), 0, dp(context, 10), 0)
            background = roundedBg(
                context,
                fillColor = Cfg.getColorInt("chip_bg"),
                radiusDp = Cfg.getRadiusDp("entry"),
                strokeWidthDp = Cfg.getBorderWidthDp().coerceAtLeast(1),
                strokeColor = Cfg.getColorInt("border")
            )

            lblText = TextView(context).apply {
                text = currentVal
                applyCalibratedTextSize(this, 11f)
                setTextColor(Cfg.getColorInt("text_main"))
                typeface = FONT_SANS
                maxLines = 1
                ellipsize = TextUtils.TruncateAt.END
            }
            addView(lblText, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f))

            val arrow = TextView(context).apply {
                text = "▾"
                applyCalibratedTextSize(this, 11f)
                setTextColor(Cfg.getColorInt("text_muted"))
                setPadding(dp(context, 6), 0, 0, 0)
            }
            addView(arrow)

            isClickable = true
            isFocusable = true
            setOnClickListener {
                SoundFx.playClick()
                showDropdownPopup()
            }
        }

        private fun showDropdownPopup() {
            val dlg = Dialog(context)
            dlg.requestWindowFeature(Window.FEATURE_NO_TITLE)
            val root = cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
                setPadding(dp(context, 8), dp(context, 8), dp(context, 8), dp(context, 8))
            }
            val scroll = ScrollView(context)
            val listCol = LinearLayout(context).apply { orientation = VERTICAL }
            for (opt in items) {
                val isSel = (opt == currentVal)
                val row = TextView(context).apply {
                    text = opt
                    applyCalibratedTextSize(this, 11.5f)
                    setTextColor(if (isSel) Color.WHITE else Cfg.getColorInt("text_main"))
                    typeface = if (isSel) FONT_SEMIBOLD else FONT_SANS
                    setPadding(dp(context, 14), dp(context, 9), dp(context, 14), dp(context, 9))
                    background = roundedBg(
                        context,
                        fillColor = if (isSel) Cfg.getColorInt("accent") else Color.TRANSPARENT,
                        radiusDp = Cfg.getRadiusDp("button")
                    )
                    setOnClickListener {
                        SoundFx.playClick()
                        set(opt)
                        dlg.dismiss()
                        onSelect?.invoke(opt)
                    }
                }
                listCol.addView(row, LayoutParams(dp(context, 380), LayoutParams.WRAP_CONTENT).apply {
                    bottomMargin = dp(context, 2)
                })
            }
            scroll.addView(listCol)
            root.addView(scroll, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT))
            dlg.setContentView(root)
            dlg.window?.setBackgroundDrawableResource(android.R.color.transparent)
            dlg.show()
        }

        fun get(): String = currentVal

        fun set(value: String) {
            currentVal = value
            lblText.text = value
        }

        fun setValues(newValues: List<String>, keepCurrentIfValid: Boolean = true) {
            items = newValues.ifEmpty { listOf("—") }
            if (!keepCurrentIfValid || currentVal !in items) {
                set(items.first())
            }
        }
    }

    class CtkProgressBar(context: Context, colorKey: String = "highlight", heightDp: Int = 6) : FrameLayout(context) {
        private val bar: ProgressBar

        init {
            bar = ProgressBar(context, null, android.R.attr.progressBarStyleHorizontal).apply {
                max = 1000
                progress = 0
                val bgShape = roundedBg(context, Cfg.getColorInt("border"), radiusDp = 4f)
                val fgShape = roundedBg(context, Cfg.getColorInt(colorKey), radiusDp = 4f)
                val clip = ClipDrawable(fgShape, Gravity.START, ClipDrawable.HORIZONTAL)
                val layer = LayerDrawable(arrayOf(bgShape, clip)).apply {
                    setId(0, android.R.id.background)
                    setId(1, android.R.id.progress)
                }
                progressDrawable = layer
            }
            addView(bar, LayoutParams(LayoutParams.MATCH_PARENT, dp(context, heightDp)))
        }

        fun set(fraction: Float) {
            bar.progress = (fraction.coerceIn(0f, 1f) * 1000f).roundToInt()
        }
    }

    class CtkSegmentedTabs(
        context: Context,
        private val values: List<String>,
        private val onChange: (String) -> Unit
    ) : LinearLayout(context) {
        private val tabBtns = mutableMapOf<String, TextView>()
        private var currentVal: String = values.firstOrNull() ?: ""

        init {
            orientation = HORIZONTAL
            setPadding(dp(context, 3), dp(context, 3), dp(context, 3), dp(context, 3))
            background = roundedBg(
                context,
                fillColor = Cfg.getColorInt("bg_main"),
                radiusDp = Cfg.getRadiusDp("button"),
                strokeWidthDp = Cfg.getBorderWidthDp(),
                strokeColor = Cfg.getColorInt("border")
            )
            for (v in values) {
                val tv = TextView(context).apply {
                    text = v
                    applyCalibratedTextSize(this, 11f)
                    typeface = FONT_SEMIBOLD
                    gravity = Gravity.CENTER
                    minHeight = dp(context, 28)
                    setPadding(dp(context, 10), 0, dp(context, 10), 0)
                    setOnClickListener {
                        if (currentVal != v) {
                            SoundFx.playTab()
                            set(v)
                            onChange(v)
                        }
                    }
                }
                tabBtns[v] = tv
                addView(tv, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply {
                    marginStart = dp(context, 2)
                    marginEnd = dp(context, 2)
                })
            }
            updateVisuals()
        }

        fun set(v: String) {
            currentVal = v
            updateVisuals()
        }

        fun get(): String = currentVal

        private fun updateVisuals() {
            for ((k, tv) in tabBtns) {
                val active = (k == currentVal)
                tv.setTextColor(if (active) Color.WHITE else Cfg.getColorInt("text_main"))
                tv.background = roundedBg(
                    context,
                    fillColor = if (active) Cfg.getColorInt("accent") else Color.TRANSPARENT,
                    radiusDp = Cfg.getRadiusDp("button")
                )
            }
        }
    }

    fun switchRow(
        context: Context,
        labelText: String,
        initialChecked: Boolean,
        textColorKey: String = "text_main",
        isBold: Boolean = false,
        onToggle: (Boolean) -> Unit
    ): Pair<LinearLayout, Switch> {
        val row = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(context, 4), dp(context, 3), dp(context, 4), dp(context, 3))
        }
        val sw = Switch(context).apply {
            isChecked = initialChecked
            scaleX = uiScale.coerceIn(0.78f, 1.05f)
            scaleY = uiScale.coerceIn(0.78f, 1.05f)
            setOnCheckedChangeListener { _, checked ->
                onToggle(checked)
            }
        }
        val lbl = label(
            context,
            text = labelText,
            sizeSp = 11f,
            colorKey = textColorKey,
            typeface = if (isBold) FONT_BOLD else FONT_SANS
        ).apply {
            setPadding(dp(context, 8), 0, 0, 0)
            setOnClickListener {
                sw.isChecked = !sw.isChecked
            }
        }
        row.addView(sw, LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        row.addView(lbl, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        return row to sw
    }

    fun checkBoxRow(
        context: Context,
        labelText: String,
        initialChecked: Boolean,
        onToggle: (Boolean) -> Unit
    ): Pair<LinearLayout, CheckBox> {
        val row = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val cb = CheckBox(context).apply {
            text = labelText
            isChecked = initialChecked
            applyCalibratedTextSize(this, 11f)
            setTextColor(Cfg.getColorInt("text_main"))
            typeface = FONT_SANS
            setOnCheckedChangeListener { _, checked ->
                SoundFx.playClick()
                onToggle(checked)
            }
        }
        row.addView(cb)
        return row to cb
    }

    fun pageHeader(
        context: Context,
        titleText: String,
        subtitleText: String = "",
        badgeText: String? = null,
        rightWidgetBuilder: ((LinearLayout) -> Unit)? = null
    ): LinearLayout {
        return LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            val topBar = LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
            }
            val leftCol = LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
            }
            val titleRow = LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
            }
            titleRow.addView(
                label(context, titleText, sizeSp = 18f, colorKey = "text_main", typeface = FONT_SEMIBOLD)
            )
            if (!badgeText.isNullOrBlank()) {
                val badge = TextView(context).apply {
                    text = badgeText
                    applyCalibratedTextSize(this, 10f)
                    setTextColor(Cfg.getColorInt("text_muted"))
                    typeface = FONT_MONO
                    setPadding(dp(context, 7), dp(context, 2), dp(context, 7), dp(context, 2))
                    background = roundedBg(
                        context,
                        fillColor = Cfg.getColorInt("bg_main"),
                        radiusDp = 4f,
                        strokeWidthDp = Cfg.getBorderWidthDp(),
                        strokeColor = Cfg.getColorInt("border")
                    )
                }
                titleRow.addView(badge, LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    marginStart = dp(context, 10)
                })
            }
            leftCol.addView(titleRow)
            if (subtitleText.isNotBlank()) {
                leftCol.addView(
                    label(context, subtitleText, sizeSp = 11f, colorKey = "text_muted").apply {
                        setPadding(0, dp(context, 2), 0, 0)
                    }
                )
            }
            topBar.addView(leftCol, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))

            if (rightWidgetBuilder != null) {
                val rightBox = LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                }
                rightWidgetBuilder(rightBox)
                topBar.addView(rightBox)
            }
            addView(topBar, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))

            val divider = View(context).apply {
                setBackgroundColor(Cfg.getColorInt("border"))
            }
            addView(divider, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(context, 1)).apply {
                topMargin = dp(context, 10)
            })
        }
    }

    fun showNotification(rootContainer: FrameLayout, message: String, kind: String = "info") {
        val ctx = rootContainer.context
        val accentKey = when (kind) {
            "success" -> "success"
            "error" -> "danger"
            "warning" -> "warning"
            else -> "accent"
        }
        val accentCol = Cfg.getColorInt(accentKey)
        val popup = LinearLayout(ctx).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = roundedBg(
                ctx,
                fillColor = Cfg.getColorInt("card_base"),
                radiusDp = Cfg.getRadiusDp("chip"),
                strokeWidthDp = 1,
                strokeColor = accentCol
            )
        }
        val bar = View(ctx).apply {
            setBackgroundColor(accentCol)
        }
        popup.addView(bar, LinearLayout.LayoutParams(dp(ctx, 3), ViewGroup.LayoutParams.MATCH_PARENT).apply {
            marginEnd = dp(ctx, 10)
        })
        val lbl = label(ctx, message, sizeSp = 11f, colorKey = "text_main", typeface = FONT_SEMIBOLD).apply {
            setPadding(dp(ctx, 4), dp(ctx, 8), dp(ctx, 18), dp(ctx, 8))
        }
        popup.addView(lbl)

        val lp = FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            gravity = Gravity.TOP or Gravity.CENTER_HORIZONTAL
            topMargin = dp(ctx, 16)
        }
        rootContainer.addView(popup, lp)
        popup.bringToFront()
        popup.postDelayed({
            try {
                rootContainer.removeView(popup)
            } catch (_: Exception) {
            }
        }, 3000L)
    }

    fun msgBoxInfo(context: Context, title: String, message: String) {
        AlertDialog.Builder(context)
            .setTitle(title)
            .setMessage(message)
            .setPositiveButton("OK", null)
            .show()
    }

    fun msgBoxError(context: Context, title: String, message: String) {
        AlertDialog.Builder(context)
            .setTitle(title)
            .setMessage(message)
            .setPositiveButton("OK", null)
            .show()
    }

    fun msgBoxConfirm(context: Context, title: String, message: String, onYes: () -> Unit, onNo: (() -> Unit)? = null) {
        AlertDialog.Builder(context)
            .setTitle(title)
            .setMessage(message)
            .setPositiveButton("Yes / Sim") { _, _ -> onYes() }
            .setNegativeButton(t("btn_cancel")) { _, _ -> onNo?.invoke() }
            .show()
    }
}

enum class FileDialogMode {
    OPEN_FILE,
    OPEN_FOLDER,
    SAVE_FILE
}

/**
 * Delegates directly to Android's native OS storage picker / installed storage apps
 * (ACTION_OPEN_DOCUMENT / ACTION_GET_CONTENT / ACTION_OPEN_DOCUMENT_TREE / ACTION_CREATE_DOCUMENT)
 * without any custom internal file explorer.
 */
object DesktopFileDialog {
    fun show(
        context: Context,
        mode: FileDialogMode,
        title: String = "Select Path",
        extensions: List<String> = emptyList(),
        initialDir: String? = null,
        defaultFileName: String = "",
        onPicked: (String) -> Unit
    ) {
        val activity = context as? MainActivity ?: return
        activity.launchSystemStoragePicker(
            mode = mode,
            title = title,
            extensions = extensions,
            initialDir = initialDir,
            defaultFileName = defaultFileName,
            onPicked = onPicked
        )
    }
}
