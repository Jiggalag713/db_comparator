#!/usr/bin/env bash
# Assembles the deb package from the PyInstaller onedir output.
# Usage: packaging/deb/build.sh [dist_dir] [output_dir]
#   dist_dir   - directory produced by PyInstaller for the GUI (default dist/dbcomparator)
#   output_dir - where the .deb is written (default packaging/deb/output)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

DIST_DIR="${1:-${REPO_ROOT}/dist/dbcomparator}"
CLI_DIST_DIR="${CLI_DIST_DIR:-${REPO_ROOT}/dist/dbcomparator-cli}"
OUTPUT_DIR="${2:-${SCRIPT_DIR}/output}"

VERSION="$(grep -Po '(?<=^version = ")[^"]+' "${REPO_ROOT}/pyproject.toml")"
PACKAGE_ROOT="$(mktemp -d)"
trap 'rm -rf "${PACKAGE_ROOT}"' EXIT

# Debian control metadata
install -d "${PACKAGE_ROOT}/DEBIAN"
sed "s/@VERSION@/${VERSION}/" "${SCRIPT_DIR}/control" \
    > "${PACKAGE_ROOT}/DEBIAN/control"

# Application files (PyInstaller onedir, GUI and CLI bundles side by side)
install -d "${PACKAGE_ROOT}/opt/dbcomparator" "${PACKAGE_ROOT}/opt/dbcomparator-cli"
cp -r "${DIST_DIR}/." "${PACKAGE_ROOT}/opt/dbcomparator/"
cp -r "${CLI_DIST_DIR}/." "${PACKAGE_ROOT}/opt/dbcomparator-cli/"

# CLI and GUI launchers on PATH
install -d "${PACKAGE_ROOT}/usr/bin"
cat > "${PACKAGE_ROOT}/usr/bin/dbcomparator" <<'LAUNCHER'
#!/bin/sh
exec /opt/dbcomparator/dbcomparator "$@"
LAUNCHER
cat > "${PACKAGE_ROOT}/usr/bin/dbcomparator-cli" <<'LAUNCHER'
#!/bin/sh
exec /opt/dbcomparator-cli/dbcomparator-cli "$@"
LAUNCHER
chmod 0755 "${PACKAGE_ROOT}/usr/bin/dbcomparator" \
    "${PACKAGE_ROOT}/usr/bin/dbcomparator-cli"

# Desktop entry and menu icon
install -d "${PACKAGE_ROOT}/usr/share/applications" \
    "${PACKAGE_ROOT}/usr/share/pixmaps"
install -m 0644 "${SCRIPT_DIR}/dbcomparator.desktop" \
    "${PACKAGE_ROOT}/usr/share/applications/dbcomparator.desktop"
install -m 0644 "${REPO_ROOT}/resources/slowpoke.png" \
    "${PACKAGE_ROOT}/usr/share/pixmaps/dbcomparator.png"

mkdir -p "${OUTPUT_DIR}"
dpkg-deb --root-owner-group --build "${PACKAGE_ROOT}" \
    "${OUTPUT_DIR}/dbcomparator_${VERSION}_amd64.deb"

echo "Package written to ${OUTPUT_DIR}/dbcomparator_${VERSION}_amd64.deb"
