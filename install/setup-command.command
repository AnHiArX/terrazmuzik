#!/bin/bash
cd "$(dirname "$0")"

# Automatically compile the latest Swift changes into the app bundle
SWIFT_FILE="HomemuzikSetup.swift"
APP_EXEC="HomemuzikSetup.app/Contents/MacOS/HomemuzikSetup"

if [ -f "$SWIFT_FILE" ]; then
    echo "Compiling latest changes in $SWIFT_FILE..."
    mkdir -p "$(dirname "$APP_EXEC")"
    swiftc -O -o "$APP_EXEC" "$SWIFT_FILE" -framework AppKit
    if [ $? -ne 0 ]; then
        echo "Compilation failed! Check your Swift syntax."
        exit 1
    fi
fi

# Launch the updated app
open "./HomemuzikSetup.app"