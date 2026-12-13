#!/bin/zsh
set -euo pipefail
cd "${0:A:h:h}"

target="${1:?Укажите .app или .dmg для заверения Apple}"
auth=()
if [[ -n "${NOTARY_KEYCHAIN_PROFILE:-}" ]]; then
  auth=(--keychain-profile "$NOTARY_KEYCHAIN_PROFILE")
else
  : "${APPLE_ID:?Для заверения нужен APPLE_ID или NOTARY_KEYCHAIN_PROFILE}"
  : "${APPLE_TEAM_ID:?Для заверения нужен APPLE_TEAM_ID}"
  : "${APPLE_APP_SPECIFIC_PASSWORD:?Для заверения нужен APPLE_APP_SPECIFIC_PASSWORD}"
  auth=(--apple-id "$APPLE_ID" --team-id "$APPLE_TEAM_ID" --password "$APPLE_APP_SPECIFIC_PASSWORD")
fi
if [[ -n "${CODE_SIGN_KEYCHAIN:-}" ]]; then
  auth+=(--keychain "$CODE_SIGN_KEYCHAIN")
fi

temporary_dir=$(mktemp -d "$PWD/build/notary.XXXXXX")
trap 'rm -rf "$temporary_dir"' EXIT
upload="$target"
if [[ "$target" == *.app ]]; then
  upload="$temporary_dir/application.zip"
  ditto -c -k --sequesterRsrc --keepParent "$target" "$upload"
fi
xcrun notarytool submit "$upload" "${auth[@]}" --wait --timeout 30m --output-format json > "$temporary_dir/result.json"
if ! python3 - "$temporary_dir/result.json" <<'PY'
import json, sys
result = json.load(open(sys.argv[1]))
print('Notarization:', result.get('status'), result.get('id'))
sys.exit(0 if result.get('status') == 'Accepted' else 1)
PY
then
  submission_id=$(plutil -extract id raw -o - "$temporary_dir/result.json")
  xcrun notarytool log "$submission_id" "${auth[@]}" || true
  exit 1
fi
xcrun stapler staple "$target"
xcrun stapler validate "$target"
