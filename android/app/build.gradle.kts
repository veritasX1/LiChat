import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("io.github.takahirom.roborazzi")
}

// The release is signed with its own key, named in keystore.properties (never in the repository).
val keystoreProperties = Properties().apply {
    val file = rootProject.file("keystore.properties")
    if (file.exists()) file.inputStream().use { load(it) }
}

// Without the key there is no release: signed with the debug key it would look like one, and no LiChat could be updated with it.
gradle.taskGraph.whenReady {
    if (keystoreProperties.isEmpty() && allTasks.any { it.project == project && Regex("(package|assemble|bundle|sign)Release(Bundle)?").matches(it.name) })
        throw GradleException("Release ohne Signaturschlüssel: android/keystore.properties fehlt (storeFile, storePassword, keyAlias, keyPassword). Zum Ausprobieren: assembleDebug")
}

android {
    namespace = "io.github.veritasx1.lichat"
    compileSdk = 36

    defaultConfig {
        applicationId = "io.github.veritasx1.lichat"
        minSdk = 26
        targetSdk = 35
        buildConfigField("long", "SICHERUNG_ALLE_S", "86400L")
        versionCode = (project.findProperty("probefassung") as String?)?.toInt() ?: 110          // -P…: only for trying the update
        versionName = "1.5"
        // 9f07ed48: where LiUpdate looks for version.json – only the release build (the test build has its own package)
        buildConfigField("String", "UPDATE_QUELLE", "\"\"")
        // 486923f5: -Pvorschau builds a preview; LiUpdate compares it with what the server says
        manifestPlaceholders["reife"] = if (project.hasProperty("vorschau")) "vorschau" else "stabil"
        ndk { abiFilters += listOf((project.findProperty("abi") as String?) ?: "arm64-v8a") }          // -Pabi=x86_64: the emulator
    }

    signingConfigs {
        create("release") {
            if (keystoreProperties.isNotEmpty()) {
                storeFile = rootProject.file(keystoreProperties["storeFile"] as String)
                storePassword = keystoreProperties["storePassword"] as String
                keyAlias = keystoreProperties["keyAlias"] as String
                keyPassword = keystoreProperties["keyPassword"] as String
            }
        }
    }

    buildTypes {
        // The test build lives next to a real LiChat (Michelle Z5 c): own package and name.
        debug {
            // -Pkennung=gross: once more beside the test app, with an account of its own („Test gross“)
            val beside = project.findProperty("kennung") as String?
            applicationIdSuffix = "." + (beside ?: "test")
            // -Pmessung: the same test app, but not debuggable – only so its CPU load counts (07ecc820: debug code is interpreted)
            isDebuggable = !project.hasProperty("messung")
            versionNameSuffix = "-test"
            // … and it can update itself from a test server on the computer (6a849621, tools/update-probe.py); -Pprobefassung=69: a newer one
            // -Psicherungalle=300: the daily backup every five minutes, to see it happen
            (project.findProperty("sicherungalle") as String?)?.let { buildConfigField("long", "SICHERUNG_ALLE_S", "${it.toLong()}L") }
            if (project.hasProperty("messung")) buildConfigField("String", "UPDATE_QUELLE", "\"http://127.0.0.1:8092/\"")
            manifestPlaceholders["appLabel"] = if (beside == null) "Test LiChat" else "Test " + (if (beside == "gross") "groß" else beside)
            manifestPlaceholders["testVor"] = "Test: "
        }
        release {
            manifestPlaceholders["appLabel"] = "LiChat"
            manifestPlaceholders["testVor"] = ""
            buildConfigField("String", "UPDATE_QUELLE", "\"https://lisoftware.de/lichat/download/\"")
            signingConfig = signingConfigs.getByName("release")
            // Not shrunk for now: JNA and the uniffi bindings work by reflection – safe first, smaller later.
            isMinifyEnabled = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }

    // Karte 68be1961: graues Symbol mit Band „TEST“ (src/testfassung, erzeugt von testfassung.py) für alles, was neben der echten App liegt
    sourceSets.getByName("debug").res.srcDir("src/testfassung/res")

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

// Built on Mike (JDK 21) as well: Kotlin's target pinned to Java's, or the two disagree.
kotlin { compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) } }

