#!/usr/bin/env python3
"""
Módulo USB para detección y comunicación con Interson SP-L01
Solo recepción Bulk IN - sin operaciones de escritura
"""

import usb.core
import usb.util
import logging
import time
from typing import Optional, Tuple

from config import VID, PID, BULK_IN_EP, INTERFACE_NUM, CONFIGURATION, USB_TIMEOUT_MS

logger = logging.getLogger(__name__)


class IntersonUSBDevice:
    """Wrapper para dispositivo Interson SP-L01 usando PyUSB"""

    def __init__(self, vid: int = VID, pid: int = PID):
        self.vid = vid
        self.pid = pid
        self.device: Optional[usb.core.Device] = None
        self.interface = INTERFACE_NUM
        self.bulk_in_ep = BULK_IN_EP
        self._ep_in: Optional[usb.core.Endpoint] = None
        self._claimed = False
        self._kernel_driver_detached = False
        self._set_configuration_executed = False

    def find_device(self) -> bool:
        """Buscar dispositivo Interson SP-L01"""
        self.device = usb.core.find(idVendor=self.vid, idProduct=self.pid)
        if self.device is None:
            logger.error(f"Dispositivo no encontrado: VID=0x{self.vid:04X}, PID=0x{self.pid:04X}")
            return False

        logger.info(f"Dispositivo encontrado: {self.device}")
        return True

    def inspect_device(self) -> dict:
        """Inspeccionar configuración, interfaces y endpoints del dispositivo"""
        if self.device is None:
            raise RuntimeError("Dispositivo no inicializado")

        info = {
            'vid': self.vid,
            'pid': self.pid,
            'configurations': [],
            'interfaces': [],
            'endpoints': []
        }

        # Configuración activa
        try:
            cfg = self.device.get_active_configuration()
            info['active_configuration'] = cfg.bConfigurationValue
        except Exception as e:
            logger.warning(f"No se pudo obtener configuración activa: {e}")
            info['active_configuration'] = None

        # Todas las configuraciones
        for cfg in self.device:
            cfg_info = {
                'bConfigurationValue': cfg.bConfigurationValue,
                'iConfiguration': cfg.iConfiguration,
                'bmAttributes': cfg.bmAttributes,
                'bMaxPower': cfg.bMaxPower,
                'interfaces': []
            }

            for intf in cfg:
                intf_info = {
                    'bInterfaceNumber': intf.bInterfaceNumber,
                    'bAlternateSetting': intf.bAlternateSetting,
                    'bInterfaceClass': intf.bInterfaceClass,
                    'bInterfaceSubClass': intf.bInterfaceSubClass,
                    'bInterfaceProtocol': intf.bInterfaceProtocol,
                    'endpoints': []
                }

                for ep in intf:
                    ep_info = {
                        'bEndpointAddress': ep.bEndpointAddress,
                        'bmAttributes': ep.bmAttributes,
                        'wMaxPacketSize': ep.wMaxPacketSize,
                        'bInterval': ep.bInterval,
                        'direction': 'IN' if usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_IN else 'OUT'
                    }
                    intf_info['endpoints'].append(ep_info)

                cfg_info['interfaces'].append(intf_info)

            info['configurations'].append(cfg_info)

        return info

    def check_interface_available(self) -> Tuple[bool, str]:
        """Verificar si la interfaz está disponible (no reclamada por kernel driver)"""
        if self.device is None:
            return False, "Dispositivo no inicializado"

        try:
            # Intentar obtener descriptor de configuración
            cfg = self.device.get_active_configuration()
            intf = usb.util.find_descriptor(
                cfg,
                bInterfaceNumber=self.interface
            )
            if intf is None:
                return False, f"Interfaz {self.interface} no encontrada"

            # Verificar si hay kernel driver activo
            if self.device.is_kernel_driver_active(self.interface):
                return False, f"Kernel driver activo en interfaz {self.interface}"

            return True, "Interfaz disponible"

        except Exception as e:
            return False, f"Error verificando interfaz: {e}"

    def open(self, detach_kernel: bool = True) -> bool:
        """
        Abrir dispositivo y reclamar interfaz.
        Consulta configuración activa primero; solo ejecuta SET_CONFIGURATION si no está activa.
        No cambia alternate settings.
        Registra todas las operaciones USB de configuración realizadas.
        """
        if not self.find_device():
            return False

        available, msg = self.check_interface_available()
        if not available:
            if detach_kernel:
                logger.info(f"Desconectando kernel driver: {msg}")
                try:
                    self.device.detach_kernel_driver(self.interface)
                    self._kernel_driver_detached = True
                    logger.info(f"Kernel driver desconectado de interfaz {self.interface}")
                except Exception as e:
                    logger.warning(f"No se pudo desconectar kernel driver: {e}")
            else:
                logger.error(f"Interfaz no disponible: {msg}")
                return False

        try:
            # Consultar configuración activa antes de ejecutar SET_CONFIGURATION
            active_cfg = None
            try:
                active_cfg = self.device.get_active_configuration()
                active_cfg_value = active_cfg.bConfigurationValue
                logger.info(f"Configuración activa actual: {active_cfg_value}")
            except Exception as e:
                logger.warning(f"No se pudo obtener configuración activa: {e}")
                active_cfg_value = None

            # Solo ejecutar SET_CONFIGURATION si la configuración 1 no está activa
            if active_cfg_value != CONFIGURATION:
                logger.info(f"Ejecutando SET_CONFIGURATION({CONFIGURATION}) - configuración activa era {active_cfg_value}")
                self.device.set_configuration(CONFIGURATION)
                self._set_configuration_executed = True
                logger.info(f"SET_CONFIGURATION({CONFIGURATION}) completado")
            else:
                logger.info(f"Configuración {CONFIGURATION} ya activa - NO se ejecuta SET_CONFIGURATION")

            # Reclamar interfaz (no cambiar alternate setting)
            usb.util.claim_interface(self.device, self.interface)
            self._claimed = True
            logger.info(f"Interfaz {self.interface} reclamada (alternate setting 0)")

            # Obtener endpoint Bulk IN
            cfg = self.device.get_active_configuration()
            intf = usb.util.find_descriptor(cfg, bInterfaceNumber=self.interface)
            self._ep_in = usb.util.find_descriptor(
                intf,
                custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN
                and usb.util.endpoint_type(e.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK
            )

            if self._ep_in is None:
                logger.error("Endpoint Bulk IN no encontrado")
                self.close()
                return False

            logger.info(f"Dispositivo abierto: Endpoint IN=0x{self._ep_in.bEndpointAddress:02X}, "
                       f"MaxPacketSize={self._ep_in.wMaxPacketSize}, "
                       f"config_set={self._set_configuration_executed}, "
                       f"kernel_detached={self._kernel_driver_detached}")
            return True

        except Exception as e:
            logger.error(f"Error abriendo dispositivo: {e}")
            self.close()
            return False

    def read_bulk(self, size: int, timeout: int = USB_TIMEOUT_MS) -> bytes:
        """
        Leer datos del endpoint Bulk IN.
        Preserva la excepción original y registra su código y detalles.
        No afirma recepción parcial sin evidencia.
        No cambia arbitrariamente el tamaño de lectura.
        """
        if self._ep_in is None:
            raise RuntimeError("Endpoint IN no inicializado")

        read_start = time.time()
        try:
            data = self._ep_in.read(size, timeout=timeout)
            read_duration = time.time() - read_start
            result_bytes = bytes(data)
            logger.debug(f"Bulk IN read: solicitados={size} bytes, recibidos={len(result_bytes)} bytes, duracion={read_duration*1000:.1f}ms")
            return result_bytes

        except usb.core.USBTimeoutError as e:
            read_duration = time.time() - read_start
            # PyUSB/libusb: en timeout, no hay forma fiable de saber bytes transferidos antes del timeout
            # La excepción original no expone bytes parciales en la API pública
            logger.warning(f"Bulk IN timeout: solicitados={size} bytes, duracion={read_duration*1000:.1f}ms, timeout_ms={timeout}")
            logger.warning(f"USBTimeoutError original: errno={getattr(e, 'errno', 'N/A')}, str={str(e)}")
            # Re-lanzar preservando la excepción original
            raise

        except usb.core.USBError as e:
            read_duration = time.time() - read_start
            errno = getattr(e, 'errno', None)
            backend_error = getattr(e, 'backend_error', None)
            logger.error(f"Bulk IN USBError: solicitados={size} bytes, duracion={read_duration*1000:.1f}ms, "
                        f"errno={errno}, backend_error={backend_error}, str={str(e)}")
            # Re-lanzar preservando la excepción original
            raise

    def close(self):
        """Cerrar dispositivo y liberar interfaz"""
        if self._claimed and self.device is not None:
            try:
                usb.util.release_interface(self.device, self.interface)
                logger.info("Interfaz liberada")
            except Exception as e:
                logger.warning(f"Error liberando interfaz: {e}")
            self._claimed = False

        # Re-adjuntar kernel driver si fue desprendido
        if self._kernel_driver_detached and self.device is not None:
            try:
                self.device.attach_kernel_driver(self.interface)
                logger.info(f"Kernel driver re-adjunto a interfaz {self.interface}")
            except Exception as e:
                logger.warning(f"No se pudo re-adjuntar kernel driver: {e}")
            self._kernel_driver_detached = False

    def get_usb_operations_log(self) -> dict:
        """Obtener registro de operaciones USB de configuración realizadas"""
        return {
            'set_configuration_executed': self._set_configuration_executed,
            'kernel_driver_detached': self._kernel_driver_detached,
            'interface_claimed': self._claimed
        }


def list_usb_devices() -> list:
    """Listar todos los dispositivos USB Interson conectados"""
    devices = []
    for dev in usb.core.find(find_all=True, idVendor=VID, idProduct=PID):
        devices.append({
            'vid': dev.idVendor,
            'pid': dev.idProduct,
            'bus': dev.bus,
            'address': dev.address,
            'speed': dev.speed if hasattr(dev, 'speed') else 'unknown'
        })
    return devices


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)

    print("=== Inspección Dispositivo Interson SP-L01 ===")
    dev = IntersonUSBDevice()

    if dev.find_device():
        info = dev.inspect_device()
        import json
        print(json.dumps(info, indent=2))

        available, msg = dev.check_interface_available()
        print(f"\nInterfaz disponible: {available} - {msg}")

        if available and dev.open():
            print("Dispositivo abierto correctamente")
            print(f"Operaciones USB: {dev.get_usb_operations_log()}")
            dev.close()
    else:
        print("No se encontró dispositivo Interson SP-L01")