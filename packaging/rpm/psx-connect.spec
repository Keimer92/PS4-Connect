%global debug_package %{nil}

# Macros de Python: en un entorno con python3-devel ya vienen definidas.
%{!?__python3:%global __python3 /usr/bin/python3}
%{!?python3_version:%global python3_version %(%{__python3} -c "import sys; print('%d.%d' % sys.version_info[:2])")}
%{!?python3_sitelib:%global python3_sitelib %{_prefix}/lib/python%{python3_version}/site-packages}

Name:           psx-connect
Version:        0.1.0
Release:        9%{?dist}
Summary:        Conexion automatica y puente HID para mandos PS4 y Xbox

License:        GPL-3.0-or-later
URL:            https://github.com/keimer/psx-connect
Source0:        %{name}-%{version}.tar.gz

BuildArch:      noarch
Requires:       python3
Requires:       python3-evdev
Requires:       python3-pyside6
Requires:       bluez
Requires:       systemd
Requires:       polkit

%description
PSX Connect mantiene conectado un mando PS4 o un clon de DualShock 4 y lo
expone como gamepad virtual en Linux.

Algunos clones abren el canal HID antes de que el enlace Bluetooth este
cifrado; el kernel lo rechaza y el mando termina desconectandose. El puente
abre los canales desde el PC una vez cifrado el enlace, mantiene el
emparejamiento del clon y traduce los informes HID a un gamepad estandar
(uinput). Tambien permite configurar el color de la luz LED.

Para mandos Xbox (originales y clones) detecta los dispositivos y precarga
el driver xpad al arrancar, evitando que algunos clones se reenumeren como
mando PlayStation en el primer enchufe.

Incluye un servicio de usuario systemd, una regla udev para /dev/uinput y una
accion polkit para ajustar UserspaceHID en BlueZ.

%prep
%autosetup -n %{name}-%{version}

%build
# Paquete Python puro: no hay nada que compilar.