android {

    // Bewegungen aller Li-Apps (card f97a1bd3): LiMaterial als gemeinsamer Quellordner (~/LiMaterial/README.md)
    sourceSets["main"].java.srcDirs(
        "../../../LiMaterial/kern/src",
        "../../../LiMaterial/compose/src",
    )
    // The notification tones, the same files as on Ubuntu
    sourceSets["main"].res.srcDir("../../shared/toene")
    // The colour combinations (card e18e7a37), the same file as on Ubuntu
    sourceSets["main"].assets.srcDirs("../../shared/farben", "../../shared/mastodon/vorschlaege", "../../shared/schriften", "../../shared/hinweise", "../../shared/lizenzen")          // 4785b820: with their licences

    buildFeatures {
        compose = true
        buildConfig = true
    }

    testOptions {
        unitTests.isIncludeAndroidResources = true
        unitTests.all {
            // The core for this computer (JNA finds liblichat_core.so there): cargo build --release --features mobile
            it.maxHeapSize = "1536m"          // 512 MB were full after some 500 tests with pictures: 40 minutes instead of 6
            it.systemProperty("jna.library.path", rootProject.file("../core/target/release").absolutePath)
            it.systemProperty("robolectric.pixelCopyRenderMode", "hardware")
            it.systemProperty("lichat.server", rootProject.file("../server").absolutePath)
            // What is really in the release package, for LizenzenTest (161e53c3)
            it.jvmArgumentProviders.add(CommandLineArgumentProvider {
                val packed = configurations.getByName("releaseRuntimeClasspath").incoming
                    .artifactView { attributes { attribute(Attribute.of("artifactType", String::class.java), "android-classes-jar") } }
                    .artifacts.artifacts.map { a -> a.id.componentIdentifier }.filterIsInstance<org.gradle.api.artifacts.component.ModuleComponentIdentifier>()
                listOf("-Dlichat.bestandteile=" + packed.map { c -> "${c.group}:${c.module}:${c.version}" }.distinct().sorted().joinToString(","))
            })
            (project.findProperty("shots") as String?)?.let { folder -> it.systemProperty("lichat.shots", folder) }
        }
    }

    packaging {
        resources.excludes.add("/META-INF/{AL2.0,LGPL2.1}")
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.09.03")
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.activity:activity-compose:1.9.2")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.6")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-graphics")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.exifinterface:exifinterface:1.3.7")
    implementation("com.airbnb.android:lottie:6.6.0")          // TGS stickers (Lottie) – 32c97057
    // Voice calls (1ce3a760): Google's libwebrtc, built by the open webrtc-sdk project. Foreign data arrives here – keep it up to date.
    implementation("io.github.webrtc-sdk:android:150.7871.10")
    // QR codes to link a device (Olaf 09.10.): ZXing draws and reads them, CameraX for the camera – all on the phone (as LiCal).
    implementation("com.google.zxing:core:3.5.3")
    val cameraxVersion = "1.4.0"
    implementation("androidx.camera:camera-core:$cameraxVersion")
    implementation("androidx.camera:camera-camera2:$cameraxVersion")
    implementation("androidx.camera:camera-lifecycle:$cameraxVersion")
    implementation("androidx.camera:camera-view:$cameraxVersion")
    implementation("androidx.camera:camera-video:$cameraxVersion")        // round video messages (f097)
    // A clip for a status (7fb41993): made smaller and shorter on the phone – Media3 Transformer, no player.
    val media3 = "1.5.1"
    implementation("androidx.media3:media3-transformer:$media3")
    implementation("androidx.media3:media3-effect:$media3")
    implementation("androidx.media3:media3-exoplayer:$media3")
    implementation("androidx.media3:media3-common:$media3")
    constraints { implementation("com.google.guava:guava:33.7.2-android") }          // Media3 asks for 33.3.1 (1eccc999)
    // The Rust core through uniffi (JNA calls into liblichat_core.so).
    implementation("net.java.dev.jna:jna:5.17.0@aar")
    testImplementation("net.java.dev.jna:jna:5.17.0")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.13")
    testImplementation("io.github.takahirom.roborazzi:roborazzi:1.32.2")
    testImplementation("io.github.takahirom.roborazzi:roborazzi-compose:1.32.2")
    testImplementation("androidx.compose.ui:ui-test-junit4")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}
