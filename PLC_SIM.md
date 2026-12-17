# PLC-SIM — Simulador del PLC LOGO! 9

> 🇬🇧 English version: [PLC_SIM.en.md](PLC_SIM.en.md)

`plc_sim.py` simula el **PLC LOGO! 9** de la orquestación Aysafi mientras el LOGO!
real todavía no está programado. Implementa el **MAPA B** del contrato
[`orchetra/REGISTER_MAP.md`](https://github.com/asdrubalfuentes/orchetra/blob/main/REGISTER_MAP.md)
(`CONTRACT_VERSION = 1`).

```
   nodos LoRa ──► nodeIO_master ──(Modbus TCP, MAPA A)──►  PLC-SIM  ──(Modbus TCP, MAPA B)──►  miHMI / SCADA
                  (servidor :502)        cliente            servidor :502
```

- **Servidor Modbus TCP** (por defecto `0.0.0.0:502`, Unit ID 1): expone el MAPA B
  (estaciones en unidades de ingeniería, alarmas, comandos, bloque de escalado y
  bloque global). Es lo que consumen el HMI y el SCADA.
- **Cliente Modbus TCP**: sondea el MAPA A de la pasarela LoRa (`nodeIO_master`)
  y trae el crudo por nodo.
- **Lógica**: escalado crudo→ingeniería (contrato §5), integración de acumulados
  día/mes, árbol de alarmas (§4.4) y control de sirena (auto/manual/silenciar).
- Publica `IR 2007 = 0` (origen **SIM**). El LOGO! real publicará `1`.

**Acople seguro con el LOGO! real:** cuando el LOGO! esté listo, el HMI y el
SCADA solo repuntan la IP — mismo mapa, mismo puerto, mismo Unit ID. La
superficie de comandos (coils `cb+0..8` por estación) está congelada en el
contrato; el LOGO! debe interpretarla igual.

## Cómo se usa

Desde la web (`python app.py`, http://localhost:5000) → pestaña **🏭 PLC-SIM (LOGO! 9)**:

1. **Servidor Modbus TCP (Mapa B):** host/puerto/Unit ID donde escuchará.
   El puerto 502 suele requerir admin/root; si falla, usa `1502` y repunta el HMI.
2. **Cliente → Pasarela LoRa (Mapa A):** IP y puerto del `nodeIO_master`, Unit ID,
   periodo de sondeo y timeout. **Guardar configuración**.
3. **Iniciar simulador.** La línea de estado muestra `server_listen`, si el
   gateway está conectado, el heartbeat y el uptime.
4. Cada estación muestra Nivel/Caudal (y su crudo), acumulados, enlace, RSSI,
   alarmas activas y estado de la sirena, con botones para
   **Silenciar / AUTO↔MANUAL / Sirena ON-OFF / Reset acumulados**.
5. **Escalado por estación:** raw_min/raw_max/eng_min/eng_max/unidad/filtro para
   Nivel y Caudal. **Aplicar escala** escribe `hb+20..31` del Mapa B y pulsa el
   coil `cb+8` — igual que hará la página de rangos del HMI.

Sin tocar la web:

```bash
python plc_sim.py          # arranca con plc_sim_config.json y hace un dump por consola
```

La configuración vive en `plc_sim_config.json` (se crea con valores por defecto la
primera vez; no se versiona).

## API REST (montada en `app.py`, puerto 5000)

| Método | Ruta | Efecto |
|---|---|---|
| GET  | `/api/plcsim/status` | estado vivo + estaciones |
| GET  | `/api/plcsim/config` | configuración completa |
| POST | `/api/plcsim/config` | patch parcial (deep-merge); devuelve `restart_required` |
| POST | `/api/plcsim/start`  | arranca el simulador |
| POST | `/api/plcsim/stop`   | lo detiene |
| POST | `/api/plcsim/command`| `{station, action, value}` — `action` ∈ `silence`, `siren_auto`, `siren_manual`, `reset_day`, `reset_month`, `apply_scale` |

Cambiar `server.host` / `server.port` exige reiniciar el simulador; el resto
(gateway, sondeo, timeouts, escalado, límites de alarma) se aplica en caliente.

## Probar sin pasarela real

`plc_sim.py` tolera que el gateway no exista: marca las estaciones sin enlace,
levanta alarmas de enlace/dato obsoleto y sigue sirviendo el Mapa B. Para una
prueba end-to-end se puede levantar un servidor Modbus TCP cualquiera con el
MAPA A (11 input regs por nodo en base `i*16`) y apuntar el cliente a él.

## Notas de implementación

- Un solo hilo con su propio event loop asyncio; dentro, dos tareas: servidor y
  motor. Los comandos de la web entran por una cola y se aplican **dentro** del
  loop (sin condiciones de carrera con el datastore).
- 32 bits con **palabra alta en la dirección menor** (`word_order_hi_first`,
  contrato §2). Es el único parámetro a cambiar si el LOGO! resulta más cómodo al
  revés (y entonces se sube `CONTRACT_VERSION`).
- Requiere `pymodbus==3.5.0` (ya en `requirements.txt`).
