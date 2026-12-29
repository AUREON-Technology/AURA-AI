package com.auraai.aura_client

import android.app.PendingIntent
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Build
import android.os.PersistableBundle
import android.util.Log
import java.io.File
import java.security.MessageDigest
import kotlin.concurrent.thread

/**
 * Installs an update that has been downloaded and checked, once the person has been away from AURA for
 * a while (lib/core/update/android_background_install.dart decides when it may be set up).
 *
 * Android 12 and later let an app update itself without asking when the person has allowed it to
 * install apps, the app holds UPDATE_PACKAGES_WITHOUT_USER_ACTION and the session says
 * USER_ACTION_NOT_REQUIRED. Installing ends this process; the next opening is the new version. Android
 * may still ask for the person (or refuse): then [confirmBuild] remembers the build, and the app offers
 * it with its own sheet the next time it is opened.
 */
class UpdateInstallJob : JobService() {
    override fun onStartJob(params: JobParameters): Boolean {
        thread(name = "aura-update-install") {
            val build = params.extras.getInt(BUILD)
            try {
                install(File(params.extras.getString(PATH)!!), params.extras.getString(SHA256)!!, build)
            } catch (e: Exception) {
                Log.w(TAG, "background update failed", e)
                needsPerson(this, build)
            }
            jobFinished(params, false)
        }
        return true
    }

    override fun onStopJob(params: JobParameters): Boolean = false

    private fun install(file: File, sha256: String, build: Int) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return
        val apk = file.canonicalFile
        // The file can be gone: Android clears caches to make room. The app then downloads it again.
        if (onScreen || !AppUpdatePlugin.isUpdateFile(this, apk) || !AppUpdatePlugin.mayInstall(this)) return
        val installer = packageManager.packageInstaller
        val session = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
            setAppPackageName(packageName)
            setSize(apk.length())
            setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
        }
        val id = installer.createSession(session)
        try {
            installer.openSession(id).use { active ->
                // Hashed as it is handed over, so what is installed is what was checked.
                val digest = MessageDigest.getInstance("SHA-256")
                active.openWrite("aura.apk", 0, apk.length()).use { out ->
                    apk.inputStream().use { input ->
                        val buffer = ByteArray(1 shl 16)
                        while (true) {
                            val read = input.read(buffer)
                            if (read < 0) break
                            digest.update(buffer, 0, read)
                            out.write(buffer, 0, read)
                        }
                    }
                    active.fsync(out)
                }
                val actual = digest.digest().joinToString("") { "%02x".format(it) }
                if (actual != sha256) throw SecurityException("the downloaded update changed on disk")
                if (onScreen) throw InterruptedException("AURA was opened again")
                val answer = PendingIntent.getBroadcast(
                    this,
                    id,
                    Intent(this, UpdateInstallReceiver::class.java).putExtra(BUILD, build),
                    PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_MUTABLE,
                )
                active.commit(answer.intentSender)
            }
        } catch (e: InterruptedException) {
            installer.abandonSession(id)
        } catch (e: Exception) {
            installer.abandonSession(id)
            throw e
        }
    }

    companion object {
        const val TAG = "AuraUpdate"
        const val BUILD = "build"
        private const val PATH = "path"
        private const val SHA256 = "sha256"
        private const val JOB = 0x41555241
        private const val PREFS = "aura_update"
        private const val CONFIRM_BUILD = "confirm_build"

        /** Set by MainActivity. False in a process Android started only for this job. */
        @Volatile
        var onScreen = false

        fun schedule(context: Context, path: String, sha256: String, build: Int, delayMs: Long) {
            val extras = PersistableBundle().apply {
                putString(PATH, path)
                putString(SHA256, sha256)
                putInt(BUILD, build)
            }
            val job = JobInfo.Builder(JOB, ComponentName(context, UpdateInstallJob::class.java))
                .setMinimumLatency(delayMs)
                .setExtras(extras)
                .build()
            scheduler(context).schedule(job)
        }

        fun cancel(context: Context) = scheduler(context).cancel(JOB)

        /** The build Android would not install without the person, or 0. */
        fun confirmBuild(context: Context): Int = prefs(context).getInt(CONFIRM_BUILD, 0)

        fun needsPerson(context: Context, build: Int) {
            prefs(context).edit().putInt(CONFIRM_BUILD, build).apply()
        }

        private fun scheduler(context: Context) =
            context.getSystemService(Context.JOB_SCHEDULER_SERVICE) as JobScheduler

        private fun prefs(context: Context) = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
    }
}

/** Hears what became of a background install. After a success this process is usually gone. */
class UpdateInstallReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)
        if (status == PackageInstaller.STATUS_SUCCESS) return
        val session = intent.getIntExtra(PackageInstaller.EXTRA_SESSION_ID, -1)
        Log.w(UpdateInstallJob.TAG, "background update: status $status, ${intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE)}")
        // Nothing may open over whatever the person is doing now: AURA asks when it is next opened.
        if (status == PackageInstaller.STATUS_PENDING_USER_ACTION && session >= 0) {
            runCatching { context.packageManager.packageInstaller.abandonSession(session) }
        }
        UpdateInstallJob.needsPerson(context, intent.getIntExtra(UpdateInstallJob.BUILD, 0))
    }
}
