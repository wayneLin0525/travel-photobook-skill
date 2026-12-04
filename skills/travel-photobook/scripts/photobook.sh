#!/bin/sh
# Bootstrap uses OS tools only; the engine carries Python and all Python dependencies.
set -eu
skill_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
if [ -n "${PHOTOBOOK_ENGINE:-}" ]; then exec "$PHOTOBOOK_ENGINE" "$@"; fi
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64) platform=macos-arm64 ;;
  Darwin-x86_64)
    if [ "$(sysctl -in sysctl.proc_translated 2>/dev/null || true)" = 1 ]; then
      platform=macos-arm64
    else platform=macos-x64; fi ;;
  Linux-x86_64) platform=linux-x64 ;;
  *) printf '%s\n' '尚未发布此系统/架构的运行包。' >&2; exit 2 ;;
esac
manifest_for() {
  if [ -f "$skill_dir/assets/runtime/$1.url" ] || [ -f "$skill_dir/assets/runtime/$1.sha256" ]; then
    printf '%s\n' "$skill_dir/assets/runtime/$1"
  else printf '%s\n' "$skill_dir/scripts/runtime-$1"; fi
}
manifest=$(manifest_for "$platform")
if [ "$platform" = macos-arm64 ]; then
  current=$(sw_vers -productVersion)
  if [ "${current%%.*}" = 13 ]; then
    legacy=$(manifest_for macos-arm64-13)
    if [ -f "$legacy.url" ] && [ -f "$legacy.sha256" ]; then manifest=$legacy; fi
  fi
fi
if [ -f "$manifest.minos" ]; then
  minimum=$(cat "$manifest.minos")
  current=$(sw_vers -productVersion)
  if ! awk -v current="$current" -v minimum="$minimum" 'BEGIN {
    if (minimum !~ /^[0-9]+([.][0-9]+)*$/) exit 1
    split(current, a, "."); split(minimum, b, ".")
    for (i = 1; i <= 3; i++) {
      if (a[i]+0 < b[i]+0) exit 1
      if (a[i]+0 > b[i]+0) exit 0
    }
  }'; then
    printf '此 %s 运行包最低需要 macOS %s，当前为 %s。\n' "$platform" "$minimum" "$current" >&2
    exit 2
  fi
fi
version=0.3.0
# In a source checkout, use the independently built local candidate on this platform.
repo_root="$skill_dir/../.."
candidate="$repo_root/dist/$version-$platform/photobook-engine/photobook-engine"
if [ "${legacy:-}" != "$manifest" ] && [ -f "$repo_root/pyproject.toml" ] && [ -x "$candidate" ]; then exec "$candidate" "$@"; fi
if [ -n "${PHOTOBOOK_CACHE:-}" ]; then cache=$PHOTOBOOK_CACHE
elif [ "$(uname -s)" = Darwin ]; then cache="$HOME/Library/Caches/travel-photobook"
else cache="${XDG_CACHE_HOME:-$HOME/.cache}/travel-photobook"; fi
if [ ! -f "$manifest.url" ] || [ ! -f "$manifest.sha256" ]; then
  printf '%s\n' "尚未配置 $platform 的已发布运行包。请查看此平台的支持状态。" >&2; exit 2
fi
url=$(cat "$manifest.url"); expected=$(cat "$manifest.sha256")
case "$url" in
  https://*) ;;
  file://*) [ "${PHOTOBOOK_ALLOW_LOCAL_RELEASE:-0}" = 1 ] || { printf '%s\n' '本地发行仅用于开发验证。' >&2; exit 2; } ;;
  *) printf '%s\n' '运行包下载地址不合法。' >&2; exit 2 ;;
esac
case "$expected" in *[!0-9a-f]*|'') exit 2 ;; esac
[ "${#expected}" -eq 64 ] || exit 2
target="$cache/runtime/$version/$platform-$expected"
engine="$target/photobook-engine/photobook-engine"
if [ ! -x "$engine" ] || [ ! -f "$target/.ready" ]; then
  mkdir -p "$cache/runtime/$version"
  install_lock="$cache/runtime/$version/.lock-$platform-$expected"
  attempts=0
  until mkdir "$install_lock" 2>/dev/null; do
    if [ -f "$install_lock/pid" ]; then
      owner=$(cat "$install_lock/pid")
      case "$owner" in *[!0-9]*|'') ;; *)
        if ! kill -0 "$owner" 2>/dev/null; then rm -f "$install_lock/pid"; rmdir "$install_lock" 2>/dev/null || true; continue; fi ;;
      esac
    fi
    if [ -x "$engine" ] && [ -f "$target/.ready" ]; then exec "$engine" "$@"; fi
    attempts=$((attempts+1))
    [ "$attempts" -le 30 ] || { printf '%s\n' '另一任务正在准备运行组件，助手应稍后重试。' >&2; exit 2; }
    sleep 1
  done
  printf '%s\n' "$$" > "$install_lock/pid"
  staging=$(mktemp -d "$cache/runtime/$version/.install-XXXXXX")
  trap 'rm -rf "$staging"; rm -f "$install_lock/pid"; rmdir "$install_lock" 2>/dev/null || true' EXIT HUP INT TERM
  curl --fail --location --retry 3 --connect-timeout 20 "$url" -o "$staging/runtime.zip"
  if command -v sha256sum >/dev/null 2>&1; then actual=$(sha256sum "$staging/runtime.zip" | cut -d ' ' -f 1)
  elif command -v openssl >/dev/null 2>&1; then actual=$(openssl dgst -sha256 -r "$staging/runtime.zip" | cut -d ' ' -f 1)
  elif command -v shasum >/dev/null 2>&1; then actual=$(LC_ALL=C LANG=C shasum -a 256 "$staging/runtime.zip" | cut -d ' ' -f 1)
  else printf '%s\n' '系统缺少SHA-256校验工具，拒绝未校验安装。' >&2; exit 2; fi
  [ "$actual" = "$expected" ] || { printf '%s\n' '运行包SHA-256校验失败，拒绝安装。' >&2; exit 2; }
  mkdir "$staging/unpacked"
  unzip -q "$staging/runtime.zip" -d "$staging/unpacked"
  [ -f "$staging/unpacked/photobook-engine/photobook-engine" ] || exit 2
  chmod +x "$staging/unpacked/photobook-engine/photobook-engine"
  printf '%s\n' "$expected" > "$staging/unpacked/.ready"
  if [ -e "$target" ]; then
    [ -f "$target/.ready" ] || { printf '%s\n' '现有运行包不完整，请保留诊断后重新安装。' >&2; exit 2; }
  else mv "$staging/unpacked" "$target"; fi
  rm -rf "$staging"; rm -f "$install_lock/pid"; rmdir "$install_lock"; trap - EXIT HUP INT TERM
fi
exec "$engine" "$@"
