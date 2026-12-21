package com.ps2manager.app.ui

import android.app.Activity
import android.app.Dialog
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.style.ForegroundColorSpan
import android.text.style.StyleSpan
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.Window
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.SeekBar
import android.widget.TextView
import com.ps2manager.app.core.APP_VERSION
import com.ps2manager.app.core.Cfg
import com.ps2manager.app.core.DataManager
import com.ps2manager.app.core.GameEntry
import com.ps2manager.app.core.LANGS
import com.ps2manager.app.core.RemoteNotice
import com.ps2manager.app.core.RemoteNoticeClient
import com.ps2manager.app.core.SoundFx
import com.ps2manager.app.core.t
import com.ps2manager.app.workers.ArtScraperWorker
import com.ps2manager.app.workers.HashReportInfo
import java.io.File
import kotlin.math.roundToInt
import kotlin.system.exitProcess

class SetupView(
    context: Context,
    private val onFinishSetup: () -> Unit
) : FrameLayout(context) {
    private val card: LinearLayout
    private var selLang: String = Cfg.getString("language", "EN").ifBlank { "EN" }
    private var selModel: String = Cfg.getString("ps2_model", "SCPH-9000x")
    private var selType: String = Cfg.getString("ps2_type", "SLIM")
    private var selTheme: String = Cfg.getString("theme", "Midnight Neon")
    private var selXmas: Boolean = Cfg.isChristmasMode()
    private var selSnd: Boolean = Cfg.getBoolean("sound_enabled", true)
    private var selBgm: Boolean = Cfg.getBoolean("bgm_enabled", true)

    init {
        setBackgroundColor(Cfg.getColorInt("bg_main"))
        card = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(DesktopUI.dp(context, 24), DesktopUI.dp(context, 18), DesktopUI.dp(context, 24), DesktopUI.dp(context, 18))
        }
        val scroll = ScrollView(context).apply {
            isVerticalScrollBarEnabled = false
            addView(card, LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        }
        val w = (context.resources.displayMetrics.widthPixels * 0.72f).roundToInt().coerceAtMost(DesktopUI.dp(context, 480))
        val lp = LayoutParams(w, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            gravity = Gravity.CENTER
            topMargin = DesktopUI.dp(context, 12)
            bottomMargin = DesktopUI.dp(context, 12)
        }
        addView(scroll, lp)
        showStep(0)
    }

    private fun renderHeader(stepIdx: Int, title: String) {
        card.removeAllViews()
        val topRow = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        topRow.addView(
            DesktopUI.label(context, "PS2 Manager $APP_VERSION", sizeSp = 12f, colorKey = "text_muted", typeface = DesktopUI.FONT_SEMIBOLD),
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        )
        topRow.addView(DesktopUI.label(context, "${(stepIdx + 1).coerceAtMost(3)} / 3", sizeSp = 10.5f, colorKey = "text_muted"))
        card.addView(topRow, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })
        card.addView(
            DesktopUI.label(context, title, sizeSp = 16.5f, colorKey = "text_main", typeface = DesktopUI.FONT_SEMIBOLD).apply {
                setPadding(0, 0, 0, DesktopUI.dp(context, 10))
            },
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        )
    }

    private fun showStep(idx: Int) {
        when (idx) {
            0 -> showStepLanguage()
            1 -> showStepPreferences()
            else -> showStepReady()
        }
    }

    private fun showStepLanguage() {
        renderHeader(0, t("setup_welcome_title"))
        card.addView(
            DesktopUI.label(context, t("setup_lang"), sizeSp = 11.5f, colorKey = "text_muted").apply {
                setPadding(0, 0, 0, DesktopUI.dp(context, 10))
            },
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        )
        val langs = listOf(
            "English" to "EN",
            "Português (Brasil)" to "PT_BR",
            "Português (Portugal)" to "PT",
            "Español" to "ES",
            "Русский" to "RU",
            "日本語" to "JA"
        )
        for ((lbl, code) in langs) {
            val isSel = (selLang == code)
            val btn = DesktopUI.button(
                context,
                text = lbl,
                fgKey = if (isSel) "accent" else "bg_main",
                textColorHex = if (isSel) "#FFFFFF" else Cfg.getColorHex("text_main"),
                heightDp = 34,
                hasBorder = !isSel
            ) {
                SoundFx.playClick()
                selLang = code
                Cfg.data["language"] = code
                Cfg.save()
                showStep(1)
            }
            card.addView(btn, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 5)
            })
        }
    }

    private fun showStepPreferences() {
        renderHeader(1, t("setup_console_title"))
        val models = listOf("SCPH-10000", "SCPH-3000x", "SCPH-5000x", "SCPH-7000x", "SCPH-9000x", "PSX DESR")
        card.addView(DesktopUI.label(context, t("setup_model"), sizeSp = 10.5f, colorKey = "text_muted"), LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        val cmbModel = DesktopUI.CtkOptionMenu(context, models, selModel, heightDp = 33) { selModel = it }
        card.addView(cmbModel, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 2)
            bottomMargin = DesktopUI.dp(context, 8)
        })

        card.addView(DesktopUI.label(context, t("setup_type"), sizeSp = 10.5f, colorKey = "text_muted"), LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        val cmbType = DesktopUI.CtkOptionMenu(context, listOf("SLIM", "FAT"), selType, heightDp = 33) { selType = it }
        card.addView(cmbType, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 2)
            bottomMargin = DesktopUI.dp(context, 8)
        })

        card.addView(DesktopUI.label(context, t("set_theme"), sizeSp = 10.5f, colorKey = "text_muted"), LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        val themeKeys = com.ps2manager.app.core.THEMES.keys.toList()
        val cmbTheme = DesktopUI.CtkOptionMenu(context, themeKeys, selTheme, heightDp = 33) { th ->
            selTheme = th
            if (th == "Natal") selXmas = true
        }
        card.addView(cmbTheme, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 2)
            bottomMargin = DesktopUI.dp(context, 8)
        })

        val (rXmas, _) = DesktopUI.switchRow(context, t("set_xmas_mode"), selXmas) { SoundFx.playClick(); selXmas = it }
        val (rSnd, _) = DesktopUI.switchRow(context, t("set_snd"), selSnd) { selSnd = it }
        val (rBgm, _) = DesktopUI.switchRow(context, t("set_bgm"), selBgm) { selBgm = it }
        card.addView(rXmas)
        card.addView(rSnd)
        card.addView(rBgm)

        val nav = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
        nav.addView(DesktopUI.button(context, t("btn_back_short"), fgKey = "bg_main", textColorHex = Cfg.getColorHex("text_main"), heightDp = 36, hasBorder = true) {
            SoundFx.playClick()
            showStep(0)
        }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 6) })
        nav.addView(DesktopUI.button(context, t("setup_continue"), fgKey = "accent", heightDp = 36) {
            SoundFx.playClick()
            selModel = cmbModel.get()
            selType = cmbType.get()
            selTheme = cmbTheme.get()
            showStep(2)
        }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 2f).apply { marginStart = DesktopUI.dp(context, 6) })
        card.addView(nav, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 10)
        })
    }

    private fun showStepReady() {
        renderHeader(2, t("setup_finish"))
        val box = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "chip").apply {
            setPadding(DesktopUI.dp(context, 12), DesktopUI.dp(context, 10), DesktopUI.dp(context, 12), DesktopUI.dp(context, 10))
        }
        fun addRow(k: String, v: String) {
            val r = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
            r.addView(DesktopUI.label(context, k, sizeSp = 10.5f, colorKey = "text_muted"), LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
            r.addView(DesktopUI.label(context, v, sizeSp = 10.5f, colorKey = "text_main", typeface = DesktopUI.FONT_SEMIBOLD))
            box.addView(r, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 5)
            })
        }
        addRow(t("setup_sum_lang"), selLang)
        addRow(t("setup_sum_console"), "PS2 $selType ($selModel)")
        addRow(t("setup_sum_theme"), selTheme)
        card.addView(box, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 14)
        })

        val nav = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
        nav.addView(DesktopUI.button(context, t("btn_back_short"), fgKey = "bg_main", textColorHex = Cfg.getColorHex("text_main"), heightDp = 38, hasBorder = true) {
            SoundFx.playClick()
            showStep(1)
        }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 6) })
        nav.addView(DesktopUI.button(context, t("setup_launch_btn"), fgKey = "success", heightDp = 38, fontSizeSp = 12f) {
            Cfg.data["language"] = selLang
            Cfg.data["ps2_model"] = selModel
            Cfg.data["ps2_type"] = selType
            Cfg.data["theme"] = selTheme
            Cfg.data["christmas_mode"] = selXmas
            Cfg.data["sound_enabled"] = selSnd
            Cfg.data["bgm_enabled"] = selBgm
            Cfg.data["setup_done"] = true
            Cfg.save()
            SoundFx.syncFromConfig()
            SoundFx.playSuccess()
            onFinishSetup()
        }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 2f).apply { marginStart = DesktopUI.dp(context, 6) })
        card.addView(nav, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
    }
}

