#!/bin/zsh
set -euo pipefail

cd "${0:A:h}"

APP_NAME="Жми"
APP_VERSION="1.8"
APP_BUILD="9"
BUILD_DIR="build"
APP_DIR="$BUILD_DIR/$APP_NAME.app"
MACOS_DIR="$APP_DIR/Contents/MacOS"
RESOURCES_DIR="$APP_DIR/Contents/Resources"
ICON_SOURCE="Resources/AppIconSource.png"
ICON_TRANSPARENT="$BUILD_DIR/AppIconTransparent.png"
SIGN_IDENTITY="${CODE_SIGN_IDENTITY:--}"

if [[ "$SIGN_IDENTITY" != "-" && "$SIGN_IDENTITY" != "Developer ID Application:"* ]]; then
  print -u2 "Для распространения нужен сертификат Developer ID Application."
  exit 1
fi

rm -rf "$APP_DIR"
mkdir -p "$MACOS_DIR" "$RESOURCES_DIR"
export CLANG_MODULE_CACHE_PATH="$PWD/$BUILD_DIR/ModuleCache"
export SWIFT_MODULECACHE_PATH="$CLANG_MODULE_CACHE_PATH"

swift -module-cache-path "$SWIFT_MODULECACHE_PATH" scripts/make_transparent_icon.swift "$ICON_SOURCE" "$ICON_TRANSPARENT"
cp "$ICON_TRANSPARENT" "$RESOURCES_DIR/AppLogo.png"
ICONSET="$BUILD_DIR/AppIcon.iconset"
mkdir -p "$ICONSET"
for size in 16 32 128 256 512; do
  sips -z "$size" "$size" "$ICON_TRANSPARENT" --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
  double_size=$((size * 2))
  sips -z "$double_size" "$double_size" "$ICON_TRANSPARENT" --out "$ICONSET/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$RESOURCES_DIR/AppIcon.icns"

swiftc \
  -parse-as-library \
  -module-cache-path "$SWIFT_MODULECACHE_PATH" \
  -target arm64-apple-macosx15.0 \
  -framework SwiftUI \
  -framework AppKit \
  -framework UserNotifications \
  -o "$MACOS_DIR/$APP_NAME" \
  Sources/ZhmiApp.swift

cat > "$APP_DIR/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>ru</string>
  <key>CFBundleExecutable</key>
  <string>Жми</string>
  <key>CFBundleIdentifier</key>
  <string>local.zhmi.compressor</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>Жми</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon.icns</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>1.8</string>
  <key>CFBundleVersion</key>
  <string>9</string>
  <key>LSMinimumSystemVersion</key>
  <string>15.0</string>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>NSSupportsAutomaticGraphicsSwitching</key>
  <true/>
</dict>
</plist>
PLIST

plutil -replace CFBundleShortVersionString -string "$APP_VERSION" "$APP_DIR/Contents/Info.plist"
plutil -replace CFBundleVersion -string "$APP_BUILD" "$APP_DIR/Contents/Info.plist"

if [[ "${BUNDLE_FFMPEG:-1}" == "1" ]]; then
  # Older CI configurations call this script without installing build dependencies.
  if [[ "${GITHUB_ACTIONS:-false}" == "true" ]] && ! command -v ffmpeg >/dev/null; then
    HOMEBREW_NO_AUTO_UPDATE=1 brew install ffmpeg
  fi
  python3 scripts/bundle_ffmpeg.py "$APP_DIR"
fi

sign_args=(--force --sign "$SIGN_IDENTITY")
if [[ "$SIGN_IDENTITY" != "-" ]]; then
  sign_args+=(--options runtime --timestamp)
  if [[ -n "${CODE_SIGN_KEYCHAIN:-}" ]]; then
    sign_args+=(--keychain "$CODE_SIGN_KEYCHAIN")
  fi
fi

# Sign nested code first; --deep is only used for verification, never signing.
while IFS= read -r -d '' binary; do
  codesign "${sign_args[@]}" "$binary"
done < <(find "$APP_DIR/Contents/Frameworks" "$APP_DIR/Contents/Helpers" -type f -print0 2>/dev/null || true)
codesign "${sign_args[@]}" "$APP_DIR"
codesign --verify --deep --strict "$APP_DIR"
if [[ "${GITHUB_ACTIONS:-false}" == "true" && "${BUNDLE_FFMPEG:-1}" == "1" ]]; then
  python3 scripts/verify_bundle.py "$APP_DIR"
fi
echo "$APP_DIR"
