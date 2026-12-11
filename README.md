# PS4 Connect

Conexión automática y puente HID para mandos PS4 y clones en Linux.

El puente abre los canales HID del mando (PSM 17 y 19) desde el PC cuando el
enlace Bluetooth ya está cifrado, y traduce los informes del mando a un
gamepad virtual (`uinput`). También mantiene el emparejamiento del clon y
permite configurar el color del LED.

> Estado: paquete Python + CLI + tests (fase 1) y empaquetado RPM con udev y
> polkit (fase 2). La GUI Qt llegará en la fase 3.

## Instalación

```bash
python3 -m pip install --user .
ps4connect install
```

`install` crea el servicio de usuario `ps4-connect.service`, el lanzador de
escritorio y aplica una vez `UserspaceHID=false` en
`/etc/bluetooth/input.conf` (pide contraseña con `pkexec`).

Requisitos: BlueZ, `python3-evdev` y un `/dev/uinput` accesible por el usuario.

## Uso

```bash
ps4connect                 # abre la GUI (o el menú si no hay entorno gráfico)
ps4connect gui             # interfaz gráfica Qt
ps4connect menu            # menú de texto
ps4connect install         # aplica el fix y activa el servicio
ps4connect test            # prueba la conexión ahora
ps4connect pair            # re-empareja (mando en modo Share+PS)
ps4connect led 0000FF      # color del LED (RRGGBB o auto)
ps4connect status          # estado del servicio y del mando
ps4connect diagnose        # informe de diagnóstico
ps4connect uninstall       # desinstala el servicio
ps4connect daemon          # ejecuta el puente en primer plano
```

Uso normal: enciende el mando con **PS**. Si es la primera vez o el clon
perdió la clave, ponlo en modo emparejamiento (**Share + PS**) y ejecuta
`ps4connect pair`.

## Arquitectura

| Módulo | Responsabilidad |
| --- | --- |
| `ps4connect.bluetooth` | Envoltorio de `bluetoothctl` y filtrado de mandos |
| `ps4connect.bluez` | Monitor D-Bus de BlueZ (estado por eventos) |
| `ps4connect.inputdev` | Detección del dispositivo de entrada operativo |
| `ps4connect.hid` | Canales L2CAP, parseo de informes y paquete LED |
| `ps4connect.gamepad` | Creación del gamepad virtual (`uinput`) |
| `ps4connect.bridge` | Sesión HID y bucle del servicio |
| `ps4connect.pairing` | Emparejamiento que persiste en clones |
| `ps4connect.config` | Configuración (`led = RRGGBB`) |
| `ps4connect.service` | Servicio systemd, lanzador y ajuste de Bluetooth |
| `ps4connect.diagnostics` | Estado e informe de diagnóstico |
| `ps4connect.gui` / `gui_qt` | Interfaz gráfica Qt6 (PySide6) |
| `ps4connect.theme` | Paletas y hoja de estilos (oscuro, claro o sistema) |
| `ps4connect.controller_view` | Test visual del mando |
| `ps4connect.i18n` | Traducciones es/en |
| `ps4connect.cli` | Interfaz de línea de comandos |

El gamepad virtual se anuncia con el layout estándar de Linux (el de
`xpad`/Xbox 360) porque es el que SDL, los navegadores y la mayoría de juegos
mapean correctamente. El mando físico sigue siendo el PS4/clon.

## Empaquetado RPM

El paquete incluye la unidad de usuario en `/usr/lib/systemd/user`, la regla
udev de `/dev/uinput`, la carga del módulo `uinput`, la acción polkit
`org.ps4connect.set-userspacehid` y el helper root
`/usr/libexec/ps4-connect/set-userspacehid`.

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

El lanzador de la aplicación abre una terminal porque el menú actual es de
texto; la GUI Qt llegará en la fase 3.

Si no usas SuperInstall:

```bash
sudo rpm -U rpmbuild/RPMS/noarch/ps4-connect-*.rpm
systemctl --user enable --now ps4-connect.service
```

Tras instalar el RPM, `ps4connect install` solo activa el servicio (la unidad
ya está en el sistema) y, si hace falta, aplica `UserspaceHID=false` mediante
polkit. Para desplegar un usuario de sesión con `uinput` accesible, la regla
udev añade `uaccess` a `/dev/uinput`.

## Desarrollo

```bash
python3 -m unittest discover -s tests -v
```

Los tests no necesitan dependencias extra (solo `unittest`).

## Licencia

GPL-3.0-or-later. Ver `LICENSE`.
