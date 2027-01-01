#!/bin/bash
set -eu
for m in "" "-DPRO_HDR_JPEG" "-DPRO_HDR_JPEG -DPRO_MOVIE_RAW -DPRO_CLARITY_AHEAD -DPRO_HDR_HEIF"; do
 echo "$m"
 cc -O2 -DPRO_HOST_TEST -DPRO_MSG_SIM -Imain/payload/src $m main/tests/test_message_box.c -o build/test-msg && build/test-msg || exit 1
done
