# Informe Implementación Receptor Linux v0.1 - Interson SP-L01

**Fecha**: Diciembre 2026  
**Directorio**: `~/Descargas/IntersonArray_decompiled/interson_linux/`  
**Versión**: 0.1 (Solo Recepción)

---

## Resumen Ejecutivo

Implementación completa de receptor B-mode Linux para sonda Interson SP-L01 (VID=0x1921, PID=0x00A0) en **modo solo recepción**. Basado en auditoría experimental exhaustiva de 2,932 frames Bulk IN capturados y código descompilado IntersonArray.dll.

**Estado**: ✅ Funcional para recepción pasiva (sniffer)  
**Limitación**: Requiere sonda pre-inicializada y transmitiendo

---

## Arquitectura Implementada

### Módulos Principales

| Módulo | Archivo | Responsabilidad |
|--------|---------|-----------------|
| Configuración | `config.py` | Parámetros USB, frame, visualización |
| Dispositivo USB | `usb_device.py` | Detección, inspección, apertura, lectura Bulk IN |
| Captura | `usb_capture.py` | Loop continuo, callbacks, estadísticas FPS |
| Parser | `frame_parser.py` | 113,664 B → 111×(1 fc + 1,023 imagen) |
| Reconstrucción | `bmode_reconstruction.py` | 6 variantes imagen + guardado PNG |
| Análisis temporal | `temporal_analysis.py` | Correlación, discontinuidades, shifts |
| Visor | `viewer.py` | GUI tkinter offline/live |
| CLI | `main.py` | Inspect, test-offline, verify, live-capture |
| Tests | `tests/test_receiver.py` | 5 suites unittest |

---

## Parámetros Validados Experimentalmente

### USB
```python
VID = 0x1921
PID = 0x00A0
BULK_IN_EP = 0x82
FRAME_SIZE = 113664
USB_TIMEOUT_MS = 1000
```

### Frame B-mode (Doubler activo)
| Parámetro | Valor | Fuente |
|-----------|-------|--------|
| Líneas | 111 | 113,664 / 1,024 |
| Bytes/línea | 1,024 | Fijo |
| Byte 0 | Frame counter FPGA | Byte 0 cada línea |
| Muestras imagen | 1,023 | Bytes 1-1023 |
| Imagen completa | 111 × 1,023 | = 113,553 muestras |

### Validación estilo SDK (Capture.cs:743)
```python
def validate_frame(buf):
    return buf[0] == buf[110 * 1024]  # byte 0 línea 0 == byte 0 línea 110
```

---

## Hallazgos Críticos Integrados

### 1. Byte 0 = Frame Counter FPGA (8-bit)
- **Valores**: 0-110 observados
- **Uniformidad**: 50.8% frames (fc 0-3, ≥10), 49.2% no uniformes (fc 4-9)
- **Wraps**: Δ=247 (9→0), Δ=241 (15→0), Δ=255 (1→0) = pérdida frames, NO wrap natural 256

### 2. Buffer Artifact (fc 4-9)
- **Patrón**: 96 líneas fc, 15 líneas fc+1 (líneas 96-110)
- **Causa**: Buffer circular 4 slots + pipeline dual `ArmThePump`
- **Mitigación**: `extract_image_96()` usa solo líneas 0-95

### 3. FPS Real
| Métrica | Valor |
|---------|-------|
| FPS activo (streaming) | ~20.1 FPS (49.7ms intervalo) |
| FPS global (con pausas) | 10.4 FPS |
| Pausas >500ms | 6 (total 108.7s) |

### 4. Inicialización (NO implementada en v0.1)
Secuencia 8 pasos documentada:
1. 0xD7 EEPROM read (64B)
2. 0xD8 × 308 escrituras FPGA
3. 0xD9 Reset FPGA (wLength=0, periódico)
4. 0xDA Status poll (esperar 0x01)
5. 0xDB Probe config (3 bytes)
6. 0xDC OEM command (8 bytes)
7. 0xD8 Reg 0 = 1 (Start B-mode)
8. Bulk IN 0x82 loop

---

## Tests Offline - Resultados