class NewsOverlayView(
    context: Context,
    val notice: RemoteNotice,
    private val onDismiss: () -> Unit
) : FrameLayout(context) {
    val newsId: Int = notice.id

    init {
        if (newsId > 0) {
            RemoteNoticeClient.markSeen(newsId)
        }
        // Semi-black dimmed background inside the same window task
        setBackgroundColor(Color.parseColor("#CC090B10"))
        isClickable = true
        isFocusable = true

        val kind = notice.k.lowercase()
        val isUpdate = (kind == "update")

        val cardW = DesktopUI.dp(context, if (isUpdate) 460 else 410)
        val card = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            val grad = GradientDrawable(
                GradientDrawable.Orientation.TOP_BOTTOM,
                intArrayOf(Color.rgb(45, 50, 62), Color.rgb(35, 39, 49))
            ).apply {
                cornerRadius = DesktopUI.dpF(context, 16f)
                setStroke(DesktopUI.dp(context, 1), Color.rgb(74, 82, 100))
            }
            background = grad
            elevation = DesktopUI.dpF(context, 18f)
        }

        // Body message container
        val bodyBox = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(DesktopUI.dp(context, 34), DesktopUI.dp(context, 32), DesktopUI.dp(context, 34), DesktopUI.dp(context, 26))
        }

        val msgView = TextView(context).apply {
            gravity = Gravity.CENTER
            DesktopUI.applyCalibratedTextSize(this, 15.5f)
            typeface = DesktopUI.FONT_SEMIBOLD
            setLineSpacing(DesktopUI.dpF(context, 4f), 1.0f)
        }

        if (isUpdate) {
            val verStr = notice.v.trim()
            val ssb = SpannableStringBuilder()
            val p1 = "Version "
            ssb.append(p1)
            ssb.setSpan(ForegroundColorSpan(Color.WHITE), 0, ssb.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)

            val vStart = ssb.length
            ssb.append(verStr)
            ssb.setSpan(ForegroundColorSpan(Color.parseColor("#22C55E")), vStart, ssb.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            ssb.setSpan(StyleSpan(android.graphics.Typeface.BOLD), vStart, ssb.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)

            val p2Start = ssb.length
            ssb.append(" is available!\nClick the button below to go to the GitHub page.")
            ssb.setSpan(ForegroundColorSpan(Color.parseColor("#E2E8F0")), p2Start, ssb.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            msgView.text = ssb
        } else {
            val txtCol = when (kind) {
                "warn" -> Color.parseColor("#FACC15")
                "warnuu" -> Color.parseColor("#FF4D4D")
                else -> Color.WHITE
            }
            msgView.setTextColor(txtCol)
            msgView.text = notice.m
        }
        bodyBox.addView(msgView, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        card.addView(bodyBox)

        // Divider line above footer
        val divider = View(context).apply {
            setBackgroundColor(Color.rgb(54, 60, 74))
        }
        card.addView(divider, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, DesktopUI.dp(context, 1)))

        // Footer bar (#191C23)
        val footer = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            setPadding(DesktopUI.dp(context, 20), DesktopUI.dp(context, 14), DesktopUI.dp(context, 20), DesktopUI.dp(context, 14))
            background = GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                val r = DesktopUI.dpF(context, 16f)
                cornerRadii = floatArrayOf(0f, 0f, 0f, 0f, r, r, r, r)
                setColor(Color.rgb(25, 28, 35))
            }
        }

        val btnOk = TextView(context).apply {
            text = "OK"
            DesktopUI.applyCalibratedTextSize(this, 13f)
            setTextColor(Color.WHITE)
            typeface = DesktopUI.FONT_BOLD
            gravity = Gravity.CENTER
            minHeight = DesktopUI.dp(context, 38)
            minWidth = DesktopUI.dp(context, if (isUpdate) 126 else 148)
            background = DesktopUI.roundedBg(
                context,
                fillColor = Color.rgb(46, 51, 64),
                radiusDp = 10f,
                strokeWidthDp = 1,
                strokeColor = Color.rgb(78, 86, 106)
            )
            setOnClickListener {
                SoundFx.playClick()
                RemoteNoticeClient.markSeen(newsId)
                onDismiss()
            }
        }
        footer.addView(btnOk)

        if (isUpdate) {
            val btnUpd = TextView(context).apply {
                text = t("news_btn_update")
                DesktopUI.applyCalibratedTextSize(this, 13f)
                setTextColor(Color.WHITE)
                typeface = DesktopUI.FONT_BOLD
                gravity = Gravity.CENTER
                minHeight = DesktopUI.dp(context, 38)
                minWidth = DesktopUI.dp(context, 166)
                setPadding(DesktopUI.dp(context, 18), 0, DesktopUI.dp(context, 18), 0)
                background = DesktopUI.roundedBg(
                    context,
                    fillColor = Color.rgb(25, 158, 75),
                    radiusDp = 10f,
                    strokeWidthDp = 1,
                    strokeColor = Color.rgb(62, 210, 115)
                )
                setOnClickListener {
                    SoundFx.playClick()
                    RemoteNoticeClient.markSeen(newsId)
                    try {
                        val intent = Intent(Intent.ACTION_VIEW, Uri.parse(RemoteNoticeClient.RELEASES_URL))
                        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                        context.startActivity(intent)
                    } catch (_: Exception) {
                    }
                    postDelayed({
                        try {
                            com.ps2manager.app.core.RemoteControlManager.stop()
                            com.ps2manager.app.core.TelemetryManager.shutdown()
                        } catch (_: Exception) {}
                        (context as? Activity)?.finishAffinity()
                    }, 220L)
                }
            }
            footer.addView(btnUpd, LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                marginStart = DesktopUI.dp(context, 12)
            })
        }

        card.addView(footer, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        addView(card, LayoutParams(cardW, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            gravity = Gravity.CENTER
        })

        when (kind) {
            "warnuu" -> SoundFx.playError()
            "warn" -> SoundFx.playWarning()
            "update" -> SoundFx.playSuccess()
            else -> SoundFx.playClick()
        }
    }
}

