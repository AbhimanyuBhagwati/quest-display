plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "dev.questdisplay.receiver"
    compileSdk = 34

    defaultConfig {
        applicationId = "dev.questdisplay.receiver"
        minSdk = 32 // Quest 3 ships with Android 12L or newer
        targetSdk = 34
        versionCode = 1
        versionName = "0.1.0"
        ndk { abiFilters += "arm64-v8a" }
        // The OpenXR loader is built against the shared C++ runtime.
        externalNativeBuild { cmake { arguments += "-DANDROID_STL=c++_shared" } }
    }

    // The dark theater (native OpenXR): src/main/cpp.
    ndkVersion = "28.2.13676358"
    externalNativeBuild {
        cmake {
            path = file("src/main/cpp/CMakeLists.txt")
            version = "3.31.6"
        }
    }
    buildFeatures { prefab = true }

    buildTypes {
        release {
            isMinifyEnabled = false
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
    // Khronos' OpenXR loader: finds the Quest's OpenXR runtime.
    implementation("org.khronos.openxr:openxr_loader_for_android:1.1.63")
}
