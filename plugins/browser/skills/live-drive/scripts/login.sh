# 在子 shell 內 source。只透過環境變數交給 Playwright，不輸出值。
load_login() {
  local key value
  unset LIVE_DRIVE_USERNAME LIVE_DRIVE_PASSWORD
  for key in username password; do
    value="$(awk -v key="live-drive-$key:" '
      index($0, key) == 1 {
        sub(/^[^:]+:[[:blank:]]*/, "")
        sub(/[[:space:]]+$/, "")
        value = $0
        count++
      }
      END { if (count != 1) exit 1; print value }
    ' < "$1")" || return 1
    case "$value" in
      \"*\"|\'*\') value="${value:1:${#value}-2}" ;;
    esac
    [[ -n $value ]] || return 1
    if [[ $key == username ]]; then LIVE_DRIVE_USERNAME=$value
    else LIVE_DRIVE_PASSWORD=$value; fi
  done
  export LIVE_DRIVE_USERNAME LIVE_DRIVE_PASSWORD
}
