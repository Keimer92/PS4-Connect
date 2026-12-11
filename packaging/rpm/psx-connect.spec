%global debug_package %{nil}

# Macros de Python: en un entorno con python3-devel ya vienen definidas.
%{!?__python3:%global __python3 /usr/bin/python3}
%{!?python3_version:%global python3_version %(%{__python3} -c "import sys; print('%d.%d' % sys.version_info[:2])")}
%{!?python3_sitelib:%global python3_sitelib %{_prefix}/lib/python%{python3_version}/site-packages}

Name:           ps4-connect
Version:        0.1.0
Release:        1%{?dist}
Summary:        Conexion automatica y puente HID para mandos PS4/clon

License:        GPL-3.0-or-later
URL:            https://github.com/keimer/ps4-connect
Source0:        %{name}-%{version}.tar.gz

BuildArch:      noarch
Requires:       python3
Requires:       python3-evdev
Requires:       python3-pyside6
Requires:       bluez
Requires:       systemd
Requires:       polkit

%description
PS4 Connect mantiene conectado un mando PS4 o un clon de DualShock 4 y lo
expone como gamepad virtual en Linux.

Algunos clones abren el canal HID antes de que el enlace Bluetooth este
cifrado; el kernel lo rechaza y el mando termina desconectandose. El puente
abre los canales desde el PC una vez cifrado el enlace, mantiene el
emparejamiento del clon y traduce los informes HID a un gamepad estandar
(uinput). Tambien permite configurar el color de la luz LED.

Incluye un servicio de usuario systemd, una regla udev para /dev/uinput y una
accion polkit para ajustar UserspaceHID en BlueZ.

%prep
%autosetup -n %{name}-%{version}

%build
# Paquete Python puro: no hay nada que compilar.

%install
install -d "%{buildroot}%{python3_sitelib}/ps4connect"
install -m644 src/ps4connect/*.py "%{buildroot}%{python3_sitelib}/ps4connect/"

install -d "%{buildroot}%{_bindir}"
cat > "%{buildroot}%{_bindir}/ps4connect" <<'EOF'
#!/usr/bin/python3
from ps4connect.cli import main
raise SystemExit(main())
EOF
chmod 0755 "%{buildroot}%{_bindir}/ps4connect"

install -Dpm644 packaging/systemd/ps4-connect.service \
    "%{buildroot}%{_userunitdir}/ps4-connect.service"
install -Dpm644 packaging/udev/70-ps4-connect.rules \
    "%{buildroot}%{_udevrulesdir}/70-ps4-connect.rules"
install -Dpm644 packaging/modules-load.d/ps4-connect.conf \
    "%{buildroot}%{_modulesloaddir}/ps4-connect.conf"
install -Dpm644 packaging/polkit/org.ps4connect.policy \
    "%{buildroot}%{_datadir}/polkit-1/actions/org.ps4connect.policy"
install -Dpm755 packaging/libexec/set-userspacehid \
    "%{buildroot}%{_libexecdir}/ps4-connect/set-userspacehid"
install -Dpm644 packaging/desktop/ps4-connect.desktop \
    "%{buildroot}%{_datadir}/applications/ps4-connect.desktop"
install -Dpm644 packaging/metainfo/org.ps4connect.PS4Connect.metainfo.xml \
    "%{buildroot}%{_metainfodir}/org.ps4connect.PS4Connect.metainfo.xml"
install -Dpm644 packaging/icons/ps4-connect.svg \
    "%{buildroot}%{_iconsdir}/hicolor/scalable/apps/ps4-connect.svg"
install -Dpm644 packaging/man/ps4connect.1 \
    "%{buildroot}%{_mandir}/man1/ps4connect.1"

%post
if [ -x /usr/bin/udevadm ]; then
    /usr/bin/udevadm control --reload-rules >/dev/null 2>&1 || :
    /usr/bin/udevadm trigger --subsystem-match=misc --sysname-match=uinput >/dev/null 2>&1 || :
fi
echo "Activa el servicio con: systemctl --user enable --now ps4-connect.service"

%postun
if [ -x /usr/bin/udevadm ]; then
    /usr/bin/udevadm control --reload-rules >/dev/null 2>&1 || :
fi

%files
%license LICENSE
%doc README.md
%{_bindir}/ps4connect
%{python3_sitelib}/ps4connect
%{_userunitdir}/ps4-connect.service
%{_udevrulesdir}/70-ps4-connect.rules
%{_modulesloaddir}/ps4-connect.conf
%{_datadir}/polkit-1/actions/org.ps4connect.policy
%{_libexecdir}/ps4-connect/set-userspacehid
%{_datadir}/applications/ps4-connect.desktop
%{_metainfodir}/org.ps4connect.PS4Connect.metainfo.xml
%{_iconsdir}/hicolor/scalable/apps/ps4-connect.svg
%{_mandir}/man1/ps4connect.1*

%changelog
* Wed Dec 09 2026 Keimer <keimer@localhost> - 0.1.0-1
- Paquete inicial: puente HID, servicio de usuario, LED, udev y polkit.
