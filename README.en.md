<div align="center">

# modbusWEB

**Modbus RTU/ASCII web tool (master, slave and dashboards) with a Siemens LOGO! 9 PLC simulator over Modbus TCP.**

![Python](https://img.shields.io/badge/Python-3.7%2B-3776AB?logo=python&logoColor=white) ![Flask](https://img.shields.io/badge/Flask-3-000000?logo=flask&logoColor=white) ![pymodbus](https://img.shields.io/badge/pymodbus-3.5-0A66C2) ![Modbus](https://img.shields.io/badge/Modbus-RTU%20%C2%B7%20ASCII%20%C2%B7%20TCP-0A66C2)

[🇪🇸 Español](README.md) · 🇬🇧 **English**

</div>

## ✨ Highlights

- **Modbus master** with reads (FC01–04), writes (FC05/06) and automatic polling of several devices from the browser.
- **Emulated slave** that generates data to test master software without hardware.
- **Configurable dashboards** and a **REST API** to integrate or automate tests.
- **PLC-SIM:** simulates the AYSAFI orchestration PLC, serves Map B over Modbus TCP and polls the real LoRa gateway.

## 🧩 Part of a complete system

This repository is one piece of **AYSAFI's well telemetry and control platform**: LoRa remote I/O, a Modbus gateway, a Siemens LOGO! 9 PLC, touch HMIs and a cloud bridge. Each piece lives in its own repo and all of them honour a single register contract.

```
 Campo / Field                      Planta / Plant                         Nube / Cloud
 ┌─────────────┐   LoRa 915 MHz   ┌───────────────┐  Modbus TCP  ┌──────────────┐
 │ nodeIO  ×8  │ ───────────────► │ nodeIO_master │ ◄──────────► │ LOGO! 9 PLC  │
 │ 4-20 mA, DI │                  │   (gateway)   │              │ / PLC-SIM    │
 │ relés/relays│                  └──────┬────────┘              └──────────────┘
 └─────────────┘                         │ Modbus TCP ──► miHMI / miHMI7
                                         └ MQTT/TLS  ──► broker ──► SCADA / apps
```

| Repo | Role |
|---|---|
| [nodeIO_Hardware](https://github.com/asdrubalfuentes/nodeIO_Hardware) | Remote node carrier board (PCB) |
| [nodeIO](https://github.com/asdrubalfuentes/nodeIO) | LoRa remote node firmware · 4 AI · 4 DI · 4 relays |
| [nodeIO_master](https://github.com/asdrubalfuentes/nodeIO_master) | LoRa ⇄ Modbus TCP/RTU gateway + MQTT bridge |
| [orchetra](https://github.com/asdrubalfuentes/orchetra) | Register contract, PLC logic and system documentation |
| [miHMI](https://github.com/asdrubalfuentes/miHMI) | 2.8" touch HMI (ESP32 CYD, LVGL) |
| [miHMI7](https://github.com/asdrubalfuentes/miHMI7) | 7" touch HMI (ESP32-S3, LVGL) |
| [modbusWEB](https://github.com/asdrubalfuentes/modbusWEB) | Modbus web tool + PLC simulator **← this repo** |

---

## 📘 Technical documentation

Web application for a Modbus RTU/ASCII controller with Master (reader) and Slave (data generator) modes.

> **PLC-SIM (LOGO! 9).** Besides Master/Slave/Dashboards, the
> **🏭 PLC-SIM (LOGO! 9)** tab simulates the PLC of the Aysafi orchestration: it exposes
> **Map B** over Modbus TCP (for the HMI and the SCADA) and polls **Map A** of the
> LoRa gateway (`nodeIO_master`). The web UI stays on `:5000`; the simulator starts
> its own Modbus TCP server (`:502` by default). Detail in
> [`PLC_SIM.en.md`](PLC_SIM.en.md) and the contract in
> [`orchetra/REGISTER_MAP.md`](https://github.com/asdrubalfuentes/orchetra/blob/main/REGISTER_MAP.en.md).

## 🚀 Features

### Master mode (🔴 Reader)
- Connection to Modbus Slave devices over a serial port
- Reading with 4 Modbus functions:
  - Function 01: Read Coils
  - Function 02: Read Discrete Inputs
  - Function 03: Read Holding Registers
  - Function 04: Read Input Registers
- Writing with 2 Modbus functions:
  - Function 05: Write Single Coil
  - Function 06: Write Single Register
- Configurable automatic polling of multiple devices
- Real-time data display

### Slave mode (🟢 Generator)
- Modbus Slave device emulation
- Automatic generation of random data in the registers
- Manual modification of registers from the interface
- Supports every Modbus register type

### Configurable dashboards (📊)
- Create custom monitoring panels
- Independent configuration for Master and Slave
- Automatic periodic refresh
- Display of multiple panels at the same time

## 📋 Requirements

- Python 3.7+
- Dependencies in `requirements.txt`:
  ```bash
  pip install -r requirements.txt
  ```

## ⚙️ Installation

1. **Install the dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Run the application:**
   ```bash
   python app.py
   ```

3. **Open it in the browser:**
   ```
   http://localhost:5000
   ```

## 🎮 Usage

### Master mode

1. Select the serial port of the Slave device
2. Set the communication parameters:
   - Speed (baud rate): typically 9600 bps
   - Mode: RTU or ASCII
   - Parity: None, Even or Odd
   - Stop bits: 1 or 2
   - Byte size: 8 bits (standard)
   - Timeout: time to wait for a response

3. Click "Connect"
4. Read data using the "Data Reading" section:
   - Slave ID: device identifier (1-247)
   - Type: select the register type to read
   - Address: start position
   - Quantity: number of registers to read

5. For automatic polling:
   - Click "Add Reading" to configure reads
   - Set the refresh interval
   - Click "Start Polling"

### Slave mode

1. Select the serial port (it can be the same as the Master's in simulation)
2. Set the communication parameters
3. Set the Slave ID (it must match the one used by the Master)
4. Click "Start Slave"
5. The registers will update automatically with random data
6. You can modify values manually using "Modify Slave Register"

### Custom dashboards

1. Go to the "Dashboards" tab
2. Fill in the form:
   - Descriptive name
   - Mode (Master or Slave)
   - Register type
   - Base address and quantity
   - Refresh interval

3. Click "Create Panel"
4. The panel will refresh automatically
5. You can create several panels at the same time

## 📊 Supported Modbus functions

| Function | Description | Access |
|---------|-------------|----------|
| 01 | Read Coils | Read |
| 02 | Read Discrete Inputs | Read |
| 03 | Read Holding Registers | Read |
| 04 | Read Input Registers | Read |
| 05 | Write Coil | Write |
| 06 | Write Register | Write |

## 🔧 Parameter configuration

### Speed (Baud rate)
- 300, 1200, 2400, 4800, **9600** (recommended)
- 19200, 38400, 57600, 115200

### Parity
- **N** (None) - Recommended
- E (Even)
- O (Odd)

### Stop bits
- **1** (Recommended)
- 2

### Byte size
- **8** (Modbus standard)
- 7, 6, 5 (rarely used)

## 🌐 REST API

### Status
```
GET /api/status
```

### Available ports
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

### Dashboards
```
GET /api/panels
POST /api/panels/create
GET /api/panels/<panel_id>
DELETE /api/panels/<panel_id>
POST /api/panels/<panel_id>/update
```

## 🐛 Troubleshooting

### No ports are detected
- Check that the device is connected
- Check the serial port drivers
- Run as administrator if necessary

### Connection error
- Check the port and the speed
- Check the communication parameters
- Make sure the Slave device is active
- Check the physical connections (DB9, USB, etc.)

### Read timeouts
- Increase the timeout in the configuration
- Check that the device responds
- Check the transmission speed

### Master and Slave on the same port
- Both modes cannot be active at the same time
- Use two different ports or interfaces
- For testing, use Modbus emulation software

## 📝 Notes

- The application generates random numbers in Slave mode to simulate real devices
- Data is kept in memory (it does not persist across restarts)
- Automatic polling is independent for each panel
- The interface updates in real time
- Compatible with standard Modbus RTU/ASCII devices

## 🎯 Use cases

1. **Device testing**: connect and test real Modbus equipment
2. **Simulation**: emulate Slave devices to test Master software
3. **Monitoring**: create custom panels for supervision
4. **Development**: develop and integrate Modbus applications
5. **Education**: learn the Modbus protocol interactively

## 📞 Support

To report problems or suggestions, first check that:
- Python 3.7+ is installed
- The dependencies are up to date
- The serial port is accessible
- You have the necessary permissions on the device

---

**Version**: 1.0  
**Last updated**: 2024

---

## 👤 Author

**Asdrúbal José Fuentes** — founder of **[AYSAFI · Engineering & Technology](https://aysafi.com)**, Coquimbo, Chile.

End-to-end engineering: electronic design, embedded firmware, industrial communications (Modbus, LoRa, MQTT) and web software for automation, telemetry and IoT. Technology built outside the big capital cities, with a focus on efficient and sustainable solutions.

📧 [asdrubal@aysafi.com](mailto:asdrubal@aysafi.com) · 🌐 [aysafi.com](https://aysafi.com) · 🗂️ [More projects](https://github.com/asdrubalfuentes)

> Need something similar for your plant, building or project? Get in touch.

<p align="center"><a href="https://aysafi.com"><img src="https://raw.githubusercontent.com/asdrubalfuentes/miHMI/main/assets/logos/src/LOGO%20AYSAFI%20-%20Horizontal.svg" alt="AYSAFI · Ingeniería y Tecnología" width="220"></a></p>
