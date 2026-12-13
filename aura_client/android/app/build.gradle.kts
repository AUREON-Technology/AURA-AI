import java.io.File
import java.util.Properties

plugins {
    id("com.android.application")
    id("kotlin-android")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
    id("com.google.gms.google-services")
}

// Release signing is optional. Prefer env (CI / Play upload):
//   AURA_RELEASE_STORE_FILE, AURA_RELEASE_STORE_PASSWORD,
//   AURA_RELEASE_KEY_PASSWORD, AURA_RELEASE_KEY_ALIAS
// or a gitignored android/key.properties with storeFile, storePassword,
// keyPassword, keyAlias. This script never generates a keystore.
// When the store file is absent, release keeps debug signing so
// `flutter run --release` still works locally -- unless AURA_REQUIRE_RELEASE_SIGNING is set
// (see below), which store builds use.
val keystoreProperties = Properties()
val keystorePropertiesFile = rootProject.file("key.properties")
if (keystorePropertiesFile.exists()) {
    keystorePropertiesFile.inputStream().use { keystoreProperties.load(it) }
}

fun auraReleaseProp(envName: String, propertyName: String): String? {
    val fromEnv = System.getenv(envName)?.trim()
    if (!fromEnv.isNullOrEmpty()) return fromEnv
    val fromFile = keystoreProperties.getProperty(propertyName)?.trim()
    return fromFile?.takeIf { it.isNotEmpty() }
}

val auraReleaseStorePath = auraReleaseProp("AURA_RELEASE_STORE_FILE", "storeFile")
val auraReleaseStorePassword = auraReleaseProp("AURA_RELEASE_STORE_PASSWORD", "storePassword")
val auraReleaseKeyPassword = auraReleaseProp("AURA_RELEASE_KEY_PASSWORD", "keyPassword")
val auraReleaseKeyAlias = auraReleaseProp("AURA_RELEASE_KEY_ALIAS", "keyAlias")

fun resolveAuraReleaseStoreFile(): File? {
    val path = auraReleaseStorePath ?: return null
    val candidate = File(path)
    val resolved =
        if (candidate.isAbsolute) {
            candidate
        } else {
            val fromAndroidRoot = rootProject.file(path)
            if (fromAndroidRoot.exists()) fromAndroidRoot else file(path)
        }
    return resolved.takeIf { it.isFile }
}

val auraReleaseStoreFile = resolveAuraReleaseStoreFile()
val hasAuraReleaseSigning =
    auraReleaseStoreFile != null &&
        !auraReleaseStorePassword.isNullOrEmpty() &&
        !auraReleaseKeyPassword.isNullOrEmpty() &&
        !auraReleaseKeyAlias.isNullOrEmpty()

// A store build must never fall back to the debug key below: Play refuses an upload signed with
// it, and an app published under the wrong key cannot be updated with the right one later.
// Setting AURA_REQUIRE_RELEASE_SIGNING=true (environment, or -PAURA_REQUIRE_RELEASE_SIGNING=true)
// turns a missing or incomplete keystore into a build failure instead.
// Only release-apk.yml's signed-AAB step sets it. client-ci.yml's build-android gate (no
// secrets, placeholder backend) and local `flutter run --release` / `flutter build apk` do not,
// so they keep the debug-signed fallback exactly as before.
val auraRequireReleaseSigning =
    (System.getenv("AURA_REQUIRE_RELEASE_SIGNING")?.trim()
        ?: (findProperty("AURA_REQUIRE_RELEASE_SIGNING") as String?)?.trim())
        .equals("true", ignoreCase = true)
if (auraRequireReleaseSigning && !hasAuraReleaseSigning) {
    val missing =
        listOfNotNull(
            if (auraReleaseStoreFile == null) "AURA_RELEASE_STORE_FILE (storeFile, an existing file)" else null,
            if (auraReleaseStorePassword.isNullOrEmpty()) "AURA_RELEASE_STORE_PASSWORD (storePassword)" else null,
            if (auraReleaseKeyPassword.isNullOrEmpty()) "AURA_RELEASE_KEY_PASSWORD (keyPassword)" else null,
            if (auraReleaseKeyAlias.isNullOrEmpty()) "AURA_RELEASE_KEY_ALIAS (keyAlias)" else null,
        )
    throw GradleException(
        "AURA_REQUIRE_RELEASE_SIGNING=true but the release keystore is not configured. Missing: " +
            missing.joinToString(", ") +
            ". Refusing to sign a store build with the debug key.",
    )
}

android {
    namespace = "com.auraai.aura_client"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = JavaVersion.VERSION_17.toString()
    }

    defaultConfig {
        // Must match backend `android_package_name` / Play Integrity packageName.
        applicationId = "com.auraai.aura_client"
        // You can update the following values to match your application needs.
        // For more information, see: https://flutter.dev/to/review-gradle-config.
        minSdk = flutter.minSdkVersion
        targetSdk = flutter.targetSdkVersion
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    signingConfigs {
        if (hasAuraReleaseSigning) {
            create("release") {
                storeFile = auraReleaseStoreFile
                storePassword = auraReleaseStorePassword
                keyPassword = auraReleaseKeyPassword
                keyAlias = auraReleaseKeyAlias
            }
        }
    }

    buildTypes {
        release {
            signingConfig =
                if (hasAuraReleaseSigning) {
                    signingConfigs.getByName("release")
                } else {
                    signingConfigs.getByName("debug")
                }
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }
}

flutter {
    source = "../.."
}

dependencies {
    // Official Play Integrity library. Tokens go to X-Device-Attestation.
    implementation("com.google.android.play:integrity:1.4.0")
}
