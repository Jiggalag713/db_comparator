#!/usr/bin/env bash
# Installs the built deb into a clean Ubuntu container and smoke-tests it.
# Usage: packaging/deb/install-test.sh [deb_path]
#   deb_path - the .deb to test (default packaging/deb/output/dbcomparator_*_amd64.deb)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

DEB_PATH="${1:-}"
if [[ -z "${DEB_PATH}" ]]; then
    DEB_PATH="$(ls "${SCRIPT_DIR}"/output/dbcomparator_*_amd64.deb | head -n 1)"
fi
DEB_PATH="$(cd "$(dirname "${DEB_PATH}")" && pwd)/$(basename "${DEB_PATH}")"

# The GUI itself cannot start without a display; the smoke test verifies
# package installation, launcher presence and a CLI run against an
# unreachable database (expected exit code 1 with a written summary).
docker run --rm \
    -v "${DEB_PATH}:/pkgs/dbcomparator.deb:ro" \
    ubuntu:24.04 \
    bash -euo pipefail -c '
        export DEBIAN_FRONTEND=noninteractive
        apt-get update -qq
        apt-get install -y /pkgs/dbcomparator.deb
        dpkg -s dbcomparator | grep -q "^Status: install ok installed$"
        set -x
        test -x /opt/dbcomparator/dbcomparator
        test -x /opt/dbcomparator-cli/dbcomparator-cli
        test -x /usr/bin/dbcomparator
        test -x /usr/bin/dbcomparator-cli
        test -f /usr/share/applications/dbcomparator.desktop
        test -f /usr/share/pixmaps/dbcomparator.png
        mkdir -p /tmp/results
        CONFIG="$(mktemp)"
        echo "{}" > "${CONFIG}"
        set +e
        COMPARATOR_RESULTS_DIR=/tmp/results \
            /usr/bin/dbcomparator-cli --config "${CONFIG}"
        CODE=$?
        set -e
        test "${CODE}" -eq 1
        find /tmp/results -name summary.json | grep -q summary.json
        echo "deb install smoke test passed (cli exit ${CODE})"
    '
