# AGENTS.md - PSX Connect

Contexto para cualquier agente que trabaje en este repositorio. Leelo entero
antes de cambiar codigo. Tambien hay detalle en `README.md`.

## Que es este proyecto

Aplicacion de Linux (probada en Nobara/Fedora con KDE Plasma Wayland) que
mantiene conectado un mando PS4 o un clon de DualShock 4 y lo expone como
gamepad virtual. Tambien detecta y da soporte a mandos Xbox originales y
clones (los gestiona el driver `xpad` del kernel).

Fallo que resuelve: muchos clones DS4 abren el canal HID (PSM 17) antes de que
el enlace Bluetooth este cifrado. El kernel responde `Connection refused -
security block`, el clon no reintenta y el host desconecta a los ~4 s con
`Authentication Failure`. Resultado: el mando se conecta un par de segundos y
nunca aparece `/dev/input/jsX`.

La solucion abre los canales desde el PC una vez cifrado el enlace, mantiene el
emparejamiento del clon y traduce los informes HID a un gamepad estandar.

## Estado actual

- Fases 1-3 hechas: paquete Python + CLI + tests, RPM con udev/polkit, GUI Qt.
- 132 tests (`python3 -m unittest discover -s tests`).
- Instalado en el sistema del autor con `pip install --user .` y servicio de
  usuario `psx-connect.service`.
- El RPM se genera en `rpmbuild/RPMS/noarch/psx-connect-*.rpm`.

## Arquitectura

| Modulo | Responsabilidad |
| --- | --- |
| `psxconnect.bluetooth` | Envoltorio de `bluetoothctl`, filtrado de mandos |
| `psxconnect.bluez` | Monitor D-Bus de BlueZ (estado sin sondeo) |
| `psxconnect.inputdev` | Deteccion de la entrada operativa (kernel o virtual) |
| `psxconnect.hid` | Canales L2CAP, parseo de informes 0x11/0x01, informes de salida |
| `psxconnect.gamepad` | Gamepad virtual con `uinput` (python-evdev) |
| `psxconnect.bridge` | Sesion HID y servicio multi-mando |
| `psxconnect.pairing` | Emparejamiento que persiste en clones |
| `psxconnect.pads` | Registro `pads.json` (MAC -> evento) y comandos GUI |
| `psxconnect.config` | `~/.config/psx-connect/config` (`led`, `lang`) |
| `psxconnect.service` | Unidad systemd, lanzador, ajuste de BlueZ |
| `psxconnect.diagnostics` | Estado e informe de diagnostico |
| `psxconnect.gui` / `gui_qt` | GUI Qt6 con PySide6 |
| `psxconnect.controller_view` | Dibujo del mando y lector evdev |
| `psxconnect.graphs` | Graficas en tiempo real (drift y motores) |
| `psxconnect.singleton` | Bloqueo de instancia unica (puente y GUI) |
| `psxconnect.xbox` | Deteccion de mandos Xbox y precarga de `xpad` |
| `psxconnect.wiimote` | Deteccion y conexion de Wiimote / Wii U Pro (`hid-wiimote`) |
| `psxconnect.i18n` | Traducciones es/en |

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
- No puentear mandos ajenos: `bluetooth.is_ps4_device` acepta nombres
  explicitos (DualShock/DualSense/PlayStation/PS4/Sony) y, para el nombre
  generico "Wireless Controller", exige fabricante Sony (`v054C`) cuando
  BlueZ publica el `Modalias`. Asi un clon de Xbox que se anuncia como
  "Wireless Controller" no se confunde con un DS4. `inputdev` considera
  operativa cualquier entrada del kernel con la MAC del mando, aunque se
  llame "Microsoft X-Box 360 pad", para no competir con `xpad`/`hidp`.
- La GUI no espera al sondeo de configuracion para el LED: envia ordenes por
  `commands/<MAC>.cmd` (`led preview RRGGBB`, `led commit RRGGBB`,
  `led restore`) y el puente las atiende cada 0,1 s. El dialogo de color es el
  de Qt (no nativo) para poder previsualizar al mover el cursor; al cancelar se
  restaura el color que habia antes de la vista previa. El sondeo de config se
  mantiene en 0,5 s como respaldo.
- `UserspaceHID=false` en `/etc/bluetooth/input.conf` (unica accion con root,
  via helper polkit `/usr/libexec/psx-connect/set-userspacehid`).
