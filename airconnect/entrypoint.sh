#!/bin/sh
# Checks the settings and replaces itself with the selected bridge. The arguments are
# fixed here: there is no configuration file, settings page or API to change them.
# The bridge itself checks AIRCONNECT_SENDERS and AIRCONNECT_SPEAKER.
set -eu

fail() {
  echo "airconnect: $1" >&2
  exit 64
}

number() { # value, most digits. No grep here: the one in Alpine miscounts repetitions.
  case $1 in '' | *[!0-9]*) return 1 ;; esac
  [ "${#1}" -le "$2" ]
}

valid_latency() { # RTP or RTP:HTTP, with an optional :f at the end
  value=${1%:f}
  number "${value%%:*}" 4 || return 1
  case $value in *:*) number "${value#*:}" 4 ;; esac
}

bind=${AIRCONNECT_BIND:-}
codec=${AIRCONNECT_CODEC:-flac}
latency=${AIRCONNECT_LATENCY:-}
port=${AIRCONNECT_PORT:-46100}

private=
case $bind in
  *[!0-9.]*) ;;
  10.*.*.* | 192.168.*.* | 169.254.*.* | 172.1[6-9].*.* | 172.2[0-9].*.* | 172.3[01].*.*) private=1 ;;
esac
[ -n "$private" ] || fail "AIRCONNECT_BIND must be the private IPv4 address of this host"
[ "$bind" != "${AIRCONNECT_SPEAKER:-}" ] ||
  fail "AIRCONNECT_BIND and AIRCONNECT_SPEAKER must differ"
case $codec in
  flac | flac:[0-8] | wav | pcm) ;;
  *) fail "AIRCONNECT_CODEC must be flac, wav or pcm" ;;
esac
[ -z "$latency" ] || valid_latency "$latency" ||
  fail "AIRCONNECT_LATENCY must look like 1000:2000, in milliseconds"
if ! number "$port" 5 || [ "$port" -lt 1024 ] || [ "$port" -gt 65520 ]; then
  fail "AIRCONNECT_PORT must be between 1024 and 65520"
fi

# The 16 ports are for AirPlay control, audio and the stream the speaker fetches.
set -- -Z -b "$bind" -a "$port:16" -c "$codec" -d all=warn -x /nonexistent
[ -z "$latency" ] || set -- "$@" -l "$latency"

case ${AIRCONNECT_MODE:-} in
  dlna) exec /usr/local/bin/airupnp "$@" ;;
  cast) [ "$codec" != pcm ] || fail "Cast does not play pcm, use flac or wav"
        exec /usr/local/bin/aircast "$@" ;;
  *) fail "AIRCONNECT_MODE must be dlna or cast" ;;
esac
