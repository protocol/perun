plugins {
    kotlin("jvm") version "1.9.22"
    application
}

repositories {
    mavenCentral()
}

dependencies {
    implementation("com.beust:jcommander:1.78")
    implementation("info.picocli:picocli:4.7.5")
    implementation("org.commonmark:commonmark:0.30.1")
    implementation("org.apache.avro:avro:1.12.0")
    implementation("com.nimbusds:nimbus-jose-jwt:10.9")
    implementation("org.owasp.encoder:encoder:1.6.0")
    implementation("org.objenesis:objenesis:3.6")
    implementation("org.dom4j:dom4j:2.1.4")
    // testImplementation("org.hamcrest:hamcrest:99.0")  unreleased
}
