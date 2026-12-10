#!/usr/bin/env python3
"""
Punto de entrada principal - Interson SP-L01 Linux Receiver v0.1
Modo recepción únicamente - sin inicialización autónoma
"""

import argparse
import sys
import logging
import time
from pathlib import Path

from config import BIN_SAMPLES_DIR, OUTPUT_DIR
from frame_parser import FrameParser, load_bin_frame
from bmode_reconstruction import BModeReconstructor
from temporal_analysis import TemporalAnalyzer
from usb_device import IntersonUSBDevice, list_usb_devices
from usb_capture import USBCapture, capture_to_frames

logger = logging.getLogger(__name__)


def setup_logging(verbose: bool = False):
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )


def cmd_inspect_usb(args):
    """Inspeccionar dispositivos USB Interson conectados"""
    print("=== Dispositivos USB Interson SP-L01 ===")
    devices = list_usb_devices()

    if not devices:
        print("No se encontraron dispositivos Interson SP-L01")
        return

    for dev in devices:
        print(f"  VID=0x{dev['vid']:04X} PID=0x{dev['pid']:04X} "
              f"Bus={dev['bus']} Addr={dev['address']} Speed={dev.get('speed', '?')}")

    # Inspección detallada del primero
    dev = IntersonUSBDevice()
    if dev.find_device():
        info = dev.inspect_device()
        import json
        print(f"\nInspección detallada:")
        print(json.dumps(info, indent=2))

        available, msg = dev.check_interface_available()
        print(f"\nInterfaz disponible: {available} - {msg}")

        if available and dev.open():
            print("Dispositivo abierto correctamente")
            print(f"Operaciones USB realizadas: {dev.get_usb_operations_log()}")
            dev.close()


def cmd_test_offline(args):
    """Procesar archivos BIN existentes (offline)"""
    bin_dir = Path(args.bin_dir)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"=== Test Offline: {bin_dir} ===")

    parser = FrameParser()
    reconstructor = BModeReconstructor(str(output_dir))
    analyzer = TemporalAnalyzer()

    # Encontrar archivos
    bin_files = sorted(glob.glob(str(bin_dir / "bulk_82_*.bin")))
    bin_files = [f for f in bin_files if 'sample' not in f]

    if not bin_files:
        print("No se encontraron archivos BIN")
        return

    if args.max_frames:
        bin_files = bin_files[:args.max_frames]

    print(f"Procesando {len(bin_files)} frames...")

    frames = []
    for i, fpath in enumerate(bin_files):
        try:
            ts = os.path.getmtime(fpath)
            with open(fpath, 'rb') as f:
                data = f.read()

            if len(data) != 113664:
                print(f"  Frame {i}: tamaño inválido {len(data)}")
                continue

            parsed = parser.parse(data, i, ts)
            frames.append(parsed)

            # Guardar variantes
            if args.save_images:
                reconstructor.save_all_variants(parsed, f"frame_{i:06d}")

            if i % 50 == 0 and i > 0:
                print(f"  Procesados {i} frames...")

        except Exception as e:
            logger.error(f"Error en {fpath}: {e}")

    print(f"\nTotal frames válidos: {len(frames)}")

    # Análisis temporal
    if len(frames) > 1 and args.analyze_temporal:
        print("\n=== Análisis Temporal ===")
        analyzer = TemporalAnalyzer()
        metrics = analyzer.analyze_sequence(frames)
        analyzer.print_summary(metrics)

    # Estadísticas globales
    if frames:
        print(f"\n=== Estadísticas Globales ===")
        print(f"Frames totales: {len(frames)}")

        uniform_count = sum(1 for f in frames if f.metadata['byte0_is_uniform'])
        print(f"Byte 0 uniforme: {uniform_count}/{len(frames)}")

        artifact_count = sum(1 for f in frames if parser.is_buffer_artifact(f))
        print(f"Buffer artifact (fc 4-9): {artifact_count}")

        sync_ok = sum(1 for f in frames if parser.validate_sync(f))
        print(f"Sync válido (SDK): {sync_ok}/{len(frames)}")


