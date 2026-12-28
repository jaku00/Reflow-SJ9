#!/usr/bin/env bash
# Usage: scan_images.sh LABEL=IMAGE... Reports every finding and rejects fixable critical ones.
# With REPORT_ONLY=1 the critical check is skipped, for already published images.
set -euo pipefail
: "${RUNNER_TEMP:?}"
trivy="$RUNNER_TEMP/trivy"
if [[ ! -x "$trivy" ]]; then
  curl -fsSL --retry 3 https://github.com/aquasecurity/trivy/releases/download/v0.77.0/trivy_0.77.0_Linux-64bit.tar.gz -o "$RUNNER_TEMP/scanner.tgz"
  echo "c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6  $RUNNER_TEMP/scanner.tgz" | sha256sum -c -
  tar xzf "$RUNNER_TEMP/scanner.tgz" -C "$RUNNER_TEMP" trivy
fi
for target in "$@"; do
  label=${target%%=*}
  report="$RUNNER_TEMP/$label.json"
  "$trivy" image --image-src docker --scanners vuln --no-progress --format json -o "$report" "${target#*=}"
  "$trivy" convert --format table --severity HIGH,CRITICAL "$report"
  python3 -S -m tools.scan_summary "$label" "$report"
  if [[ -z "${REPORT_ONLY:-}" ]]; then
    jq -e '[.Results[]?.Vulnerabilities[]? | select(.Severity=="CRITICAL" and (.FixedVersion // "")!="")] | length == 0' "$report"
  fi
done
