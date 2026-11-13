#!/bin/sh
set -eu
: "${JAVA_HOME:?Set JAVA_HOME to a Java 21 JDK}"
: "${BUILD_DIR:?Set BUILD_DIR to an empty, task-owned directory}"
[ -d "$BUILD_DIR" ] && [ -z "$(ls -A "$BUILD_DIR")" ] || { echo 'BUILD_DIR must exist and be empty' >&2; exit 1; }
"$JAVA_HOME/bin/javac" --release 21 -d "$BUILD_DIR" "${SMOKE_SOURCE:-tests/java-smoke/Smoke.java}"
"$JAVA_HOME/bin/java" -cp "$BUILD_DIR" Smoke
