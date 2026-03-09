#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

repo_root=""
if command -v git >/dev/null 2>&1; then
  repo_root="$(git -C "$script_dir" rev-parse --show-toplevel 2>/dev/null || true)"
fi
if [[ -z "$repo_root" ]]; then
  repo_root="$(cd "$script_dir/../.." && pwd)"
fi

find_python() {
  local candidate
  for candidate in python3.12 python3.11 python3.10; do
    if command -v "$candidate" >/dev/null 2>&1; then
      echo "$candidate"
      return 0
    fi
  done
  return 1
}

python_bin="$(find_python || true)"
if [[ -z "$python_bin" ]]; then
  cat <<'EOF' >&2
ERROR: Python 3.10+ is required for recurring_tracker.
Please install Python 3.10 or newer, then re-run bootstrap.sh.
EOF
  exit 2
fi

tools_root="$repo_root/.tools/recurring_tracker"
venv_dir="$tools_root/.venv"
pip_cache_dir="$tools_root/pip-cache"

mkdir -p "$tools_root" "$pip_cache_dir"

if [[ ! -d "$venv_dir" ]]; then
  "$python_bin" -m venv "$venv_dir"
fi

pip="$venv_dir/bin/pip"
python_exec="$venv_dir/bin/python"

export PIP_CACHE_DIR="$pip_cache_dir"

"$pip" install -U pip

if [[ -s "$script_dir/requirements.txt" ]]; then
  "$pip" install -r "$script_dir/requirements.txt"
fi

swiftc_bin=""
if command -v xcrun >/dev/null 2>&1 && xcrun --find swiftc >/dev/null 2>&1; then
  swiftc_bin="$(xcrun --find swiftc)"
elif command -v swiftc >/dev/null 2>&1; then
  swiftc_bin="$(command -v swiftc)"
fi

swift_bridge=""
if [[ -n "$swiftc_bin" ]]; then
  swift_cache_dir="$tools_root/swift-cache"
  mkdir -p "$swift_cache_dir"
  if CLANG_MODULE_CACHE_PATH="$swift_cache_dir" SWIFTPM_MODULECACHE_OVERRIDE="$swift_cache_dir" \
    "$swiftc_bin" "$script_dir/calendar_sync.swift" -o "$tools_root/calendar_sync" >/dev/null 2>&1; then
    swift_bridge="$tools_root/calendar_sync"
  fi
fi

echo "Installed recurring_tracker environment:"
"$python_exec" --version
echo "Venv: $venv_dir"
if [[ -n "$swift_bridge" ]]; then
  echo "Calendar bridge: $swift_bridge"
else
  echo "Calendar bridge: runtime xcrun swift fallback"
fi
echo "SwiftUI app: $repo_root/apps/RecurringTrackerMac/run.sh"
echo "Legacy web entrypoint: retired"
