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
}
