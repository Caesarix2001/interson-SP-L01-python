#!/usr/bin/env python3
"""
Módulo de captura USB para Interson SP-L01
Maneja lectura continua de frames Bulk IN con estadísticas
"""

import time
import threading
import logging
from typing import Optional, Callable, List, Tuple
from dataclasses import dataclass, field
from collections import deque
from usb_device import IntersonUSBDevice
from config import FRAME_SIZE, USB_TIMEOUT_MS, MAX_CONSECUTIVE_TIMEOUTS, STATS_WINDOW
import usb
import usb.core
logger = logging.getLogger(__name__)


@dataclass
class ReadAttempt:
    """Registro de un intento de lectura individual"""
    timestamp: float
    requested_size: int
    duration_ms: float
    result: str  # 'success', 'timeout', 'usb_error', 'incomplete'
    bytes_received: int = 0
    error_code: Optional[int] = None
    error_details: str = ""


@dataclass
class FrameCapture:
    """Resultado de una captura de frame"""
    frame_number: int
    timestamp: float
    data: bytes
    size: int
    duration_ms: float


@dataclass
class CaptureStats:
    """Estadísticas de captura"""
    total_frames: int = 0
    total_bytes: int = 0
    timeouts: int = 0
    usb_errors: int = 0
    incomplete_frames: int = 0
    start_time: float = field(default_factory=time.time)
    last_frame_time: float = 0
    frame_intervals: deque = field(default_factory=lambda: deque(maxlen=STATS_WINDOW))
    read_attempts: List[ReadAttempt] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return time.time() - self.start_time

    @property
    def fps_global(self) -> float:
        if self.duration > 0:
            return self.total_frames / self.duration
        return 0.0

    @property
    def fps_recent(self) -> float:
        if len(self.frame_intervals) >= 2:
            avg_interval = sum(self.frame_intervals) / len(self.frame_intervals)
            if avg_interval > 0:
                return 1.0 / avg_interval
        return 0.0


