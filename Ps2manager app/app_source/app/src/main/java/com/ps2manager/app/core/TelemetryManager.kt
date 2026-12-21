package com.ps2manager.app.core

import android.content.Context

object TelemetryManager {
    fun initAndStart(context: Context) {}

    fun getMode(): String = "off"

    fun setMode(mode: String) {
        Cfg.data["telemetry_mode"] = "off"
        Cfg.save()
    }

    fun isEnabled(): Boolean = false

    fun onTabChange(tabKey: String) {}

    fun onAppResume() {}

    fun onAppPauseOrStop() {}

    fun triggerPatchSync() {}

    fun shutdown() {}
}
