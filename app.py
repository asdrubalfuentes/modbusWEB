"""
Aplicación Flask para Modbus Master/Slave
"""
from flask import Flask, render_template, request, jsonify
from modbus_handler import ModbusHandler
from plc_sim import plc_sim
import json
import os
from datetime import datetime
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config['JSON_SORT_KEYS'] = False

# Inicializar el manejador Modbus
modbus = ModbusHandler()

# Almacenamiento de paneles configurados
panels = {}
panel_counter = 0


@app.route('/')
def index():
    """Página principal"""
    return render_template('index.html')


@app.route('/api/ports', methods=['GET'])
def get_ports():
    """Obtiene lista de puertos seriales disponibles"""
    try:
        ports = ModbusHandler.get_available_ports()
        return jsonify({
            'success': True,
            'ports': ports
        })
    except Exception as e:
        logger.error(f"Error obteniendo puertos: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/status', methods=['GET'])
def get_status():
    """Obtiene el estado actual"""
    try:
        status = modbus.get_status()
        return jsonify({
            'success': True,
            'status': status
        })
    except Exception as e:
        logger.error(f"Error obteniendo estado: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# ========== MODO MASTER ==========

@app.route('/api/master/connect', methods=['POST'])
def master_connect():
    """Conecta al puerto serial en modo Master"""
    try:
        data = request.json
        port = data.get('port')
        baudrate = int(data.get('baudrate', 9600))
        mode = data.get('mode', 'RTU')
        parity = data.get('parity', 'N')
        stopbits = int(data.get('stopbits', 1))
        bytesize = int(data.get('bytesize', 8))
        timeout = float(data.get('timeout', 1.0))
        
        # Actualizar timeout en el cliente si está disponible
        success, msg = modbus.connect(port, baudrate, mode, parity, stopbits, bytesize)
        
        if success and modbus.client:
            modbus.client.timeout = timeout
        
        return jsonify({
            'success': success,
            'message': msg
        })
    except Exception as e:
        logger.error(f"Error en master_connect: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/master/disconnect', methods=['POST'])
def master_disconnect():
    """Desconecta del puerto serial"""
    try:
        if modbus.is_polling:
            modbus.stop_polling()
        success = modbus.disconnect()
        return jsonify({
            'success': success,
            'message': 'Desconectado' if success else 'Error al desconectar'
        })
    except Exception as e:
        logger.error(f"Error en master_disconnect: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/master/read', methods=['POST'])
def master_read():
    """Lee datos del dispositivo Slave"""
    try:
        data = request.json
        slave_id = int(data.get('slave_id', 1))
        reg_type = data.get('type', 'Holding Register')
        address = int(data.get('address', 0))
        count = int(data.get('count', 1))
        
        if reg_type == 'Coil':
            result = modbus.read_coil(slave_id, address, count)
        elif reg_type == 'Discrete Input':
            result = modbus.read_discrete_input(slave_id, address, count)
        elif reg_type == 'Holding Register':
            result = modbus.read_holding_register(slave_id, address, count)
        elif reg_type == 'Input Register':
            result = modbus.read_input_register(slave_id, address, count)
        else:
            result = None
        
        if result is not None:
            return jsonify({
                'success': True,
                'data': result,
                'timestamp': datetime.now().isoformat()
            })
        else:
            return jsonify({
                'success': False,
                'error': 'No se pudieron leer los datos'
            }), 500
            
    except Exception as e:
        logger.error(f"Error en master_read: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/master/write', methods=['POST'])
def master_write():
    """Escribe datos a un dispositivo Slave"""
    try:
        data = request.json
        slave_id = int(data.get('slave_id', 1))
        reg_type = data.get('type', 'Holding Register')
        address = int(data.get('address', 0))
        value = data.get('value')
        
        if reg_type == 'Coil':
            success = modbus.write_coil(slave_id, address, bool(value))
        elif reg_type == 'Holding Register':
            success = modbus.write_register(slave_id, address, int(value))
        else:
            success = False
        
        return jsonify({
            'success': success,
            'message': 'Escrito correctamente' if success else 'Error al escribir'
        })
        
    except Exception as e:
        logger.error(f"Error en master_write: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/master/polling/start', methods=['POST'])
def start_polling():
    """Inicia polling automático"""
    try:
        data = request.json
        poll_config = data.get('config', [])
        interval = float(data.get('interval', 1.0))
        
        if not modbus.is_connected:
            return jsonify({
                'success': False,
                'error': 'No hay conexión Master activa'
            }), 400
        
        success = modbus.start_polling(poll_config, interval)
        return jsonify({
            'success': success,
            'message': 'Polling iniciado' if success else 'Error iniciando polling'
        })
        
    except Exception as e:
        logger.error(f"Error en start_polling: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/master/polling/stop', methods=['POST'])
def stop_polling():
    """Detiene el polling automático"""
    try:
        success = modbus.stop_polling()
        return jsonify({
            'success': success,
            'message': 'Polling detenido' if success else 'Error deteniendo polling'
        })
    except Exception as e:
        logger.error(f"Error en stop_polling: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/master/readings', methods=['GET'])
def get_readings():
    """Obtiene lecturas del polling"""
    try:
        readings = modbus.get_readings()
        return jsonify({
            'success': True,
            'readings': readings
        })
    except Exception as e:
        logger.error(f"Error en get_readings: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# ========== MODO SLAVE ==========

@app.route('/api/slave/start', methods=['POST'])
def start_slave():
    """Inicia el modo Slave"""
    try:
        data = request.json
        port = data.get('port')
        baudrate = int(data.get('baudrate', 9600))
        slave_id = int(data.get('slave_id', 1))
        mode = data.get('mode', 'RTU')
        parity = data.get('parity', 'N')
        stopbits = int(data.get('stopbits', 1))
        bytesize = int(data.get('bytesize', 8))
        timeout = float(data.get('timeout', 1.0))
        
        success, msg = modbus.start_slave_mode(
            port, baudrate, slave_id, mode, parity, stopbits, bytesize, timeout
        )
        
        return jsonify({
            'success': success,
            'message': msg
        })
    except Exception as e:
        logger.error(f"Error en start_slave: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/slave/stop', methods=['POST'])
def stop_slave():
    """Detiene el modo Slave"""
    try:
        success = modbus.stop_slave_mode()
        return jsonify({
            'success': success,
            'message': 'Modo Slave detenido' if success else 'Error deteniendo Slave'
        })
    except Exception as e:
        logger.error(f"Error en stop_slave: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/slave/registers', methods=['GET'])
def get_slave_registers():
    """Obtiene registros del Slave"""
    try:
        registers = modbus.get_slave_registers()
        return jsonify({
            'success': True,
            'registers': registers
        })
    except Exception as e:
        logger.error(f"Error en get_slave_registers: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/slave/register/set', methods=['POST'])
def set_slave_register():
    """Establece un registro Slave"""
    try:
        data = request.json
        reg_type = data.get('type')
        address = int(data.get('address'))
        value = data.get('value')
        
        success = modbus.set_slave_register(reg_type, address, value)
        return jsonify({
            'success': success,
            'message': 'Registro actualizado' if success else 'Error al actualizar'
        })
    except Exception as e:
        logger.error(f"Error en set_slave_register: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# ========== PANELES CONFIGURABLES ==========

@app.route('/api/panels', methods=['GET'])
def get_panels():
    """Obtiene lista de paneles configurados"""
    try:
        return jsonify({
            'success': True,
            'panels': list(panels.values())
        })
    except Exception as e:
        logger.error(f"Error en get_panels: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/panels/create', methods=['POST'])
def create_panel():
    """Crea un nuevo panel"""
    try:
        global panel_counter
        data = request.json
        
        panel_id = f"panel_{panel_counter}"
        panel_counter += 1
        
        panel = {
            'id': panel_id,
            'name': data.get('name', f'Panel {panel_counter}'),
            'mode': data.get('mode', 'master'),  # 'master' o 'slave'
            'slave_id': int(data.get('slave_id', 1)),
            'register_type': data.get('register_type', 'Holding Register'),
            'address': int(data.get('address', 0)),
            'count': int(data.get('count', 1)),
            'refresh_interval': int(data.get('refresh_interval', 1000)),
            'created_at': datetime.now().isoformat()
        }
        
        panels[panel_id] = panel
        return jsonify({
            'success': True,
            'panel': panel
        })
    except Exception as e:
        logger.error(f"Error en create_panel: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/panels/<panel_id>', methods=['GET'])
def get_panel(panel_id):
    """Obtiene un panel específico"""
    try:
        if panel_id not in panels:
            return jsonify({
                'success': False,
                'error': 'Panel no encontrado'
            }), 404
        
        panel = panels[panel_id]
        
        # Obtener datos según el modo
        if panel['mode'] == 'master':
            if modbus.is_connected:
                if panel['register_type'] == 'Coil':
                    data = modbus.read_coil(panel['slave_id'], panel['address'], panel['count'])
                elif panel['register_type'] == 'Discrete Input':
                    data = modbus.read_discrete_input(panel['slave_id'], panel['address'], panel['count'])
                elif panel['register_type'] == 'Holding Register':
                    data = modbus.read_holding_register(panel['slave_id'], panel['address'], panel['count'])
                elif panel['register_type'] == 'Input Register':
                    data = modbus.read_input_register(panel['slave_id'], panel['address'], panel['count'])
                else:
                    data = None
            else:
                data = None
        else:  # slave
            registers = modbus.get_slave_registers()
            reg_map = {
                'Coil': 'coils',
                'Discrete Input': 'discrete_inputs',
                'Holding Register': 'holding_registers',
                'Input Register': 'input_registers'
            }
            category = reg_map.get(panel['register_type'], 'holding_registers')
            regs = registers.get(category, {})
            data = [regs.get(i + panel['address'], 0) for i in range(panel['count'])]
        
        return jsonify({
            'success': True,
            'panel': panel,
            'data': data,
            'timestamp': datetime.now().isoformat()
        })
    except Exception as e:
        logger.error(f"Error en get_panel: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/panels/<panel_id>', methods=['DELETE'])
def delete_panel(panel_id):
    """Elimina un panel"""
    try:
        if panel_id not in panels:
            return jsonify({
                'success': False,
                'error': 'Panel no encontrado'
            }), 404
        
        del panels[panel_id]
        return jsonify({
            'success': True,
            'message': 'Panel eliminado'
        })
    except Exception as e:
        logger.error(f"Error en delete_panel: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/panels/<panel_id>/update', methods=['POST'])
def update_panel(panel_id):
    """Actualiza un panel"""
    try:
        if panel_id not in panels:
            return jsonify({
                'success': False,
                'error': 'Panel no encontrado'
            }), 404
        
        data = request.json
        panel = panels[panel_id]
        
        # Actualizar solo los campos proporcionados
        for key in ['name', 'slave_id', 'register_type', 'address', 'count', 'refresh_interval']:
            if key in data:
                if key in ['slave_id', 'address', 'count', 'refresh_interval']:
                    panel[key] = int(data[key])
                else:
                    panel[key] = data[key]
        
        return jsonify({
            'success': True,
            'panel': panel
        })
    except Exception as e:
        logger.error(f"Error en update_panel: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# ========== SIMULADOR DE PLC LOGO! 9 (MAPA B, Modbus TCP :502) ==========
# Ver ORCHESTRATION/REGISTER_MAP.md y modbusMaster/PLC_SIM.md.
# La web Flask sigue en :5000; el simulador expone su servidor Modbus TCP aparte.

@app.route('/api/plcsim/status', methods=['GET'])
def plcsim_status():
    return jsonify({'success': True, 'status': plc_sim.get_status()})


@app.route('/api/plcsim/config', methods=['GET'])
def plcsim_get_config():
    return jsonify({'success': True, 'config': plc_sim.get_config()})


@app.route('/api/plcsim/config', methods=['POST'])
def plcsim_set_config():
    try:
        res = plc_sim.update_config(request.json or {})
        return jsonify({'success': True, **res, 'config': plc_sim.get_config()})
    except Exception as e:
        logger.error(f"plcsim_set_config: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/plcsim/start', methods=['POST'])
def plcsim_start():
    res = plc_sim.start()
    return jsonify({'success': res['ok'], 'message': res['message']}), \
        (200 if res['ok'] else 500)


@app.route('/api/plcsim/stop', methods=['POST'])
def plcsim_stop():
    res = plc_sim.stop()
    return jsonify({'success': res['ok'], 'message': res['message']})


@app.route('/api/plcsim/command', methods=['POST'])
def plcsim_command():
    """Comandos de la web hacia el Mapa B: silence / siren_auto / siren_manual /
    reset_day / reset_month / apply_scale (payload: {station, action, value})."""
    try:
        d = request.json or {}
        res = plc_sim.ui_command(int(d.get('station', 0)),
                                 d.get('action', ''), d.get('value'))
        return jsonify({'success': res['ok'], 'message': res.get('message', '')}), \
            (200 if res['ok'] else 400)
    except Exception as e:
        logger.error(f"plcsim_command: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


if __name__ == '__main__':
    logger.info("Iniciando aplicación Modbus Master/Slave...")
    logger.info("Abre el navegador en: http://localhost:5000")
    if plc_sim.get_config().get('autostart'):
        logger.info("PLC-SIM autostart: %s", plc_sim.start())
    app.run(host='0.0.0.0', port=5000, debug=False)
