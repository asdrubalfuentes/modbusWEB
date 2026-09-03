# Modbus Master/Slave Web Application

Aplicación web para controlador Modbus RTU/ASCII con modos Master (lector) y Slave (generador de datos).

> **PLC-SIM (LOGO! 9).** Además de Master/Slave/Paneles, la pestaña
> **🏭 PLC-SIM (LOGO! 9)** simula el PLC de la orquestación Aysafi: expone el
> **Mapa B** por Modbus TCP (para el HMI y el SCADA) y sondea el **Mapa A** de la
> pasarela LoRa (`nodeIO_master`). La web sigue en `:5000`; el simulador levanta
> su propio servidor Modbus TCP (`:502` por defecto). Detalle en
> [`PLC_SIM.md`](PLC_SIM.md) y contrato en
> [`../ORCHESTRATION/REGISTER_MAP.md`](../ORCHESTRATION/REGISTER_MAP.md).

## 🚀 Características

### Modo Master (🔴 Lector)
- Conexión a dispositivos Modbus Slave por puerto serial
- Lectura de 4 funciones Modbus:
  - Función 01: Lectura de Bobinas (Coils)
  - Función 02: Lectura de Entradas Discretas (Discrete Inputs)
  - Función 03: Lectura de Registros de Tenencia (Holding Registers)
  - Función 04: Lectura de Registros de Entrada (Input Registers)
- Escritura de 2 funciones Modbus:
  - Función 05: Escritura de Bobinas (Write Single Coil)
  - Función 06: Escritura de Registros (Write Single Register)
- Polling automático configurable de múltiples dispositivos
- Visualización de datos en tiempo real

### Modo Slave (🟢 Generador)
- Emulación de dispositivo Modbus Slave
- Generación automática de datos aleatorios en registros
- Modificación manual de registros desde la interfaz
- Soporta todos los tipos de registros Modbus

### Paneles Configurables (📊)
- Crear paneles personalizados para monitoreo
- Configuración independiente para Master y Slave
- Actualización periódica automática
- Visualización de múltiples paneles simultáneamente

## 📋 Requisitos

- Python 3.7+
- Dependencias en `requirements.txt`:
  ```bash
  pip install -r requirements.txt
  ```

## ⚙️ Instalación

1. **Instalar dependencias:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Ejecutar la aplicación:**
   ```bash
   python app.py
   ```

3. **Acceder en el navegador:**
   ```
   http://localhost:5000
   ```

## 🎮 Uso

### Modo Master

1. Selecciona el puerto serial del dispositivo Slave
2. Configura los parámetros de comunicación:
   - Velocidad (baudrate): típicamente 9600 bps
   - Modo: RTU o ASCII
   - Paridad: Ninguna, Par o Impar
   - Bits de parada: 1 o 2
   - Tamaño de byte: 8 bits (estándar)
   - Timeout: tiempo de espera para respuesta

3. Haz clic en "Conectar"
4. Lee datos usando la sección "Lectura de Datos":
   - ID Slave: identificador del dispositivo (1-247)
   - Tipo: selecciona el tipo de registro a leer
   - Dirección: posición inicial
   - Cantidad: número de registros a leer

5. Para Polling automático:
   - Haz clic en "Agregar Lectura" para configurar lecturas
   - Define intervalo de actualización
   - Haz clic en "Iniciar Polling"

### Modo Slave

1. Selecciona el puerto serial (puede ser el mismo que Master en simulación)
2. Configura los parámetros de comunicación
3. Establece el ID Slave (debe coincidir con el que usa Master)
4. Haz clic en "Iniciar Slave"
5. Los registros se actualizarán automáticamente con datos aleatorios
6. Puedes modificar manualmente valores usando "Modificar Registro Slave"

### Paneles Personalizados

1. Ve a la pestaña "Paneles"
2. Completa el formulario:
   - Nombre descriptivo
   - Modo (Master o Slave)
   - Tipo de registro
   - Dirección base y cantidad
   - Intervalo de actualización

3. Haz clic en "Crear Panel"
4. El panel se actualizará automáticamente
5. Puedes crear múltiples paneles simultáneamente

## 📊 Funciones Modbus Soportadas

| Función | Descripción | Permisos |
|---------|-------------|----------|
| 01 | Leer Bobinas | Lectura |
| 02 | Leer Entradas Discretas | Lectura |
| 03 | Leer Registros de Tenencia | Lectura |
| 04 | Leer Registros de Entrada | Lectura |
| 05 | Escribir Bobina | Escritura |
| 06 | Escribir Registro | Escritura |

## 🔧 Configuración de Parámetros

### Velocidad (Baudrate)
- 300, 1200, 2400, 4800, **9600** (recomendado)
- 19200, 38400, 57600, 115200

### Paridad
- **N** (Ninguna) - Recomendado
- E (Par)
- O (Impar)

### Bits de Parada
- **1** (Recomendado)
- 2

### Tamaño de Byte
- **8** (Estándar Modbus)
- 7, 6, 5 (Raramente usado)

## 🌐 API REST

### Status
```
GET /api/status
```

### Puertos Disponibles
```
GET /api/ports
```

### Master
```
POST /api/master/connect
POST /api/master/disconnect
POST /api/master/read
POST /api/master/write
POST /api/master/polling/start
POST /api/master/polling/stop
GET /api/master/readings
```

### Slave
```
POST /api/slave/start
POST /api/slave/stop
GET /api/slave/registers
POST /api/slave/register/set
```

### Paneles
```
GET /api/panels
POST /api/panels/create
GET /api/panels/<panel_id>
DELETE /api/panels/<panel_id>
POST /api/panels/<panel_id>/update
```

## 🐛 Solución de Problemas

### No se detectan puertos
- Verificar que el dispositivo esté conectado
- Comprobar drivers del puerto serial
- Usar administrador si es necesario

### Error de conexión
- Verificar puerto y velocidad
- Comprobar parámetros de comunicación
- Asegurar que el dispositivo Slave esté activo
- Verificar conexiones físicas (DB9, USB, etc.)

### Timeout en lecturas
- Aumentar el timeout en la configuración
- Verificar que el dispositivo responde
- Comprobar velocidad de transmisión

### Master y Slave en el mismo puerto
- No es posible tener ambos modos activos simultáneamente
- Usar dos puertos o interfaces diferentes
- Para pruebas, usar software de emulación Modbus

## 📝 Notas

- La aplicación genera números aleatorios en modo Slave para simular dispositivos reales
- Los datos se guardan en memoria (no persisten al reiniciar)
- El polling automático es independiente en cada panel
- La interfaz se actualiza en tiempo real
- Compatible con dispositivos Modbus RTU/ASCII estándar

## 🎯 Casos de Uso

1. **Testing de dispositivos**: Conecta y prueba equipos Modbus reales
2. **Simulación**: Emula dispositivos Slave para testing de software Master
3. **Monitoreo**: Crea paneles personalizados para supervisión
4. **Desarrollo**: Desarrolla e integra aplicaciones Modbus
5. **Educación**: Aprende sobre protocolo Modbus de forma interactiva

## 📞 Soporte

Para reportar problemas o sugerencias, verifica que:
- Python 3.7+ esté instalado
- Las dependencias estén actualizadas
- El puerto serial sea accesible
- Tengas permisos necesarios en el dispositivo

---

**Versión**: 1.0  
**Última actualización**: 2024
