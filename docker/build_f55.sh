#!/bin/sh
# Builds opentsense:f55-cacti from docker/Dockerfile.f55. Run from the repo root. The context is ../../_build/f55-cacti,
# holding `git archive` of CACTI_COMMIT (make it with: git -C <clone> archive --format=tar $CACTI_COMMIT -o <ctx>/cacti-1ffd8df.tar).
set -eu
. docker/versions.env
CTX=../../_build/f55-cacti
docker build -f docker/Dockerfile.f55 -t opentsense:f55-cacti --build-arg CACTI_TAR_SHA256="$CACTI_TAR_SHA256" "$CTX"
docker image inspect opentsense:f55-cacti --format '{{.Id}}'
MSYS_NO_PATHCONV=1 docker run --rm --entrypoint cat opentsense:f55-cacti /opt/cacti/CHECKSUM
