#!/usr/bin/env bash
# Build and test the gateway and its test companion. Never publishes or contacts a LAN device.
set -euo pipefail
: "${IMAGE:?}" "${VERSION:?}" "${GITHUB_SHA:?}" "${RUNNER_TEMP:?}"

base=$(sed -n 's/^ARG PYTHON_IMAGE=//p' Dockerfile)
[[ "$base" =~ ^python:3\.12-alpine3\.[0-9]+@sha256:[a-f0-9]{64}$ ]]
docker pull "$base"
echo "Base image $base" >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
docker build --build-arg PYTHON_IMAGE="$base" \
  --label org.opencontainers.image.version="$VERSION" \
  --label org.opencontainers.image.source="${GITHUB_SERVER_URL:-https://github.com}/${GITHUB_REPOSITORY:-jaku00/Reflow-SJ9}" \
  --label org.opencontainers.image.revision="$GITHUB_SHA" -t "$IMAGE:gateway" .
git archive HEAD tests | tar -x -C "$RUNNER_TEMP"
docker build -t "$IMAGE:check" -f - "$RUNNER_TEMP/tests" <<EOF
FROM $IMAGE:gateway
COPY . ./tests
HEALTHCHECK NONE
CMD ["python", "-S", "-m", "tests.synology_check"]
EOF

echo "Test device identity proofs using the shipped Python dependencies"
docker run --rm --network none --read-only --cap-drop ALL \
  --security-opt no-new-privileges:true "$IMAGE:check" \
  python -c 'from cryptography import x509; import unittest; unittest.main(module="tests.test_device_auth", verbosity=2)'

echo "Verify packages, files and linked modules in both images"
for role in gateway check; do
  # Root without capabilities can read every image path but not write to the filesystem.
  docker run --rm -i --network none --read-only --cap-drop ALL --user 0:0 \
    --security-opt no-new-privileges:true "$IMAGE:$role" python -IS - < tests/image_inventory.py
done

echo "Verify the exact pull-only project without LAN access"
trap 'docker compose -f compose.pull.yml down' EXIT
docker compose -f compose.pull.yml up --pull never --abort-on-container-exit --exit-code-from check

echo "Verify hardening and favorites across two non-root containers"
test "$(docker image inspect "$IMAGE:gateway" --format '{{.Config.User}}')" = 10001:10001
docker compose -f compose.gateway.yml config --quiet
# The first volume starts empty. The second starts with a manually written INI file.
for phases in "write read" "seed extend reread"; do
  volume=$(mktemp -d)
  docker run --rm --network none --read-only --cap-drop ALL --cap-add CHOWN --user 0:0 \
    --security-opt no-new-privileges:true -v "$volume:/data" "$IMAGE:gateway" \
    python -IS -c "import os; os.chown('/data', 10001, 10001)"
  for phase in $phases; do
    docker run --rm -i --network none --read-only --cap-drop ALL \
      --security-opt no-new-privileges:true -v "$volume:/data" \
      "$IMAGE:gateway" python -S - "$phase" < tests/volume_smoke.py
  done
done