- Regla udev con `TAG+="uaccess"` para `/dev/uinput` y modulo `uinput`.
  `packaging/modules-load.d/psx-connect.conf` carga `xpad` y
  `packaging/dracut/psx-connect.conf` lo fuerza en el initramfs. Los clones
  Xbox se anuncian como `045e:028e` y, si el driver no esta cargado cuando
  se enumeran, o se reenumeran como `054c:0268` (Sony PS3) o quedan
  "detectados" pero sin enviar datos hasta reconectarlos. Basta con que
  `xpad` falte en el primer enchufe para que el clon quede mal inicializado;
  recargar el driver o reautorizar el USB **no** lo recupera, solo un ciclo
  de alimentacion real o reconectar el cable. `modules-load.d` corre despues
  del USB, por eso la precarga que de verdad funciona es la del initramfs
  (`force_drivers+=" xpad "`): al cambiar esa configuracion hay que
  regenerar con `dracut -f` (lo hacen el RPM y el helper polkit). `psxconnect.xbox`
  detecta esos mandos y `psxconnect xbox` / `status` / `diagnose` muestran
  el estado. La aplicacion no intercepta Xbox: el puente HID es solo DS4.
  Averiguado en diciembre de 2026: con `xpad` ya precargado desde el initramfs
  los clones `045e:028e` siguen quedando mudos tras un arranque en frio (el
  endpoint OUT acepta LED/rumble, pero el IN nunca responde). Probados sin
  exito `USBDEVFS_RESET`, reset y ciclo de energia del puerto (0,4 s y 10 s),
  `authorized=0/1` del mando y del hub, recarga de `xpad` y `clear halt` del
  endpoint. **Solo un ciclo fisico del conector los revive** (desenchufar y
  volver a enchufar el cable). `xbox.silent_pads` detecta el estado comparando
  el contador `urbnum` antes y despues de abrir el nodo evdev; la GUI muestra
  un aviso en la pestana y `psxconnect xbox`/`diagnose` avisan. No perder tiempo
  con mas resets por software: no funciona con estos clones ni con este hub.
  En la GUI cada mando Xbox real (nodo `/dev/input/eventN` de
  `psxconnect.xbox.event_devices`) tiene su pestana con mapeado, drift,
  triggers y motores; la vibracion va por force feedback de evdev
  (`controller_view.RumblePlayer`), no por el puente. Los ejes se
  normalizan a 0..255 con el AbsInfo real del dispositivo (xpad usa
  -32768..32767 en los sticks); la vista tiene un modo `xbox` con el dibujo
  del mando Xbox, y las pestanas conservan su numero (1, 2...) mientras la
  aplicacion sigue abierta.
- Mandos Wii (Wiimote / Wii U Pro / clones): el kernel los lleva con
  `hid-wiimote`, que crea la entrada evdev "Nintendo Wii Remote" (y
  "Nintendo Wii Remote Pro Controller" para el Pro; acelerometro, IR y
  extensiones son entradas aparte). PSX Connect **no** les abre canales HID
  ni crea gamepad virtual: solo los detecta, empareja/conecta y muestra en
  estado y diagnostico (`psxconnect.wiimote`, `psxconnect wii`). BlueZ exige
  por defecto `ClassicBondedOnly=true`: un Wiimote **debe** estar emparejado.
  No usa SSP sino el PIN legacy unico (la direccion del adaptador), que el
  plugin `autopair` de BlueZ responde solo cuando el mando se pone en modo
  emparejamiento con el **boton rojo SYNC** (tapa de las pilas). Con `1+2`
  no se empareja ni reconecta; solo funcionaria con `ClassicBondedOnly=false`
  y `connect` sin `pair` (se intenta como respaldo). `wiimote.pair` usa
  `bluetoothctl --agent NoInputNoOutput pair` para que un intento fallido no
  se quede pidiendo PIN; si ya esta emparejado, `connect` solo conecta.
  El escaneo va por BR/EDR (`scan bredr`), no por LE.
  `pairing.attempt_once` escanea una vez y conecta Wiimotes antes de intentar
  emparejar PS4; el daemon sigue buscando Wiimotes cada `scan_interval`
  aunque haya un PS4 conectado (va en un hilo aparte). Las entradas de
  extension tambien empiezan por "Nintendo Wii Remote", por eso
  `wiimote.MAIN_INPUT_RE` solo acepta el mando principal. En sysfs, un
  adaptador Bluetooth USB cuelga de `/usbX/.../bluetooth/hci0`, por lo que
  `bluetooth_only` comprueba `/bluetooth/` y no la ausencia de `/usb`.
  La GUI tiene una pestana propia (`layout="wii"` en `PadTab`, dibujo en
  `ControllerView._paint_wii`): muestra el Wiimote, D-pad, A/B, 1/2, Home,
  +/- y el estado de bateria (`wiimote.battery_percent` lee
  `wiimote_battery_*` de power_supply), con vibracion por force feedback.
  Capacidades evdev reales de `event22`: KEY_UP/LEFT/RIGHT/DOWN, BTN_1/BTN_2,
  BTN_A/BTN_B, BTN_MODE, KEY_NEXT/KEY_PREVIOUS, FF_RUMBLE + FF_PERIODIC;
  acelerometro/Motion Plus en ABS_RX/RY/RZ; IR en ABS_HAT0..3.
