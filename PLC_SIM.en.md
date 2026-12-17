# PLC-SIM — LOGO! 9 PLC simulator

> 🇪🇸 Spanish original: [PLC_SIM.md](PLC_SIM.md)

`plc_sim.py` simulates the Aysafi orchestration's **LOGO! 9 PLC** while the real LOGO!
is not programmed yet. It implements **MAP B** of the contract
[`orchetra/REGISTER_MAP.md`](https://github.com/asdrubalfuentes/orchetra/blob/main/REGISTER_MAP.en.md)
(`CONTRACT_VERSION = 1`).

```
   LoRa nodes ──► nodeIO_master ──(Modbus TCP, MAP A)──►  PLC-SIM  ──(Modbus TCP, MAP B)──►  miHMI / SCADA
                  (server :502)          client             server :502
```

- **Modbus TCP server** (default `0.0.0.0:502`, Unit ID 1): exposes MAP B
  (stations in engineering units, alarms, commands, scaling block and
  global block). This is what the HMI and the SCADA consume.
- **Modbus TCP client**: polls MAP A of the LoRa gateway (`nodeIO_master`)
  and fetches the raw data per node.
- **Logic**: raw→engineering scaling (contract §5), integration of day/month
  totals, alarm tree (§4.4) and siren control (auto/manual/silence).
- Publishes `IR 2007 = 0` (**SIM** source). The real LOGO! will publish `1`.

**Safe hand-over to the real LOGO!:** when the LOGO! is ready, the HMI and the
SCADA only re-point the IP — same map, same port, same Unit ID. The
command surface (coils `cb+0..8` per station) is frozen in the
contract; the LOGO! must interpret it the same way.

## How to use it

From the web UI (`python app.py`, http://localhost:5000) → **🏭 PLC-SIM (LOGO! 9)** tab:

1. **Modbus TCP server (Map B):** host/port/Unit ID it will listen on.
   Port 502 usually requires admin/root; if it fails, use `1502` and re-point the HMI.
2. **Client → LoRa gateway (Map A):** IP and port of the `nodeIO_master`, Unit ID,
   polling period and timeout. **Save configuration**.
3. **Start simulator.** The status line shows `server_listen`, whether the
   gateway is connected, the heartbeat and the uptime.
4. Each station shows Level/Flow (and its raw value), totals, link, RSSI,
   active alarms and siren state, with buttons for
   **Silence / AUTO↔MANUAL / Siren ON-OFF / Reset totals**.
5. **Scaling per station:** raw_min/raw_max/eng_min/eng_max/unit/filter for
   Level and Flow. **Apply scale** writes `hb+20..31` of Map B and pulses
   coil `cb+8` — just like the HMI's ranges page will.

Without the web UI:

```bash
python plc_sim.py          # starts with plc_sim_config.json and dumps to the console
```

The configuration lives in `plc_sim_config.json` (created with default values the
first time; not versioned).

## REST API (mounted in `app.py`, port 5000)

| Method | Route | Effect |
|---|---|---|
| GET  | `/api/plcsim/status` | live status + stations |
| GET  | `/api/plcsim/config` | full configuration |
| POST | `/api/plcsim/config` | partial patch (deep-merge); returns `restart_required` |
| POST | `/api/plcsim/start`  | starts the simulator |
| POST | `/api/plcsim/stop`   | stops it |
| POST | `/api/plcsim/command`| `{station, action, value}` — `action` ∈ `silence`, `siren_auto`, `siren_manual`, `reset_day`, `reset_month`, `apply_scale` |

Changing `server.host` / `server.port` requires restarting the simulator; the rest
(gateway, polling, timeouts, scaling, alarm limits) is applied live.

## Testing without a real gateway

`plc_sim.py` tolerates a missing gateway: it marks the stations as having no link,
raises link/stale-data alarms and keeps serving Map B. For an
end-to-end test you can start any Modbus TCP server with
MAP A (11 input regs per node at base `i*16`) and point the client at it.

## Implementation notes

- A single thread with its own asyncio event loop; inside it, two tasks: server and
  engine. Commands from the web UI arrive through a queue and are applied **inside** the
  loop (no race conditions with the datastore).
- 32-bit values with the **high word at the lower address** (`word_order_hi_first`,
  contract §2). It is the only parameter to change if the LOGO! turns out to be more convenient the
  other way round (and then `CONTRACT_VERSION` is bumped).
- Requires `pymodbus==3.5.0` (already in `requirements.txt`).