object Modals {
    fun showHashReport(context: Context, info: HashReportInfo) {
        val dlg = Dialog(context)
        dlg.requestWindowFeature(Window.FEATURE_NO_TITLE)
        val root = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 20), DesktopUI.dp(context, 18), DesktopUI.dp(context, 20), DesktopUI.dp(context, 18))
        }
        root.addView(DesktopUI.label(context, info.filename, sizeSp = 14f, colorKey = "text_main", typeface = DesktopUI.FONT_SEMIBOLD))
        root.addView(DesktopUI.label(context, "${t("game_size")}: ${info.sizeStr}", sizeSp = 11f, colorKey = "text_muted", typeface = DesktopUI.FONT_MONO).apply {
            setPadding(0, DesktopUI.dp(context, 2), 0, DesktopUI.dp(context, 12))
        })

        val reportTxt = "CRC32 : ${info.crc32}\nMD5   : ${info.md5}\nSHA-1 : ${info.sha1}"
        val box = DesktopUI.textbox(context, initialText = reportTxt, heightDp = 110, editable = false, bgKey = "card_base")
        root.addView(box, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 14)
        })

        val btnRow = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
        btnRow.addView(
            DesktopUI.button(context, "Copy Hashes", fgKey = "accent", heightDp = 34) {
                val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
                cm?.setPrimaryClip(ClipData.newPlainText("Hashes", reportTxt))
                SoundFx.playSuccess()
            },
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 6) }
        )
        btnRow.addView(
            DesktopUI.button(context, t("btn_close"), fgKey = "card_base", textColorHex = Cfg.getColorHex("text_main"), heightDp = 34, hasBorder = true) {
                SoundFx.playClose()
                dlg.dismiss()
            },
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 6) }
        )
        root.addView(btnRow)

        val w = DesktopUI.dp(context, 480)
        dlg.setContentView(root, ViewGroup.LayoutParams(w, ViewGroup.LayoutParams.WRAP_CONTENT))
        dlg.window?.setLayout(w, ViewGroup.LayoutParams.WRAP_CONTENT)
        dlg.window?.setBackgroundDrawableResource(android.R.color.transparent)
        dlg.show()
    }

    fun showGameDetails(
        context: Context,
        game: GameEntry,
        onTestEmulator: (String) -> Unit,
        onSendToInstall: (String) -> Unit,
        onSendToOplCfg: (GameEntry) -> Unit,
        onRemoved: () -> Unit
    ) {
        val dlg = Dialog(context)
        dlg.requestWindowFeature(Window.FEATURE_NO_TITLE)
        val root = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 22), DesktopUI.dp(context, 18), DesktopUI.dp(context, 22), DesktopUI.dp(context, 18))
        }

        root.addView(DesktopUI.label(context, game.name, sizeSp = 16f, colorKey = "text_main", typeface = DesktopUI.FONT_SEMIBOLD).apply {
            gravity = Gravity.CENTER
        })
        root.addView(DesktopUI.label(context, game.path, sizeSp = 9.5f, colorKey = "text_muted", typeface = DesktopUI.FONT_MONO).apply {
            gravity = Gravity.CENTER
            setPadding(0, DesktopUI.dp(context, 2), 0, DesktopUI.dp(context, 12))
        })

        val metaCard = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 16), DesktopUI.dp(context, 10), DesktopUI.dp(context, 16), DesktopUI.dp(context, 10))
        }

        fun addMetaRow(k: String, v: String, isHighlight: Boolean = false) {
            val r = LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                setPadding(0, DesktopUI.dp(context, 4), 0, DesktopUI.dp(context, 4))
            }
            r.addView(DesktopUI.label(context, k, sizeSp = 11f, colorKey = "text_muted", typeface = DesktopUI.FONT_BOLD), LinearLayout.LayoutParams(DesktopUI.dp(context, 140), ViewGroup.LayoutParams.WRAP_CONTENT))
            r.addView(DesktopUI.label(context, v, sizeSp = 11f, colorKey = if (isHighlight) "highlight" else "text_main", typeface = DesktopUI.FONT_MONO_BOLD))
            metaCard.addView(r)
        }

        addMetaRow(t("game_id"), game.id, isHighlight = true)
        addMetaRow(t("game_format"), "${game.format} (${game.mediaType})")
        addMetaRow(t("game_size"), game.sizeStr)
        addMetaRow(t("game_region"), game.region)
        root.addView(metaCard, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 14)
        })

        val row1 = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
        row1.addView(
            DesktopUI.button(context, t("lib_btn_test"), fgKey = "accent", heightDp = 36) {
                SoundFx.playClick()
                onTestEmulator(game.path)
            },
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 5) }
        )
        row1.addView(
            DesktopUI.button(context, t("lib_btn_inst"), fgKey = "success", heightDp = 36) {
                SoundFx.playClick()
                dlg.dismiss()
                onSendToInstall(game.path)
            },
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 5) }
        )
        root.addView(row1, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 8)
        })

        root.addView(
            DesktopUI.button(context, t("lib_btn_cfg"), fgKey = "chip_bg", textColorHex = Cfg.getColorHex("highlight"), heightDp = 36, hasBorder = true) {
                SoundFx.playClick()
                dlg.dismiss()
                onSendToOplCfg(game)
            },
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = DesktopUI.dp(context, 8)
            }
        )

        val row2 = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
        row2.addView(
            DesktopUI.button(context, t("lib_btn_rem"), fgKey = "danger", heightDp = 34) {
                SoundFx.playClick()
                DesktopUI.msgBoxConfirm(context, t("confirm"), t("msg_remove_confirm"), onYes = {
                    DataManager.library.removeAll { it.path == game.path }
                    DataManager.save()
                    SoundFx.playSuccess()
                    dlg.dismiss()
                    onRemoved()
                })
            },
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = DesktopUI.dp(context, 5) }
        )
        row2.addView(
            DesktopUI.button(context, t("lib_btn_close"), fgKey = "border", textColorHex = Cfg.getColorHex("text_main"), heightDp = 34) {
                SoundFx.playClose()
                dlg.dismiss()
            },
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = DesktopUI.dp(context, 5) }
        )
        root.addView(row2)

        val w = DesktopUI.dp(context, 470)
        dlg.setContentView(root, ViewGroup.LayoutParams(w, ViewGroup.LayoutParams.WRAP_CONTENT))
        dlg.window?.setLayout(w, ViewGroup.LayoutParams.WRAP_CONTENT)
        dlg.window?.setBackgroundDrawableResource(android.R.color.transparent)
        dlg.show()
    }

    private data class ReleaseInfo(
        val ver: String,
        val date: String,
        val titles: List<String>,
        val descs: List<String>
    )

    private val RELEASES = listOf(
        ReleaseInfo(
            "v0.3 Beta", "21/12/2026",
            listOf(
                "PS2Manager Mobile 0.3 Beta — Christmas Mode, Studio Beta, Debug & Batch ISO⇄ZSO",
                "PS2Manager Mobile 0.3 Beta — Modo Natal, Studio Beta, Debug & Lote ISO⇄ZSO",
                "PS2Manager Mobile 0.3 Beta — Modo Natal, Studio Beta, Debug & Lote ISO⇄ZSO",
                "PS2Manager Mobile 0.3 Beta — Modo Navidad, Studio Beta, Debug y Lote ISO⇄ZSO",
                "PS2Manager Mobile 0.3 Beta — Рождество, Studio Beta, Debug и Пакет ISO⇄ZSO",
                "PS2Manager Mobile 0.3 Beta — クリスマス・Studio Beta・デバッグ・一括ISO⇄ZSO"
            ),
            listOf(
                "English default language everywhere, Christmas festive theme with falling snowflakes (toggleable in Settings), new Beta Options & PS2 Hardware Studio UI (off by default), 4-tab Debug Console (userdata reset, logs, patches, storage), Batch ISO ⇄ ZSO converter with live space estimator, upgraded 4-step Setup Wizard, plus critical fixes for USBUtil CRC32, ZSO alignment decompression, UDF-safe ESR patching, safe USB defrag & Memory Card import.",
                "Idioma inglês padrão universal, Modo Natal com flocos de neve caindo (ativado por padrão e configurável), menu de Opções Beta + nova interface PS2 Hardware Studio (desativada por padrão), Console de Debug completo (reset de userdata, logs, patches e USB), Conversor em Lote ISO ⇄ ZSO com estimativa de espaço, Setup em 4 etapas e correções críticas de CRC32 do USBUtil, ZSO, ESR/UDF, Defrag USB e Memory Card.",
                "Inglês padrão universal, Modo Natal com flocos de neve, Opções Beta + PS2 Hardware Studio UI, Consola de Debug, Conversor em Lote ISO ⇄ ZSO, Setup melhorado e correções críticas nos motores.",
                "Inglés predeterminado universal, Modo Navidad con nieve, Opciones Beta + PS2 Hardware Studio UI, Consola de Debug, Conversor por Lotes ISO ⇄ ZSO, Setup de 4 pasos y correcciones críticas de motores.",
                "Английский язык по умолчанию, Рождественский режим со снегом, Бета-опции и Studio UI, Консоль отладки, пакетный конвертер ISO ⇄ ZSO, обновлённый мастер настройки и исправления движков.",
                "英語デフォルト統一、クリスマスモード＆雪演出、ベータオプション＋新Studio UI、4タブデバッグコンソール、一括ISO⇄ZSO＋容量推定、4段階セットアップ、主要エンジン不具合修正。"
            )
        ),
        ReleaseInfo(
            "v0.2 Beta", "27/11/2026",
            listOf(
                "PS2Manager Mobile 0.2 Beta — Remote Control & Crash Diagnostics",
                "PS2Manager Mobile 0.2 Beta — Controle Remoto, Patches & Log Detalhado",
                "PS2Manager Mobile 0.2 Beta — Controlo Remoto, Patches & Log Detalhado",
                "PS2Manager Mobile 0.2 Beta — Control Remoto, Parches y Diagnóstico",
                "PS2Manager Mobile 0.2 Beta — Удалённый контроль, патчи и логи",
                "PS2Manager Mobile 0.2 Beta — リモート制御・パッチ・詳細ログ対応"
            ),
            listOf(
                "Real-time live sync, mandatory .zip patch updates, remote block & per-tab maintenance protection, Send Feedback button in Settings, ultra-detailed session logging with critical error reporter popup, and smoother async tab navigation.",
                "Sincronização Remote em tempo real (SSE), sistema de patch obrigatório (.zip), bloqueio remoto e manutenção inteligente por aba sem interromper tarefas ativas, botão Enviar Feedback nas Configurações, log ultra-detalhado com pop-up de envio de erros críticos e navegação de abas mais fluida.",
                "Sincronização Remote em tempo real (SSE), patches obrigatórios (.zip), manutenção por aba, Enviar Feedback nas Definições, log detalhado com envio de erros críticos e navegação mais fluida.",
                "Sincronización Remote en tiempo real (SSE), parches obligatorios (.zip), mantenimiento por pestaña, Enviar Feedback en Ajustes, registro detallado con reporte de errores críticos y navegación más fluida.",
                "Синхронизация Remote в реальном времени (SSE), обязательные патчи (.zip), техобслуживание вкладок, отправка отзывов, подробные логи с отчетами об ошибках и плавная навигация.",
                "リアルタイムRemote同期(SSE)、必須パッチ適用、タブ別メンテナンス保護、フィードバック送信、詳細ログ＋重大エラー報告ダイアログ、非同期タブ切替の高速化。"
            )
        ),
        ReleaseInfo(
            "v0.1 Beta", "21/11/2026",
            listOf(
                "PS2Manager Mobile Edition (0.1 Beta)",
                "PS2Manager Edição Mobile (0.1 Beta)",
                "PS2Manager Edição Mobile (0.1 Beta)",
                "PS2Manager Edición Móvil (0.1 Beta)",
                "PS2Manager Мобильная версия (0.1 Beta)",
                "PS2Manager モバイル版 (0.1 Beta)"
            ),
            listOf(
                "Initial Mobile Beta release: 1:1 Desktop UI on Android, USB OTG Pendrive auto-detection & OPL folder routing, native Android storage chooser, real DPI calibration (Mobile vs Tablet), USB Defrag, OPL CFG/GSM/16:9 Editor, PS1 BIN/CUE ➔ .VCD, ISO Studio (ZSO/BIN/ISO), Art Scraper 2.0 & Memory Card Manager.",
                "Lançamento inicial Mobile (0.1 Beta): Interface 1:1 igual ao PC no Android, detecção automática de Pendrive USB OTG com leitura e roteamento direto das pastas OPL (DVD, CD, CFG, ART, VMC, CHT, APPS, POPS), seletor de armazenamento nativo do Android, calibração real de DPI (Celular vs Tablet), Otimizador USB, Editor CFG/GSM/16:9, PS1 ➔ .VCD, ISO Studio (ZSO/BIN/ISO), Art Scraper 2.0 e Memory Card Manager.",
                "Lançamento inicial Mobile (0.1 Beta): Interface 1:1 no Android, deteção automática de Pendrive USB OTG, seletor de armazenamento nativo do Android, calibração real de DPI (Telemóvel vs Tablet) e todas as ferramentas OPL.",
                "Lanzamiento inicial Móvil (0.1 Beta): Interfaz 1:1 de escritorio en Android, detección automática de Pendrive USB OTG, selector de almacenamiento nativo, calibración real de DPI (Móvil vs Tablet) y todas las herramientas OPL.",
                "Первый мобильный бета-релиз (0.1 Beta): интерфейс ПК 1:1 на Android, автоопределение USB OTG флешек, системный выбор файлов, калибровка DPI и все инструменты OPL.",
                "モバイル版初期ベータ (0.1 Beta): PC版1:1インターフェース、USB OTG自動検出、Android標準ストレージ選択、DPI自動調整、全OPLツール搭載。"
            )
        )
    )

    fun showChangelogTimeline(context: Context) {
        val dlg = Dialog(context)
        dlg.requestWindowFeature(Window.FEATURE_NO_TITLE)
        var curIdx = 0
        val langIdx = LANGS[Cfg.getString("language", "EN")] ?: 0

        val root = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 22), DesktopUI.dp(context, 16), DesktopUI.dp(context, 22), DesktopUI.dp(context, 16))
        }

        val hdr = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        hdr.addView(
            DesktopUI.label(context, t("roadmap_title"), sizeSp = 16f, colorKey = "text_main", typeface = DesktopUI.FONT_SEMIBOLD),
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        )
        hdr.addView(
            DesktopUI.button(context, "✕", fgKey = "danger", heightDp = 28, widthDp = 34) {
                SoundFx.playClose()
                dlg.dismiss()
            }
        )
        root.addView(hdr)
        root.addView(DesktopUI.label(context, t("roadmap_sub"), sizeSp = 11f, colorKey = "text_muted").apply {
            setPadding(0, DesktopUI.dp(context, 2), 0, DesktopUI.dp(context, 10))
        })

        val timelineCard = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 12), DesktopUI.dp(context, 10), DesktopUI.dp(context, 12), DesktopUI.dp(context, 10))
        }
        val nodesRow = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
        val nodeLbls = mutableListOf<TextView>()
        for (r in RELEASES) {
            val tv = DesktopUI.label(context, r.ver, sizeSp = 9.5f, colorKey = "text_muted", typeface = DesktopUI.FONT_BOLD).apply {
                gravity = Gravity.CENTER
            }
            nodeLbls.add(tv)
            nodesRow.addView(tv, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        }
        timelineCard.addView(nodesRow)

        val seek = SeekBar(context).apply {
            max = RELEASES.size - 1
            progress = curIdx
        }
        timelineCard.addView(seek, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 6)
        })
        root.addView(timelineCard, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 10)
        })

        val detailCard = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(DesktopUI.dp(context, 22), DesktopUI.dp(context, 18), DesktopUI.dp(context, 22), DesktopUI.dp(context, 18))
        }
        val lblVer = DesktopUI.label(context, "", sizeSp = 20f, colorKey = "highlight", typeface = DesktopUI.FONT_SEMIBOLD).apply { gravity = Gravity.CENTER }
        val lblDate = DesktopUI.label(context, "", sizeSp = 11f, colorKey = "text_muted", typeface = DesktopUI.FONT_MONO_BOLD).apply {
            gravity = Gravity.CENTER
            setPadding(0, DesktopUI.dp(context, 2), 0, DesktopUI.dp(context, 10))
        }
        val lblTitle = DesktopUI.label(context, "", sizeSp = 15f, colorKey = "text_main", typeface = DesktopUI.FONT_BOLD).apply {
            gravity = Gravity.CENTER
            setPadding(0, 0, 0, DesktopUI.dp(context, 8))
        }
        val lblDesc = DesktopUI.label(context, "", sizeSp = 12f, colorKey = "text_main").apply {
            gravity = Gravity.CENTER
        }
        detailCard.addView(lblVer)
        detailCard.addView(lblDate)
        detailCard.addView(lblTitle)
        detailCard.addView(lblDesc)
        root.addView(detailCard, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 12)
        })

        fun updateView() {
            val item = RELEASES[curIdx]
            val isCur = (curIdx == 0)
            lblVer.text = if (isCur) "${item.ver} — ${t("roadmap_cur")}" else item.ver
            lblVer.setTextColor(Cfg.getColorInt(if (isCur) "highlight" else "accent"))
            lblDate.text = "Release Date: ${item.date}"
            lblTitle.text = item.titles.getOrElse(langIdx) { item.titles[0] }
            lblDesc.text = item.descs.getOrElse(langIdx) { item.descs[0] }
            for ((idx, tv) in nodeLbls.withIndex()) {
                tv.setTextColor(Cfg.getColorInt(if (idx == curIdx) "highlight" else "text_muted"))
            }
        }

        seek.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                if (progress != curIdx) {
                    curIdx = progress
                    if (fromUser) SoundFx.playClick()
                    updateView()
                }
            }
            override fun onStartTrackingTouch(seekBar: SeekBar?) {}
            override fun onStopTrackingTouch(seekBar: SeekBar?) {}
        })

        val navRow = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
        navRow.addView(
            DesktopUI.button(context, t("roadmap_prev"), fgKey = "card_base", textColorHex = Cfg.getColorHex("text_main"), heightDp = 34, widthDp = 150, hasBorder = true) {
                SoundFx.playClick()
                curIdx = (curIdx - 1).coerceAtLeast(0)
                seek.progress = curIdx
                updateView()
            }
        )
        navRow.addView(View(context), LinearLayout.LayoutParams(0, 1, 1f))
        navRow.addView(
            DesktopUI.button(context, t("roadmap_next"), fgKey = "card_base", textColorHex = Cfg.getColorHex("text_main"), heightDp = 34, widthDp = 150, hasBorder = true) {
                SoundFx.playClick()
                curIdx = (curIdx + 1).coerceAtMost(RELEASES.size - 1)
                seek.progress = curIdx
                updateView()
            }
        )
        root.addView(navRow)
        updateView()

        val w = (context.resources.displayMetrics.widthPixels * 0.80f).roundToInt()
        dlg.setContentView(root, ViewGroup.LayoutParams(w, ViewGroup.LayoutParams.WRAP_CONTENT))
        dlg.window?.setLayout(w, ViewGroup.LayoutParams.WRAP_CONTENT)
        dlg.window?.setBackgroundDrawableResource(android.R.color.transparent)
        dlg.show()
    }

    // Version rollback (/VER) removed in Patch 4.

    fun showCheatEditor(
        context: Context,
        chtFolder: String,
        editFile: File? = null,
        onSaved: () -> Unit
    ) {
        val dlg = Dialog(context)
        dlg.requestWindowFeature(Window.FEATURE_NO_TITLE)
        val root = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 20), DesktopUI.dp(context, 16), DesktopUI.dp(context, 20), DesktopUI.dp(context, 16))
        }

        val hdr = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        hdr.addView(
            DesktopUI.label(context, "PS2Manager Cheats (.CHT)", sizeSp = 14f, colorKey = "text_main", typeface = DesktopUI.FONT_SEMIBOLD),
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        )
        hdr.addView(
            DesktopUI.button(context, "✕", fgKey = "danger", heightDp = 28, widthDp = 34) {
                SoundFx.playClose()
                dlg.dismiss()
            }
        )
        root.addView(hdr, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 10)
        })

        val entName = DesktopUI.entry(context, placeholder = "SLUS_209.46", heightDp = 32, bgKey = "card_base", isMono = true)
        val txtCodes = DesktopUI.textbox(context, initialText = "", heightDp = 150, editable = true, bgKey = "card_base")

        if (editFile == null) {
            root.addView(DesktopUI.label(context, t("cht_sel_game"), sizeSp = 11f, colorKey = "accent", typeface = DesktopUI.FONT_BOLD))
            val gameOpts = listOf(t("cht_manual")) + DataManager.library.map { "${it.id} - ${it.name}" }
            val cmbGames = DesktopUI.CtkOptionMenu(context, gameOpts, gameOpts.first(), heightDp = 32) { picked ->
                if (picked != t("cht_manual") && " - " in picked) {
                    val gid = ArtScraperWorker.formatOplId(picked.substringBefore(" - "))
                    val gname = picked.substringAfter(" - ")
                    entName.setText(gid)
                    if (txtCodes.text.toString().isBlank()) {
                        txtCodes.setText("\"$gname /ID $gid\"\nMastercode\n90000000 00000000\n\n// Cheat Code\n")
                    }
                }
            }
            root.addView(cmbGames, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = DesktopUI.dp(context, 4)
                bottomMargin = DesktopUI.dp(context, 8)
            })
        } else {
            var baseName = editFile.name
            if (baseName.endsWith(".disabled", true)) baseName = baseName.dropLast(9)
            if (baseName.endsWith(".cht", true)) baseName = baseName.dropLast(4)
            entName.setText(baseName)
            try {
                txtCodes.setText(editFile.readText(Charsets.UTF_8))
            } catch (_: Exception) {
            }
        }

        root.addView(DesktopUI.label(context, t("cht_name"), sizeSp = 11f, colorKey = "text_main", typeface = DesktopUI.FONT_BOLD))
        root.addView(entName, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            topMargin = DesktopUI.dp(context, 4)
            bottomMargin = DesktopUI.dp(context, 8)
        })

        root.addView(DesktopUI.label(context, "Cheat Codes (RAW PS2RD):", sizeSp = 11f, colorKey = "text_main", typeface = DesktopUI.FONT_BOLD))
        root.addView(txtCodes, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, DesktopUI.dp(context, 150)).apply {
            topMargin = DesktopUI.dp(context, 4)
            bottomMargin = DesktopUI.dp(context, 12)
        })

        root.addView(
            DesktopUI.button(context, t("cht_save"), fgKey = "success", heightDp = 38) {
                SoundFx.playClick()
                var name = entName.text.toString().trim()
                if (name.isEmpty()) return@button
                if (!name.lowercase().endsWith(".cht")) name += ".cht"
                if (editFile != null && editFile.name.endsWith(".disabled", true)) name += ".disabled"
                try {
                    val dir = File(chtFolder).apply { mkdirs() }
                    val outFile = File(dir, name)
                    if (editFile != null && editFile.exists() && editFile.canonicalPath != outFile.canonicalPath) {
                        editFile.delete()
                    }
                    outFile.writeText(txtCodes.text.toString(), Charsets.UTF_8)
                    SoundFx.playSuccess()
                    DesktopUI.msgBoxInfo(context, t("success"), t("cht_succ"))
                    dlg.dismiss()
                    onSaved()
                } catch (e: Exception) {
                    SoundFx.playError()
                    DesktopUI.msgBoxError(context, t("error"), "${t("cht_err")} ${e.message}")
                }
            }
        )

        val w = (context.resources.displayMetrics.widthPixels * 0.76f).roundToInt()
        dlg.setContentView(root, ViewGroup.LayoutParams(w, ViewGroup.LayoutParams.WRAP_CONTENT))
        dlg.window?.setLayout(w, ViewGroup.LayoutParams.WRAP_CONTENT)
        dlg.window?.setBackgroundDrawableResource(android.R.color.transparent)
        dlg.show()
    }

    fun showTelemetryConfirm(
        context: Context,
        onEnableMinimal: () -> Unit,
        onKeep: () -> Unit,
        onDisableAll: () -> Unit
    ) {
        val dlg = Dialog(context)
        dlg.requestWindowFeature(Window.FEATURE_NO_TITLE)
        var resolved = false

        val root = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 18), DesktopUI.dp(context, 16), DesktopUI.dp(context, 18), DesktopUI.dp(context, 16))
        }

        val card = DesktopUI.cardFrame(context, bgKey = "card_base", radiusType = "card").apply {
            setPadding(DesktopUI.dp(context, 16), DesktopUI.dp(context, 14), DesktopUI.dp(context, 16), DesktopUI.dp(context, 14))
        }

        card.addView(
            DesktopUI.label(context, t("priv_modal_title"), sizeSp = 15f, colorKey = "highlight", typeface = DesktopUI.FONT_SEMIBOLD).apply {
                setPadding(0, 0, 0, DesktopUI.dp(context, 8))
            }
        )
        card.addView(
            DesktopUI.label(context, t("priv_modal_body"), sizeSp = 11f, colorKey = "text_main").apply {
                setPadding(0, 0, 0, DesktopUI.dp(context, 12))
            }
        )

        val subBox = DesktopUI.cardFrame(context, bgKey = "bg_main", radiusType = "chip").apply {
            setPadding(DesktopUI.dp(context, 12), DesktopUI.dp(context, 8), DesktopUI.dp(context, 12), DesktopUI.dp(context, 8))
        }
        val (subRow, _) = DesktopUI.switchRow(context, t("set_priv_sub"), false, textColorKey = "text_main", isBold = true) { checked ->
            if (checked && !resolved) {
                resolved = true
                SoundFx.playSuccess()
                dlg.dismiss()
                onEnableMinimal()
            }
        }
        subBox.addView(subRow)
        card.addView(subBox, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = DesktopUI.dp(context, 12)
        })

        val btnRow = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
        btnRow.addView(
            DesktopUI.button(context, t("priv_btn_keep"), fgKey = "accent", heightDp = 36, fontSizeSp = 10.5f) {
                if (!resolved) {
                    resolved = true
                    SoundFx.playClick()
                    dlg.dismiss()
                    onKeep()
                }
            },
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 2f).apply { marginEnd = DesktopUI.dp(context, 6) }
        )
        btnRow.addView(
            DesktopUI.button(context, t("priv_btn_disable_all"), fgKey = "danger", heightDp = 36, fontSizeSp = 10.5f) {
                if (!resolved) {
                    resolved = true
                    SoundFx.playClick()
                    dlg.dismiss()
                    onDisableAll()
                }
            },
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 3f).apply { marginStart = DesktopUI.dp(context, 6) }
        )
        card.addView(btnRow)
        root.addView(card)

        dlg.setOnCancelListener {
            if (!resolved) {
                resolved = true
                onKeep()
            }
        }

        val w = (context.resources.displayMetrics.widthPixels * 0.78f).roundToInt().coerceAtMost(DesktopUI.dp(context, 560))
        val scroll = ScrollView(context).apply { addView(root) }
        dlg.setContentView(scroll, ViewGroup.LayoutParams(w, ViewGroup.LayoutParams.WRAP_CONTENT))
        dlg.window?.setLayout(w, ViewGroup.LayoutParams.WRAP_CONTENT)
        dlg.window?.setBackgroundDrawableResource(android.R.color.transparent)
        SoundFx.playWarning()
        dlg.show()
    }
}
