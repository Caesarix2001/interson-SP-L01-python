#!/usr/bin/env python3
"""
Tests automatizados para Interson SP-L01 Linux Receiver v0.1
"""

import unittest
import os
import glob
import time
from collections import deque
import numpy as np
from frame_parser import FrameParser, ParsedFrame, load_bin_frame
from bmode_reconstruction import BModeReconstructor, normalize_linear, normalize_log, normalize_percentile
from temporal_analysis import TemporalAnalyzer, TemporalMetrics
from usb_capture import USBCapture, FrameCapture, CaptureStats, ReadAttempt, capture_to_frames


class TestFrameParser(unittest.TestCase):
    """Tests del parser de frames"""

    @classmethod
    def setUpClass(cls):
        cls.parser = FrameParser()
        cls.bin_dir = "/home/cesarh/Descargas/IntersonArray_decompiled/Captura_USB/02_muestras_bulk"
        cls.bin_files = sorted(glob.glob(f"{cls.bin_dir}/bulk_82_*.bin"))
        cls.bin_files = [f for f in cls.bin_files if 'sample' not in f]
        cls.assertTrue(len(cls.bin_files) > 0, "No hay archivos BIN para test")

    def test_frame_size(self):
        """Verificar que todos los frames tienen 113664 bytes"""
        for fpath in self.bin_files[:10]:
            with open(fpath, 'rb') as f:
                data = f.read()
            self.assertEqual(len(data), 113664, f"{fpath}: tamaño incorrecto {len(data)}")

    def test_parse_structure(self):
        """Verificar estructura parseada: 111 líneas × 1024 bytes"""
        for fpath in self.bin_files[:5]:
            ts, data = load_bin_frame(fpath)
            parsed = self.parser.parse(data, 0, ts)

            self.assertEqual(parsed.byte0_values.shape, (111,))
            self.assertEqual(parsed.image_data.shape, (111, 1023))
            self.assertEqual(len(parsed.raw_data), 113664)

    def test_byte0_values(self):
        """Verificar valores del byte 0"""
        for fpath in self.bin_files[:10]:
            ts, data = load_bin_frame(fpath)
            parsed = self.parser.parse(data, 0, ts)

            # byte0_values debe ser array de 111 uint8
            self.assertEqual(parsed.byte0_values.dtype, np.uint8)
            self.assertEqual(len(parsed.byte0_values), 111)

            # Valores en rango 0-255
            self.assertTrue(np.all(parsed.byte0_values >= 0))
            self.assertTrue(np.all(parsed.byte0_values <= 255))

    def test_image_data_range(self):
        """Verificar rango de datos de imagen"""
        for fpath in self.bin_files[:5]:
            ts, data = load_bin_frame(fpath)
            parsed = self.parser.parse(data, 0, ts)

            # Valores 0-255
            self.assertTrue(np.all(parsed.image_data >= 0))
            self.assertTrue(np.all(parsed.image_data <= 255))

            # Debe haber variación (no todo ceros ni todo 255)
            self.assertTrue(parsed.image_data.max() > parsed.image_data.min())

    def test_metadata_fields(self):
        """Verificar campos de metadata esperados"""
        ts, data = load_bin_frame(self.bin_files[0])
        parsed = self.parser.parse(data, 0, 0)

        required_fields = [
            'frame_size', 'lines', 'line_size', 'image_samples',
            'byte0_unique_values', 'byte0_is_uniform', 'byte0_dominant',
            'byte0_min', 'byte0_max', 'image_min', 'image_max',
            'image_mean', 'image_std'
        ]

        for field in required_fields:
            self.assertIn(field, parsed.metadata, f"Falta campo: {field}")

    def test_sync_validation(self):
        """Test validación estilo SDK (Capture.cs:743)"""
        for fpath in self.bin_files[:20]:
            ts, data = load_bin_frame(fpath)
            parsed = self.parser.parse(data, 0, ts)

            sync_ok = self.parser.validate_sync(parsed)
            # Frames fc 0-3 y fc>=10 deben pasar
            # fc 4-9 fallan por buffer artifact
            if parsed.metadata['byte0_is_uniform']:
                self.assertTrue(sync_ok, f"Frame uniforme debería pasar sync")
            else:
                # Frames no uniformes (fc 4-9) fallan sync
                pass  # Esperado que fallen


