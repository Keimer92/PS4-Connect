# AGENTS.md - PS4 Connect

Contexto para cualquier agente que trabaje en este repositorio. Leelo entero
antes de cambiar codigo. Tambien hay detalle en `README.md`.

## Que es este proyecto

Aplicacion de Linux (probada en Nobara/Fedora con KDE Plasma Wayland) que
mantiene conectado un mando PS4 o un clon de DualShock 4 y lo expone como
gamepad virtual.

Fallo que resuelve: muchos clones DS4 abren el canal HID (PSM 17) antes de que
el enlace Bluetooth este cifrado. El kernel responde `Connection refused -
security block`, el clon no reintenta y el host desconecta a los ~4 s con
`Authentication Failure`. Resultado: el mando se conecta un par de segundos y
nunca aparece `/dev/input/jsX`.

La solucion abre los canales desde el PC una vez cifrado el enlace, mantiene el
emparejamiento del clon y traduce los informes HID a un gamepad estandar.

## Estado actual

- Fases 1-3 hechas: paquete Python + CLI + tests, RPM con udev/polkit, GUI Qt.
- 67 tests (`python3 -m unittest discover -s tests`).
- Instalado en el sistema del autor con `pip install --user .` y servicio de
  usuario `ps4-connect.service`.
- El RPM se genera en `rpmbuild/RPMS/noarch/ps4-connect-*.rpm`.

## Arquitectura

| Modulo | Responsabilidad |
| --- | --- |
| `ps4connect.bluetooth` | Envoltorio de `bluetoothctl`, filtrado de mandos |
| `ps4connect.bluez` | Monitor D-Bus de BlueZ (estado sin sondeo) |
| `ps4connect.inputdev` | Deteccion de la entrada operativa (kernel o virtual) |
| `ps4connect.hid` | Canales L2CAP, parseo de informes 0x11/0x01, informes de salida |
| `ps4connect.gamepad` | Gamepad virtual con `uinput` (python-evdev) |
| `ps4connect.bridge` | Sesion HID y servicio multi-mando |
| `ps4connect.pairing` | Emparejamiento que persiste en clones |
| `ps4connect.pads` | Registro `pads.json` (MAC -> evento) y comandos GUI |
| `ps4connect.config` | `~/.config/ps4-connect/config` (`led`, `lang`) |
| `ps4connect.service` | Unidad systemd, lanzador, ajuste de BlueZ |
| `ps4connect.diagnostics` | Estado e informe de diagnostico |
| `ps4connect.gui` / `gui_qt` | GUI Qt6 con PySide6 |
| `ps4connect.controller_view` | Dibujo del mando y lector evdev |
| `ps4connect.graphs` | Graficas en tiempo real (drift y motores) |
| `ps4connect.i18n` | Traducciones es/en |

## Decisiones clave (no las reviertas sin motivo)

- El gamepad virtual se anuncia como **Xbox 360** (`045e:028e`, layout xpad).
  SDL aplica al GUID de DualShock 4 un perfil pensado para el driver HID crudo
  y en un dispositivo evdev los botones salen descolocados. Con xpad el mapeo
  es correcto en SDL, navegadores y juegos. El mando fisico sigue siendo PS4.
- El informe de salida del LED es el 0x11 real de DS4 por Bluetooth:
  `hw_control=0xC4`, `valid_flag0=0x03` (motor + LED), color en los bytes 8-10
  y **CRC32 con semilla 0xA2** en little endian (igual que `hid-playstation`).
  Se envia como `0x52` + informe.
- El LED se **reaplica tras el primer informe de entrada**: algunos clones lo
  reinician a blanco al abrir la sesion HID.
- `UserspaceHID=false` en `/etc/bluetooth/input.conf` (unica accion con root,
  via helper polkit `/usr/libexec/ps4-connect/set-userspacehid`).
- Regla udev con `TAG+="uaccess"` para `/dev/uinput` y modulo `uinput`.
- Multi-mando: un hilo puente por MAC conectada, registro en `pads.json`, y
  comandos de la GUI por archivo (`commands/<MAC>.cmd`, p. ej. rumble).
