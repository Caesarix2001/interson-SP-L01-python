# Instrucciones de Prueba Diagnóstica - Interson SP-L01 en Devuan
## Receptor Linux v0.1 - Solo Recepción

---

## 1. Preparación del Entorno (Devuan/Debian)

### 1.1 Dependencias del Sistema
```bash
sudo apt-get update
sudo apt-get install -y \
    python3 python3-pip python3-venv python3-tk \
    libusb-1.0-0-dev \
    usbutils \
    v4l-utils
```

### 1.2 Entorno Virtual Python
```bash
cd /home/usuario/Descargas/IntersonArray_decompiled/interson_linux
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### 1.3 Permisos USB (usuario no-root)
```bash
# Opción A: Grupo plugdev (recomendado)
sudo usermod -a -G plugdev $USER
# Cerrar sesión y volver a entrar, o:
newgrp plugdev

# Opción B: Regla udev persistente
sudo tee /etc/udev/rules.d/99-interson.rules <<'EOF'
SUBSYSTEM=="usb", ATTR{idVendor}=="1921", ATTR{idProduct}=="00a0", GROUP="plugdev", MODE="0660"
EOF
sudo udevadm control --reload-rules
sudo udevadm trigger
```

---

## 2. Verificación Previa (sin sonda)

### 2.1 Tests Offline Obligatorios
```bash
cd /home/usuario/Descargas/IntersonArray_decompiled/interson_linux
source venv/bin/activate

# Tests unitarios completos
python3 -m pytest tests/ -v

# Verificar 2,932 frames BIN existentes
python3 main.py test-offline --max-frames 100 --save-images --analyze-temporal

# Verificar integridad (SHA-256)
python3 main.py verify-bins --save-hashes
```

**Criterios de éxito:**
- ✅ 17/17 tests pasando
- ✅ 100 frames de 113,664 bytes cada uno
- ✅ Imágenes PNG generadas en `output/`
- ✅ `SHA256SUMS_VERIFICATION.txt` creado

---

## 3. Inspección USB (sonda conectada)

### 3.1 Verificar detección del dispositivo
```bash
lsusb | grep 1921:00a0
# Debe mostrar: ID 1921:00a0 ...

python3 main.py inspect
```

**Salida esperada:**
- VID=0x1921 PID=0x00A0 detectado
- Configuración activa mostrada
- Interfaces y endpoints listados
- Estado de interfaz (disponible / kernel driver activo)

---

## 4. Pruebas Diagnósticas con Sonda

### 4.1 Requisitos Previos Críticos
> **IMPORTANTE**: La sonda **DEBE** estar ya transmitiendo.
> - Opción A: SimpliVue activo en Windows (VM o dual-boot), adquisición B-mode iniciada
> - Opción B: Inicialización previa completa (fase v0.2, no implementada en v0.1)
>
> Sin transmisión activa, todos los reads darán **timeout** - esto es comportamiento esperado, NO fallo del código.

### 4.2 Captura Diagnóstica (recomendada para diagnóstico)
```bash
# Duración 30 segundos, forzar desconexión kernel driver si necesario
python3 main.py diagnostic-capture --duration 30 --force -v
```

**Qué observar en la salida:**

#### A. Operaciones USB de apertura
```
INFO - Configuración activa actual: 1
INFO - Configuración 1 ya activa - NO se ejecuta SET_CONFIGURATION
INFO - Kernel driver desconectado de interfaz 0
INFO - Interfaz 0 reclamada (alternate setting 0)
INFO - Dispositivo abierto: Endpoint IN=0x82, MaxPacketSize=512, config_set=False, kernel_detached=True
INFO - Operaciones USB realizadas: {'set_configuration_executed': False, 'kernel_driver_detached': True, 'interface_claimed': True}
```

#### B. Intentos de lectura (cada frame)
```
Frame 1: 113664 bytes, 49.2ms, FC=3, Artifact=False
Frame 2: 113664 bytes, 49.8ms, FC=7, Artifact=True
...
WARNING - Timeout #1 consecutivo en captura
Frame 10: 113664 bytes, 50.1ms, FC=10, Artifact=False
```

#### C. Resumen final diagnóstico
```
=== RESULTADOS DIAGNÓSTICOS ===
Duración: 30.0s
Frames capturados: 602
FPS promedio: 20.07

=== Estadísticas de Captura ===
Frames totales: 602
Bytes totales: 68,425,728
Duración: 30.0s
FPS global: 20.07
FPS reciente: 20.1
Timeouts: 3
Errores USB: 0
Frames incompletos: 0
Intervalos (ms): min=48.5, max=52.3, avg=49.7

Resumen intentos de lectura:
  total: 605
  by_result: {'success': 602, 'timeout': 3}
  duration_ms: min=48.5, max=1000.0, avg=50.2

Primeros 5 intentos:
  t=0.049s req=113664 dur=49.2ms result=success bytes=113664 err=None
  t=0.099s req=113664 dur=49.8ms result=success bytes=113664 err=None
  ...
Últimos 5 intentos:
  t=29.950s req=113664 dur=49.6ms result=success bytes=113664 err=None