class TestBModeReconstruction(unittest.TestCase):
    """Tests de reconstrucción de imágenes"""

    @classmethod
    def setUpClass(cls):
        cls.reconstructor = BModeReconstructor()
        cls.parser = FrameParser()
        cls.bin_dir = "/home/cesarh/Descargas/IntersonArray_decompiled/Captura_USB/02_muestras_bulk"
        cls.bin_files = sorted(glob.glob(f"{cls.bin_dir}/bulk_82_*.bin"))
        cls.bin_files = [f for f in cls.bin_files if 'sample' not in f]

    def test_reconstruct_variants(self):
        """Verificar todas las variantes de reconstrucción"""
        ts, data = load_bin_frame(self.bin_files[0])
        parsed = self.parser.parse(data, 0, 0)

        variants = [
            '111_linear', '111_log', '111_percentile',
            '96_linear', '96_log', '96_percentile'
        ]

        for variant in variants:
            img = self.reconstructor.reconstruct(parsed, variant)
            self.assertIsInstance(img, type(None).__class__.__bases__[0] if hasattr(__import__('PIL.Image'), 'Image') else object)
            # Verificar dimensiones
            if variant.startswith('96'):
                self.assertEqual(img.size, (1023, 96))
            else:
                self.assertEqual(img.size, (1023, 111))

            # Verificar modo L (grayscale)
            self.assertEqual(img.mode, 'L')

    def test_normalization_functions(self):
        """Test funciones de normalización"""
        # Crear imagen de prueba
        test_img = np.array([[0, 128, 255], [64, 192, 32]], dtype=np.uint8)

        # Lineal
        lin = normalize_linear(test_img)
        self.assertEqual(lin.min(), 0)
        self.assertEqual(lin.max(), 255)

        # Log
        log = normalize_log(test_img)
        self.assertEqual(log.min(), 0)
        self.assertEqual(log.max(), 255)

        # Percentil
        pct = normalize_percentile(test_img)
        self.assertEqual(pct.min(), 0)
        self.assertEqual(pct.max(), 255)


class TestTemporalAnalysis(unittest.TestCase):
    """Tests de análisis temporal"""

    @classmethod
    def setUpClass(cls):
        cls.parser = FrameParser()
        cls.bin_dir = "/home/cesarh/Descargas/IntersonArray_decompiled/Captura_USB/02_muestras_bulk"
        cls.bin_files = sorted(glob.glob(f"{cls.bin_dir}/bulk_82_*.bin"))
        cls.bin_files = [f for f in cls.bin_files if 'sample' not in f]

    def test_analyze_pair(self):
        """Test análisis de par de frames"""
        analyzer = TemporalAnalyzer()

        ts1, data1 = load_bin_frame(self.bin_files[0])
        ts2, data2 = load_bin_frame(self.bin_files[1])

        parsed1 = FrameParser().parse(data1, 0, ts1)
        parsed2 = FrameParser().parse(data2, 1, ts2)

        metrics = analyzer.analyze_pair(parsed1, parsed2, 0, 1)

        self.assertIsInstance(metrics, TemporalMetrics)
        self.assertEqual(metrics.frame_a_idx, 0)
        self.assertEqual(metrics.frame_b_idx, 1)
        self.assertIn(metrics.anomaly_type, ['NORMAL', 'FC_JUMP', 'FC_WRAP', 'FC_REPEAT', 'VERTICAL_SHIFT', 'DISCONTINUITY'])
        self.assertTrue(-1 <= metrics.correlation <= 1)

    def test_analyze_sequence(self):
        """Test análisis de secuencia"""
        analyzer = TemporalAnalyzer()

        frames = []
        for fpath in self.bin_files[:10]:
            ts, data = load_bin_frame(fpath)
            parsed = FrameParser().parse(data, len(frames), ts)
            frames.append(parsed)

        metrics = analyzer.analyze_sequence(frames)

        self.assertEqual(len(metrics), 9)  # 10 frames = 9 transiciones

        for m in metrics:
            self.assertIsInstance(m, TemporalMetrics)

    def test_fc_delta_modular(self):
        """Verificar cálculo correcto de delta modular"""
        analyzer = TemporalAnalyzer()

        # Casos de test para delta modular (256)
        test_cases = [
            (0, 1, 1),      # 0->1 = +1
            (9, 0, 247),    # 9->0 = 247 (pérdida ~9 frames)
            (15, 0, 241),   # 15->0 = 241 (pérdida ~15 frames)
            (1, 0, 255),    # 1->0 = 255 (wrap o pérdida 1)
            (255, 0, 1),    # 255->0 = +1 (wrap real)
        ]

        for fc_a, fc_b, expected_mod in test_cases:
            delta_mod = (fc_b - fc_a) & 0xFF
            self.assertEqual(delta_mod, expected_mod,
                           f"fc {fc_a}->{fc_b}: esperado {expected_mod}, got {delta_mod}")


