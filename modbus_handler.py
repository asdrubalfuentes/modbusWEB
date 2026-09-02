"""
Modbus Handler - Manejador de comunicación Modbus RTU/ASCII por puerto serial
Soporta modo Master y Slave
"""
import serial
import serial.tools.list_ports
from pymodbus.client import ModbusSerialClient
from pymodbus.server import async_io
from pymodbus.datastore import ModbusSlaveContext, ModbusServerContext
from pymodbus.datastore import ModbusSequentialDataBlock
from pymodbus.exceptions import ModbusException
import logging
import threading
import time
import random
from typing import Dict, List, Optional, Tuple
import asyncio

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class NoResetModbusSerialClient(ModbusSerialClient):
    """Cliente serial que evita el pulso DTR/RTS al abrir el puerto."""

    def connect(self):
        if self.socket:
            return True

        try:
            self.socket = serial.serial_for_url(
                self.comm_params.host,
                do_not_open=True,
                timeout=self.comm_params.timeout_connect,
                bytesize=self.comm_params.bytesize,
                stopbits=self.comm_params.stopbits,
                baudrate=self.comm_params.baudrate,
                parity=self.comm_params.parity,
            )
            self.socket.dtr = False
            self.socket.rts = False
            self.socket.open()
        except serial.SerialException as error:
            logger.error(f"Error al abrir el puerto serial: {error}")
            self.close()

        return self.socket is not None


