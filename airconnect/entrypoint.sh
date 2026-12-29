#!/bin/sh
# Checks the settings and replaces itself with the selected bridge. The arguments are
# fixed here: there is no configuration file, settings page or API to change them.
# The bridge itself checks AIRCONNECT_SENDERS and AIRCONNECT_SPEAKER.
set -eu

fail() {
  echo "airconnect: $1" >&2
  exit 64
}

matches() { # value, extended regular expression for the whole value
  case $1 in *"
"*) return 1 ;; esac
  printf '%s\n' "$1" | grep -Eqx -- "$2"
}

bind=${AIRCONNECT_BIND:-}
codec=${AIRCONNECT_CODEC:-flac}
latency=${AIRCONNECT_LATENCY:-}
port=${AIRCONNECT_PORT:-46100}

matches "$bind" '(10|127|169\.254|172|192\.168)(\.[0-9]{1,3}){2,3}' ||
  fail "AIRCONNECT_BIND must be the private IPv4 address of this host"
[ "$bind" != "${AIRCONNECT_SPEAKER:-}" ] ||
  fail "AIRCONNECT_BIND and AIRCONNECT_SPEAKER must differ"
matches "$codec" 'flac(:[0-8])?|wav|pcm' || fail "AIRCONNECT_CODEC must be flac, wav or pcm"
matches "$latency" '([0-9]{1,4}(:[0-9]{1,4})?(:f)?)?' ||
  fail "AIRCONNECT_LATENCY must look like 1000:2000, in milliseconds"
if ! matches "$port" '[1-9][0-9]{3,4}' || [ "$port" -lt 1024 ] || [ "$port" -gt 65520 ]; then
  fail "AIRCONNECT_PORT must be between 1024 and 65520"
fi

# The first port takes UPnP events from the speaker, the 15 that follow are for AirPlay
# control, audio and the stream the speaker fetches.
set -- -Z -a "$((port + 1)):15" -c "$codec" -d all=warn -x /nonexistent
[ -z "$latency" ] || set -- "$@" -l "$latency"

case ${AIRCONNECT_MODE:-} in
  dlna) exec /usr/local/bin/airupnp -b "$bind:$port" "$@" ;;
  cast) [ "$codec" != pcm ] || fail "Cast does not play pcm, use flac or wav"
        exec /usr/local/bin/aircast -b "$bind" "$@" ;;
  *) fail "AIRCONNECT_MODE must be dlna or cast" ;;
esac