- La GUI usa PySide6; el menu de texto queda como respaldo sin entorno grafico.
- La bateria se lee del byte de estado del informe DS4 (`0x11` -> `raw[33]`,
  `0x01` -> `raw[31]`) y el puente la publica en `state/battery.json`; la GUI
  la muestra. El tema puede ser oscuro (por defecto), claro o segun el
  sistema (`theme` en la config); el contenido va en un `QScrollArea` para
  pantallas bajas. Los chips de estado usan estilos directos (cambiar
  `objectName` en caliente no reaplica el QSS).
- `ps4connect test` **no** detiene el servicio cuando esta activo: solo
  observa (`pads.json` y la entrada operativa). Detener el daemon cerraria
  la sesion HID y el clon se desconectaria sin reintentar (fue el fallo de
  "probar conexion y ya no conecta").
- El daemon escucha las senales D-Bus de BlueZ (`ps4connect.bluez`) en vez de
  lanzar `bluetoothctl` cada 2-3 s. Si `dbus-python`/`gi` no estan, cae al
  sondeo anterior. El estado de un mando por **USB** no cuenta como operativo
  para el puente Bluetooth (`ps4_input_present(..., bluetooth_only=True)`).

## Comandos utiles

```bash
make test                                  # tests (unittest)
./build-rpm.sh                             # compila el RPM
./build-rpm.sh --install                   # compila y abre SuperInstall
./build-rpm.sh --clean                     # limpia y recompila
python3 -m pip install --user --no-build-isolation .
systemctl --user restart ps4-connect        # reinicia el servicio
ps4connect gui                             # abre la GUI
ps4connect menu                            # menu de texto
ps4connect status
ps4connect diagnose
ps4connect led 0000FF
```

## Entorno de referencia del autor

- Mando clon: `DB:12:A7:9D:F8:1F` ("Wireless Controller", 054C:09CC falso).
- Adaptador: `10:63:C8:E6:42:AC` (QCA61x4, btusb), BlueZ 5.86.
- Nobara Linux, kernel 7.2.x, KDE Plasma Wayland, PySide6 6.11.
- El proyecto anterior basado en bash esta en
  `/home/keimer/Documents/mando-ps4-fix/`: no lo modifiques salvo que se pida.

## Convenciones y cuidados

- Mensajes de usuario y documentacion en espanol; codigo e identificadores en
  ingles.
- Tests con `unittest` (no hay pytest instalado).
- **Reiniciar `ps4-connect` desconecta el mando**: hazlo solo cuando se pida o
  sea necesario, y avisa.
- Cuidado con `pkill -f`/`pgrep -f`: el patron puede coincidir con el propio
  shell y matarlo. Usa PIDs o el truco `[p]atron`.
- El proyecto vive en un disco externo montado por FUSE; `rpmbuild` falla si la
  ruta tiene espacios, por eso `build-rpm.sh` compila en `/tmp`.
- No hay memoria entre chats: si tomas una decision importante, anotala aqui o
  en `README.md`.

<!-- compass-go:begin -->
## Compass Go (herramienta del entorno)

Los builds, releases y tareas de desarrollo de este proyecto se lanzan
con Compass Go. Si algo falla en un build o en una tarea, revisa el codigo
de Compass **antes** de culpar a este proyecto.

- Raíz de Compass: `/run/media/keimer/6CB24F77B24F4534/Mis Proyectos/PS4 Connect` (variable `COMPASS_HOME`).
- Documentación completa y mapa de código: `/run/media/keimer/6CB24F77B24F4534/Mis Proyectos/PS4 Connect/AGENTS.md`.
- Entrypoint GUI: `/run/media/keimer/6CB24F77B24F4534/Mis Proyectos/PS4 Connect/cmd/compass-web/main.go`.
- Puente Go/UI: `/run/media/keimer/6CB24F77B24F4534/Mis Proyectos/PS4 Connect/internal/webui`.
- Tareas por plataforma: `/run/media/keimer/6CB24F77B24F4534/Mis Proyectos/PS4 Connect/internal/tasks`.

Este bloque lo gestiona Compass; editalo solo dentro de los marcadores.
<!-- compass-go:end -->
