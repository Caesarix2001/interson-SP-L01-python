#!/usr/bin/env python3>
"""
Análisis temporal de frames B-mode consecutivos
Detecta discontinuidades, saltos, correlación inter-frame
"""

import numpy as np
from typing import List, Tuple, Optional
from dataclasses import dataclass
from frame_parser import ParsedFrame
import logging

logger = logging.getLogger(__name__)


@dataclass
class TemporalMetrics:
    """Métricas entre dos frames consecutivos"""
    frame_a_idx: int
    frame_b_idx: int
    frame_a_fc: int
    frame_b_fc: int
    fc_delta: int
    fc_delta_mod256: int
    diff_mean: float
    diff_std: float
    diff_max: float
    identical_pixels: int
    identical_percent: float
    correlation: float
    vertical_shift: int
    max_correlation: float
    is_discontinuity: bool
    anomaly_type: str


class TemporalAnalyzer:
    """Analizador de continuidad temporal entre frames"""
    
    def __init__(self, max_shift: int = 10):
        self.max_shift = max_shift
        self.metrics_history: List[TemporalMetrics] = []
    
    def analyze_pair(self, frame_a: ParsedFrame, frame_b: ParsedFrame, 
                     idx_a: int, idx_b: int) -> TemporalMetrics:
        """Analizar par de frames consecutivos"""
        img_a = frame_a.image_data.astype(np.float32)
        img_b = frame_b.image_data.astype(np.float32)
        
        fc_a = int(frame_a.byte0_values[0])
        fc_b = int(frame_b.byte0_values[0])
        
        # Delta frame counter
        fc_delta = fc_b - fc_a
        fc_delta_mod = (fc_b - fc_a) & 0xFF
        
        # Diferencia absoluta
        diff = img_b - img_a
        
        # Correlación Pearson
        correlation = np.corrcoef(img_a.flatten(), img_b.flatten())[0, 1]
        
        # Buscar mejor desplazamiento vertical
        max_corr = correlation
        best_shift = 0
        
        for shift in range(-self.max_shift, self.max_shift + 1):
            if shift < 0:
                c = np.corrcoef(img_a[:shift].flatten(), img_b[-shift:].flatten())[0, 1]
            elif shift > 0:
                c = np.corrcoef(img_a[shift:].flatten(), img_b[:-shift].flatten())[0, 1]
            else:
                c = correlation
            
            if c > max_corr:
                max_corr = c
                best_shift = shift
        
        # Detectar discontinuidad
        is_disc = max_corr < 0.5
        
        # Clasificar anomalía
        if is_disc:
            anomaly = "DISCONTINUITY"
        elif abs(best_shift) > 2:
            anomaly = f"VERTICAL_SHIFT_{best_shift}"
        elif fc_delta_mod > 10 and fc_delta_mod < 240:
            anomaly = f"FC_JUMP_{fc_delta_mod}"
        elif fc_delta_mod in [241, 247, 255]:
            anomaly = f"FC_WRAP_{fc_delta_mod}"
        elif fc_delta_mod == 0:
            anomaly = "FC_REPEAT"
        else:
            anomaly = "NORMAL"
        
        metrics = TemporalMetrics(
            frame_a_idx=idx_a,
            frame_b_idx=idx_b,
            frame_a_fc=fc_a,
            frame_b_fc=fc_b,
            fc_delta=fc_delta,
            fc_delta_mod256=fc_delta_mod,
            diff_mean=float(diff.mean()),
            diff_std=float(diff.std()),
            diff_max=float(np.abs(diff).max()),
            identical_pixels=int(np.sum(diff == 0)),
            identical_percent=float(np.sum(diff == 0) / diff.size * 100),
            correlation=float(correlation),
            vertical_shift=best_shift,
            max_correlation=float(max_corr),
            is_discontinuity=is_disc,
            anomaly_type=anomaly
        )
        
        self.metrics_history.append(metrics)
        return metrics
    
    def analyze_sequence(self, frames: List[ParsedFrame]) -> List[TemporalMetrics]:
        """Analizar secuencia completa de frames"""
        results = []
        for i in range(1, len(frames)):
            metrics = self.analyze_pair(frames[i-1], frames[i], i-1, i)
            results.append(metrics)
        return results
    
    def print_summary(self, metrics: List[TemporalMetrics]):
        """Imprimir resumen de análisis temporal"""
        print(f"\n=== Análisis Temporal: {len(metrics)} transiciones ===")
        print(f"{'Idx':>4} {'FC_A':>4} {'FC_B':>4} {'ΔFC':>5} {'ΔMOD':>5} {'Corr':>7} {'Shift':>6} {'Id%':>6} {'Anomalía'}")
        print("-" * 70)
        
        for m in metrics:
            print(f"{m.frame_b_idx:4} {m.frame_a_fc:4} {m.frame_b_fc:4} "
                  f"{m.fc_delta:5} {m.fc_delta_mod256:5} "
                  f"{m.correlation:7.4f} {m.vertical_shift:6} "
                  f"{m.identical_percent:6.2f} {m.anomaly_type}")
        
        # Estadísticas
        disc = sum(1 for m in metrics if m.is_discontinuity)
        jumps = sum(1 for m in metrics if 'JUMP' in m.anomaly_type)
        wraps = sum(1 for m in metrics if 'WRAP' in m.anomaly_type)
        repeats = sum(1 for m in metrics if 'REPEAT' in m.anomaly_type)
        shifts = sum(1 for m in metrics if 'SHIFT' in m.anomaly_type)
        
        print(f"\nDiscontinuidades: {disc}/{len(metrics)}")
        print(f"Saltos FC: {jumps}")
        print(f"Wraps FC: {wraps}")
        print(f"Repeticiones FC: {repeats}")
        print(f"Desplazamientos verticales: {shifts}")
        
        corr_vals = [m.correlation for m in metrics]
        print(f"Correlación media: {np.mean(corr_vals):.4f} (min={np.min(corr_vals):.4f}, max={np.max(corr_vals):.4f})")


