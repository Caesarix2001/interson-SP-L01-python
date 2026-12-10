#!/usr/bin/env python3
"""
Configuración del receptor Interson SP-L01 v0.1
Solo recepción - sin inicialización autónoma
"""

# Parámetros USB del dispositivo
VID = 0x1921
PID = 0x00A0
BULK_IN_EP = 0x82
INTERFACE_NUM = 0
CONFIGURATION = 1

# Parámetros de frame B-mode (Doubler activo)
FRAME_SIZE = 113664          # bytes por transferencia Bulk IN
LINES = 111                  # líneas por frame
LINE_SIZE = 1024             # bytes por línea (1 byte 0 + 1023 imagen)
IMAGE_SAMPLES = 1023         # muestras útiles por línea (bytes 1-1023)
BYTE0_OFFSET = 0             # offset del byte 0 en cada línea

# Timeouts y reintentos
USB_TIMEOUT_MS = 1000        # timeout de lectura Bulk IN
MAX_CONSECUTIVE_TIMEOUTS = 10
RECONNECT_DELAY_S = 2.0

# Estadísticas
STATS_WINDOW = 100           # frames para cálculo FPS móvil

# Rutas de datos
BIN_SAMPLES_DIR = "/home/cesarh/Descargas/IntersonArray_decompiled/Captura_USB/02_muestras_bulk"
OUTPUT_DIR = "/home/cesarh/Descargas/IntersonArray_decompiled/interson_linux/output"

# Visualización
COLORMAP_LINEAR = "gray"
COLORMAP_LOG = "inferno"