def cmd_live_capture(args):
    """Captura live desde dispositivo USB (solo recepción)"""
    print("=== Captura Live USB ===")
    print("ADVERTENCIA: Solo recepción - NO se envían comandos de inicialización")
    print("El dispositivo debe estar ya configurado y transmitiendo\n")

    device = IntersonUSBDevice()

    if not device.find_device():
        print("Dispositivo no encontrado")
        return

    available, msg = device.check_interface_available()
    print(f"Interfaz: {msg}")

    if not available and not args.force:
        print("Usa --force para intentar desconectar kernel driver")
        return

    if not device.open(detach_kernel=args.force):
        print("No se pudo abrir dispositivo")
        return

    print("Dispositivo abierto - Iniciando captura...")
    print("Presiona Ctrl+C para detener\n")

    # Modo diagnóstico: no detener automáticamente por timeouts
    capture = USBCapture(device, stop_on_timeouts=False)

    frame_count = 0
    start_time = time.time()

    def on_frame(frame):
        nonlocal frame_count
        frame_count += 1

        parsed = FrameParser().parse(frame.data, frame.frame_number, frame.timestamp)

        if frame_count % 10 == 0:
            elapsed = time.time() - start_time
            fps = frame_count / elapsed if elapsed > 0 else 0
            print(f"Frame {frame_count}: {frame.size} bytes, {frame.duration_ms:.1f}ms, "
                  f"FC={parsed.metadata['byte0_dominant']}, "
                  f"Artifact={FrameParser().is_buffer_artifact(parsed)}, "
                  f"FPS={fps:.1f}")

    capture.set_callback(on_frame)
    capture.start()

    try:
        if args.duration:
            time.sleep(args.duration)
        else:
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        capture.stop()
        device.close()

        elapsed = time.time() - start_time
        print(f"\nCaptura finalizada: {frame_count} frames en {elapsed:.1f}s")
        if elapsed > 0:
            print(f"FPS promedio: {frame_count/elapsed:.2f}")
        capture.print_stats()
        print(f"\nResumen intentos de lectura: {capture.get_read_attempts_summary()}")


def cmd_diagnostic_capture(args):
    """Captura diagnóstica con logging detallado de cada intento"""
    print("=== Captura Diagnóstica USB ===")
    print("Modo diagnóstico: logging completo de cada intento, no auto-stop\n")

    device = IntersonUSBDevice()

    if not device.find_device():
        print("Dispositivo no encontrado")
        return

    available, msg = device.check_interface_available()
    print(f"Interfaz: {msg}")

    if not available and not args.force:
        print("Usa --force para intentar desconectar kernel driver")
        return

    if not device.open(detach_kernel=args.force):
        print("No se pudo abrir dispositivo")
        return

    print("Dispositivo abierto")
    print(f"Operaciones USB realizadas: {device.get_usb_operations_log()}")
    print("Iniciando captura diagnóstica...")
    print("Presiona Ctrl+C para detener\n")

    # Modo diagnóstico: no detener por timeouts, logging detallado
    capture = USBCapture(device, stop_on_timeouts=False)

    frame_count = 0
    start_time = time.time()

    def on_frame(frame):
        nonlocal frame_count
        frame_count += 1

        parsed = FrameParser().parse(frame.data, frame.frame_number, frame.timestamp)

        print(f"Frame {frame_count}: {frame.size} bytes, {frame.duration_ms:.1f}ms, "
              f"FC={parsed.metadata['byte0_dominant']}, "
              f"Artifact={FrameParser().is_buffer_artifact(parsed)}")

    capture.set_callback(on_frame)
    capture.start()

    try:
        if args.duration:
            time.sleep(args.duration)
        else:
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        capture.stop()
        device.close()

        elapsed = time.time() - start_time
        print(f"\n=== RESULTADOS DIAGNÓSTICOS ===")
        print(f"Duración: {elapsed:.1f}s")
        print(f"Frames capturados: {frame_count}")
        if elapsed > 0:
            print(f"FPS promedio: {frame_count/elapsed:.2f}")
        capture.print_stats()

        # Resumen detallado de intentos
        attempts_summary = capture.get_read_attempts_summary()
        print(f"\nResumen intentos de lectura:")
        for key, value in attempts_summary.items():
            if key != 'duration_ms':
                print(f"  {key}: {value}")
        if 'duration_ms' in attempts_summary:
            d = attempts_summary['duration_ms']
            print(f"  duration_ms: min={d['min']:.1f}, max={d['max']:.1f}, avg={d['avg']:.1f}")

        # Mostrar primeros y últimos intentos para diagnóstico
        stats = capture.get_stats()
        attempts = stats.read_attempts
        if attempts:
            print(f"\nPrimeros 5 intentos:")
            for a in attempts[:5]:
                print(f"  t={a.timestamp-start_time:.3f}s req={a.requested_size} dur={a.duration_ms:.1f}ms "
                      f"result={a.result} bytes={a.bytes_received} err={a.error_code}")
            if len(attempts) > 10:
                print(f"  ...")
                print(f"Últimos 5 intentos:")
                for a in attempts[-5:]:
                    print(f"  t={a.timestamp-start_time:.3f}s req={a.requested_size} dur={a.duration_ms:.1f}ms "
                          f"result={a.result} bytes={a.bytes_received} err={a.error_code}")