def detect_acquisition_boundaries(frames: List[ParsedFrame], 
                                  corr_threshold: float = 0.5) -> List[int]:
    """Detectar límites de adquisición (cambios de modo/reinicio)"""
    analyzer = TemporalAnalyzer()
    metrics = analyzer.analyze_sequence(frames)
    
    boundaries = [0]
    for i, m in enumerate(metrics):
        if m.is_discontinuity or 'WRAP' in m.anomaly_type:
            boundaries.append(i + 1)
    boundaries.append(len(frames))
    
    return boundaries


if __name__ == '__main__':
    import glob
    import os
    from frame_parser import FrameParser, load_bin_frame
    
    logging.basicConfig(level=logging.INFO)
    
    bin_dir = "/home/cesarh/Descargas/IntersonArray_decompiled/Captura_USB/02_muestras_bulk"
    bin_files = sorted(glob.glob(f"{bin_dir}/bulk_82_*.bin"))
    bin_files = [f for f in bin_files if 'sample' not in f]
    
    parser = FrameParser()
    frames = []
    
    print("Cargando frames para análisis temporal...")
    for i, fpath in enumerate(bin_files[:100]):
        try:
            ts = os.path.getmtime(fpath)
            with open(fpath, 'rb') as f:
                data = f.read()
            
            if len(data) == 113664:
                parsed = parser.parse(data, i, ts)
                frames.append(parsed)
        except Exception as e:
            logger.error(f"Error cargando {fpath}: {e}")
    
    print(f"Cargados {len(frames)} frames")
    
    analyzer = TemporalAnalyzer()
    metrics = analyzer.analyze_sequence(frames)
    analyzer.print_summary(metrics)
    
    # Detectar límites
    boundaries = detect_acquisition_boundaries(frames)
    print(f"\nLímites de adquisición detectados: {boundaries}")