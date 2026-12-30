#!/bin/sh
set -eu
CDPATH=''
cd "$(dirname "$0")"
if [ "$#" -ne 0 ]; then
    echo 'Usage: sh start.sh' >&2
    exit 2
fi
if command -v sha256sum >/dev/null 2>&1; then
    sha256sum -c SHA256SUMS >/dev/null
else
    shasum -a 256 -c SHA256SUMS >/dev/null
fi
# Reject an incomplete or mixed checkout before building.
(
    cd ../kit
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum -c SHA256SUMS >/dev/null
    else
        shasum -a 256 -c SHA256SUMS >/dev/null
    fi
)
docker compose version >/dev/null
platform=$(docker version --format '{{.Server.Os}}/{{.Server.Arch}}')
case "$platform" in
    linux/arm64|linux/amd64) ;;
    *) echo 'Use a local Linux container engine on ARM64 or AMD64.' >&2; exit 2 ;;
esac
base=$(sed -n '1s/^FROM //p' Dockerfile)
if ! local_platform=$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$base"); then
    echo "Install the pinned base image on the local engine first: $base" >&2
    exit 1
fi
if [ "$local_platform" != "$platform" ]; then
    echo "The installed base is $local_platform. This engine needs $platform." >&2
    exit 1
fi
(
    cd ..
    docker build --pull=false --network=none --platform "$platform" \
        -f workbench/Dockerfile -t rulf/k0:dp1-workbench-c1 .
)
docker compose -p rulf-dp1-workbench-c1 -f compose.yaml up \
    --pull never --no-build -d --wait --wait-timeout 180 desk
echo 'Open http://127.0.0.1:7863/'
echo 'Stop from workbench/ with docker compose -p rulf-dp1-workbench-c1 -f compose.yaml stop desk'
