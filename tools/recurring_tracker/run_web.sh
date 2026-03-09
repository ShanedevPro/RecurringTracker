#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "$script_dir/../.." && pwd)"

cat <<EOF
The Gradio UI has been retired.

Use the native SwiftUI app instead:
  $repo_root/apps/RecurringTrackerMac/run.sh

Or:
  cd $repo_root/apps/RecurringTrackerMac
  swift run
EOF

exit 1