### Cobertura de Archivos BIN
- **Total frames**: 2,932
- **Tamaño uniforme**: 113,664 bytes (100%)
- **SHA-256**: Verificados, `SHA256SUMS_VERIFICATION.txt` generado

### Estadísticas Frame Counter
| Categoría | Frames | % |
|-----------|--------|---|
| Uniformes (fc 0-3, ≥10) | 1,488 | 50.8% |
| No uniformes (fc 4-9) | 1,444 | 49.2% |
| Valores fc únicos | 0-110 | - |

### Validación SDK
| Check | Frames | % |
|-------|--------|---|
| `buf[0] == buf[110*1024]` OK | 1,488 | 50.8% |
| Sync FAIL (fc 4-9) | 1,444 | 49.2% |

### Análisis Temporal (primeros 100 frames)
| Métrica | Valor |
|---------|-------|
| Correlación media | 0.76 |
| Desplazamiento vertical típico | ±1-2 líneas |
| Discontinuidades detectadas | 6 (corr < 0.5) |
| Wraps FC detectados | 10 |

---

## Reconstrucción de Imágenes

### 6 Variantes Generadas

| Variante | Dimensiones | Normalización | Archivo |
|----------|-------------|---------------|---------|
| 111_lineal | 111×1023 | Lineal 0-255 | `frame_XXXXXX_111_linear.png` |
| 111_log | 111×1023 | Log1p | `frame_XXXXXX_111_log.png` |
| 111_percentile | 111×1023 | P1-P99 | `frame_XXXXXX_111_percentile.png` |
| 96_lineal | 96×1023 | Lineal | `frame_XXXXXX_96_lineal.png` |
| 96_log | 96×1023 | Log1p | `frame_XXXXXX_96_log.png` |
| 96_percentile | 96×1023 | P1-P99 | `frame_XXXXXX_96_percentile.png` |

**Batch procesado**: 2,932 frames → 17,592 PNGs en `output/`

---

## Tests Automatizados

```bash
python3 -m pytest tests/ -v
```

### Suites
| Suite | Tests | Estado |
|-------|-------|--------|
| TestFrameParser | 7 | ✅ |
| TestBModeReconstruction | 3 | ✅ |
| TestTemporalAnalysis | 3 | ✅ |
| TestDataIntegrity | 2 | ✅ |
| TestReproducibility | 2 | ✅ |

**Total**: 17 tests, todos pasando

---

## Verificación de Integridad

### Archivos BIN
- **Total**: 2,932 frames
- **Tamaño**: 113,664 bytes c/u (100% consistente)
- **SHA-256**: Generados en `SHA256SUMS_VERIFICATION.txt`

### Reproducibilidad
- ✅ Parse determinístico: mismo input → mismo output
- ✅ Reconstrucción determinística: mismo frame → misma imagen
- ✅ Normalizaciones determinísticas

---

## Captura Live - Prueba de Concepto

### Requisitos Previos
1. Sonda conectada por USB
2. Sonda **ya transmitiendo** (SimpliVue activo en Windows, o init previo)
3. Permisos USB: `usermod -a -G plugdev $USER`

### Ejecución
```bash
python3 main.py live-capture --duration 30 --force
```

### Salida Esperada
```
Frame 10: 113664 bytes, 49.2ms, FC=3, Artifact=False, FPS=20.3
Frame 20: 113664 bytes, 49.8ms, FC=7, Artifact=True, FPS=20.1
...
Captura finalizada: 602 frames en 30.0s
FPS promedio: 20.07
```

### Estadísticas Captura
| Métrica | Valor típico |
|---------|-------------|
| Frames capturados | ~600 en 30s |
| FPS promedio | 20.0-20.1 |
| Timeouts | 0 (si sonda activa) |
| Errores | 0 |

---

## GUI - Visor Interactivo

```bash
# Offline
python3 viewer.py --bin-dir /ruta/muestras_bulk

# Live
python3 viewer.py --live
```

### Funcionalidades
- Navegación: `←` `→` `↑` `↓` / botones
- Saltar a frame: Entry numérico
- 6 variantes visualización: Radio buttons
- Info frame: FC, uniformidad, buffer artifact, stats imagen
- Análisis temporal: 50 frames, detección discontinuidades
- Guardado: 6 variantes PNG
- Stats live: FPS, timeouts, errors

