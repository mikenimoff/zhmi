#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."

tag="${1:?Укажите тег релиза, например v1.8}"
version="${tag#v}"
[[ "$version" =~ ^[0-9]+([.][0-9]+)*$ ]] || { echo 'Некорректная версия релиза' >&2; exit 1; }
assets=("build/zhmi-$version-macOS-arm64.dmg" "build/zhmi-$version-ffmpeg-sources.tar.gz" "build/SHA256SUMS.txt")
for asset in "${assets[@]}" build/signing-status.txt; do
  test -s "$asset"
done
(cd build && shasum -a 256 -c SHA256SUMS.txt)

cat > build/release-notes.md <<'TEXT'
Установка на Mac с Apple Silicon и macOS 15 или новее:

1. Скачайте файл `zhmi-*-macOS-arm64.dmg` из Assets ниже.
2. Откройте DMG и перетащите «Жми» в Applications («Программы»).
3. Извлеките диск и запустите «Жми» из «Программ».

FFmpeg и ffprobe включены в приложение. Устанавливать Homebrew и дополнительные пакеты не требуется.

Исходники встроенного FFmpeg и его библиотек доступны в архиве `zhmi-*-ffmpeg-sources.tar.gz` рядом с DMG. FFmpeg распространяется по GPL-3.0-or-later; лицензии компонентов включены в приложение. Контрольные суммы файлов — в `SHA256SUMS.txt`.
TEXT
if [[ "$(cat build/signing-status.txt)" == 'notarized=1' ]]; then
  cat >> build/release-notes.md <<'TEXT'

Приложение и DMG подписаны Developer ID и заверены Apple.
TEXT
else
  cat >> build/release-notes.md <<'TEXT'

Эта сборка пока не заверена Apple. DMG упрощает установку, но при первом запуске macOS может заблокировать приложение. Для версии из этого репозитория: «Готово» → «Системные настройки» → «Конфиденциальность и безопасность» → «Всё равно открыть» для «Жми». Подтвердите запуск. Глобально отключать защиту macOS не требуется.
TEXT
fi

if gh release view "$tag" >/dev/null 2>&1; then
  gh release upload "$tag" "${assets[@]}" --clobber
else
  gh release create "$tag" "${assets[@]}" --verify-tag --title "Жми $version" --notes-file build/release-notes.md
fi
