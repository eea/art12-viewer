#!/bin/sh
# Run the test suite (and the lint checks) in the test image, the way the app
# runs: non-root, read-only root filesystem. The tests use their own
# PostgreSQL container, on a network of their own.
#
# Usage: test/run-tests.sh <test image>
#
# Writes the reports for SonarQube/Jenkins to $REPORTS_DIR (default
# test-reports/): coverage.xml and junit.xml.
#
# No bind mounts: on Jenkins the agent runs in a container, so its workspace
# does not exist for the Docker daemon.
set -eu

IMAGE="$1"
# the version production runs
POSTGRES_IMAGE="${POSTGRES_IMAGE:-postgres:13-alpine}"
NAME="${TESTS_NAME:-art12-tests-$$}"
NET="$NAME-net"
DB="$NAME-db"
REPORTS="$NAME-reports"
REPORTS_DIR="${REPORTS_DIR:-test-reports}"

cleanup() {
  docker rm -f -v "$REPORTS" "$DB" > /dev/null 2>&1 || true
  docker volume rm "$REPORTS" > /dev/null 2>&1 || true
  docker network rm "$NET" > /dev/null 2>&1 || true
}
trap cleanup EXIT

docker network create "$NET" > /dev/null
# Hosts are short network aliases: the container names hold the Jenkins build tag
# and can be longer than a DNS label (63 characters), which does not resolve.
docker run -d --name "$DB" --network "$NET" --network-alias db \
  -e POSTGRES_USER=art12 -e POSTGRES_PASSWORD=art12 -e POSTGRES_DB=art12test \
  "$POSTGRES_IMAGE" > /dev/null

# The reports go to a volume, writable by the app user, copied out at the end.
docker volume create "$REPORTS" > /dev/null
docker run --rm -v "$REPORTS:/reports" --user 0 --entrypoint python "$IMAGE" \
  -c "import os; os.chown('/reports', 10001, 10001)"

run() {
  docker run --rm --network "$NET" --read-only --tmpfs /tmp \
    -v "$REPORTS:/reports" \
    -e COVERAGE_FILE=/reports/.coverage \
    -e DB_USER_TEST=art12 -e DB_PASSWORD_TEST=art12 \
    -e DB_HOST_TEST=db -e DB_NAME_TEST=art12test \
    --entrypoint python "$IMAGE" "$@"
}

run -m flake8 art12 eea_integration testsuite

echo "Waiting for PostgreSQL..."
for _ in $(seq 60); do
  docker exec "$DB" pg_isready -q -U art12 -d art12test && break
  sleep 2
done
docker exec "$DB" pg_isready -q -U art12 -d art12test

rc=0
run -m pytest testsuite -p no:cacheprovider -q \
  --cov --cov-report=xml:/reports/coverage.xml --cov-report=term:skip-covered \
  --junitxml=/reports/junit.xml || rc=$?

# copy the reports out (also when tests failed)
rm -rf "$REPORTS_DIR" && mkdir -p "$REPORTS_DIR"
docker create --name "$REPORTS" -v "$REPORTS:/reports" "$IMAGE" > /dev/null
docker cp "$REPORTS:/reports/." "$REPORTS_DIR/"
rm -f "$REPORTS_DIR/.coverage"
ls -l "$REPORTS_DIR"

exit $rc
