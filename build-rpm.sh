#!/usr/bin/env bash
# Genera el tarball de fuentes y compila el RPM.
#
#   ./build-rpm.sh            # solo compilar
#   ./build-rpm.sh --install  # compilar y abrir SuperInstall
#   ./build-rpm.sh --clean    # limpiar antes de compilar
#
# Variables: TOPDIR (por defecto ./rpmbuild)
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
name=ps4-connect

install_after=0
clean=0
for arg in "$@"; do
	case "$arg" in
		-i|--install) install_after=1 ;;
		-c|--clean) clean=1 ;;
		-h|--help)
			sed -n '2,7p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
			exit 0
			;;
		*)
			echo "Opcion desconocida: $arg" >&2
			exit 2
			;;
	esac
done

version="$(python3 - "$root/pyproject.toml" <<'PY'
import sys, tomllib
with open(sys.argv[1], "rb") as handle:
    print(tomllib.load(handle)["project"]["version"])
PY
)"

topdir="${TOPDIR:-$root/rpmbuild}"
if [ "$clean" = 1 ]; then
	rm -rf "$topdir"
	rm -rf "${TMPDIR:-/tmp}/ps4-connect-rpmbuild"
fi
mkdir -p "$topdir"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS}

# Si la ruta del proyecto tiene espacios, rpmbuild falla en el post-procesado
# (add-det no soporta espacios). Se compila en un directorio temporal limpio.
builddir="$topdir/BUILD"
buildrootdir="$topdir/BUILDROOT"
case "$root" in
	*" "*)
		workdir="${TMPDIR:-/tmp}/ps4-connect-rpmbuild"
		mkdir -p "$workdir"/{BUILD,BUILDROOT}
		builddir="$workdir/BUILD"
		buildrootdir="$workdir/BUILDROOT"
		;;
esac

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

rpmbuild -bb "$root/packaging/rpm/$name.spec" \
	--define "_topdir $topdir" \
	--define "_sourcedir $topdir/SOURCES" \
	--define "_builddir $builddir" \
	--define "_buildrootdir $buildrootdir" \
	--define "_rpmdir $topdir/RPMS" \
	--define "_specdir $topdir/SPECS" \
	--define "_srcrpmdir $topdir/SRPMS"

rpmfile="$(ls -t "$topdir"/RPMS/noarch/"$name"-*.rpm 2>/dev/null | head -n1 || true)"
echo
echo "RPM generado:"
[ -n "$rpmfile" ] && echo "  $rpmfile" || find "$topdir/RPMS" -name '*.rpm'

if [ "$install_after" = 1 ]; then
	if ! command -v superinstall >/dev/null 2>&1; then
		echo "No se encontro superinstall. Instala a mano con:" >&2
		echo "  sudo rpm -i \"$rpmfile\"" >&2
		exit 1
	fi
	if [ -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
		echo "SuperInstall necesita entorno grafico (DISPLAY/WAYLAND_DISPLAY)." >&2
		exit 1
	fi
	echo "Abriendo SuperInstall con: $rpmfile"
	exec superinstall "$rpmfile"
fi
