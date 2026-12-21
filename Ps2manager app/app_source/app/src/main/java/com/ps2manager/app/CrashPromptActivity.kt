package com.ps2manager.app

import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.util.TypedValue
import android.view.Gravity
import android.view.ViewGroup
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import com.ps2manager.app.core.RemoteControlManager
import org.json.JSONObject
import java.io.File
import kotlin.math.roundToInt
import kotlin.system.exitProcess

/**
 * Runs in an isolated ':crash' process so even when PS2Manager crashes fatally,
 * the user immediately gets the prompt: "Deseja enviar esse erro para conserto?" (Sim / Não).
 */
class CrashPromptActivity : AppCompatActivity() {
    private val mainHandler = Handler(Looper.getMainLooper())
    private var sending = false

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density).roundToInt()

    private fun pill(fill: String, radiusDp: Float = 10f, stroke: String? = null, strokeDp: Int = 1): GradientDrawable {
        return GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = radiusDp * resources.displayMetrics.density
            setColor(Color.parseColor(fill))
            if (stroke != null) setStroke(dp(strokeDp), Color.parseColor(stroke))
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val pendingPath = intent.getStringExtra("pending_file") ?: ""
        val pendingFile = if (pendingPath.isNotBlank()) File(pendingPath) else null
        var source = "Fechamento Inesperado do App"
        var summary = "Erro crítico inesperado"
        var fullLog = ""
        var activeTab = ""
        var installId = "mob_unknown"
        var userNum = 0

        try {
            if (pendingFile != null && pendingFile.exists()) {
                val obj = JSONObject(pendingFile.readText(Charsets.UTF_8))
                source = obj.optString("source", source)
                summary = obj.optString("summary", summary)
                fullLog = obj.optString("full_log", "")
                activeTab = obj.optString("active_tab", "")
                installId = obj.optString("install_id", installId)
                userNum = obj.optInt("user_number", 0)
                pendingFile.delete()
            }
        } catch (_: Exception) {
        }

        if (fullLog.isBlank()) {
            finish()
            return
        }

        val root = FrameLayout(this).apply {
            setBackgroundColor(Color.parseColor("#CC07090E"))
            setPadding(dp(20), dp(20), dp(20), dp(20))
        }

        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = pill("#141821", radiusDp = 14f, stroke = "#DC2626", strokeDp = 2)
            setPadding(dp(20), dp(18), dp(20), dp(18))
        }

        val title = TextView(this).apply {
            text = "Deseja enviar esse erro para conserto?"
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 17f)
            setTextColor(Color.parseColor("#F8FAFC"))
            typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
        }
        card.addView(title)

        val sub = TextView(this).apply {
            text = "O PS2Manager encontrou um erro crítico e precisou ser encerrado. Um log detalhado será enviado ao desenvolvedor."
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f)
            setTextColor(Color.parseColor("#94A3B8"))
            setPadding(0, dp(6), 0, dp(10))
        }
        card.addView(sub)

        val errScroll = ScrollView(this).apply {
            background = pill("#0B0E14", radiusDp = 8f, stroke = "#252C3C", strokeDp = 1)
            setPadding(dp(10), dp(8), dp(10), dp(8))
        }
        errScroll.addView(TextView(this).apply {
            text = "[$source]\n$summary"
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 11f)
            setTextColor(Color.parseColor("#FCA5A5"))
            typeface = Typeface.MONOSPACE
        })
        card.addView(errScroll, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(86)).apply {
            bottomMargin = dp(10)
        })

        val lblStatus = TextView(this).apply {
            text = ""
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 11f)
            setTextColor(Color.parseColor("#60A5FA"))
            typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
        }
        card.addView(lblStatus, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = dp(10)
        })

        val btnRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }

        val btnNo = TextView(this).apply {
            text = "Não"
            gravity = Gravity.CENTER
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 13.5f)
            setTextColor(Color.parseColor("#E2E8F0"))
            typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
            setPadding(dp(14), dp(11), dp(14), dp(11))
            background = pill("#1E2534", radiusDp = 9f, stroke = "#334155", strokeDp = 1)
            setOnClickListener {
                if (!sending) closeCompletely()
            }
        }

        val btnYes = TextView(this).apply {
            text = "Sim"
            gravity = Gravity.CENTER
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 13.5f)
            setTextColor(Color.WHITE)
            typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
            setPadding(dp(14), dp(11), dp(14), dp(11))
            background = pill("#DC2626", radiusDp = 9f, stroke = "#F87171", strokeDp = 1)
        }

        btnYes.setOnClickListener {
            if (sending) return@setOnClickListener
            sending = true
            btnYes.isEnabled = false
            btnNo.isEnabled = false
            btnYes.text = "Enviando..."
            lblStatus.text = "Enviando log detalhado..."
            Thread {
                val (ok, err) = RemoteControlManager.sendCrashReportSync(
                    source = source,
                    summary = summary,
                    fullLog = fullLog,
                    errorType = "app_crash",
                    activeTab = activeTab,
                    installIdOverride = installId,
                    userNumOverride = userNum
                )
                mainHandler.post {
                    if (ok) {
                        Toast.makeText(this, "Relatório de erro enviado para conserto!", Toast.LENGTH_LONG).show()
                        closeCompletely()
                    } else {
                        sending = false
                        btnYes.isEnabled = true
                        btnNo.isEnabled = true
                        btnYes.text = "Sim"
                        lblStatus.text = "Erro ao enviar ($err)"
                        lblStatus.setTextColor(Color.parseColor("#F87171"))
                    }
                }
            }.start()
        }

        btnRow.addView(btnNo, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = dp(6) })
        btnRow.addView(btnYes, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = dp(6) })
        card.addView(btnRow)

        val cardW = (resources.displayMetrics.widthPixels * 0.78f).roundToInt().coerceAtMost(dp(500))
        root.addView(card, FrameLayout.LayoutParams(cardW, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER))
        setContentView(root)
    }

    private fun closeCompletely() {
        finishAffinity()
        exitProcess(0)
    }
}