- Multi-mando: un hilo puente por MAC conectada, registro en `pads.json`, y
  comandos de la GUI por archivo (`commands/<MAC>.cmd`, p. ej. rumble).
- La GUI usa PySide6; el menu de texto queda como respaldo sin entorno grafico.
- Instancia unica (`psxconnect.singleton`, `flock` sobre
  `~/.local/state/psx-connect/{bridge,gui}.lock`): el servicio/puente y la GUI
  se niegan a arrancar dos copias. La GUI ya abierta se trae al frente por el
  socket local `psx-connect-gui` (QLocalServer); una segunda GUI termina con
  codigo 0. El puente devuelve 3 si ya hay otro, y la unidad systemd lleva
  `RestartPreventExitStatus=3` para no entrar en bucle de reinicios. No borrar
  los `.lock`: `flock` depende del inodo.
- Autoarranque con la sesion: `~/.config/autostart/psx-connect.desktop`
  ejecuta `psxconnect gui --tray` y el RPM instala ademas una copia en
  `/etc/xdg/autostart`. La GUI con `--tray` no abre ventana si hay bandeja;
  si el escritorio no la ofrece, se muestra maximizada para no quedar
  inaccesible. `psxconnect install` escribe el autoarranque tambien con RPM
  (mismo nombre: la copia de usuario sustituye a la del sistema).
- La bateria se lee del byte de estado del informe DS4 (`0x11` -> `raw[33]`,
  `0x01` -> `raw[31]`) y el puente la publica en `state/battery.json`; la GUI
  la muestra. El tema puede ser oscuro (por defecto), claro o segun el
  sistema (`theme` en la config); el contenido va en un `QScrollArea` para
  pantallas bajas. Los chips de estado usan estilos directos (cambiar
  `objectName` en caliente no reaplica el QSS).
- `psxconnect test` **no** detiene el servicio cuando esta activo: solo
  observa (`pads.json` y la entrada operativa). Detener el daemon cerraria
  la sesion HID y el clon se desconectaria sin reintentar (fue el fallo de
  "probar conexion y ya no conecta").
- El daemon escucha las senales D-Bus de BlueZ (`psxconnect.bluez`) en vez de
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
systemctl --user restart psx-connect        # reinicia el servicio
psxconnect gui                             # abre la GUI
psxconnect gui --tray                      # GUI minimizada en la bandeja
psxconnect menu                            # menu de texto
psxconnect status
psxconnect diagnose
psxconnect led 0000FF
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
- **Reiniciar `psx-connect` desconecta el mando**: hazlo solo cuando se pida o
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

**Empaquetado Wails v3 en Linux (fallo conocido):**
- `build/linux/Taskfile.yml` debe entrecomillar `"{{.ROOT_DIR}}"` en `-out`, `-builddir`,
  `-outputdir`, `mkdir -p`, etc. Si la ruta del proyecto tiene espacios (p. ej.
  `Mis Proyectos`), `wails3 tool package` recibe argumentos partidos y sale con
  codigo 0 sin generar el `.deb`/`.rpm`/`.AppImage`.
- `build/linux/nfpm/nfpm.yaml` no debe referenciar `*.exe` (ni en `name`, ni en
  `contents.src`/`dst`, ni en el `.desktop`): el binario Linux es `bin/<APP_NAME>`.
  Compass Go repara ambos automaticamente antes de empaquetar
  (`ensureWailsLinuxPackaging` en `internal/tasks/wails_linux_fix.go`).

**Reglas universales de identidad y carpetas de la app:**
- Identificador de la app: `com.keimerlabs.<nombre-de-la-app>`
  (p. ej. `com.keimerlabs.gympro`).
- Las carpetas de datos, base de datos, logs e instalacion usan el **nombre
  visible de la app** (p. ej. `GymPro`, `ELA Academy`), nunca el identificador
  inverso (`com.keimerlabs.gympro`) ni un slug. Si existen instalaciones
  previas con el identificador como carpeta, migrar sus datos automaticamente
  a la carpeta con el nombre de la app.
- En Windows el instalador instala en `C:\Program Files\<App>` (sin carpeta
  de compania) y en modo usuario en `%LOCALAPPDATA%\Programs\<App>`. Los
  datos van a `%APPDATA%\<App>` y `%LOCALAPPDATA%\<App>`. En Wails, corregir
  `build/windows/nsis/project.nsi` para no incluir `${INFO_COMPANYNAME}` en
  `InstallDir`.

Este bloque lo gestiona Compass; editalo solo dentro de los marcadores.
<!-- compass-go:end -->
