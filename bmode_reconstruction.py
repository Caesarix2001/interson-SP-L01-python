#!/usr/bin/env python3>
"""
Reconstrucción y visualización B-mode Interson SP-L01
Genera imágenes PNG desde frames parseados
"""

import numpy as np
from PIL import Image
from pathlib import Path
from typing import Optional, Tuple, List
import logging
from frame_parser import ParsedFrame, FrameParser
from config import OUTPUT_DIR

logger = logging.getLogger(__name__)


def normalize_linear(image: np.ndarray) -> np.ndarray:
    """Normalización lineal a 0-255"""
    mn, mx = image.min(), image.max()
    if mx == mn:
        return np.zeros_like(image, dtype=np.uint8)
    return ((image - mn) * 255.0 / (mx - mn)).astype(np.uint8)


def normalize_log(image: np.ndarray) -> np.ndarray:
    """Normalización logarítmica (log1p) a 0-255"""
    log_img = np.log1p(image.astype(np.float32))
    mn, mx = log_img.min(), log_img.max()
    if mx == mn:
        return np.zeros_like(image, dtype=np.uint8)
    return ((log_img - mn) * 255.0 / (mx - mn)).astype(np.uint8)


def normalize_percentile(image: np.ndarray, p_low: float = 1, p_high: float = 99) -> np.ndarray:
    """Normalización por percentiles para mejor contraste"""
    low, high = np.percentile(image, [p_low, p_high])
    if high == low:
        return np.zeros_like(image, dtype=np.uint8)
    clipped = np.clip(image, low, high)
    return ((clipped - low) * 255.0 / (high - low)).astype(np.uint8)


class BModeReconstructor:
    """Reconstructor de imágenes B-mode con múltiples variantes"""
    
    def __init__(self, output_dir: str = OUTPUT_DIR):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.parser = FrameParser()
    
    def reconstruct(self, parsed: ParsedFrame, variant: str = '111_linear') -> Image.Image:
        """
        Reconstruir imagen según variante
        
        Variantes:
        - '111_linear': 111x1023, normalización lineal
        - '111_log': 111x1023, normalización logarítmica
        - '111_percentile': 111x1023, normalización por percentiles
        - '96_linear': 96x1023 (líneas 0-95), lineal
        - '96_log': 96x1023, logarítmica
        - '96_percentile': 96x1023, percentiles
        """
        if variant.startswith('96'):
            image_data = parsed.image_data[:96, :]  # (96, 1023)
        else:
            image_data = parsed.image_data  # (111, 1023)
        
        if variant.endswith('_linear'):
            normalized = normalize_linear(image_data)
        elif variant.endswith('_log'):
            normalized = normalize_log(image_data)
        elif variant.endswith('_percentile'):
            normalized = normalize_percentile(image_data)
        else:
            normalized = normalize_linear(image_data)
        
        return Image.fromarray(normalized, mode='L')
    
    def save_all_variants(self, parsed: ParsedFrame, prefix: str = 'frame') -> List[Path]:
        """Guardar todas las variantes de visualización"""
        variants = [
            '111_linear', '111_log', '111_percentile',
            '96_linear', '96_log', '96_percentile'
        ]
        
        saved = []
        for variant in variants:
            img = self.reconstruct(parsed, variant)
            filename = f"{prefix}_{parsed.frame_number:06d}_{variant}.png"
            filepath = self.output_dir / filename
            img.save(filepath)
            saved.append(filepath)
            logger.debug(f"Guardado: {filepath}")
        
        return saved
    
    def reconstruct_from_raw(self, raw_data: bytes, frame_number: int, 
                             timestamp: float, variant: str = '111_linear') -> Image.Image:
        """Reconstruir desde datos crudos directamente"""
        parsed = self.parser.parse(raw_data, frame_number, timestamp)
        return self.reconstruct(parsed, variant)
    
    def batch_reconstruct(self, frames_dir: str, max_frames: Optional[int] = None) -> int:
        """Procesar todos los BIN en un directorio"""
        import glob
        
        bin_files = sorted(glob.glob(f"{frames_dir}/bulk_82_*.bin"))
        bin_files = [f for f in bin_files if 'sample' not in f]
        
        if max_frames:
            bin_files = bin_files[:max_frames]
        
        print(f"Procesando {len(bin_files)} frames...")
        count = 0
        
        for fpath in bin_files:
            try:
                import os
                ts = os.path.getmtime(fpath)
                with open(fpath, 'rb') as f:
                    data = f.read()
                
                if len(data) != 113664:
                    continue
                
                parsed = self.parser.parse(data, count, ts)
                self.save_all_variants(parsed, f"frame_{count:06d}")
                count += 1
                
                if count % 50 == 0:
                    print(f"  Procesados {count} frames...")
                    
            except Exception as e:
                logger.error(f"Error procesando {fpath}: {e}")
        
        print(f"Completado: {count} frames procesados")
        return count


def create_comparison_grid(parsed: ParsedFrame, output_path: Path) -> Path:
    """Crear grilla de comparación 2x3 con todas las variantes"""
    reconstructor = BModeReconstructor()
    
    variants = [
        ('111_linear', '111×1023 Linear'),
        ('111_log', '111×1023 Log'),
        ('111_percentile', '111×1023 P1-P99'),
        ('96_linear', '96×1023 Linear'),
        ('96_log', '96×1023 Log'),
        ('96_percentile', '96×1023 P1-P99'),
    ]
    
    images = []
    for variant, _ in variants:
        images.append(reconstructor.reconstruct(parsed, variant))
    
    # Crear grilla 2x3
    w, h = images[0].size
    grid = Image.new('L', (3*w, 2*h))
    
    for idx, img in enumerate(images):
        x = (idx % 3) * w
        y = (idx // 3) * h
        grid.paste(img, (x, y))
    
    grid.save(output_path)
    return output_path


if __name__ == '__main__':
    import sys
    import glob
    
    logging.basicConfig(level=logging.INFO)
    
    # Test con primeros frames
    bin_dir = "/home/cesarh/Descargas/IntersonArray_decompiled/Captura_USB/02_muestras_bulk"
    bin_files = sorted(glob.glob(f"{bin_dir}/bulk_82_*.bin"))
    bin_files = [f for f in bin_files if 'sample' not in f]
    
    reconstructor = BModeReconstructor()
    parser = FrameParser()
    
    for i, fpath in enumerate(bin_files[:5]):
        try:
            import os
            ts = os.path.getmtime(fpath)
            with open(fpath, 'rb') as f:
                data = f.read()
            
            if len(data) != 113664:
                continue
            
            parsed = parser.parse(data, i, ts)
            saved = reconstructor.save_all_variants(parsed, f"frame_{i:06d}")
            
            print(f"Frame {i}: guardadas {len(saved)} variantes")
            
        except Exception as e:
            print(f"Error: {e}")