plugins {
    java
    application
}

repositories {
    mavenCentral()
}

dependencies {
    implementation("org.assertj:assertj-core:3.26.0")
    implementation("io.github.classgraph:classgraph:4.8.180")
    implementation("net.bytebuddy:byte-buddy:1.15.0")
    implementation("org.javassist:javassist:3.30.2-GA")
    implementation("org.commonmark:commonmark-ext-gfm-tables:0.28.0")
    implementation("com.jayway.jsonpath:json-path:2.9.0")
    implementation("org.reflections:reflections:0.10.2")
    implementation("com.univocity:univocity-parsers:2.9.1")
    // testImplementation("org.hamcrest:hamcrest:99.0")  unreleased
}
