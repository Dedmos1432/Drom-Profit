import java.net.URI

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.hilt.android)
    alias(libs.plugins.ksp)
}

val productionApiBaseUrl = "https://drom-profit.ru/"
val demoScenarioProperty = providers.gradleProperty("dromProfitDemoScenario").orNull
val dromProfitDemoEmpty = demoScenarioProperty == null &&
    providers.gradleProperty("dromProfitDemoEmpty").orElse("false").get().toBooleanStrict()
val dromProfitApiBaseUrl = providers.gradleProperty("dromProfitApiBaseUrl").orNull?.trim()
    ?: if (demoScenarioProperty != null || dromProfitDemoEmpty) "" else productionApiBaseUrl
val dromProfitTestCa = providers.gradleProperty("dromProfitTestCa").orNull?.let(rootProject::file)
val dromProfitTestIp = providers.gradleProperty("dromProfitTestIp").orElse("").get()
require(dromProfitTestIp in setOf("", "10.0.2.2", "127.0.0.1")) { "Тестовый IP должен указывать на локальный стенд." }
val testTrustResources = layout.buildDirectory.dir("generated/testTrust/res")
val generateTestTrust = tasks.register("generateTestTrustResources") {
    if (dromProfitTestCa != null) {
        inputs.file(dromProfitTestCa)
        inputs.property("testTrustHost", URI(dromProfitApiBaseUrl).host.orEmpty())
        outputs.dir(testTrustResources)
        doLast {
            require(dromProfitTestCa.isFile) { "Укажите PEM-файл тестового CA в dromProfitTestCa." }
            val raw = testTrustResources.get().dir("raw").asFile.apply { mkdirs() }
            dromProfitTestCa.copyTo(raw.resolve("r2_test_ca.pem"), overwrite = true)
            val xml = testTrustResources.get().dir("xml").asFile.apply { mkdirs() }
            xml.resolve("r2_network_security.xml").writeText("""
                <?xml version="1.0" encoding="utf-8"?>
                <network-security-config>
                    <base-config cleartextTrafficPermitted="false" />
                    <domain-config cleartextTrafficPermitted="false">
                        <domain includeSubdomains="false">${URI(dromProfitApiBaseUrl).host ?: error("Для тестового CA нужен HTTPS endpoint.")}</domain>
                        <trust-anchors>
                            <certificates src="system" />
                            <certificates src="@raw/r2_test_ca" />
                        </trust-anchors>
                    </domain-config>
                    <domain-config cleartextTrafficPermitted="true">
                        <domain includeSubdomains="false">10.0.2.2</domain>
                        <domain includeSubdomains="false">127.0.0.1</domain>
                    </domain-config>
                </network-security-config>
            """.trimIndent())
        }
    }
}
val dromProfitDemoScenario = demoScenarioProperty ?: if (dromProfitDemoEmpty) "empty" else "showcase"
require(dromProfitDemoScenario in setOf("empty", "seeded", "showcase", "negative", "list-error")) {
    "dromProfitDemoScenario должен быть empty, seeded, showcase, negative или list-error."
}
if (dromProfitApiBaseUrl.isNotBlank()) {
    val endpoint = runCatching { URI(dromProfitApiBaseUrl) }.getOrNull()
    require(
        endpoint != null &&
            endpoint.scheme in listOf("http", "https") &&
            endpoint.host != null &&
            endpoint.rawUserInfo == null &&
            endpoint.rawQuery == null &&
            endpoint.rawFragment == null
    ) {
        "dromProfitApiBaseUrl должен содержать базовый HTTP(S)-адрес без логина, запроса и фрагмента."
    }
}

android {
    namespace = "ru.dedmos.dromprofit"
    compileSdk = 37
    buildToolsVersion = "36.0.0"
    defaultConfig {
        applicationId = "ru.dedmos.dromprofit"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "1.0"

        buildConfigField("String", "DROM_PROFIT_API_BASE_URL", "\"$dromProfitApiBaseUrl\"")
        buildConfigField("String", "DROM_PROFIT_TEST_IP", "\"\"")
        buildConfigField("String", "DROM_PROFIT_DEMO_SCENARIO", "\"$dromProfitDemoScenario\"")
        buildConfigField("boolean", "DROM_PROFIT_DEMO_EMPTY", dromProfitDemoEmpty.toString())

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    val sharedFixtures = rootProject.file("../shared/fixtures")
    sourceSets.getByName("debug").assets.directories.add(sharedFixtures.absolutePath)
    if (dromProfitTestCa != null) sourceSets.getByName("debug").res.directories.add(testTrustResources.get().asFile.absolutePath)
    testOptions.unitTests.all { test ->
        val calculationVectors = sharedFixtures.resolve("calculation-tests.json")
        test.inputs.file(calculationVectors)
        test.systemProperty("dromProfitCalculationVectors", calculationVectors.absolutePath)
        test.inputs.files(
            sharedFixtures.resolve("money-contract-tests.json"),
            sharedFixtures.resolve("confirmation-plan-vectors.json"),
            sharedFixtures.resolve("demo-showcase.json"),
            sharedFixtures.resolve("demo-showcase-assessments.json"),
        )
        val negotiationVectors = rootProject.file("../shared/proposals/negotiation-2.0.0/vectors.json")
        test.inputs.file(negotiationVectors)
        test.systemProperty("dromProfitNegotiationVectors", negotiationVectors.absolutePath)
        test.systemProperty("dromProfitSharedFixtures", sharedFixtures.absolutePath)
    }

    buildTypes {
        getByName("debug") {
            buildConfigField("String", "DROM_PROFIT_TEST_IP", "\"$dromProfitTestIp\"")
            manifestPlaceholders["debugNetworkSecurityConfig"] =
                if (dromProfitTestCa == null) "@xml/debug_network_security" else "@xml/r2_network_security"
        }
        release {
            val releaseOrigin = dromProfitApiBaseUrl.ifBlank { productionApiBaseUrl }
            buildConfigField("String", "DROM_PROFIT_API_BASE_URL", "\"$releaseOrigin\"")
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
}

tasks.matching { it.name == "preDebugBuild" }.configureEach { dependsOn(generateTestTrust) }

dependencies {
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.material3)
    implementation(libs.androidx.compose.material.icons.extended)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.navigation.compose)
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.compose.ui.tooling.preview)

    implementation(libs.hilt.android)
    ksp(libs.hilt.android.compiler)
    implementation(libs.androidx.hilt.lifecycle.viewmodel.compose)

    implementation(libs.androidx.room.runtime)
    implementation(libs.androidx.room.ktx)
    ksp(libs.androidx.room.compiler)

    implementation(libs.androidx.datastore.preferences)

    implementation(libs.maplibre.compose)
    implementation(libs.play.services.location)

    testImplementation(libs.junit)
    testImplementation(libs.kotlinx.coroutines.test)

    androidTestImplementation(platform(libs.androidx.compose.bom))
    androidTestImplementation(libs.androidx.compose.ui.test.junit4)
    androidTestImplementation(libs.androidx.espresso.core)
    androidTestImplementation(libs.androidx.junit)
    androidTestImplementation(libs.androidx.room.testing)

    debugImplementation(libs.androidx.compose.ui.tooling)
    debugImplementation(libs.androidx.compose.ui.test.manifest)

    implementation(libs.retrofit)
    implementation(libs.gson)
}
