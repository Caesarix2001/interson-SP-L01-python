#!/usr/bin/env python3>
"""
Visor interactivo para frames B-mode Interson SP-L01
Modo offline (archivos BIN) y modo live (captura USB)
"""

import time
import threading
import logging
from pathlib import Path
from typing import Optional, List, Callable
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from frame_parser import FrameParser, ParsedFrame, load_bin_frame
from bmode_reconstruction import BModeReconstructor, normalize_linear, normalize_log, normalize_percentile
from temporal_analysis import TemporalAnalyzer
import glob
import os

logger = logging.getLogger(__name__)


class OfflineViewer:
    """Visor para archivos BIN offline con navegación y análisis"""
    
    def __init__(self, bin_dir: str):
        self.bin_dir = Path(bin_dir)
        self.parser = FrameParser()
        self.reconstructor = BModeReconstructor()
        self.analyzer = TemporalAnalyzer()
        
        self.bin_files: List[Path] = []
        self.frames: List[ParsedFrame] = []
        self.current_idx = 0
        self.variant = '111_linear'
        
        self._load_bin_files()
    
    def _load_bin_files(self):
        """Cargar lista de archivos BIN"""
        files = sorted(glob.glob(str(self.bin_dir / "bulk_82_*.bin")))
        self.bin_files = [Path(f) for f in files if 'sample' not in f]
        print(f"Encontrados {len(self.bin_files)} archivos BIN")
    
    def load_frame(self, idx: int) -> Optional[ParsedFrame]:
        """Cargar frame específico bajo demanda"""
        if idx < 0 or idx >= len(self.bin_files):
            return None
        
        # Verificar si ya está en caché
        if idx < len(self.frames) and self.frames[idx] is not None:
            return self.frames[idx]
        
        fpath = self.bin_files[idx]
        try:
            ts = os.path.getmtime(fpath)
            with open(fpath, 'rb') as f:
                data = f.read()
            
            if len(data) != 113664:
                return None
            
            parsed = self.parser.parse(data, idx, ts)
            
            # Expandir caché si necesario
            while len(self.frames) <= idx:
                self.frames.append(None)
            self.frames[idx] = parsed
            
            return parsed
        except Exception as e:
            logger.error(f"Error cargando {fpath}: {e}")
            return None
    
    def get_image(self, idx: int, variant: str = None) -> Optional[Image.Image]:
        """Obtener imagen renderizada para un frame"""
        if variant is None:
            variant = self.variant
        
        parsed = self.load_frame(idx)
        if parsed is None:
            return None
        
        return self.reconstructor.reconstruct(parsed, variant)
    
    def next_frame(self) -> bool:
        if self.current_idx < len(self.bin_files) - 1:
            self.current_idx += 1
            return True
        return False
    
    def prev_frame(self) -> bool:
        if self.current_idx > 0:
            self.current_idx -= 1
            return True
        return False
    
    def jump_to(self, idx: int) -> bool:
        if 0 <= idx < len(self.bin_files):
            self.current_idx = idx
            return True
        return False
    
    def set_variant(self, variant: str):
        self.variant = variant
    
    def analyze_temporal(self, start: int = 0, count: int = 50):
        """Analizar continuidad temporal"""
        print(f"Analizando {count} frames desde {start}...")
        
        # Cargar frames
        frames_to_analyze = []
        for i in range(start, min(start + count, len(self.bin_files))):
            parsed = self.load_frame(i)
            if parsed:
                frames_to_analyze.append(parsed)
        
        if len(frames_to_analyze) < 2:
            print("Insuficientes frames")
            return
        
        analyzer = TemporalAnalyzer()
        metrics = analyzer.analyze_sequence(frames_to_analyze)
        analyzer.print_summary(metrics)
        
        return metrics


class LiveViewer:
    """Visor en tiempo real para captura USB (requiere dispositivo conectado)"""
    
    def __init__(self):
        from usb_device import IntersonUSBDevice
        from usb_capture import USBCapture, FrameCapture
        
        self.device = IntersonUSBDevice()
        self.capture: Optional[USBCapture] = None
        self.parser = FrameParser()
        self.reconstructor = BModeReconstructor()
        self.analyzer = TemporalAnalyzer()
        
        self.latest_frame: Optional[FrameCapture] = None
        self.latest_parsed: Optional[ParsedFrame] = None
        self.frame_history: List[ParsedFrame] = []
        self.running = False
        self.variant = '111_linear'
    
    def start_capture(self) -> bool:
        """Iniciar captura USB live"""
        if not self.device.find_device():
            print("Dispositivo no encontrado")
            return False
        
        if not self.device.open():
            print("No se pudo abrir dispositivo")
            return False
        
        self.capture = USBCapture(self.device)
        self.capture.set_callback(self._on_frame)
        self.capture.start()
        self.running = True
        print("Captura live iniciada")
        return True
    
    def stop_capture(self):
        if self.capture:
            self.capture.stop()
        if self.device:
            self.device.close()
        self.running = False
        print("Captura live detenida")
    
    def _on_frame(self, frame_capture: 'FrameCapture'):
        """Callback para cada frame capturado"""
        self.latest_frame = frame_capture
        
        try:
            parsed = self.parser.parse(frame_capture.data, frame_capture.frame_number, frame_capture.timestamp)
            self.latest_parsed = parsed
            self.frame_history.append(parsed)
            
            # Mantener historial limitado
            if len(self.frame_history) > 100:
                self.frame_history = self.frame_history[-100:]
                
        except Exception as e:
            logger.error(f"Error parseando frame live: {e}")
    
    def get_current_image(self, variant: str = None) -> Optional[Image.Image]:
        if variant is None:
            variant = self.variant
        
        if self.latest_parsed:
            return self.reconstructor.reconstruct(self.latest_parsed, variant)
        return None
    
    def get_stats(self):
        if self.capture:
            self.capture.print_stats()