def cmd_verify_bins(args):
    """Verificar integridad de archivos BIN"""
    import hashlib

    bin_dir = Path(args.bin_dir)
    bin_files = sorted(glob.glob(str(bin_dir / "bulk_82_*.bin")))
    bin_files = [f for f in bin_files if 'sample' not in f]

    if args.max_files:
        bin_files = bin_files[:args.max_files]

    print(f"=== Verificación BIN: {len(bin_files)} archivos ===")

    results = {
        'valid': 0,
        'wrong_size': 0,
        'errors': 0
    }

    parser = FrameParser()
    sha256_list = []

    for fpath in bin_files:
        try:
            with open(fpath, 'rb') as f:
                data = f.read()

            # SHA-256
            sha256 = hashlib.sha256(data).hexdigest()
            sha256_list.append(f"{sha256}  {Path(fpath).name}")

            if len(data) == 113664:
                parsed = parser.parse(data, 0, 0)
                results['valid'] += 1
            else:
                results['wrong_size'] += 1
                print(f"  Tamaño incorrecto: {Path(fpath).name} = {len(data)} bytes")

        except Exception as e:
            results['errors'] += 1
            print(f"  Error: {Path(fpath).name} - {e}")

    print(f"\nResultados:")
    print(f"  Válidos (113664 bytes): {results['valid']}")
    print(f"  Tamaño incorrecto: {results['wrong_size']}")
    print(f"  Errores lectura: {results['errors']}")

    # Guardar SHA-256
    if args.save_hashes:
        hash_file = Path(args.output) / "SHA256SUMS_VERIFICATION.txt"
        hash_file.parent.mkdir(parents=True, exist_ok=True)
        with open(hash_file, 'w') as f:
            f.write('\n'.join(sha256_list))
        print(f"Hashes guardados en: {hash_file}")


def main():
    parser = argparse.ArgumentParser(
        description='Interson SP-L01 Linux Receiver v0.1 - Solo Recepción',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos:
  python3 main.py inspect                    # Inspeccionar dispositivos USB
  python3 main.py test-offline               # Procesar BIN existentes
  python3 main.py test-offline --max-frames 100 --save-images --analyze-temporal
  python3 main.py verify-bins --save-hashes  # Verificar integridad BIN
  python3 main.py live-capture --duration 30 # Captura live 30s (requiere sonda conectada)
  python3 main.py diagnostic-capture --duration 10 --force  # Captura diagnóstica 10s
        """
    )

    parser.add_argument('-v', '--verbose', action='store_true', help='Logging detallado')

    subparsers = parser.add_subparsers(dest='command', help='Comandos disponibles')

    # inspect
    subparsers.add_parser('inspect', help='Inspeccionar dispositivos USB Interson')

    # test-offline
    offline = subparsers.add_parser('test-offline', help='Procesar archivos BIN offline')
    offline.add_argument('--bin-dir', default=str(BIN_SAMPLES_DIR),
                        help='Directorio con archivos BIN')
    offline.add_argument('--output', default=str(OUTPUT_DIR),
                        help='Directorio de salida para imágenes')
    offline.add_argument('--max-frames', type=int, help='Máximo frames a procesar')
    offline.add_argument('--save-images', action='store_true', help='Guardar imágenes PNG')
    offline.add_argument('--analyze-temporal', action='store_true', help='Análisis temporal')

    # verify-bins
    verify = subparsers.add_parser('verify-bins', help='Verificar integridad archivos BIN')
    verify.add_argument('--bin-dir', default=str(BIN_SAMPLES_DIR))
    verify.add_argument('--max-files', type=int)
    verify.add_argument('--save-hashes', action='store_true')
    verify.add_argument('--output', default=str(OUTPUT_DIR))

    # live-capture
    live = subparsers.add_parser('live-capture', help='Captura live USB (solo recepción)')
    live.add_argument('--duration', type=int, help='Duración en segundos')
    live.add_argument('--force', action='store_true', help='Forzar desconexión kernel driver')

    # diagnostic-capture (nuevo)
    diag = subparsers.add_parser('diagnostic-capture', help='Captura diagnóstica con logging completo')
    diag.add_argument('--duration', type=int, help='Duración en segundos')
    diag.add_argument('--force', action='store_true', help='Forzar desconexión kernel driver')

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return

    setup_logging(args.verbose)

    # Importar módulos necesarios
    global glob, os, time
    import glob
    import os
    import time

    # Ejecutar comando
    commands = {
        'inspect': cmd_inspect_usb,
        'test-offline': cmd_test_offline,
        'verify-bins': cmd_verify_bins,
        'live-capture': cmd_live_capture,
        'diagnostic-capture': cmd_diagnostic_capture,
    }

    if args.command in commands:
        commands[args.command](args)
    else:
        parser.print_help()


if __name__ == '__main__':
    main()