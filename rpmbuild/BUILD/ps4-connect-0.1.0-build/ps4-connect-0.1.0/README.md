# PS4 Connect

Conexión automática y puente HID para mandos PS4 y clones en Linux.

El puente abre los canales HID del mando (PSM 17 y 19) desde el PC cuando el
enlace Bluetooth ya está cifrado, y traduce los informes del mando a un
gamepad virtual (`uinput`). También mantiene el emparejamiento del clon y
permite configurar el color del LED.

> Fase 1: paquete Python + CLI + tests. La GUI Qt y el RPM llegarán en fases
> posteriores.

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
ps4connect                 # menú de texto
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
| `ps4connect.inputdev` | Detección del dispositivo de entrada operativo |
| `ps4connect.hid` | Canales L2CAP, parseo de informes y paquete LED |
| `ps4connect.gamepad` | Creación del gamepad virtual (`uinput`) |
| `ps4connect.bridge` | Sesión HID y bucle del servicio |
| `ps4connect.pairing` | Emparejamiento que persiste en clones |
| `ps4connect.config` | Configuración (`led = RRGGBB`) |
| `ps4connect.service` | Servicio systemd, lanzador y ajuste de Bluetooth |
| `ps4connect.diagnostics` | Estado e informe de diagnóstico |
| `ps4connect.cli` | Interfaz de línea de comandos |

El gamepad virtual se anuncia con el layout estándar de Linux (el de
`xpad`/Xbox 360) porque es el que SDL, los navegadores y la mayoría de juegos
mapean correctamente. El mando físico sigue siendo el PS4/clon.

## Desarrollo

```bash
python3 -m unittest discover -s tests -v
```

## Licencia

GPL-3.0-or-later. Ver `LICENSE`.
