#!/usr/bin/env python3>
"""
Parser de frames B-mode Interson SP-L01
Interpreta bloques de 113664 bytes como 111 líneas × 1024 bytes
"""

import numpy as np
from typing import Tuple, List, Optional, NamedTuple
from dataclasses import dataclass
from config import FRAME_SIZE, LINES, LINE_SIZE, IMAGE_SAMPLES, BYTE0_OFFSET

import logging
logger = logging.getLogger(__name__)


@dataclass
class ParsedFrame:
    """Frame parseado con metadatos"""
    frame_number: int
    timestamp: float
    byte0_values: np.ndarray          # shape (111,) - byte 0 de cada línea
    image_data: np.ndarray            # shape (111, 1023) - bytes 1-1023
    raw_data: bytes                   # datos originales (113664 bytes)
    metadata: dict                    # información adicional


class FrameParser:
    """Parser para frames B-mode Interson SP-L01"""
    
    def __init__(self, frame_size: int = FRAME_SIZE):
        self.frame_size = frame_size
        self.expected_lines = LINES
        self.line_size = LINE_SIZE
        self.image_samples = IMAGE_SAMPLES
    
    def parse(self, data: bytes, frame_number: int = 0, timestamp: float = 0.0) -> ParsedFrame:
        """
        Parsear un bloque de datos crudos
        
        Args:
            data: bytes crudos (debe ser 113664 bytes)
            frame_number: número de secuencia
            timestamp: timestamp de captura
            
        Returns:
            ParsedFrame con byte0_values e image_data separados
        """
        if len(data) != self.frame_size:
            raise ValueError(f"Tamaño inválido: {len(data)} != {self.frame_size}")
        
        # Reshape a (111, 1024)
        lines = np.frombuffer(data, dtype=np.uint8).reshape(self.expected_lines, self.line_size)
        
        # Separar byte 0 y datos de imagen
        byte0_values = lines[:, BYTE0_OFFSET].copy()           # shape (111,)
        image_data = lines[:, BYTE0_OFFSET + 1:].copy()        # shape (111, 1023)
        
        # Metadatos del frame
        unique_byte0 = np.unique(byte0_values)
        metadata = {
            'frame_size': len(data),
            'lines': self.expected_lines,
            'line_size': self.line_size,
            'image_samples': self.image_samples,
            'byte0_unique_values': unique_byte0.tolist(),
            'byte0_is_uniform': len(unique_byte0) == 1,
            'byte0_dominant': int(byte0_values[0]),
            'byte0_min': int(byte0_values.min()),
            'byte0_max': int(byte0_values.max()),
            'image_min': int(image_data.min()),
            'image_max': int(image_data.max()),
            'image_mean': float(image_data.mean()),
            'image_std': float(image_data.std()),
        }
        
        # Detectar anomalía byte 0 (fc 4-9)
        if not metadata['byte0_is_uniform']:
            # Contar ocurrencias
            for val in unique_byte0:
                count = np.sum(byte0_values == val)
                metadata[f'byte0_count_{val}'] = int(count)
        
        return ParsedFrame(
            frame_number=frame_number,
            timestamp=timestamp,
            byte0_values=byte0_values,
            image_data=image_data,
            raw_data=data,
            metadata=metadata
        )
    
    def validate_sync(self, parsed: ParsedFrame) -> bool:
        """
        Validación estilo SDK: byte 0 primera línea == byte 0 última línea
        Según Capture.cs:743: data[0] == data[110*1024]
        """
        return parsed.byte0_values[0] == parsed.byte0_values[-1]
    
    def is_buffer_artifact(self, parsed: ParsedFrame) -> bool:
        """
        Detectar frames con artefacto de buffer (fc 4-9):
        - byte 0 no uniforme
- primeras ~96 líneas con valor X, últimas ~15 con X+1
        """
        if parsed.metadata['byte0_is_uniform']:
            return False
        
        # Verificar patrón: 96 líneas valor X, 15 líneas valor X+1
        unique = parsed.metadata['byte0_unique_values']
        if len(unique) == 2:
            v1, v2 = sorted(unique)
            if v2 == v1 + 1:
                count_v1 = parsed.metadata.get(f'byte0_count_{v1}', 0)
                count_v2 = parsed.metadata.get(f'byte0_count_{v2}', 0)
                if count_v1 >= 90 and count_v2 >= 10:
                    return True
        
        return False
    
    def extract_image_96(self, parsed: ParsedFrame) -> np.ndarray:
        """Extraer imagen usando solo primeras 96 líneas (evita artefacto fc 4-9)"""
        return parsed.image_data[:96, :]  # shape (96, 1023)
    
    def extract_image_111(self, parsed: ParsedFrame) -> np.ndarray:
        """Extraer imagen completa 111 líneas"""
        return parsed.image_data  # shape (111, 1023)
    
    def parse_batch(self, data_list: List[Tuple[float, bytes]]) -> List[ParsedFrame]:
        """Parsear múltiples frames"""
        return [self.parse(data, i, ts) for i, (ts, data) in enumerate(data_list)]


def load_bin_frame(filepath: str) -> Tuple[float, bytes]:
    """Cargar frame desde archivo BIN"""
    import os
    timestamp = os.path.getmtime(filepath)
    with open(filepath, 'rb') as f:
        data = f.read()
    return timestamp, data


if __name__ == '__main__':
    import sys
    import glob
    
    logging.basicConfig(level=logging.INFO)
    
    parser = FrameParser()
    
    # Test con archivos BIN existentes
    bin_dir = "/home/cesarh/Descargas/IntersonArray_decompiled/Captura_USB/02_muestras_bulk"
    bin_files = sorted(glob.glob(f"{bin_dir}/bulk_82_*.bin"))
    bin_files = [f for f in bin_files if 'sample' not in f]
    
    print(f"Encontrados {len(bin_files)} archivos BIN")
    
    for i, fpath in enumerate(bin_files[:10]):
        try:
            ts, data = load_bin_frame(fpath)
            parsed = parser.parse(data, i, ts)
            
            print(f"\nFrame {i}: {fpath}")
            print(f"  byte0 uniforme: {parsed.metadata['byte0_is_uniform']}")
            print(f"  byte0 valores: {parsed.metadata['byte0_unique_values']}")
            print(f"  imagen shape: {parsed.image_data.shape}")
            print(f"  imagen min/max: {parsed.metadata['image_min']}/{parsed.metadata['image_max']}")
            print(f"  imagen mean/std: {parsed.metadata['image_mean']:.1f}/{parsed.metadata['image_std']:.1f}")
            print(f"  sync válido: {parser.validate_sync(parsed)}")
            print(f"  buffer artifact: {parser.is_buffer_artifact(parsed)}")
            
            # Extraer variantes
            img_111 = parser.extract_image_111(parsed)
            img_96 = parser.extract_image_96(parsed)
            print(f"  img_111: {img_111.shape}, img_96: {img_96.shape}")
            
        except Exception as e:
            print(f"Error parseando {fpath}: {e}")