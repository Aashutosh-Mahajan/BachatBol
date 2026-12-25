plugins {
    kotlin("jvm") version "2.0.21"
}

group = "in.bachatbol.parser"
version = "1.0.0"

repositories {
    mavenCentral()
}

dependencies {
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
}

kotlin {
    jvmToolchain(17)
}
