# PSX Connect

Conexión automática y puente HID para mandos PS4 y Xbox (originales y clones)
en Linux.

El puente abre los canales HID del mando (PSM 17 y 19) desde el PC cuando el
enlace Bluetooth ya está cifrado, y traduce los informes del mando a un
gamepad virtual (`uinput`). También mantiene el emparejamiento del clon y
permite configurar el color del LED.

Para los mandos Xbox (que gestiona el driver `xpad` del kernel) la aplicación
los detecta, los muestra en el estado y precarga `xpad` **desde el initramfs**
(dracut), antes de que el kernel enumere el USB. Así se evita la carrera del
primer enchufe, en la que algunos clones o se reenumera como mando PlayStation
o quedan «detectados» pero sin enviar datos. Cargarlo solo en
`modules-load.d` llega tarde; el initramfs sí llega antes.

Aun con `xpad` cargado a tiempo, algunos clones con cable se quedan mudos en
el arranque en frío: aceptan los paquetes de salida (LED y vibración) pero su
endpoint de entrada nunca responde. Se ha comprobado que ese estado **no se
recupera por software** (reset de dispositivo o de puerto, ciclo de energía del
puerto, reautorizar, recargar el driver, `clear halt`); solo lo revive un ciclo
físico del conector. Por eso la aplicación detecta el caso, avisa en la pestaña
del mando y en `psxconnect xbox`/`diagnose`, y pide desenchufar y volver a
enchufar el cable una vez.

En la GUI cada mando Xbox aparece como su propia pestaña «Xbox Controller N»,
con el dibujo de un mando Xbox y el mismo seguimiento que los PS4: mapeado de
botones y ejes en vivo, sticks y triggers, test de drift y prueba de motores
(vibración por force feedback del propio mando). Las pestañas conservan su
número mientras la aplicación sigue abierta.

> Estado: paquete Python + CLI + tests, empaquetado RPM con udev, polkit y
> servicio de usuario, y GUI Qt con bandeja, pestañas multi-mando, test de
> drift y prueba de motores.

## Instalación

```bash
python3 -m pip install --user .
psxconnect install
```

`install` crea el servicio de usuario `psx-connect.service`, el lanzador de
escritorio, el autoarranque de la GUI en la bandeja
(`~/.config/autostart/psx-connect.desktop`) y aplica una vez
`UserspaceHID=false` en `/etc/bluetooth/input.conf` (pide contraseña con
`pkexec`). También deja `xpad` precargado en el initramfs
(`/etc/dracut.conf.d/psx-connect.conf` + `dracut -f`) para que los clones Xbox
funcionen en el primer arranque sin reconectarlos.

Requisitos: BlueZ, `python3-evdev` y un `/dev/uinput` accesible por el usuario.

## Uso

```bash
psxconnect                 # abre la GUI (o el menú si no hay entorno gráfico)
psxconnect gui             # interfaz gráfica Qt
psxconnect gui --tray      # GUI minimizada en el área de notificaciones
psxconnect menu            # menú de texto
psxconnect install         # aplica el fix y activa el servicio
psxconnect test            # prueba la conexión ahora
psxconnect pair            # re-empareja (mando en modo Share+PS)
psxconnect led 0000FF      # color del LED (RRGGBB o auto)
psxconnect status          # estado del servicio y del mando
psxconnect diagnose        # informe de diagnóstico
psxconnect xbox            # estado del soporte Xbox (xpad y mandos)
psxconnect wii             # estado del soporte Wii (Wiimote / Wii U Pro)
psxconnect uninstall       # desinstala el servicio
psxconnect daemon          # ejecuta el puente en primer plano
```

Uso normal: enciende el mando con **PS**. Si es la primera vez o el clon
perdió la clave, ponlo en modo emparejamiento (**Share + PS**) y ejecuta
`psxconnect pair`.