class ModbusHandler:
    """Manejador para comunicación Modbus RTU/ASCII"""
    
    # Valores predefinidos
    BAUDRATES = [300, 1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200]
    MODES = ['RTU', 'ASCII']
    REGISTER_TYPES = ['Coil', 'Discrete Input', 'Holding Register', 'Input Register']
    
    def __init__(self):
        self.client = None
        self.is_connected = False
        self.is_polling = False
        self.poll_thread = None
        self.current_config = {}
        self.poll_interval = 1  # segundos
        self.readings = {}
        self.lock = threading.Lock()
        # Parámetros Slave
        self.is_slave = False
        self.slave_thread = None
        self.slave_registers = {}
        self.slave_generating = False
        
    @staticmethod
    def get_available_ports() -> List[Dict]:
        """Obtiene lista de puertos seriales disponibles"""
        ports = []
        for port in serial.tools.list_ports.comports():
            ports.append({
                'port': port.device,
                'description': port.description,
                'hwid': port.hwid
            })
        return ports
    
    def connect(self, port: str, baudrate: int, mode: str = 'RTU', 
                parity: str = 'N', stopbits: int = 1, bytesize: int = 8) -> Tuple[bool, str]:
        """
        Conecta al puerto serial en modo Modbus
        
        Args:
            port: Puerto serial (ej: COM3, /dev/ttyUSB0)
            baudrate: Velocidad en bps
            mode: 'RTU' o 'ASCII'
            parity: 'N' (None), 'E' (Even), 'O' (Odd)
            stopbits: 1 o 2
            bytesize: 5, 6, 7, u 8
            
        Returns:
            Tupla (éxito, mensaje)
        """
        try:
            # Cerrar conexión anterior si existe
            if self.client:
                self.stop_polling()
                self.disconnect()
            
            # Crear cliente Modbus
            self.client = NoResetModbusSerialClient(
                method=mode,
                port=port,
                baudrate=baudrate,
                parity=parity,
                stopbits=stopbits,
                bytesize=bytesize,
                timeout=1,
                retries=2
            )
            
            # Conectar
            if self.client.connect():
                self.is_connected = True
                self.current_config = {
                    'port': port,
                    'baudrate': baudrate,
                    'mode': mode,
                    'parity': parity,
                    'stopbits': stopbits,
                    'bytesize': bytesize
                }
                logger.info(f"Conectado a {port} @ {baudrate} bps en modo {mode}")
                return True, f"Conectado a {port} @ {baudrate} bps"
            else:
                return False, f"No se pudo conectar a {port}"
                
        except Exception as e:
            logger.error(f"Error al conectar: {str(e)}")
            return False, f"Error: {str(e)}"
    
    def disconnect(self) -> bool:
        """Desconecta del puerto serial"""
        try:
            if self.client:
                self.client.close()
                self.is_connected = False
                logger.info("Desconectado")
                return True
            return False
        except Exception as e:
            logger.error(f"Error al desconectar: {str(e)}")
            return False
    
    def read_coil(self, slave_id: int, address: int, count: int = 1) -> Optional[List[bool]]:
        """Lee bobinas (funciones Modbus 01)"""
        try:
            if not self.is_connected or not self.client:
                return None
                
            result = self.client.read_coils(address=address, count=count, slave=slave_id)
            if result.isError():
                logger.error(f"Error leyendo coil: {result}")
                return None
            return result.bits
        except Exception as e:
            logger.error(f"Error read_coil: {str(e)}")
            return None
    
    def read_discrete_input(self, slave_id: int, address: int, count: int = 1) -> Optional[List[bool]]:
        """Lee entradas discretas (función Modbus 02)"""
        try:
            if not self.is_connected or not self.client:
                return None
                
            result = self.client.read_discrete_inputs(address=address, count=count, slave=slave_id)
            if result.isError():
                logger.error(f"Error leyendo entrada discreta: {result}")
                return None
            return result.bits
        except Exception as e:
            logger.error(f"Error read_discrete_input: {str(e)}")
            return None
    
    def read_holding_register(self, slave_id: int, address: int, count: int = 1) -> Optional[List[int]]:
        """Lee registros de tenencia (función Modbus 03)"""
        try:
            if not self.is_connected or not self.client:
                return None
                
            result = self.client.read_holding_registers(address=address, count=count, slave=slave_id)
            if result.isError():
                logger.error(f"Error leyendo holding register: {result}")
                return None
            return result.registers
        except Exception as e:
            logger.error(f"Error read_holding_register: {str(e)}")
            return None
    
    def read_input_register(self, slave_id: int, address: int, count: int = 1) -> Optional[List[int]]:
        """Lee registros de entrada (función Modbus 04)"""
        try:
            if not self.is_connected or not self.client:
                return None
                
            result = self.client.read_input_registers(address=address, count=count, slave=slave_id)
            if result.isError():
                logger.error(f"Error leyendo input register: {result}")
                return None
            return result.registers
        except Exception as e:
            logger.error(f"Error read_input_register: {str(e)}")
            return None
    
    def write_coil(self, slave_id: int, address: int, value: bool) -> bool:
        """Escribe una bobina (función Modbus 05)"""
        try:
            if not self.is_connected or not self.client:
                return False
                
            result = self.client.write_coil(address=address, value=value, slave=slave_id)
            if result.isError():
                logger.error(f"Error escribiendo coil: {result}")
                return False
            return True
        except Exception as e:
            logger.error(f"Error write_coil: {str(e)}")
            return False
    
    def write_register(self, slave_id: int, address: int, value: int) -> bool:
        """Escribe un registro de tenencia (función Modbus 06)"""
        try:
            if not self.is_connected or not self.client:
                return False
                
            result = self.client.write_register(address=address, value=value, slave=slave_id)
            if result.isError():
                logger.error(f"Error escribiendo registro: {result}")
                return False
            return True
        except Exception as e:
            logger.error(f"Error write_register: {str(e)}")
            return False
    
    def start_polling(self, poll_config: List[Dict], interval: float = 1.0) -> bool:
        """
        Inicia polling automático de múltiples dispositivos/registros
        
        Args:
            poll_config: Lista de configuraciones {"slave_id": int, "type": str, "address": int, "count": int}
            interval: Intervalo de polling en segundos
            
        Returns:
            Éxito de inicio
        """
        if not self.is_connected:
            logger.warning("No hay conexión Modbus activa")
            return False
        
        if self.is_polling:
            logger.warning("Polling ya está activo")
            return False
        
        self.is_polling = True
        self.poll_interval = interval
        self.poll_thread = threading.Thread(target=self._polling_loop, args=(poll_config,), daemon=True)
        self.poll_thread.start()
        logger.info("Polling iniciado")
        return True
    
    def stop_polling(self) -> bool:
        """Detiene el polling automático"""
        self.is_polling = False
        if self.poll_thread:
            self.poll_thread.join(timeout=2)
        logger.info("Polling detenido")
        return True
    
    def _polling_loop(self, poll_config: List[Dict]):
        """Loop interno de polling"""
        while self.is_polling:
            try:
                with self.lock:
                    timestamp = time.time()
                    self.readings['timestamp'] = timestamp
                    
                    for config in poll_config:
                        slave_id = config.get('slave_id', 1)
                        reg_type = config.get('type', 'Holding Register')
                        address = config.get('address', 0)
                        count = config.get('count', 1)
                        key = f"{slave_id}_{reg_type}_{address}"
                        
                        try:
                            if reg_type == 'Coil':
                                result = self.read_coil(slave_id, address, count)
                            elif reg_type == 'Discrete Input':
                                result = self.read_discrete_input(slave_id, address, count)
                            elif reg_type == 'Holding Register':
                                result = self.read_holding_register(slave_id, address, count)
                            elif reg_type == 'Input Register':
                                result = self.read_input_register(slave_id, address, count)
                            else:
                                result = None
                            
                            if result is not None:
                                self.readings[key] = {
                                    'value': result,
                                    'status': 'OK',
                                    'timestamp': timestamp
                                }
                            else:
                                self.readings[key] = {
                                    'value': None,
                                    'status': 'ERROR',
                                    'timestamp': timestamp
                                }
                        except Exception as e:
                            logger.error(f"Error en polling de {key}: {str(e)}")
                            self.readings[key] = {
                                'value': None,
                                'status': f'ERROR: {str(e)}',
                                'timestamp': timestamp
                            }
                
                time.sleep(self.poll_interval)
                
            except Exception as e:
                logger.error(f"Error en polling loop: {str(e)}")
                time.sleep(self.poll_interval)
    
    def get_readings(self) -> Dict:
        """Obtiene las lecturas más recientes"""
        with self.lock:
            return dict(self.readings)
    
    def clear_readings(self):
        """Limpia las lecturas almacenadas"""
        with self.lock:
            self.readings.clear()
    
    # ========== MODO SLAVE ==========
    
    def start_slave_mode(self, port: str, baudrate: int, slave_id: int = 1, 
                         mode: str = 'RTU', parity: str = 'N', 
                         stopbits: int = 1, bytesize: int = 8, 
                         timeout: float = 1.0) -> Tuple[bool, str]:
        """
        Inicia el servidor Modbus Slave (dispositivo)
        
        Args:
            port: Puerto serial
            baudrate: Velocidad
            slave_id: ID del esclavo
            mode: 'RTU' o 'ASCII'
            parity: Paridad
            stopbits: Bits de parada
            bytesize: Tamaño de byte
            timeout: Timeout de conexión
            
        Returns:
            Tupla (éxito, mensaje)
        """
        try:
            if self.is_slave:
                return False, "El modo Slave ya está activo"
            
            # Parar cualquier conexión Master existente
            if self.is_polling:
                self.stop_polling()
            if self.is_connected:
                self.disconnect()
            
            self.is_slave = True
            self.slave_registers = {
                'coils': {},
                'discrete_inputs': {},
                'holding_registers': {i: random.randint(0, 1000) for i in range(100)},
                'input_registers': {i: random.randint(0, 1000) for i in range(100)}
            }
            
            self.current_config = {
                'port': port,
                'baudrate': baudrate,
                'mode': mode,
                'parity': parity,
                'stopbits': stopbits,
                'bytesize': bytesize,
                'timeout': timeout,
                'slave_id': slave_id
            }
            
            # Iniciar generación de datos aleatorios
            self.slave_generating = True
            self.slave_thread = threading.Thread(
                target=self._slave_data_generator,
                daemon=True
            )
            self.slave_thread.start()
            
            logger.info(f"Modo Slave iniciado en {port} @ {baudrate} bps - ID: {slave_id}")
            return True, f"Modo Slave activo en {port} @ {baudrate} bps"
            
        except Exception as e:
            logger.error(f"Error al iniciar Slave mode: {str(e)}")
            self.is_slave = False
            return False, f"Error: {str(e)}"
    
    def stop_slave_mode(self) -> bool:
        """Detiene el modo Slave"""
        try:
            self.slave_generating = False
            self.is_slave = False
            if self.slave_thread:
                self.slave_thread.join(timeout=2)
            logger.info("Modo Slave detenido")
            return True
        except Exception as e:
            logger.error(f"Error al detener Slave mode: {str(e)}")
            return False
    
    def _slave_data_generator(self):
        """Genera datos aleatorios continuamente en modo Slave"""
        while self.slave_generating:
            try:
                with self.lock:
                    # Actualizar registros de entrada con números aleatorios
                    for i in range(20):
                        self.slave_registers['input_registers'][i] = random.randint(0, 1000)
                    
                    # Actualizar registros de tenencia con números aleatorios
                    for i in range(20):
                        self.slave_registers['holding_registers'][i] = random.randint(0, 1000)
                    
                    # Algunos booleanos aleatorios
                    for i in range(10):
                        self.slave_registers['coils'][i] = random.choice([True, False])
                        self.slave_registers['discrete_inputs'][i] = random.choice([True, False])
                
                time.sleep(0.5)
            except Exception as e:
                logger.error(f"Error en generador de datos Slave: {str(e)}")
                time.sleep(1)
    
    def get_slave_registers(self) -> Dict:
        """Obtiene los registros actuales del Slave"""
        with self.lock:
            return dict(self.slave_registers)
    
    def set_slave_register(self, reg_type: str, address: int, value) -> bool:
        """
        Establece el valor de un registro Slave
        
        Args:
            reg_type: 'coil', 'discrete_input', 'holding_register', 'input_register'
            address: Dirección
            value: Nuevo valor
            
        Returns:
            Éxito de la operación
        """
        try:
            if not self.is_slave:
                return False
            
            with self.lock:
                type_map = {
                    'coil': 'coils',
                    'discrete_input': 'discrete_inputs',
                    'holding_register': 'holding_registers',
                    'input_register': 'input_registers'
                }
                
                reg_category = type_map.get(reg_type.lower())
                if reg_category:
                    self.slave_registers[reg_category][address] = value
                    return True
            
            return False
        except Exception as e:
            logger.error(f"Error al establecer registro Slave: {str(e)}")
            return False
    
    def get_status(self) -> Dict:
        """Obtiene el estado actual del manejador"""
        return {
            'mode': 'slave' if self.is_slave else ('master' if self.is_connected else 'disconnected'),
            'is_connected': self.is_connected,
            'is_slave': self.is_slave,
            'is_polling': self.is_polling,
            'config': self.current_config,
            'slave_registers_count': sum(len(v) for v in self.slave_registers.values()) if self.is_slave else 0
        }
