#!/bin/bash
# The tests of OpenThinRDP's commits to FreeRDP (image/freerdp/freerdp.conf): the client against the sample server
# of FreeRDP, to which test-server.patch teaches NLA and enough of the USB and camera channels. Needs Docker and,
# for USB and cameras, a Linux host with sudo and the modules dummy_hcd, libcomposite, usb_f_*, cdc_acm,
# usb_storage and vivid.
# Usage: tests/freerdp/run.sh <FreeRDP source> [plain|asan|tsan] [events usb cameras]
# It works in <FreeRDP source>.test-<kind>; the source itself is not changed.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
SRC=$(cd "$1" && pwd)
KIND=${2:-plain}
shift $(($# > 1 ? 2 : 1))
TESTS=("${@:-events usb cameras}")
OTR=$HERE/../../rootfs/opt/openthinrdp
WORK=$SRC.test-$KIND
IMAGE=otr-freerdp-test

case $KIND in
  plain) SANITIZE=() ;;
  asan) SANITIZE=(-DWITH_SANITIZE_ADDRESS=ON) ;;
  tsan) SANITIZE=(-DWITH_SANITIZE_THREAD=ON) ;;
  *)
    echo "plain, asan or tsan, not $KIND"
    exit 2
    ;;
esac

# the image is built again only when the Dockerfile changed (its sum is a label of the image): a build downloads the
# packages of Debian
SUM=$(sha256sum <"$HERE/Dockerfile" | cut -c1-64)
if [ "$(docker image inspect -f '{{index .Config.Labels "otr.dockerfile"}}' $IMAGE 2>/dev/null)" != "$SUM" ]; then
  docker build -q --label otr.dockerfile="$SUM" -t "$IMAGE" - <"$HERE/Dockerfile" >/dev/null
fi
# what was compiled once is kept here (ccache), out of the work folders: a new copy or a cleaned one is built again
# in minutes, the three kinds share what they can
CACHE=${FREERDP_CCACHE:-$HOME/.cache/otr-freerdp-ccache}
mkdir -p "$CACHE"
mkdir -p "$WORK/build"
# only what changed is copied, so a second run builds only that
rm -rf "$WORK/new"
git -c advice.detachedHead=false clone -q "$SRC" "$WORK/new"
git -C "$WORK/new" apply "$HERE/test-server.patch"
mkdir -p "$WORK/src"
docker run --rm -v "$WORK":/w "$IMAGE" bash -c 'cd /w/new && rm -rf .git &&
  find . -type f | while read -r f; do cmp -s "$f" "/w/src/$f" || install -D -m 644 "$f" "/w/src/$f"; done'
rm -rf "$WORK/new"
docker run --rm -v "$WORK/src":/src -v "$WORK/build":/b -v "$CACHE":/ccache -e CCACHE_DIR=/ccache \
  -e CCACHE_BASEDIR=/src -e CCACHE_MAXSIZE=15G "$IMAGE" bash -c "
  grep -qs '^CMAKE_C_COMPILER_LAUNCHER:STRING=ccache' /b/CMakeCache.txt ||
    cmake -G Ninja -S /src -B /b -DCMAKE_C_COMPILER_LAUNCHER:STRING=ccache -DCMAKE_CXX_COMPILER_LAUNCHER:STRING=ccache \
    -DCMAKE_BUILD_TYPE=RelWithDebInfo -DWITH_RDPEUDP=ON \
    -DWITH_RDPEUDP_SERVER=ON -DWITH_SERVER=ON -DWITH_SAMPLE=ON -DWITH_PROXY=OFF -DWITH_SHADOW=OFF \
    -DWITH_CLIENT_SDL=OFF -DBUILD_TESTING=OFF -DWITH_KRB5=ON -DCHANNEL_URBDRC=ON -DCHANNEL_RDPECAM_CLIENT=ON \
    -DWITH_WAYLAND=OFF -DWITH_MANPAGES=OFF ${SANITIZE[*]} >/b/cmake.log
  nice ninja -C /b -j ${JOBS:-12} xfreerdp sfreerdp-server >/b/ninja.log || { grep -E 'error|FAILED' /b/ninja.log; exit 1; }"

# stdbuf, for the output line by line, is preloaded before the runtime of ASan
ASAN=detect_leaks=0:verify_asan_link_order=0
# the signal handler of FreeRDP 3.34.2 allocates: not reported; tsan.supp says the rest
TSAN=halt_on_error=0:second_deadlock_stack=1:report_signal_unsafe=0:suppressions=/t/tsan.supp
failed=0
# run <test> <docker options...>
run() {
  local test=$1
  shift
  echo "=== $test ($KIND)"
  timeout 900 docker run --rm "$@" -v "$WORK/src":/src:ro -v "$WORK/build":/b:ro -v "$HERE":/t:ro -v "$OTR":/otr:ro \
    -e PYTHONDONTWRITEBYTECODE=1 -e ASAN_OPTIONS="$ASAN" -e TSAN_OPTIONS="$TSAN" \
    "$IMAGE" python3 "/t/test_$test.py" || failed=1
}

# shellcheck disable=SC2068 # the words of the default are three tests
for test in ${TESTS[@]}; do
  case $test in
    events) run events --cap-add NET_ADMIN --sysctl net.ipv6.conf.all.disable_ipv6=0 ;;
    usb)
      for module in libcomposite "dummy_hcd num=6" cdc_acm; do
        read -ra words <<<"$module" # the parameter of a module is a word of its own
        sudo -n modprobe "${words[@]}"
      done
      run usb --privileged --net=host -v /dev/bus/usb:/dev/bus/usb -v /run/udev:/run/udev:ro \
        -v /sys/kernel/config:/sys/kernel/config
      # the gadget functions and the host drivers that came with the gadgets
      for module in dummy_hcd usb_f_fs usb_f_mass_storage usb_f_acm libcomposite cdc_acm uas usb_storage; do
        sudo -n modprobe -r "$module" 2>/dev/null || true
      done
      ;;
    cameras)
      sudo -n modprobe -r vivid 2>/dev/null || true
      sudo -n modprobe vivid n_devs=3 node_types=0x1,0x1,0x1
      sleep 1
      run cameras --privileged --net=host
      sudo -n modprobe -r vivid || true
      ;;
  esac
done
exit "$failed"
