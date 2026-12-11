#!/usr/bin/env bash
# Genera el tarball de fuentes y compila el RPM.
#   ./packaging/rpm/build-rpm.sh
# Variables: TOPDIR (por defecto ./rpmbuild)
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../.." && pwd)"
name=ps4-connect
version="$(python3 - "$root/pyproject.toml" <<'PY'
import sys, tomllib
with open(sys.argv[1], "rb") as handle:
    print(tomllib.load(handle)["project"]["version"])
PY
)"
topdir="${TOPDIR:-$root/rpmbuild}"
mkdir -p "$topdir"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS}

tarball="$topdir/SOURCES/$name-$version.tar.gz"
tar -C "$root" \
	--exclude='./rpmbuild' \
	--exclude='./.git' \
	--exclude='./build' \
	--exclude='./dist' \
	--exclude='./.pytest_cache' \
	--exclude='*.egg-info' \
	--exclude='__pycache__' \
	--exclude='*.pyc' \
	--transform "s,^\.,$name-$version," \
	-czf "$tarball" .

rpmbuild -bb "$here/$name.spec" \
	--define "_topdir $topdir" \
	--define "_sourcedir $topdir/SOURCES" \
	--define "_builddir $topdir/BUILD" \
	--define "_rpmdir $topdir/RPMS" \
	--define "_specdir $topdir/SPECS" \
	--define "_srcrpmdir $topdir/SRPMS"

echo
echo "RPM generado en: $topdir/RPMS/"
find "$topdir/RPMS" -name '*.rpm' -printf '  %p\n'
