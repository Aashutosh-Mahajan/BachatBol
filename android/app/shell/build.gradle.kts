import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// The Play upload key stays outside the repo. Its details come from a private properties file:
// storeFile, storePassword, keyAlias, keyPassword. Without the file, release uses the local debug key.
val uploadKey = Properties().apply {
    (project.findProperty("bachatbol.uploadKey") as String?)?.let { path -> file(path).inputStream().use(::load) }
}

android {
    namespace = "in.bachatbol.app"
    compileSdk = 36

    defaultConfig {
        applicationId = "in.bachatbol.app"
        minSdk = 26
        targetSdk = 36
        versionCode = 3
        versionName = "1.0.0"
        val webOrigin = (project.findProperty("bachatbol.webOrigin") as String?) ?: "https://bachatbol.vercel.app"
        val apiBaseUrl = (project.findProperty("bachatbol.apiBaseUrl") as String?) ?: ""
        // Payment alerts are debug-only and not live. Release builds always keep the listener out of the
        // manifest and ALERTS_ENABLED=false, even if -Pbachatbol.alerts=true is passed on the command line.
        val alerts = (project.findProperty("bachatbol.alerts") as String?) == "true"
        // Builds without alerts drop WorkManager and its permissions. The alerts build crashes without them.
        sourceSets.getByName("debug").manifest.srcFile("src/${if (alerts) "alerts" else "noalerts"}/AndroidManifest.xml")
        sourceSets.getByName("release").manifest.srcFile("src/noalerts/AndroidManifest.xml")
        buildConfigField("boolean", "ALERTS_ENABLED", "false")
        buildConfigField("boolean", "ALLOW_REMOTE_CAPTURE_UPLOADS", "false")
        buildConfigField("String", "WEB_ORIGIN", "\"$webOrigin\"")
        buildConfigField("String", "API_BASE_URL", "\"$apiBaseUrl\"")
    }

    buildFeatures {
        buildConfig = true
    }

    signingConfigs {
        if (uploadKey.isNotEmpty()) {
            create("upload") {
                storeFile = file(uploadKey.getProperty("storeFile"))
                storePassword = uploadKey.getProperty("storePassword")
                keyAlias = uploadKey.getProperty("keyAlias")
                keyPassword = uploadKey.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        debug {
            val alerts = (project.findProperty("bachatbol.alerts") as String?) == "true"
            buildConfigField("boolean", "ALERTS_ENABLED", "$alerts")
        }
        release {
            buildConfigField("boolean", "ALERTS_ENABLED", "false")
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName(if (uploadKey.isNotEmpty()) "upload" else "debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
    implementation("in.bachatbol.parser:bachatbol-parser:1.0.0")
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.webkit:webkit:1.12.1")
    implementation("androidx.work:work-runtime-ktx:2.10.0")
    implementation("androidx.security:security-crypto:1.1.0-alpha06")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
}
