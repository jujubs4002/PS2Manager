package com.ps2manager.app.ui

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.view.View
import com.ps2manager.app.core.Cfg
import kotlin.math.PI
import kotlin.math.sin
import kotlin.random.Random

/**
 * Lightweight, 100% click-through falling snowflakes overlay for Christmas Mode ("Modo Natal").
 * Automatically pauses in Potato Mode, when Christmas Mode is disabled, or when paused by MainActivity
 * (e.g., onPause or while WebView/blocking overlays are visible).
 */
class ChristmasSnowView(context: Context) : View(context) {
    private data class Flake(
        var x: Float,
        var y: Float,
        var radius: Float,
        var vy: Float,
        var amp: Float,
        var freq: Float,
        var phase: Float,
        var alpha: Int,
        var isGlyph: Boolean
    )

    private val flakes = ArrayList<Flake>(26)
    private val dotPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
    private val glyphPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        textAlign = Paint.Align.CENTER
        typeface = DesktopUI.FONT_SANS
    }

    private var running = false
    private var paused = false
    private var tick = 0
    private var lastW = 0
    private var lastH = 0

    private val frameRunnable = object : Runnable {
        override fun run() {
            if (!running || paused) return
            stepFlakes()
            invalidate()
            postDelayed(this, 36L)
        }
    }

    init {
        isClickable = false
        isFocusable = false
        isFocusableInTouchMode = false
        importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO
        visibility = GONE
    }

    fun syncFromConfig() {
        val want = Cfg.isChristmasMode() && !Cfg.isPotato()
        if (want) {
            if (!running) {
                running = true
                if (!paused) {
                    visibility = VISIBLE
                    removeCallbacks(frameRunnable)
                    postDelayed(frameRunnable, 36L)
                }
            } else if (!paused && visibility != VISIBLE) {
                visibility = VISIBLE
                removeCallbacks(frameRunnable)
                postDelayed(frameRunnable, 36L)
            }
        } else {
            stop()
        }
    }

    fun setPaused(isPaused: Boolean) {
        if (paused == isPaused) return
        paused = isPaused
        if (paused) {
            removeCallbacks(frameRunnable)
            visibility = GONE
        } else if (running && Cfg.isChristmasMode() && !Cfg.isPotato()) {
            visibility = VISIBLE
            removeCallbacks(frameRunnable)
            postDelayed(frameRunnable, 36L)
        }
    }

    fun stop() {
        running = false
        removeCallbacks(frameRunnable)
        visibility = GONE
    }

    override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) {
        super.onSizeChanged(w, h, oldw, oldh)
        lastW = w
        lastH = h
        if (w > 0 && h > 0 && flakes.isEmpty()) {
            seedFlakes(w.toFloat(), h.toFloat())
        }
    }

    private fun seedFlakes(w: Float, h: Float) {
        flakes.clear()
        val d = resources.displayMetrics.density.coerceAtLeast(1f)
        val count = 24
        for (i in 0 until count) {
            val isGlyph = (i % 4 == 0)
            flakes.add(
                Flake(
                    x = Random.nextFloat() * w,
                    y = if (i < count / 2) Random.nextFloat() * h * 0.65f - h * 0.25f else -Random.nextFloat() * h * 0.45f,
                    radius = (1.6f + Random.nextFloat() * 2.1f) * d,
                    vy = (1.1f + Random.nextFloat() * 1.9f) * d,
                    amp = (0.35f + Random.nextFloat() * 0.85f) * d,
                    freq = 0.03f + Random.nextFloat() * 0.045f,
                    phase = Random.nextFloat() * (2f * PI.toFloat()),
                    alpha = Random.nextInt(145, 235),
                    isGlyph = isGlyph
                )
            )
        }
    }

    private fun stepFlakes() {
        val w = lastW.toFloat()
        val h = lastH.toFloat()
        if (w <= 0f || h <= 0f) return
        if (flakes.isEmpty()) seedFlakes(w, h)
        tick++
        for (f in flakes) {
            f.y += f.vy
            f.x += sin((tick * f.freq + f.phase).toDouble()).toFloat() * f.amp
            if (f.y > h + 20f) {
                f.y = -Random.nextFloat() * 48f - 8f
                f.x = Random.nextFloat() * w
            } else if (f.x < -12f) {
                f.x = w + 6f
            } else if (f.x > w + 12f) {
                f.x = -6f
            }
        }
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        if (!running || paused || lastW <= 0 || lastH <= 0) return
        val isLight = (Cfg.getString("theme", "Midnight Neon") == "Light") && !Cfg.isChristmasMode()
        val baseR = if (isLight) 94 else 238
        val baseG = if (isLight) 166 else 246
        val baseB = if (isLight) 232 else 255
        val d = resources.displayMetrics.density.coerceAtLeast(1f)
        for (f in flakes) {
            if (f.y < -20f || f.y > lastH + 20f) continue
            val col = Color.argb(f.alpha, baseR, baseG, baseB)
            if (f.isGlyph) {
                glyphPaint.color = col
                glyphPaint.textSize = (8.5f + (f.radius / d)) * d
                canvas.drawText("❄", f.x, f.y, glyphPaint)
            } else {
                dotPaint.color = col
                canvas.drawCircle(f.x, f.y, f.radius, dotPaint)
            }
        }
    }

    override fun onDetachedFromWindow() {
        removeCallbacks(frameRunnable)
        super.onDetachedFromWindow()
    }
}
