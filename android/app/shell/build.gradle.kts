plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "in.bachatbol.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "in.bachatbol.app"
        minSdk = 26
        targetSdk = 35
        versionCode = 1
        versionName = "0.1.0"
        val webOrigin = (project.findProperty("bachatbol.webOrigin") as String?) ?: "https://bachatbol.vercel.app"
        val apiBaseUrl = (project.findProperty("bachatbol.apiBaseUrl") as String?) ?: ""
        // Payment alerts are not live. Off means the listener is not registered with Android at all and the
        // web page gets no bridge, so nobody can switch on something that does nothing.
        val alerts = (project.findProperty("bachatbol.alerts") as String?) == "true"
        buildConfigField("boolean", "ALERTS_ENABLED", "$alerts")
        manifestPlaceholders["alertsEnabled"] = "$alerts"
        buildConfigField("boolean", "ALLOW_REMOTE_CAPTURE_UPLOADS", "false")
        buildConfigField("String", "WEB_ORIGIN", "\"$webOrigin\"")
        buildConfigField("String", "API_BASE_URL", "\"$apiBaseUrl\"")
    }

    buildFeatures {
        buildConfig = true
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            // For installing by hand. A Play Store release needs its own key.
            signingConfig = signingConfigs.getByName("debug")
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
