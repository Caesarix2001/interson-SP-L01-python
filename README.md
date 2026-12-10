# Interson SP-L01 Linux Receiver v0.1

**Receptor B-mode en modo solo recepción para sonda ecográfica Interson SP-L01 (VID=0x1921, PID=0x00A0)**

> ⚠️ **Versión 0.1 - Solo Recepción**  
> Esta versión **NO** incluye inicialización autónoma de la sonda.  
> Requiere que la sonda ya esté configurada y transmitiendo (ej. desde SimpliVue en Windows).  
> La inicialización autónoma será una fase posterior.
>
>
**IMPORTANTE MODIFICAR LAS RUTAS DE DIRECTORIOS EN LOS SCRIPTS.**

---

## Características

- ✅ **Recepción Bulk IN 0x82** - 113,664 bytes/frame, ~20 FPS activo
- ✅ **Parser de frames** - 111 líneas × 1024 bytes → byte0 + imagen 111×1023
- ✅ **Validación estilo SDK** - `buf[0] == buf[110*1024]` (Capture.cs:743)
- ✅ **Detección buffer artifact** - frames fc 4-9 con últimas 15 líneas anómalas
- ✅ **Reconstrucción B-mode** - 6 variantes (111/96 líneas × lineal/log/percentil)
- ✅ **Análisis temporal** - correlación inter-frame, detección discontinuidades
- ✅ **Tests offline** - 2,932 frames BIN verificados
- ✅ **GUI interactiva** - navegación, análisis, guardado (tkinter)
- ✅ **Captura live USB** - solo recepción, estadísticas en tiempo real

---

## Instalación en Devuan/Debian

```bash
# 1. Dependencias del sistema
sudo apt-get update
sudo apt-get install -y python3 python3-pip python3-tk libusb-1.0-0-dev

# 2. Clonar/ubicar proyecto
cd /home/usuario/Descargas/IntersonArray_decompiled/interson_linux

# 3. Dependencias Python
pip3 install -r requirements.txt
# o en entorno virtual:
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 4. Permisos USB (para usuario no-root)
sudo usermod -a -G plugdev $USER
# Reiniciar sesión o: newgrp plugdev
```

---

## Estructura del Proyecto

```
interson_linux/
├── config.py                 # Parámetros USB, frame, visualización
├── usb_device.py             # Detección, inspección, apertura USB
├── usb_capture.py            # Captura continua con estadísticas
├── frame_parser.py           # Parser 111×1024 → byte0 + imagen 111×1023
├── bmode_reconstruction.py   # Reconstrucción 6 variantes + PNG
├── temporal_analysis.py      # Análisis continuidad temporal
├── viewer.py                 # GUI tkinter (offline + live)
├── main.py                   # CLI principal
├── tests/
│   └── test_receiver.py      # Tests automatizados (unittest)
├── requirements.txt
├── README.md
└── RECEPTOR_LINUX_V01.md     # Este archivo
```

---

## Uso Rápido (CLI)

```bash
cd /home/usuario/Descargas/IntersonArray_decompiled/interson_linux

# 1. Inspeccionar dispositivos USB
python3 main.py inspect

# 2. Test offline con BIN existentes
python3 main.py test-offline --max-frames 100 --save-images --analyze-temporal

# 3. Verificar integridad BIN
python3 main.py verify-bins --save-hashes

# 4. Captura live (requiere sonda conectada Y transmitiendo)
python3 main.py live-capture --duration 30 --force

# 5. Tests automatizados
python3 -m pytest tests/ -v
# o directamente:
python3 tests/test_receiver.py
```

---

## Uso GUI

```bash
# Modo offline (archivos BIN)
python3 viewer.py --bin-dir /ruta/a/muestras_bulk

# Modo live (requiere dispositivo)
python3 viewer.py --live
```

**Controles GUI:**
- `←` `→` : Navegar frames
- `↑` `↓` : Primer/Último frame
- Radio buttons: Cambiar variante (111/96 × lineal/log/percentil)
- Botones: Análisis temporal, Guardar todas, Stats

---

## Formato de Frame

| Parámetro | Valor |
|-----------|-------|
| Tamaño transferencia | 113,664 bytes |
| Líneas | 111 |
| Bytes por línea | 1,024 |
| Byte 0 (por línea) | Frame counter FPGA (fc) |
| Muestras imagen | 1,023 (bytes 1-1023) |
| Imagen completa | 111 × 1,023 = 113,553 muestras |
| Validación SDK | `buf[0] == buf[110*1024]` |

**Artefacto conocido (fc 4-9):**
- 96 líneas con fc, 15 líneas (96-110) con fc+1
- Causa: buffer circular 4 slots + pipeline dual en `ArmThePump`
- Mitigación: usar `extract_image_96()` (líneas 0-95) o marcar frame

---

## Variantes de Visualización

| Variante | Dimensiones | Normalización | Uso recomendado |
|----------|-------------|---------------|-----------------|
| `111_lineal` | 111×1023 | Lineal 0-255 | Referencia completa |
| `111_log` | 111×1023 | Log1p | Contraste zonas oscuras |
| `111_percentile` | 111×1023 | P1-P99 | Contraste robusto |
| `96_lineal` | 96×1023 | Lineal | Sin artefacto fc 4-9 |
| `96_log` | 96×1023 | Log1p | Sin artefacto + contraste |
| `96_percentile` | 96×1023 | P1-P99 | Sin artefacto + robusto |