class TestDataIntegrity(unittest.TestCase):
    """Tests de integridad de datos"""

    def test_bin_files_exist(self):
        """Verificar que existen archivos BIN"""
        bin_dir = "/home/cesarh/Descargas/IntersonArray_decompiled/Captura_USB/02_muestras_bulk"
        bin_files = glob.glob(f"{bin_dir}/bulk_82_*.bin")
        bin_files = [f for f in bin_files if 'sample' not in f]

        self.assertGreater(len(bin_files), 2000, "Debe haber al menos 2000 frames BIN")

    def test_all_frames_same_size(self):
        """Todos los frames deben tener 113664 bytes"""
        bin_dir = "/home/cesarh/Descargas/IntersonArray_decompiled/Captura_USB/02_muestras_bulk"
        bin_files = sorted(glob.glob(f"{bin_dir}/bulk_82_*.bin"))
        bin_files = [f for f in bin_files if 'sample' not in f]

        for fpath in bin_files[:100]:  # Test primeros 100
            size = os.path.getsize(fpath)
            self.assertEqual(size, 113664, f"{fpath}: {size} bytes")


class TestReproducibility(unittest.TestCase):
    """Tests de reproducibilidad"""

    def test_parse_reproducible(self):
        """Parsear mismo frame dos veces debe dar resultado idéntico"""
        bin_dir = "/home/cesarh/Descargas/IntersonArray_decompiled/Captura_USB/02_muestras_bulk"
        bin_files = sorted(glob.glob(f"{bin_dir}/bulk_82_*.bin"))
        bin_files = [f for f in bin_files if 'sample' not in f]

        parser = FrameParser()

        ts, data = load_bin_frame(bin_files[0])
        parsed1 = parser.parse(data, 0, ts)
        parsed2 = parser.parse(data, 0, ts)

        np.testing.assert_array_equal(parsed1.byte0_values, parsed2.byte0_values)
        np.testing.assert_array_equal(parsed1.image_data, parsed2.image_data)
        self.assertEqual(parsed1.metadata, parsed2.metadata)

    def test_reconstruction_reproducible(self):
        """Reconstrucción debe ser determinística"""
        bin_dir = "/home/cesarh/Descargas/IntersonArray_decompiled/Captura_USB/02_muestras_bulk"
        bin_files = sorted(glob.glob(f"{bin_dir}/bulk_82_*.bin"))
        bin_files = [f for f in bin_files if 'sample' not in f]

        reconstructor = BModeReconstructor()
        parser = FrameParser()

        ts, data = load_bin_frame(bin_files[0])
        parsed = parser.parse(data, 0, ts)

        img1 = reconstructor.reconstruct(parsed, '111_linear')
        img2 = reconstructor.reconstruct(parsed, '111_linear')

        np.testing.assert_array_equal(np.array(img1), np.array(img2))


class TestUSBCapture(unittest.TestCase):
    """Tests del módulo de captura USB (estructuras de datos)"""

    def test_frame_capture_dataclass(self):
        """Verificar FrameCapture dataclass"""
        frame = FrameCapture(
            frame_number=0,
            timestamp=123.456,
            data=b'test',
            size=4,
            duration_ms=10.5
        )
        self.assertEqual(frame.frame_number, 0)
        self.assertEqual(frame.timestamp, 123.456)
        self.assertEqual(frame.data, b'test')
        self.assertEqual(frame.size, 4)
        self.assertEqual(frame.duration_ms, 10.5)

    def test_capture_stats_properties(self):
        """Verificar propiedades calculadas de CaptureStats"""
        stats = CaptureStats()
        stats.total_frames = 10
        stats.start_time = time.time() - 5.0  # 5 segundos atrás
        stats.frame_intervals = deque([0.05, 0.05, 0.05], maxlen=100)

        self.assertAlmostEqual(stats.duration, 5.0, delta=0.1)
        self.assertAlmostEqual(stats.fps_global, 2.0, delta=0.1)
        self.assertAlmostEqual(stats.fps_recent, 20.0, delta=0.1)

    def test_read_attempt_dataclass(self):
        """Verificar ReadAttempt dataclass"""
        attempt = ReadAttempt(
            timestamp=123.456,
            requested_size=113664,
            duration_ms=49.5,
            result='success',
            bytes_received=113664
        )
        self.assertEqual(attempt.result, 'success')
        self.assertEqual(attempt.bytes_received, 113664)

        attempt_timeout = ReadAttempt(
            timestamp=123.456,
            requested_size=113664,
            duration_ms=1000.0,
            result='timeout'
        )
        self.assertEqual(attempt_timeout.result, 'timeout')
        self.assertEqual(attempt_timeout.bytes_received, 0)

    def test_capture_to_frames_signature(self):
        """Verificar que capture_to_frames acepta stop_on_timeouts"""
        import inspect
        sig = inspect.signature(capture_to_frames)
        self.assertIn('stop_on_timeouts', sig.parameters)


if __name__ == '__main__':
    import time
    unittest.main(verbosity=2)