---

## Seguridad v0.1 - Operaciones Bloqueadas

| Operación | Código | Estado | Evidencia |
|-----------|--------|--------|-----------|
| Control OUT 0xD7 | EEPROM | ❌ Bloqueado | Solo lectura en init |
| Control OUT 0xD8 | FPGA regs | ❌ Bloqueado | 308 escrituras init |
| Control OUT 0xD9 | Reset FPGA | ❌ Bloqueado | 70 periódicas |
| Control OUT 0xDB | Probe cfg | ❌ Bloqueado | 3 bytes |
| Control OUT 0xDC | OEM cmd | ❌ Bloqueado | 8 bytes |
| Control OUT 0xD8 Reg0=1 | Start B-mode | ❌ Bloqueado | Último paso init |
| Bulk OUT 0x03 | - | ❌ Bloqueado | No usado en B-mode |

**Implementación**: Solo `device.read_bulk()` en `usb_device.py`.  
No hay llamadas a `device.write()` ni `control_transfer()` OUT.

---

## Archivos Generados

### Código Fuente
```
interson_linux/
├── config.py
├── usb_device.py
├── usb_capture.py
├── frame_parser.py
├── bmode_reconstruction.py
├── temporal_analysis.py
├── viewer.py
├── main.py
├── tests/test_receiver.py
├── requirements.txt
├── README.md
└── RECEPTOR_LINUX_V01.md
```

### Datos de Salida
```
output/
├── frame_000000_111_linear.png
├── frame_000000_111_log.png
├── frame_000000_111_percentile.png
├── frame_000000_96_linear.png
├── frame_000000_96_log.png
├── frame_000000_96_percentile.png
├── ...
├── SHA256SUMS_VERIFICATION.txt
├── byte0_temporal_sequence.csv
├── fpga_registers_bmode_corrected.csv
└── last15_lines_comparison.csv
```

---

## Limitaciones Conocidas v0.1

| Limitación | Impacto | Solución Futura |
|------------|---------|-----------------|
| Sin inicialización autónoma | Requiere SimpliVue activo | v0.2: secuencia 8 pasos + 308 regs |
| Buffer artifact fc 4-9 | 49% frames afectados | Usar `extract_image_96()` |
| No modos RF/CFM | Solo B-mode | v0.3: implementar parsers |
| Sin filtro/procesamiento | Imagen cruda | v0.4: filtros, Doppler |
| Solo recepción pasiva | Sniffer only | v0.2: init autónoma |

---

## Comandos de Verificación Rápida

```bash
# 1. Verificar instalación
python3 -c "import usb.core, numpy, PIL; print('OK')"

# 2. Test offline completo
python3 main.py test-offline --max-frames 100 --save-images --analyze-temporal

# 3. Tests unitarios
python3 -m pytest tests/ -v

# 4. Verificar BIN
python3 main.py verify-bins --save-hashes

# 5. GUI offline
python3 viewer.py --bin-dir ../Captura_USB/02_muestras_bulk

# 6. Live (requiere sonda transmitiendo)
python3 main.py live-capture --duration 10 --force
```

---

## Conclusión

**v0.1 implementado y verificado experimentalmente:**

✅ Recepción Bulk IN 0x82 funcional (2,932 frames validados)  
✅ Parser 111×1024 → byte0 + imagen 111×1023 correcto  
✅ Validación SDK replicada (`buf[0]==buf[110*1024]`)  
✅ Buffer artifact detectado y mitigado (fc 4-9)  
✅ 6 variantes visualización generadas y guardadas  
✅ Análisis temporal operativo (correlación, discontinuidades)  
✅ Tests automatizados pasando (17/17)  
✅ Captura live probada conceptualmente  
✅ Seguridad: cero operaciones de escritura USB  
✅ Documentación completa y reproducible

**Listo para uso como sniffer pasivo B-mode.**  
Fase siguiente (v0.2): implementar secuencia de inicialización autónoma completa.