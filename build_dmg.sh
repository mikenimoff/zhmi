#!/bin/zsh
set -euo pipefail
cd "${0:A:h}"

APP_DIR="build/Жми.app"
SIGN_IDENTITY="${CODE_SIGN_IDENTITY:--}"
NOTARIZE="${NOTARIZE:-$([[ "$SIGN_IDENTITY" != "-" ]] && echo 1 || echo 0)}"
if [[ "$NOTARIZE" == "1" && "$SIGN_IDENTITY" == "-" ]]; then
  print -u2 "Заверение Apple требует сертификат Developer ID Application."
  exit 1
fi
if [[ "${SKIP_BUILD:-0}" != "1" ]]; then
  BUNDLE_FFMPEG=1 ./build_app.sh
fi
python3 scripts/verify_bundle.py "$APP_DIR"
if [[ "$NOTARIZE" == "1" ]]; then
  ./scripts/notarize.sh "$APP_DIR"
  spctl --assess --type execute --verbose=2 "$APP_DIR"
fi

version=$(plutil -extract CFBundleShortVersionString raw -o - "$APP_DIR/Contents/Info.plist")
DMG="build/zhmi-$version-macOS-arm64.dmg"
staging=$(mktemp -d "$PWD/build/dmg.XXXXXX")
trap 'rm -rf "$staging"' EXIT
ditto "$APP_DIR" "$staging/Жми.app"
ln -s /Applications "$staging/Applications"
cat > "$staging/Установка.txt" <<'TEXT'
Установка «Жми»

1. Перетащите «Жми» в папку Applications («Программы»).
2. Извлеките диск «Жми».
3. Откройте «Жми» из папки «Программы».

Требуется Mac с Apple Silicon и macOS 15 или новее.
FFmpeg и ffprobe уже включены в приложение. Homebrew устанавливать не нужно.

Бесплатное приложение: https://nimoff.app/
Исходный код и новые версии: https://github.com/mikenimoff/zhmi
TEXT
if [[ "$NOTARIZE" != "1" ]]; then
  cat >> "$staging/Установка.txt" <<'TEXT'

Эта сборка пока не заверена Apple. При блокировке первого запуска:
«Готово» → «Системные настройки» → «Конфиденциальность и безопасность» →
«Всё равно открыть» для «Жми». Подтвердите запуск.
TEXT
fi
hdiutil create -volname "Жми" -srcfolder "$staging" -fs HFS+ -format UDZO -ov "$DMG"
sign_args=(--force --sign "$SIGN_IDENTITY")
if [[ "$SIGN_IDENTITY" != "-" ]]; then
  sign_args+=(--timestamp)
  if [[ -n "${CODE_SIGN_KEYCHAIN:-}" ]]; then
    sign_args+=(--keychain "$CODE_SIGN_KEYCHAIN")
  fi
fi
codesign "${sign_args[@]}" "$DMG"
if [[ "$NOTARIZE" == "1" ]]; then
  ./scripts/notarize.sh "$DMG"
  spctl --assess --type open --context context:primary-signature --verbose=2 "$DMG"
fi
hdiutil verify "$DMG"
cp "build/zhmi-ffmpeg-sources.tar.gz" "build/zhmi-$version-ffmpeg-sources.tar.gz"
(
  cd build
  shasum -a 256 "zhmi-$version-macOS-arm64.dmg" "zhmi-$version-ffmpeg-sources.tar.gz" > SHA256SUMS.txt
)
print "notarized=$NOTARIZE" > build/signing-status.txt
print "$DMG"