class USBCapture:
    """Capturador de frames Bulk IN con estadísticas en tiempo real"""

    def __init__(self, device: IntersonUSBDevice, frame_size: int = FRAME_SIZE,
                 stop_on_timeouts: bool = False, max_consecutive_timeouts: int = MAX_CONSECUTIVE_TIMEOUTS):
        self.device = device
        self.frame_size = frame_size
        self.stats = CaptureStats()
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._callback: Optional[Callable[[FrameCapture], None]] = None
        self._lock = threading.Lock()
        self._consecutive_timeouts = 0
        self._prev_frame_time: float = 0
        self._stop_on_timeouts = stop_on_timeouts
        self._max_consecutive_timeouts = max_consecutive_timeouts

    def set_callback(self, callback: Callable[[FrameCapture], None]):
        """Registrar callback para procesar cada frame"""
        self._callback = callback

    def start(self):
        """Iniciar captura en hilo separado"""
        if self._running:
            logger.warning("Captura ya en ejecución")
            return

        self._running = True
        self.stats = CaptureStats()
        self._consecutive_timeouts = 0
        self._prev_frame_time = 0  # Reset al comenzar captura
        self._thread = threading.Thread(target=self._capture_loop, daemon=True)
        self._thread.start()
        logger.info("Captura iniciada")

    def stop(self):
        """Detener captura"""
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        logger.info("Captura detenida")

    def _capture_loop(self):
        """Bucle principal de captura"""
        frame_number = 0

        while self._running:
            frame_start = time.time()

            try:
                # Leer frame completo
                data = self.device.read_bulk(self.frame_size, USB_TIMEOUT_MS)

                frame_end = time.time()
                duration_ms = (frame_end - frame_start) * 1000

                if len(data) != self.frame_size:
                    logger.warning(f"Frame incompleto: {len(data)}/{self.frame_size} bytes")
                    with self._lock:
                        self.stats.incomplete_frames += 1
                        self.stats.read_attempts.append(ReadAttempt(
                            timestamp=frame_start,
                            requested_size=self.frame_size,
                            duration_ms=duration_ms,
                            result='incomplete',
                            bytes_received=len(data)
                        ))
                    continue

                # Frame válido
                frame = FrameCapture(
                    frame_number=frame_number,
                    timestamp=frame_start,
                    data=data,
                    size=len(data),
                    duration_ms=duration_ms
                )

                # Actualizar estadísticas
                with self._lock:
                    self.stats.total_frames += 1
                    self.stats.total_bytes += len(data)
                    self.stats.last_frame_time = frame_start
                    self.stats.read_attempts.append(ReadAttempt(
                        timestamp=frame_start,
                        requested_size=self.frame_size,
                        duration_ms=duration_ms,
                        result='success',
                        bytes_received=len(data)
                    ))
                    self._consecutive_timeouts = 0

                # Calcular intervalo con frame anterior
                if self._prev_frame_time > 0:
                    interval = frame_start - self._prev_frame_time
                    with self._lock:
                        self.stats.frame_intervals.append(interval)
                self._prev_frame_time = frame_start

                # Callback
                if self._callback:
                    try:
                        self._callback(frame)
                    except Exception as e:
                        logger.error(f"Error en callback: {e}")

                frame_number += 1

            except usb.core.USBTimeoutError:
                frame_end = time.time()
                duration_ms = (frame_end - frame_start) * 1000

                with self._lock:
                    self.stats.timeouts += 1
                    self._consecutive_timeouts += 1
                    self.stats.read_attempts.append(ReadAttempt(
                        timestamp=frame_start,
                        requested_size=self.frame_size,
                        duration_ms=duration_ms,
                        result='timeout'
                    ))

                logger.warning(f"Timeout #{self._consecutive_timeouts} consecutivo en captura")

                # Solo detener si está habilitado (modo no-diagnóstico)
                if self._stop_on_timeouts and self._consecutive_timeouts >= self._max_consecutive_timeouts:
                    logger.error(f"Demasiados timeouts consecutivos ({self._consecutive_timeouts}) - deteniendo captura")
                    break

            except usb.core.USBError as e:
                frame_end = time.time()
                duration_ms = (frame_end - frame_start) * 1000

                errno = getattr(e, 'errno', None)
                with self._lock:
                    self.stats.usb_errors += 1
                    self.stats.read_attempts.append(ReadAttempt(
                        timestamp=frame_start,
                        requested_size=self.frame_size,
                        duration_ms=duration_ms,
                        result='usb_error',
                        error_code=errno,
                        error_details=str(e)
                    ))

                logger.error(f"Error USB en captura: errno={errno}, {e}")
                # No romper en error USB - continuar intentando

            except Exception as e:
                frame_end = time.time()
                duration_ms = (frame_end - frame_start) * 1000

                with self._lock:
                    self.stats.usb_errors += 1
                    self.stats.read_attempts.append(ReadAttempt(
                        timestamp=frame_start,
                        requested_size=self.frame_size,
                        duration_ms=duration_ms,
                        result='usb_error',
                        error_details=str(e)
                    ))

                logger.error(f"Error inesperado en captura: {e}")

    def get_stats(self) -> CaptureStats:
        """Obtener copia de estadísticas actuales"""
        with self._lock:
            return CaptureStats(
                total_frames=self.stats.total_frames,
                total_bytes=self.stats.total_bytes,
                timeouts=self.stats.timeouts,
                usb_errors=self.stats.usb_errors,
                incomplete_frames=self.stats.incomplete_frames,
                start_time=self.stats.start_time,
                last_frame_time=self.stats.last_frame_time,
                frame_intervals=deque(self.stats.frame_intervals),
                read_attempts=list(self.stats.read_attempts)
            )

    def print_stats(self):
        """Imprimir estadísticas actuales"""
        stats = self.get_stats()
        print(f"\n=== Estadísticas de Captura ===")
        print(f"Frames totales: {stats.total_frames}")
        print(f"Bytes totales: {stats.total_bytes:,}")
        print(f"Duración: {stats.duration:.1f}s")
        print(f"FPS global: {stats.fps_global:.2f}")
        print(f"FPS reciente: {stats.fps_recent:.2f}")
        print(f"Timeouts: {stats.timeouts}")
        print(f"Errores USB: {stats.usb_errors}")
        print(f"Frames incompletos: {stats.incomplete_frames}")
        if stats.frame_intervals:
            intervals_ms = [i * 1000 for i in stats.frame_intervals]
            print(f"Intervalos (ms): min={min(intervals_ms):.1f}, "
                  f"max={max(intervals_ms):.1f}, "
                  f"avg={sum(intervals_ms)/len(intervals_ms):.1f}")

    def get_read_attempts_summary(self) -> dict:
        """Obtener resumen de intentos de lectura para diagnóstico"""
        stats = self.get_stats()
        attempts = stats.read_attempts

        if not attempts:
            return {'total': 0}

        results = {}
        for a in attempts:
            results[a.result] = results.get(a.result, 0) + 1

        durations = [a.duration_ms for a in attempts]
        return {
            'total': len(attempts),
            'by_result': results,
            'duration_ms': {
                'min': min(durations),
                'max': max(durations),
                'avg': sum(durations) / len(durations)
            }
        }