%install
install -d "%{buildroot}%{python3_sitelib}/psxconnect"
install -m644 src/psxconnect/*.py "%{buildroot}%{python3_sitelib}/psxconnect/"

install -d "%{buildroot}%{_bindir}"
cat > "%{buildroot}%{_bindir}/psxconnect" <<'EOF'
#!/usr/bin/python3
from psxconnect.cli import main
raise SystemExit(main())
EOF
chmod 0755 "%{buildroot}%{_bindir}/psxconnect"

install -Dpm644 packaging/systemd/psx-connect.service \
    "%{buildroot}%{_userunitdir}/psx-connect.service"
install -Dpm644 packaging/udev/70-psx-connect.rules \
    "%{buildroot}%{_udevrulesdir}/70-psx-connect.rules"
install -Dpm644 packaging/modules-load.d/psx-connect.conf \
    "%{buildroot}%{_modulesloaddir}/psx-connect.conf"
install -Dpm644 packaging/dracut/psx-connect.conf \
    "%{buildroot}%{_sysconfdir}/dracut.conf.d/psx-connect.conf"
install -Dpm644 packaging/polkit/org.psxconnect.policy \
    "%{buildroot}%{_datadir}/polkit-1/actions/org.psxconnect.policy"
install -Dpm755 packaging/libexec/set-userspacehid \
    "%{buildroot}%{_libexecdir}/psx-connect/set-userspacehid"
install -Dpm644 packaging/desktop/psx-connect.desktop \
    "%{buildroot}%{_datadir}/applications/psx-connect.desktop"
install -Dpm644 packaging/autostart/psx-connect.desktop \
    "%{buildroot}%{_sysconfdir}/xdg/autostart/psx-connect.desktop"
install -Dpm644 packaging/metainfo/org.psxconnect.PSXConnect.metainfo.xml \
    "%{buildroot}%{_metainfodir}/org.psxconnect.PSXConnect.metainfo.xml"
install -Dpm644 packaging/icons/psx-connect.svg \
    "%{buildroot}%{_iconsdir}/hicolor/scalable/apps/psx-connect.svg"
install -Dpm644 packaging/man/psxconnect.1 \
    "%{buildroot}%{_mandir}/man1/psxconnect.1"

%post
if [ -x /usr/bin/udevadm ]; then
    /usr/bin/udevadm control --reload-rules >/dev/null 2>&1 || :
    /usr/bin/udevadm trigger --subsystem-match=misc --sysname-match=uinput >/dev/null 2>&1 || :
fi
echo "Activa el servicio con: systemctl --user enable --now psx-connect.service"

%postun
if [ -x /usr/bin/udevadm ]; then
    /usr/bin/udevadm control --reload-rules >/dev/null 2>&1 || :
fi

%posttrans
# Regenera el initramfs para que xpad se cargue antes del USB.
if command -v dracut >/dev/null 2>&1; then
    dracut -f >/dev/null 2>&1 || :
fi

%files
%license LICENSE
%doc README.md
%{_bindir}/psxconnect
%{python3_sitelib}/psxconnect
%{_userunitdir}/psx-connect.service
%{_udevrulesdir}/70-psx-connect.rules
%{_modulesloaddir}/psx-connect.conf
%{_sysconfdir}/dracut.conf.d/psx-connect.conf
%{_datadir}/polkit-1/actions/org.psxconnect.policy
%{_libexecdir}/psx-connect/set-userspacehid
%{_datadir}/applications/psx-connect.desktop
%{_sysconfdir}/xdg/autostart/psx-connect.desktop
%{_metainfodir}/org.psxconnect.PSXConnect.metainfo.xml
%{_iconsdir}/hicolor/scalable/apps/psx-connect.svg
%{_mandir}/man1/psxconnect.1*

%changelog
* Fri Dec 11 2026 Keimer <keimer@localhost> - 0.1.0-9
- Deteccion de mandos Xbox «detectados pero sin datos» (urbnum congelado).
- Aviso en la pestana del mando, en `psxconnect xbox` y en `diagnose`:
  desenchufar y volver a enchufar el cable una vez.
- Documentado que los clones 045e:028e no se recuperan por software tras un
  arranque en frio; el initramfs solo evita la carrera de `xpad`.
* Fri Dec 11 2026 Keimer <keimer@localhost> - 0.1.0-8
- Carga xpad desde el initramfs (dracut) para que los clones Xbox
  respondan en el primer arranque sin reconectar.
* Thu Dec 10 2026 Keimer <keimer@localhost> - 0.1.0-7
- Vista dibujado del mando Xbox redibujada.
- Activacion automatica de la pestaña al tocar un boton, D-pad o trigger.
- Rumble de mandos Xbox por force feedback (FF_RUMBLE).
* Thu Dec 10 2026 Keimer <keimer@localhost> - 0.1.0-6
- Normalizacion de ejes por AbsInfo (arregla sticks y drift en Xbox).
- Dibujo del mando Xbox en la GUI.
- Pestanas «PS4 Controller N» / «Xbox Controller N» con orden estable.
* Thu Dec 10 2026 Keimer <keimer@localhost> - 0.1.0-5
- Pestanas de mandos Xbox en la GUI: mapeado, drift, triggers y motores.
- Vibracion de mandos Xbox por force feedback de evdev.
- Logo en la cabecera de la GUI y en la barra de tareas.
* Thu Dec 10 2026 Keimer <keimer@localhost> - 0.1.0-4
- Renombrado a PSX Connect (paquete psx-connect, modulo psxconnect).
- Soporte de mandos Xbox originales y clones: deteccion y precarga de xpad.
- Nuevo logo hibrido PlayStation + Xbox.
* Thu Dec 10 2026 Keimer <keimer@localhost> - 0.1.0-3
- Vista previa del LED al mover el cursor en el selector de color.
- Cambio de color casi inmediato (ordenes LED al puente).
* Thu Dec 10 2026 Keimer <keimer@localhost> - 0.1.0-2
- Instancia unica del puente y la GUI.
- Autoarranque de la GUI minimizada en la bandeja.
* Wed Dec 09 2026 Keimer <keimer@localhost> - 0.1.0-1
- Paquete inicial: puente HID, servicio de usuario, LED, udev y polkit.
