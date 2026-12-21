package com.auraai.aura_client

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.File

/**
 * Release-train updates from GitHub Releases (lib/core/update/android_update.dart).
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
            if (call.method != "installApk") {
                result.notImplemented()
                return@setMethodCallHandler
            }
            try {
                val path = call.argument<String>("path")
                if (path == null) {
                    result.error("bad_args", "path is required", null)
                    return@setMethodCallHandler
                }
                val apk = File(path).canonicalFile
                val cache = activity.cacheDir.canonicalFile
                if (!apk.path.startsWith(cache.path + File.separator) || !apk.isFile) {
                    result.error("bad_path", "the update must be a file in the app's cache", null)
                    return@setMethodCallHandler
                }
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O &&
                    !activity.packageManager.canRequestPackageInstalls()
                ) {
                    activity.startActivity(
                        Intent(
                            Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                            Uri.parse("package:${activity.packageName}"),
                        ),
                    )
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
}