---

## Captura Live - Requisitos

La sonda **debe estar ya transmitiendo**. Opciones:

1. **Desde Windows**: Iniciar SimpliVue, iniciar adquisición B-mode, mantener ventana abierta
2. **Desde Linux previo**: Ejecutar secuencia de inicialización completa (fase posterior)

```bash
# Captura 30 segundos
python3 main.py live-capture --duration 30 --force

# Captura continua hasta Ctrl+C
python3 main.py live-capture --force
```

**Salida esperada:**
```
Frame 10: 113664 bytes, 49.2ms, FC=3, Artifact=False, FPS=20.3
Frame 20: 113664 bytes, 49.8ms, FC=7, Artifact=True, FPS=20.1
...
Captura finalizada: 602 frames en 30.0s
FPS promedio: 20.07
```

---

## Tests Offline (Obligatorios antes de live)

```bash
# Test completo con análisis
python3 -m pytest tests/ -v

# Verificar 2,932 frames BIN
python3 main.py test-offline --max-frames 2932 --analyze-temporal

# Verificar integridad (SHA-256)
python3 main.py verify-bins --save-hashes
```

**Criterios de éxito:**
- ✅ 2,932 frames de 113,664 bytes
- ✅ 1,488 frames uniformes (50.8%)
- ✅ 1,444 frames no uniformes (fc 4-9)
- ✅ 0 coincidencias exactas últimas 15 líneas (solo byte 0)
- ✅ Correlación temporal 0.7-0.9, shift ±1-2 líneas
- ✅ FPS activo ~20.1

---

## Seguridad v0.1

Esta versión **NO** realiza:

| Operación | Estado | Notas |
|-----------|--------|-------|
| Control OUT 0xD7 (EEPROM) | ❌ Bloqueado | Solo lectura en v0.1 |
| Control OUT 0xD8 (FPGA regs) | ❌ Bloqueado | 308 escrituras en init |
| Control OUT 0xD9 (Reset FPGA) | ❌ Bloqueado | 70 veces periódicas |
| Control OUT 0xDB (Probe) | ❌ Bloqueado | 3 bytes |
| Control OUT 0xDC (OEM) | ❌ Bloqueado | 8 bytes |
| Control OUT 0xD8 Reg 0 = 1 | ❌ Bloqueado | Start B-mode |
| Reiniciar FPGA | ❌ Bloqueado | - |
| Modificar registros | ❌ Bloqueado | - |

**Solo:** Bulk IN 0x82 recepción pasiva.

---

## Archivos de Referencia Generados

| Archivo | Descripción |
|---------|-------------|
| `RECEPTOR_LINUX_V01.md` | Este documento |
| `output/frame_XXXXXX_*.png` | Imágenes reconstruidas (6 variantes) |
| `SHA256SUMS_VERIFICATION.txt` | Hashes de verificación BIN |
| `byte0_temporal_sequence.csv` | 2,932 filas secuencia temporal |
| `fpga_registers_bmode_corrected.csv` | 308 registros FPGA reales |
| `last15_lines_comparison.csv` | Comparación exactas líneas 96-110 |

---

## Troubleshooting

| Problema | Solución |
|----------|----------|
| `USBError: Access denied` | `sudo usermod -a -G plugdev $USER` + relogin |
| `No se encuentra dispositivo` | Verificar `lsusb | grep 1921:00a0` |
| `Timeout en captura` | Sonda no está transmitiendo; iniciar SimpliVue |
| `Kernel driver active` | Usar `--force` o `sudo modprobe -r usbhid` |
| `ImportError: usb` | `pip3 install pyusb` + `apt-get install libusb-1.0-0-dev` |
| `ImportError: tkinter` | `apt-get install python3-tk` |

---

## Próximas Fases

| Fase | Objetivo |
|------|----------|
| v0.2 | Inicialización autónoma (secuencia 8 pasos + 308 regs) |
| v0.3 | Modos RF y CFM |
| v0.4 | Procesamiento en tiempo real (filtros, Doppler) |
| v1.0 | API completa, documentación, packaging |

---

## Referencias Técnicas

- **Auditoría completa**: `../Captura_USB/03_informes/AUDITORIA_FINAL_PRE_LINUX.md`
- **Correcciones**: `../Captura_USB/03_informes/CORRECCIONES_AUDITORIA_PRE_DRIVER.md`
- **Validación reconstrucción**: `../Captura_USB/03_informes/VALIDACION_RECONSTRUCCION_BMODE.md`
- **Código SDK**: `../IntersonArray_decompiled/IntersonArray.Imaging/Capture.cs`
- **Control USB**: `../IntersonArray_decompiled/IntersonArray.UsbAccess/`

---

## Licencia

Desarrollo experimental para investigación. Uso educativo y de investigación únicamente.

---

**Interson SP-L01 Linux Receiver v0.1** - Solo Recepción  
*Desarrollado a partir de auditoría experimental de capturas USB y código descompilado IntersonArray.dll*
