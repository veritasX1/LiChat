package io.github.veritasx1.lichat

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Karte 282f223b: Im Paket steckt kein Werbe-, Statistik- oder KI-Dienst. Verglichen wird die Liste der gepackten Bibliotheken mit einer
 *  Sperrliste, in allen Li-Apps dieselbe. Was nicht darauf steht oder als Quelltext einkopiert ist, findet dieser Prüffall nicht. */
class NoServicesTest {
    private val groups = """
        com.google.android.gms com.google.firebase com.google.mlkit com.google.ads com.google.ai com.google.genai com.google.android.datatransport
        com.google.android.ump com.google.android.libraries.ads com.crashlytics io.fabric com.facebook com.appsflyer com.adjust com.amplitude com.mixpanel
        com.segment io.sentry com.bugsnag com.flurry com.unity3d.ads com.unity3d.ads-mediation com.applovin com.mopub com.ironsource com.vungle com.chartboost
        com.inmobi com.criteo com.taboola com.onesignal com.microsoft.appcenter com.microsoft.clarity com.newrelic com.datadoghq io.branch com.braze com.appboy
        com.clevertap com.kochava com.singular com.yandex.android io.appmetrica com.huawei.hms com.huawei.agconnect com.instabug com.posthog org.matomo
        org.piwik ly.count com.smartlook com.uxcam com.hotjar com.heapanalytics com.localytics com.leanplum com.airship com.urbanairship com.moengage
        com.batch.android io.embrace com.splunk com.dynatrace com.appdynamics com.comscore com.nielsen com.umeng com.tencent.bugly com.tencent.mm
        com.aallam.openai com.openai com.anthropic dev.langchain4j ai.koog com.cohere com.amazonaws software.amazon.awssdk com.azure
    """.trim().split(Regex("\\s+"))
    private val words = Regex("(^|[^a-z])(analytics|telemetry|crashlytics|tracker|tracking|advertising|admob|attribution)([^a-z]|$)")

    private fun blocked(part: String): Boolean {
        val group = part.substringBefore(':')
        return groups.any { group == it || group.startsWith("$it.") } || words.containsMatchIn(part.lowercase())
    }

    @Test fun nothingOfTheKindIsPacked() {
        val packed = System.getProperty("lichat.bestandteile").orEmpty().split(",").filter { it.isNotEmpty() }
        assertTrue("no list", packed.any { it.startsWith("androidx.") } && packed.all { it.count { c -> c == ':' } >= 2 })
        assertEquals(emptyList<String>(), packed.filter(::blocked))
    }

    @Test fun theListKnowsThem() {
        val services = listOf(
            "com.google.firebase:firebase-analytics:22.0.0",
            "com.google.android.gms:play-services-ads:23.0.0",
            "com.facebook.android:audience-network-sdk:6.17.0",
            "io.sentry:sentry-android-core:7.0.0",
            "com.google.ai.client.generativeai:generativeai:0.9.0",
            "com.example:some-analytics:1.0")
        assertEquals(services, services.filter(::blocked))
        val harmless = listOf(
            "com.google.zxing:core:3.5.3",
            "com.google.guava:listenablefuture:1.0",
            "androidx.tracing:tracing:1.2.0",
            "com.microsoft.onnxruntime:onnxruntime-android:1.30.0")
        assertEquals(emptyList<String>(), harmless.filter(::blocked))
    }
}
