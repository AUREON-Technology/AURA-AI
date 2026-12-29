package com.auraai.aura_client

import io.flutter.embedding.android.FlutterFragmentActivity
import io.flutter.embedding.engine.FlutterEngine

class MainActivity : FlutterFragmentActivity() {
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        IntegrityAttestationPlugin.register(flutterEngine, this)
        AppUpdatePlugin.register(flutterEngine, this)
        AlertChannel.ensure(this)
    }

    // An update never installs over AURA while it is on screen (UpdateInstallJob.kt).
    override fun onStart() {
        super.onStart()
        UpdateInstallJob.onScreen = true
        UpdateInstallJob.cancel(this)
    }

    override fun onStop() {
        UpdateInstallJob.onScreen = false
        super.onStop()
    }
}
