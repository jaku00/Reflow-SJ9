#!/bin/sh
# Usage: build.sh SOURCES POLICY OUTPUT. Compiles airupnp and aircast from source.
# SANITIZE=1 builds with AddressSanitizer and UndefinedBehaviorSanitizer for tests.
set -eu
src=$(cd "$1" && pwd)
policy=$(cd "$2" && pwd)
mkdir -p "$3"
out=$(cd "$3" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
: "${CC:=gcc}"

# Signed overflow is defined and null checks are kept, this code relies on both.
flags="-std=gnu17 -g0 -fPIE -fwrapv -fno-strict-aliasing -fno-delete-null-pointer-checks
  -Wformat -Werror=format-security -Werror=implicit-function-declaration
  -Werror=incompatible-pointer-types -Werror=int-conversion
  -ffile-prefix-map=$src=. -ffile-prefix-map=$policy=policy -ffile-prefix-map=$work=build"
if [ -n "${SANITIZE:-}" ]; then
  flags="$flags -O1 -g -fno-omit-frame-pointer -U_FORTIFY_SOURCE
    -fsanitize=address,undefined -fno-sanitize=alignment -fno-sanitize-recover=all"
  link="-fsanitize=address,undefined"
else
  flags="$flags -O2 -fstack-protector-strong -fstack-clash-protection
    -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=2 -ffunction-sections -fdata-sections"
  # musl gives threads the stack size of the executable header, its default is too small.
  link="-s -Wl,--gc-sections,-z,relro,-z,now,-z,noexecstack,-z,stack-size=2097152"
fi
flags=$(printf %s "$flags" | tr -s "\n " " ")

cmake -S "$src/pupnp" -B "$work/pupnp" -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER="$CC" -DCMAKE_C_FLAGS="$flags -I$policy" \
  -DCMAKE_INSTALL_PREFIX="$work/upnp" -DCMAKE_INSTALL_LIBDIR=lib \
  -DUPNP_BUILD_SHARED=OFF -DUPNP_BUILD_SAMPLES=OFF -DUPNP_ENABLE_IPV6=OFF \
  -DUPNP_ENABLE_DEVICE_API=OFF -DUPNP_ENABLE_WEBSERVER=OFF -DUPNP_ENABLE_TESTING=OFF \
  -DUPNP_ENABLE_TESTING_INTEGRATION=OFF -DUPNP_ENABLE_BACKTRACE=OFF \
  -DUPNP_ENABLE_OPEN_SSL=OFF -DDOWNLOAD_AND_BUILD_DEPS=OFF
cmake --build "$work/pupnp" -j "$(nproc)"
cmake --install "$work/pupnp"

defines="-DNDEBUG -D_GNU_SOURCE -D_FILE_OFFSET_BITS=64 -DUPNP_STATIC_LIB -DPB_FIELD_16BIT
  -DSSL_STATIC_LIB -DOPENSSL_SUPPRESS_DEPRECATED"
include="-I$policy -I$src/airconnect/common -I$src/crosstools/src -I$src/dmap-parser
  -I$src/libcodecs/addons -I$src/libpupnp/addons -I$src/libraop/src -I$src/mdnssd
  -I$src/mdnssvc -I$src/nanopb -I$work/upnp/include/upnp"

compile() { # group, then sources
  group=$1
  shift
  mkdir -p "$work/$group"
  # Report the errors of all files, not only of the first one.
  failed=
  for file in "$@"; do
    # shellcheck disable=SC2086
    $CC $flags $defines $include -I"$(dirname "$file")" -c "$file" \
      -o "$work/$group/$(basename "$file" .c).o" || failed=1
  done
  [ -z "$failed" ] || errors=1
}

errors=
x="$src/crosstools/src"
compile common "$policy/bridge_policy.c" \
  "$x/cross_util.c" "$x/cross_log.c" "$x/cross_net.c" "$x/cross_thread.c" "$x/platform.c" "$x/cross_ssl.c" \
  "$src/libraop/src/raop_server.c" "$src/libraop/src/raop_streamer.c" "$src/libraop/src/alac.c" \
  "$src/dmap-parser/dmap_parser.c" "$src/libcodecs/addons/encoder.c" "$src/libpupnp/addons/ixmlextra.c" \
  "$src/mdnssd/mdnssd.c" "$src/mdnssvc/mdns.c" "$src/mdnssvc/mdnsd.c"
u="$src/airconnect/airupnp/src"
compile airupnp "$u/airupnp.c" "$u/avt_util.c" "$u/mr_util.c" "$u/config_upnp.c"
c="$src/airconnect/aircast/src"
compile aircast "$c/aircast.c" "$c/castcore.c" "$c/cast_util.c" "$c/cast_parse.c" "$c/config_cast.c" \
  "$c/castmessage.pb.c" "$src/nanopb/pb_common.c" "$src/nanopb/pb_decode.c" "$src/nanopb/pb_encode.c"

[ -z "$errors" ] || exit 1

libs="-lFLAC -lssl -lcrypto -lm -lpthread"
# shellcheck disable=SC2086
$CC $flags $link -pie -o "$out/airupnp" "$work"/airupnp/*.o "$work"/common/*.o \
  "$work/upnp/lib/libupnp.a" "$work/upnp/lib/libixml.a" $libs
# shellcheck disable=SC2086
$CC $flags $link -pie -o "$out/aircast" "$work"/aircast/*.o "$work"/common/*.o \
  "$work/upnp/lib/libixml.a" -ljansson $libs
sha256sum "$out/airupnp" "$out/aircast"