```

### 4.3 Captura Live Estándar (para uso normal)
```bash
python3 main.py live-capture --duration 30 --force
```

---

## 5. Interpretación de Resultados Diagnósticos

### 5.1 Tabla de Escenarios

| Observación | Significado | Acción |
|-------------|-------------|--------|
| `config_set=False`, `kernel_detached=True` | Config ya activa, kernel driver desconectado | ✅ Normal |
| `config_set=True` | SET_CONFIGURATION ejecutado (config no era 1) | ✅ Normal |
| Frames 113664 bytes, ~49ms, FPS ~20 | Sonda transmitiendo correctamente | ✅ **ÉXITO** |
| Timeouts esporádicos (1-5 en 30s) | Variación normal USB | ✅ Normal |
| **Todos timeouts**, 0 frames | Sonda **NO transmitiendo** | Verificar SimpliVue activo |
| `USBError errno=ETIMEDOUT` repetido | Problema endpoint/cable | Verificar hardware |
| `USBError errno=ENODEV` | Dispositivo desconectado | Verificar conexión |
| Frames incompletos (>0) | Corrupción de transferencia | Verificar cable/puertos |
| `duration_ms` ~1000ms en timeouts | Timeout funcionando (1000ms configurado) | ✅ Normal |

### 5.2 Distinción: Sonda Averiada vs Sin Inicializar

| Evidencia | Sonda Sin Inicializar | Sonda Averiada |
|-----------|----------------------|----------------|
| `lsusb` detecta dispositivo | ✅ Sí | ✅ Sí (o intermitente) |
| `inspect` muestra endpoints | ✅ Sí | ❌ Parcial/No |
| `open()` exitoso | ✅ Sí | ⚠️ Puede fallar |
| **Bulk IN reads** | **Todos timeout** | Timeout o USBError |
| SimpliVue en Windows funciona | N/A | ❌ No |
| Frames capturados tras init | ✅ Sí | ❌ No |

**Conclusión diagnóstica**: Si `diagnostic-capture` muestra **solo timeouts** y `inspect` es normal → **Sonda sin inicializar**. Solo si tras inicialización completa (v0.2) persisten fallos → **Posible hardware defectuoso**.

---

## 6. Logging Detallado para Análisis Posterior

```bash
# Captura con logging DEBUG a archivo
python3 main.py diagnostic-capture --duration 60 --force -v 2>&1 | tee diagnostic_log_$(date +%Y%m%d_%H%M%S).txt
```

**Buscar en el log:**
- `SET_CONFIGURATION` ejecutado o no
- `kernel driver` desconectado/re-adjunto
- Cada `Bulk IN read`: solicitados, recibidos, duración, resultado
- Códigos `errno` y `backend_error` en USBError
- Timestamps de cada intento para análisis de intervalos

---

## 7. Pruebas Específicas de Regresión

### 7.1 Verificar No-Escritura (Seguridad)
```bash
# Verificar que NO hay control_transfer OUT ni write en el código
grep -r "control_transfer\|write\|0xD[789ABCD]" --include="*.py" .
# Debe mostrar SOLO referencias en comentarios/docs, no llamadas ejecutables
```

### 7.2 Verificar Tamaño de Lectura Fijo
```bash
grep -r "113664\|FRAME_SIZE" --include="*.py" . | grep -v test | grep -v ".pyc"
# Debe ser consistente: FRAME_SIZE = 113664 en config.py, usado en usb_capture.py
```

### 7.3 Verificar No Auto-Stop en Diagnóstico
```bash
grep -A5 "stop_on_timeouts" usb_capture.py
# USBCapture(stop_on_timeouts=False) en diagnostic-capture
```

---

## 8. Checklist de Validación v0.1

| Ítem | Comando | Esperado | ✅/❌ |
|------|---------|----------|------|
| Tests unitarios | `pytest tests/ -v` | 17 passed | |
| Verificación BIN | `main.py verify-bins` | 2932 válidos | |
| Inspección USB | `main.py inspect` | VID/PID, endpoints | |
| Apertura USB | `main.py inspect` | ops log mostrado | |
| Captura diagnóstica | `main.py diagnostic-capture --duration 10 --force -v` | Log completo intentos | |
| Sin escrituras USB | `grep` verificación | 0 escrituras | |
| Tamaño lectura fijo | `grep` verificación | 113664 bytes | |
| No auto-stop diag | Código `stop_on_timeouts=False` | Confirmado | |

---

## 9. Próximos Pasos

Si la captura diagnóstica muestra **frames válidos (113664 bytes, ~20 FPS)**:
- ✅ Recepción Bulk IN funcional
- ✅ Parser y reconstrucción validados offline
- ➡️ Listo para fase v0.2: inicialización autónoma

Si la captura diagnóstica muestra **solo timeouts**:
- ➡️ Confirmar SimpliVue activo en Windows
- ➡️ Verificar cable USB 3.0, puerto directo (sin hub)
- ➡️ Probar en Windows nativo para descartar hardware
- ➡️ No implementar inicialización hasta confirmar transmisión

---

## 10. Archivos de Referencia Generados

```
interson_linux/
├── output/
│   ├── frame_XXXXXX_*.png          # 6 variantes por frame
│   └── SHA256SUMS_VERIFICATION.txt # Hashes BIN
├── diagnostic_log_YYYYMMDD_HHMMSS.txt  # Logs captura diagnóstica
├── RECEPTOR_LINUX_V01.md         # Documentación completa
└── tests/test_receiver.py        # 17 tests automatizados
```

---

**Versión**: 0.1 (Solo Recepción)  
**Fecha**: Diciembre 2026  
**Dispositivo**: Interson SP-L01 (VID=0x1921, PID=0x00A0)  
**Modo**: Diagnóstico pasivo - Sin inicialización autónoma