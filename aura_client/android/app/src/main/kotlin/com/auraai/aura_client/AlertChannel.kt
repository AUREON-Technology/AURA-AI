package com.auraai.aura_client

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.os.Build

/**
 * The one channel AURA's alerts arrive in (aura_backend adapters/fcm_push.py names it, and the
 * manifest makes it the default). Without it Android files them under "Miscellaneous" at an
 * importance that shows no heads-up, so an approval request is easy to miss.
 *
 * Made each time the app opens: doing it again only refreshes the name, in the phone's language, and
 * never overrides what the person chose for the channel.
 */
object AlertChannel {
    const val ID = "aura_alerts"

    fun ensure(context: Context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val channel = NotificationChannel(
            ID, context.getString(R.string.alerts_channel_name), NotificationManager.IMPORTANCE_HIGH
        )
        channel.description = context.getString(R.string.alerts_channel_description)
        context.getSystemService(NotificationManager::class.java)?.createNotificationChannel(channel)
    }
}
