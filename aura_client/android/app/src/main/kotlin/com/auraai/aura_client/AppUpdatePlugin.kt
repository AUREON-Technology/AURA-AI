package com.auraai.aura_client

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.net.ConnectivityManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.File

/**
 * Updates from GitHub Releases (lib/core/update/android_update.dart).
 *
 * `status` says what this phone allows. `installAfter` and `cancelInstall` set up and call off an
 * install that needs nobody (UpdateInstallJob.kt). `openPermissionPage` opens Android's "Allow from
 * this source" page.
 *
 * `installApk` hands an APK that Dart has already verified (signed manifest, SHA-256) to Android's
 * package installer, which shows its own confirmation. Android also refuses an APK not signed with
 * the installed app's key. The file must be in the app's cache directory, the only path
 * res/xml/update_file_paths.xml shares.
 *
 * Answers "started" when the install prompt is open, or "needs_permission" after opening the
 * settings page where the person allows AURA to install apps (Android 8+ asks once).
 */
object AppUpdatePlugin {
    private const val CHANNEL = "aura/app_update"

    fun register(engine: FlutterEngine, activity: Activity) {
        MethodChannel(engine.dartExecutor.binaryMessenger, CHANNEL).setMethodCallHandler { call, result ->
            try {
                when (call.method) {
                    "status" -> {
                        result.success(status(activity))
                        return@setMethodCallHandler
                    }
                    "openPermissionPage" -> {
                        openPermissionPage(activity)
                        result.success(null)
                        return@setMethodCallHandler
                    }
                    "installAfter" -> {
                        UpdateInstallJob.schedule(
                            activity,
                            path = call.argument<String>("path")!!,
                            sha256 = call.argument<String>("sha256")!!,
                            build = call.argument<Int>("build")!!,
                            delayMs = call.argument<Number>("delay_ms")!!.toLong(),
                        )
                        result.success(null)
                        return@setMethodCallHandler
                    }
                    "cancelInstall" -> {
                        UpdateInstallJob.cancel(activity)
                        result.success(null)
                        return@setMethodCallHandler
                    }
                    "installApk" -> Unit
                    else -> {
                        result.notImplemented()
                        return@setMethodCallHandler
                    }
                }
                val path = call.argument<String>("path")
                if (path == null) {
                    result.error("bad_args", "path is required", null)
                    return@setMethodCallHandler
                }
                val apk = File(path).canonicalFile
                if (!isUpdateFile(activity, apk)) {
                    result.error("bad_path", "the update must be a file in the app's cache", null)
                    return@setMethodCallHandler
                }
                if (!mayInstall(activity)) {
                    openPermissionPage(activity)
                    result.success("needs_permission")
                    return@setMethodCallHandler
                }
                val uri = FileProvider.getUriForFile(activity, "${activity.packageName}.updates", apk)
                val intent = Intent(Intent.ACTION_VIEW).apply {
                    setDataAndType(uri, "application/vnd.android.package-archive")
                    addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                activity.startActivity(intent)
                result.success("started")
            } catch (e: Exception) {
                result.error("install_failed", e.message, null)
            }
        }
    }

    /** Downloads are in the cache directory, the only path res/xml/update_file_paths.xml shares. */
    fun isUpdateFile(context: Context, apk: File): Boolean =
        apk.isFile && apk.path.startsWith(context.cacheDir.canonicalPath + File.separator)

    /** Before Android 8 one setting for the whole phone decided, and the installer itself says so. */
    fun mayInstall(context: Context): Boolean =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.O || context.packageManager.canRequestPackageInstalls()

    private fun openPermissionPage(activity: Activity) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        activity.startActivity(
            Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${activity.packageName}")),
        )
    }

    private fun status(context: Context): Map<String, Any> {
        val connectivity = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        return mapOf(
            "can_install" to mayInstall(context),
            "installs_quietly" to (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S),
            "metered" to connectivity.isActiveNetworkMetered,
            "confirm_build" to UpdateInstallJob.confirmBuild(context),
        )
    }
}