def create_gui_viewer(offline: bool = True, bin_dir: str = None):
    """Crear interfaz gráfica simple con tkinter"""
    if offline:
        viewer = OfflineViewer(bin_dir or "/home/cesarh/Descargas/IntersonArray_decompiled/Captura_USB/02_muestras_bulk")
    else:
        viewer = LiveViewer()
        if not viewer.start_capture():
            return
    
    root = tk.Tk()
    root.title(f"Interson SP-L01 Viewer v0.1 - {'Offline' if offline else 'Live'}")
    root.geometry("1200x800")
    
    # Variables
    current_image = None
    photo_image = None
    
    # Frame principal
    main_frame = ttk.Frame(root)
    main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
    
    # Panel izquierdo: controles
    control_frame = ttk.LabelFrame(main_frame, text="Controles")
    control_frame.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))
    
    # Navegación
    nav_frame = ttk.Frame(control_frame)
    nav_frame.pack(fill=tk.X, pady=5)
    
    ttk.Button(nav_frame, text="⏮ Inicio", command=lambda: on_nav('first')).pack(side=tk.LEFT, padx=2)
    ttk.Button(nav_frame, text="◀ Anterior", command=lambda: on_nav('prev')).pack(side=tk.LEFT, padx=2)
    ttk.Button(nav_frame, text="Siguiente ▶", command=lambda: on_nav('next')).pack(side=tk.LEFT, padx=2)
    ttk.Button(nav_frame, text="Final ⏭", command=lambda: on_nav('last')).pack(side=tk.LEFT, padx=2)
    
    # Entry para saltar a frame
    jump_frame = ttk.Frame(control_frame)
    jump_frame.pack(fill=tk.X, pady=5)
    ttk.Label(jump_frame, text="Ir a frame:").pack(side=tk.LEFT)
    jump_entry = ttk.Entry(jump_frame, width=8)
    jump_entry.pack(side=tk.LEFT, padx=2)
    ttk.Button(jump_frame, text="Ir", command=lambda: on_jump(jump_entry.get())).pack(side=tk.LEFT)
    
    # Variante de visualización
    variant_frame = ttk.LabelFrame(control_frame, text="Variante")
    variant_frame.pack(fill=tk.X, pady=5)
    
    variant_var = tk.StringVar(value='111_linear')
    variants = ['111_linear', '111_log', '111_percentile', '96_linear', '96_log', '96_percentile']
    for v in variants:
        ttk.Radiobutton(variant_frame, text=v, variable=variant_var, value=v, 
                       command=lambda: on_variant_change(variant_var.get())).pack(anchor=tk.W)
    
    # Información del frame
    info_frame = ttk.LabelFrame(control_frame, text="Info Frame")
    info_frame.pack(fill=tk.X, pady=5)
    
    info_text = tk.Text(info_frame, height=10, width=35)
    info_text.pack(fill=tk.BOTH, expand=True)
    
    # Botones de análisis
    analysis_frame = ttk.LabelFrame(control_frame, text="Análisis")
    analysis_frame.pack(fill=tk.X, pady=5)
    
    ttk.Button(analysis_frame, text="Analizar Temporal (50 frames)", 
              command=lambda: on_temporal_analysis()).pack(fill=tk.X, pady=2)
    ttk.Button(analysis_frame, text="Guardar Todas Variantes", 
              command=lambda: on_save_all()).pack(fill=tk.X, pady=2)
    ttk.Button(analysis_frame, text="Stats Captura", 
              command=lambda: on_stats()).pack(fill=tk.X, pady=2)
    
    # Panel derecho: imagen
    image_frame = ttk.LabelFrame(main_frame, text="Imagen B-mode")
    image_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
    
    canvas = tk.Canvas(image_frame, bg='black')
    canvas.pack(fill=tk.BOTH, expand=True)
    
    # Instancia del visor
    if offline:
        bin_dir_path = bin_dir or "/home/cesarh/Descargas/IntersonArray_decompiled/Captura_USB/02_muestras_bulk"
        app_viewer = OfflineViewer(bin_dir_path)
    else:
        app_viewer = LiveViewer()
        if not app_viewer.start_capture():
            root.destroy()
            return
    
    def update_display():
        nonlocal current_image, photo_image
        
        idx = app_viewer.current_idx if offline else 0
        img = app_viewer.get_image(idx, variant_var.get()) if offline else app_viewer.get_current_image(variant_var.get())
        
        if img:
            # Redimensionar para ajustar al canvas manteniendo aspect ratio
            canvas_w = canvas.winfo_width()
            canvas_h = canvas.winfo_height()
            
            if canvas_w > 10 and canvas_h > 10:
                img_w, img_h = img.size
                scale = min(canvas_w / img_w, canvas_h / img_h) * 0.95
                new_w = int(img_w * scale)
                new_h = int(img_h * scale)
                
                img_resized = img.resize((new_w, new_h), Image.NEAREST)
                photo_image = tk.PhotoImage(image=img_resized)
                
                canvas.delete("all")
                canvas.create_image(canvas_w // 2, canvas_h // 2, image=photo_image, anchor=tk.CENTER)
                
                # Actualizar info
                info_text.delete(1.0, tk.END)
                if offline:
                    parsed = app_viewer.load_frame(app_viewer.current_idx)
                    if parsed:
                        info_text.insert(tk.END, f"Frame: {app_viewer.current_idx}\n")
                        info_text.insert(tk.END, f"Archivo: {app_viewer.bin_files[app_viewer.current_idx].name}\n")
                        info_text.insert(tk.END, f"FC: {parsed.metadata.get('byte0_dominant', 'N/A')}\n")
                        info_text.insert(tk.END, f"Uniforme: {parsed.metadata['byte0_is_uniform']}\n")
                        info_text.insert(tk.END, f"Valores byte0: {parsed.metadata['byte0_unique_values']}\n")
                        info_text.insert(tk.END, f"Buffer artifact: {app_viewer.parser.is_buffer_artifact(parsed)}\n")
                        info_text.insert(tk.END, f"Imagen: {parsed.image_data.shape}\n")
                        info_text.insert(tk.END, f"Min/Max: {parsed.metadata['image_min']}/{parsed.metadata['image_max']}\n")
                        info_text.insert(tk.END, f"Mean/Std: {parsed.metadata['image_mean']:.1f}/{parsed.metadata['image_std']:.1f}\n")
                        info_text.insert(tk.END, f"Sync OK: {app_viewer.parser.validate_sync(parsed)}\n")
        
        root.after(100, update_display)
    
    # Callbacks
    def on_nav(action):
        if offline:
            if action == 'first':
                app_viewer.current_idx = 0
            elif action == 'prev':
                app_viewer.prev_frame()
            elif action == 'next':
                app_viewer.next_frame()
            elif action == 'last':
                app_viewer.current_idx = len(app_viewer.bin_files) - 1
    
    def on_jump(text):
        try:
            idx = int(text)
            if offline:
                app_viewer.jump_to(idx)
        except ValueError:
            pass
    
    def on_variant_change(variant):
        if offline:
            app_viewer.set_variant(variant)
    
    def on_temporal_analysis():
        if offline:
            app_viewer.analyze_temporal()
    
    def on_save_all():
        if offline and hasattr(app_viewer, 'current_idx'):
            parsed = app_viewer.load_frame(app_viewer.current_idx)
            if parsed:
                saved = app_viewer.reconstructor.save_all_variants(parsed, f"frame_{app_viewer.current_idx:06d}")
                messagebox.showinfo("Guardado", f"Guardadas {len(saved)} variantes")
    
    def on_stats():
        if not offline and hasattr(app_viewer, 'capture'):
            app_viewer.capture.print_stats()
    
    # Bind keys
    root.bind('<Left>', lambda e: on_nav('prev'))
    root.bind('<Right>', lambda e: on_nav('next'))
    root.bind('<Up>', lambda e: on_nav('first'))
    root.bind('<Down>', lambda e: on_nav('last'))
    
    # Cleanup on close
    def on_closing():
        if not offline and hasattr(app_viewer, 'capture'):
            app_viewer.stop_capture()
        root.destroy()
    
    root.protocol("WM_DELETE_WINDOW", on_closing)
    
    # Start update loop
    update_display()
    root.mainloop()


def main():
    import argparse
    
    parser = argparse.ArgumentParser(description='Interson SP-L01 B-mode Viewer v0.1')
    parser.add_argument('--live', action='store_true', help='Modo live USB (requiere dispositivo)')
    parser.add_argument('--bin-dir', default='/home/cesarh/Descargas/IntersonArray_decompiled/Captura_USB/02_muestras_bulk',
                       help='Directorio con archivos BIN (modo offline)')
    parser.add_argument('--cli', action='store_true', help='Modo línea de comandos (sin GUI)')
    
    args = parser.parse_args()
    
    if args.cli:
        # Modo CLI simple
        if args.live:
            viewer = LiveViewer()
            if viewer.start_capture():
                try:
                    while True:
                        time.sleep(1)
                        viewer.get_stats()
                except KeyboardInterrupt:
                    viewer.stop_capture()
        else:
            viewer = OfflineViewer(args.bin_dir)
            viewer.analyze_temporal(0, 50)
    else:
        # Modo GUI
        create_gui_viewer(offline=not args.live, bin_dir=args.bin_dir)


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    main()