Wiimote / Wii U Pro: el mando lo lleva el driver del kernel `hid-wiimote`
(`psxconnect wii` muestra su estado). Para emparejarlo, pulsa el **botón rojo
SYNC** (dentro de la tapa de las pilas) y ejecuta `psxconnect pair` o espera
al servicio; BlueZ responde el PIN automáticamente. Tras emparejarlo se
reconecta al pulsar cualquier botón. Los botones **1 + 2** no emparejan ni
habilitan reconexión automática: solo funcionan sin emparejar si el sistema
tiene `ClassicBondedOnly=false`. En la GUI aparece como su propia pestaña
«Wiimote N», con el dibujo del mando, el D-pad, los botones, la batería y la
vibración.

## Arquitectura

| Módulo | Responsabilidad |
| --- | --- |
| `psxconnect.bluetooth` | Envoltorio de `bluetoothctl` y filtrado de mandos |
| `psxconnect.bluez` | Monitor D-Bus de BlueZ (estado por eventos) |
| `psxconnect.inputdev` | Detección del dispositivo de entrada operativo |
| `psxconnect.hid` | Canales L2CAP, parseo de informes y paquete LED |
| `psxconnect.gamepad` | Creación del gamepad virtual (`uinput`) |
| `psxconnect.bridge` | Sesión HID y bucle del servicio |
| `psxconnect.pairing` | Emparejamiento que persiste en clones |
| `psxconnect.config` | Configuración (`led = RRGGBB`) |
| `psxconnect.service` | Servicio systemd, lanzador y ajuste de Bluetooth |
| `psxconnect.diagnostics` | Estado e informe de diagnóstico |
| `psxconnect.gui` / `gui_qt` | Interfaz gráfica Qt6 (PySide6) |
| `psxconnect.theme` | Paletas y hoja de estilos (oscuro, claro o sistema) |
| `psxconnect.controller_view` | Test visual del mando |
| `psxconnect.i18n` | Traducciones es/en |
| `psxconnect.cli` | Interfaz de línea de comandos |

El gamepad virtual se anuncia con el layout estándar de Linux (el de
`xpad`/Xbox 360) porque es el que SDL, los navegadores y la mayoría de juegos
mapean correctamente. El mando físico sigue siendo el PS4/clon.

## Empaquetado RPM

El paquete incluye la unidad de usuario en `/usr/lib/systemd/user`, el
autoarranque de la GUI en `/etc/xdg/autostart`, la regla udev de
`/dev/uinput`, la carga del módulo `uinput`, la acción polkit
`org.psxconnect.set-userspacehid` y el helper root
`/usr/libexec/psx-connect/set-userspacehid`.

```bash
./build-rpm.sh            # solo compilar
./build-rpm.sh --install  # compilar y abrir SuperInstall
./build-rpm.sh --clean    # limpiar y recompilar
```

Con `make`: `make rpm`, `make rpm-install` y `make rpm-clean`.

Para hacerlo con doble clic, usa el lanzador
`Compilar e instalar RPM.desktop` de la raíz: abre `build-rpm-gui.py`, una
ventana que muestra el progreso de compilación y permite instalar el RPM con
SuperInstall o con `pkexec rpm -U` (la contraseña se pide con polkit).

El lanzador de la aplicación abre la GUI Qt sin terminal; si se inicia con el
sistema (`--tray`) queda directamente en el área de notificaciones.

Si no usas SuperInstall:

```bash
sudo rpm -U rpmbuild/RPMS/noarch/psx-connect-*.rpm
systemctl --user enable --now psx-connect.service
```

Tras instalar el RPM, `psxconnect install` solo activa el servicio (la unidad
ya está en el sistema) y, si hace falta, aplica `UserspaceHID=false` mediante
polkit. El RPM regenera el initramfs en la instalación para que `xpad` se
cargue antes que el USB. Para desplegar un usuario de sesión con `uinput`
accesible, la regla udev añade `uaccess` a `/dev/uinput`.

## Desarrollo

```bash
python3 -m unittest discover -s tests -v
```

Los tests no necesitan dependencias extra (solo `unittest`).

## Licencia

GPL-3.0-or-later. Ver `LICENSE`.