def capture_to_frames(device: IntersonUSBDevice, max_frames: int = 100,
                      stop_on_timeouts: bool = False) -> List[Tuple[float, bytes]]:
    """
    Captura síncrona simple para testing offline.
    En fase diagnóstica, no detener por timeouts (stop_on_timeouts=False).
    """
    frames = []
    consecutive_timeouts = 0

    for i in range(max_frames):
        frame_start = time.time()
        try:
            data = device.read_bulk(FRAME_SIZE, USB_TIMEOUT_MS)
            frame_end = time.time()
            duration_ms = (frame_end - frame_start) * 1000

            if len(data) == FRAME_SIZE:
                frames.append((frame_start, data))
                consecutive_timeouts = 0
                logger.debug(f"Frame {i}: {len(data)} bytes, {duration_ms:.1f}ms")
            else:
                logger.warning(f"Frame {i}: tamaño incorrecto {len(data)}/{FRAME_SIZE} bytes, {duration_ms:.1f}ms")
                consecutive_timeouts = 0

        except usb.core.USBTimeoutError:
            frame_end = time.time()
            duration_ms = (frame_end - frame_start) * 1000
            consecutive_timeouts += 1
            logger.warning(f"Frame {i}: timeout tras {duration_ms:.1f}ms (consecutivo #{consecutive_timeouts})")

            if stop_on_timeouts and consecutive_timeouts >= MAX_CONSECUTIVE_TIMEOUTS:
                logger.error(f"Deteniendo: {consecutive_timeouts} timeouts consecutivos")
                break

        except usb.core.USBError as e:
            frame_end = time.time()
            duration_ms = (frame_end - frame_start) * 1000
            errno = getattr(e, 'errno', None)
            logger.error(f"Frame {i}: USBError errno={errno} tras {duration_ms:.1f}ms: {e}")

        except Exception as e:
            frame_end = time.time()
            duration_ms = (frame_end - frame_start) * 1000
            logger.error(f"Frame {i}: error inesperado tras {duration_ms:.1f}ms: {e}")

    return frames


if __name__ == '__main__':
    import sys
    sys.path.insert(0, '/home/cesarh/Descargas/IntersonArray_decompiled/interson_linux')
    import usb.core

    logging.basicConfig(level=logging.INFO)

    device = IntersonUSBDevice()
    if device.find_device() and device.open():
        # Modo diagnóstico: no detener por timeouts
        capture = USBCapture(device, stop_on_timeouts=False)

        def on_frame(frame: FrameCapture):
            print(f"Frame {frame.frame_number}: {frame.size} bytes, {frame.duration_ms:.1f}ms")

        capture.set_callback(on_frame)
        capture.start()

        try:
            time.sleep(10)
        except KeyboardInterrupt:
            pass
        finally:
            capture.stop()
            capture.print_stats()
            print(f"\nResumen intentos: {capture.get_read_attempts_summary()}")
            device.close()