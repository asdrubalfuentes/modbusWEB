"""
plc_sim.py - Simulador del PLC LOGO! 9 para la orquestacion Aysafi.

Implementa el MAPA B del contrato ORCHESTRATION/REGISTER_MAP.md (CONTRACT_VERSION 2):

  * SERVIDOR Modbus TCP (por defecto 0.0.0.0:502, Unit ID 1) que consumen el HMI
    (miHMI) y el SCADA remoto.
  * CLIENTE Modbus TCP que sondea el MAPA A de la pasarela LoRa (nodeIO_master).
  * Escalado crudo -> ingenieria (contrato Seccion 5), integracion de acumulados
    dia/mes, logica de sirena y arbol de alarmas (Seccion 4.4).

Objetivo: cuando el LOGO! real este programado, el HMI y el SCADA solo repuntan
la IP -- mismo mapa, mismo puerto, mismo Unit ID. Este simulador publica
IR 2007 = 0 (origen SIM); el LOGO! real publicara 1.

Se puede correr solo (sin Flask):  python plc_sim.py
o gobernarse desde app.py via la clase PlcSimulator.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
import threading
import time
from datetime import date, datetime

from pymodbus.datastore import (
    ModbusSequentialDataBlock,
    ModbusServerContext,
    ModbusSlaveContext,
)
from pymodbus.server import ModbusTcpServer

try:
    from pymodbus.client import AsyncModbusTcpClient
except ImportError:  # pragma: no cover
    AsyncModbusTcpClient = None

logger = logging.getLogger("plc_sim")

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "plc_sim_config.json")

CONTRACT_VERSION = 2
LOGIC_VERSION = 1
MAPB_MARK = 0x0B01
MAPA_MARK = 0x0203

# ----------------------------------------------------------------------------
# Offsets del MAPA B (contrato Seccion 4). Todo 0-based de protocolo.
# ----------------------------------------------------------------------------
HR_STRIDE = 32           # holding regs por estacion
DI_STRIDE = 16           # discrete inputs por estacion
CO_STRIDE = 16           # coils por estacion

# holding regs dentro del bloque de estacion
HR_LEVEL      = 0
HR_FLOW       = 1
HR_LEVEL_RAW  = 2
HR_FLOW_RAW   = 3
HR_DAY_LO     = 4
HR_DAY_HI     = 5
HR_MON_LO     = 6
HR_MON_HI     = 7
HR_STATUS     = 8
HR_ALARMS     = 9
HR_RSSI       = 10
HR_AGE        = 11
HR_LINK_ADDR  = 12
HR_RDERR      = 13
HR_SCALE_BASE = 20       # hb+20..hb+31 bloque de escalado
#   +20 level raw_min  +21 level raw_max  +22 level eng_min  +23 level eng_max
#   +24 flow  raw_min  +25 flow  raw_max  +26 flow  eng_min  +27 flow  eng_max
#   +28 unidad nivel   +29 unidad caudal  +30 filtro          +31 sello de config

# discrete inputs dentro del bloque de estacion
DI_PRESOSTATO = 0
DI_VOLT_LOCAL = 1
DI_TAMPER     = 2
DI_SPARE4     = 3
DI_LORA_OK    = 4
DI_IN_ALARM   = 5
DI_SIREN_ON   = 6
DI_FRESH      = 7

# coils dentro del bloque de estacion (superficie de comandos CONGELADA)
CO_SIREN_MANUAL = 0
CO_SIREN_AUTO   = 1
CO_SILENCE      = 2      # pulso
CO_RESET_DAY    = 3      # pulso, protegido por CO_ARM_RESET
CO_RESET_MONTH  = 4      # pulso, protegido por CO_ARM_RESET
CO_APPLY_SCALE  = 8      # pulso
CO_ARM_RESET    = 9

# bloque global - Holding Registers (contrato Seccion 4.5, v2: antes en IR 2000)
G_MARK        = 96
G_NSTATIONS   = 97
G_ONLINE_BITS = 98
G_ALARM_OR    = 99
G_HEARTBEAT   = 100
G_UPTIME_LO   = 101   # palabra alta (W0)
G_UPTIME_HI   = 102   # palabra baja (W1)
G_ORIGIN      = 103
G_LOGIC_VER   = 104
G_CONTRACT    = 105

# ----------------------------------------------------------------------------
# Offsets del MAPA A (contrato Seccion 3). Bloque por nodo i, base i*16.
# ----------------------------------------------------------------------------
A_NODE_STRIDE = 16
A_AI1   = 0     # nivel crudo
A_AI2   = 1     # caudal crudo
A_DIBITS = 4    # bit0 presostato, bit1 volt local, bit2 tamper, bit3 spare
A_RELAYBITS = 5
A_LINK  = 6
A_RSSI  = 7
A_AGE   = 8
A_ADDR  = 9
A_FW    = 10
A_COIL_RELAY = 0   # coil b+0 = consigna rele 1 (sirena)

# alarmas (bit -> significado), contrato Seccion 4.4
ALM_LEVEL_HI   = 1 << 0
ALM_LEVEL_LO   = 1 << 1
ALM_LEVEL_LOLO = 1 << 2
ALM_NO_FLOW    = 1 << 3
ALM_PRESS_FAIL = 1 << 4
ALM_VOLT_LOSS  = 1 << 5
ALM_TAMPER     = 1 << 6
ALM_LORA_LOSS  = 1 << 7
ALM_STALE      = 1 << 8
ALM_SCALE_BAD  = 1 << 9
ALM_OVERRANGE  = 1 << 10

U16 = 0xFFFF


def _u16(v: int) -> int:
    """Recorta a 16 bits sin signo (two's complement para negativos)."""
    return int(round(v)) & U16


def _split32(v: int, hi_first: bool):
    """Parte un entero de 32 bits en [w0, w1] segun el orden de palabra."""
    v = int(v) & 0xFFFFFFFF
    hi, lo = (v >> 16) & U16, v & U16
    return [hi, lo] if hi_first else [lo, hi]


def _join32(w0: int, w1: int, hi_first: bool) -> int:
    hi, lo = (w0, w1) if hi_first else (w1, w0)
    return ((hi & U16) << 16) | (lo & U16)


# ----------------------------------------------------------------------------
# Configuracion por defecto (contrato Seccion 5 y 6)
# ----------------------------------------------------------------------------
def _default_station(idx: int) -> dict:
    return {
        "name": f"Estacion {idx}",
        "node_slot": idx,                 # vinculo nodo <-> estacion (Seccion 6)
        "scale": {
            "level": {"raw_min": 800, "raw_max": 4000,
                      "eng_min": 0, "eng_max": 10000, "unit": 0, "filter": 20},
            "flow":  {"raw_min": 800, "raw_max": 4000,
                      "eng_min": 0, "eng_max": 5000, "unit": 0, "filter": 10},
        },
        "alarm_limits": {
            "level_hi_x100": 9000,
            "level_lo_x100": 1000,
            "level_lolo_x100": 500,
            "no_flow_eps_x100": 20,
            "no_flow_delay_s": 10,
            "press_fail_delay_s": 15,
            "lora_loss_delay_s": 20,
            "stale_s": 15,
            "overrange_margin_pct": 2,
        },
        "siren_on_any_alarm": True,
        # si siren_on_any_alarm es False, la sirena solo suena con estos bits:
        "siren_alarm_mask": (ALM_LEVEL_HI | ALM_LEVEL_LOLO | ALM_NO_FLOW
                             | ALM_PRESS_FAIL | ALM_VOLT_LOSS | ALM_TAMPER
                             | ALM_LORA_LOSS),
        "siren_auto_default": True,
    }


def default_config() -> dict:
    return {
        "contract_version": CONTRACT_VERSION,
        "autostart": False,
        "server": {"host": "0.0.0.0", "port": 502, "unit_id": 1},
        "gateway": {
            "host": "192.168.4.1", "port": 502, "unit_id": 1,
            "poll_ms": 1000, "timeout_s": 1.0,
        },
        "word_order_hi_first": True,     # contrato Seccion 2
        "num_stations": 2,
        "stations": [_default_station(0), _default_station(1)],
    }


def load_config() -> dict:
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
                cfg = json.load(fh)
            base = default_config()
            base.update({k: cfg[k] for k in cfg if k != "stations"})
            if "stations" in cfg and isinstance(cfg["stations"], list):
                base["stations"] = cfg["stations"]
            base["num_stations"] = len(base["stations"])
            return base
        except Exception as exc:  # pragma: no cover
            logger.warning("plc_sim_config.json ilegible (%s); usando defaults", exc)
    cfg = default_config()
    save_config(cfg)
    return cfg


def save_config(cfg: dict) -> None:
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=2, ensure_ascii=False)
    except Exception as exc:  # pragma: no cover
        logger.error("no se pudo guardar plc_sim_config.json: %s", exc)


# ----------------------------------------------------------------------------
# Escalado crudo -> ingenieria (contrato Seccion 5)
# ----------------------------------------------------------------------------
def scale_raw(raw: int, sc: dict, margin_pct: float):
    """Devuelve (eng_x100:int, alarm_bits:int)."""
    raw_min = sc["raw_min"]
    raw_max = sc["raw_max"]
    eng_min = sc["eng_min"]
    eng_max = sc["eng_max"]
    bits = 0

    if raw_max <= raw_min or eng_max == eng_min:
        return eng_min, ALM_SCALE_BAD

    span = raw_max - raw_min
    margin = span * margin_pct / 100.0
    if raw < raw_min - margin or raw > raw_max + margin:
        bits |= ALM_OVERRANGE

    eng = eng_min + (raw - raw_min) * (eng_max - eng_min) / span
    lo, hi = min(eng_min, eng_max), max(eng_min, eng_max)
    eng = max(lo, min(hi, eng))
    return int(round(eng)), bits


# unidad de caudal (hb+29) -> factor a m3/s por cada unidad de ingenieria
_FLOW_TO_M3S = {
    0: 1.0 / 1000.0,                 # L/s
    1: 1.0 / 3600.0,                 # m3/h
    2: 1.0 / 60000.0,                # L/min
    3: 3.785411784 / 60000.0,        # GPM (US)
}


class _StationState:
    """Estado vivo de una estacion entre ciclos."""

    def __init__(self):
        self.level_filt = None
        self.flow_filt = None
        self.day_m3 = 0.0
        self.month_m3 = 0.0
        self.day_key = date.today().toordinal()
        self.month_key = (date.today().year, date.today().month)
        self.no_flow_since = None
        self.press_fail_since = None
        self.lora_loss_since = None
        self.alarms = 0
        self.prev_alarms = 0
        self.silenced = False
        self.siren_on = False
        self.siren_cmd_last = None      # ultimo valor escrito al coil del gateway
        self.rderr = 0
        self.link = 0
        self.rssi = 0
        self.age = 65535
        self.addr = 0
        self.last_ok_t = 0.0
        self.republish_scale = True


class PlcSimulator:
    """Simulador gobernable. start()/stop() desde cualquier hilo (Flask)."""

    def __init__(self, config: dict | None = None):
        self._cfg = config or load_config()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_evt: asyncio.Event | None = None
        self._server: ModbusTcpServer | None = None
        self._context: ModbusServerContext | None = None
        self._client = None
        self._client_key = None
        self._next_connect = 0.0
        self._st: list[_StationState] = []
        self._stamp: list[int] = []
        self._ui_cmds: list[tuple] = []      # (station, action, value) desde la web
        self._t0 = 0.0
        self._status = {
            "running": False,
            "server_listen": None,
            "server_error": None,
            "gateway_connected": False,
            "gateway_target": None,
            "heartbeat": 0,
            "uptime_s": 0,
            "stations": [],
        }

    # ----- API de configuracion -------------------------------------------
    def get_config(self) -> dict:
        with self._lock:
            return copy.deepcopy(self._cfg)

    def update_config(self, patch: dict) -> dict:
        """Fusiona un patch parcial. Devuelve {restart_required: bool}."""
        with self._lock:
            # Solo el host/puerto del SERVIDOR exige reinicio; el gateway y el
            # resto se aplican en caliente (_ensure_client recrea el cliente).
            before = json.dumps(self._cfg["server"], sort_keys=True)
            _deep_merge(self._cfg, patch)
            if isinstance(self._cfg.get("stations"), list):
                self._cfg["num_stations"] = len(self._cfg["stations"])
            save_config(self._cfg)
            after = json.dumps(self._cfg["server"], sort_keys=True)
        # que el motor reescriba el bloque de escalado en el Mapa B
        for s in self._st:
            s.republish_scale = True
        return {"restart_required": before != after and self._status["running"]}

    def get_status(self) -> dict:
        with self._lock:
            return copy.deepcopy(self._status)

    # ----- ciclo de vida -------------------------------------------------
    def start(self) -> dict:
        if self._thread and self._thread.is_alive():
            return {"ok": True, "message": "ya estaba corriendo"}
        self._thread = threading.Thread(target=self._run, name="plc-sim", daemon=True)
        self._thread.start()
        # esperar breve a que el server intente escuchar
        for _ in range(50):
            time.sleep(0.05)
            with self._lock:
                if self._status["running"] or self._status["server_error"]:
                    break
        with self._lock:
            if self._status["server_error"]:
                return {"ok": False, "message": self._status["server_error"]}
            return {"ok": True, "message": f"escuchando en {self._status['server_listen']}"}

    def ui_command(self, station: int, action: str, value=None) -> dict:
        """Encola un comando desde la web (silenciar, sirena, resets, aplicar
        escala). El motor lo aplica dentro de su propio loop -> sin carreras."""
        if not (self._thread and self._thread.is_alive()):
            return {"ok": False, "message": "el simulador no esta corriendo"}
        known = {"siren_auto", "siren_manual", "silence",
                 "reset_day", "reset_month", "apply_scale"}
        if action not in known:
            return {"ok": False, "message": f"accion desconocida: {action}"}
        with self._lock:
            self._ui_cmds.append((int(station), action, value))
        return {"ok": True, "message": f"encolado: {action} est {station}"}

    def _drain_ui_cmds(self):
        with self._lock:
            cmds, self._ui_cmds = self._ui_cmds, []
        for station, action, value in cmds:
            n = len(self._st)
            if not (0 <= station < n):
                continue
            base = station * CO_STRIDE
            if action == "siren_auto":
                self._ctx_set_co(base + CO_SIREN_AUTO, [1 if value else 0])
            elif action == "siren_manual":
                self._ctx_set_co(base + CO_SIREN_MANUAL, [1 if value else 0])
            elif action == "silence":
                self._ctx_set_co(base + CO_SILENCE, [1])
            elif action == "reset_day":
                self._ctx_set_co(base + CO_ARM_RESET, [1])
                self._ctx_set_co(base + CO_RESET_DAY, [1])
            elif action == "reset_month":
                self._ctx_set_co(base + CO_ARM_RESET, [1])
                self._ctx_set_co(base + CO_RESET_MONTH, [1])
            elif action == "apply_scale":
                v = value or {}
                lv, fl = v.get("level", {}), v.get("flow", {})
                hb = station * HR_STRIDE + HR_SCALE_BASE
                cur = self._ctx_get_hr(hb, 12)
                regs = [
                    _u16(lv.get("raw_min", cur[0])), _u16(lv.get("raw_max", cur[1])),
                    _u16(lv.get("eng_min", cur[2])), _u16(lv.get("eng_max", cur[3])),
                    _u16(fl.get("raw_min", cur[4])), _u16(fl.get("raw_max", cur[5])),
                    _u16(fl.get("eng_min", cur[6])), _u16(fl.get("eng_max", cur[7])),
                    _u16(lv.get("unit", cur[8])), _u16(fl.get("unit", cur[9])),
                    _u16(lv.get("filter", cur[10])), cur[11],
                ]
                self._ctx_set_hr(hb, regs)
                self._ctx_set_co(base + CO_APPLY_SCALE, [1])

    def stop(self) -> dict:
        loop, evt = self._loop, self._stop_evt
        if loop and evt and loop.is_running():
            loop.call_soon_threadsafe(evt.set)
        if self._thread:
            self._thread.join(timeout=5)
        with self._lock:
            self._status["running"] = False
            self._status["gateway_connected"] = False
        return {"ok": True, "message": "detenido"}

    # ----- hilo del event loop -----------------------------------------
    def _run(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._main())
        except Exception as exc:  # pragma: no cover
            logger.exception("plc-sim main murio: %s", exc)
            with self._lock:
                self._status["server_error"] = f"fallo interno: {exc}"
        finally:
            try:
                self._loop.run_until_complete(self._loop.shutdown_asyncgens())
            except Exception:
                pass
            self._loop.close()
            self._loop = None

    async def _serve_forever(self):
        """Envuelve serve_forever(): un fallo de bind deja de ser silencioso."""
        try:
            await self._server.serve_forever()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error("servidor Modbus caido: %s", exc)
            with self._lock:
                self._status["server_error"] = f"servidor caido: {exc}"
                self._status["running"] = False
            if self._stop_evt:
                self._stop_evt.set()

    async def _main(self):
        cfg = self.get_config()
        self._stop_evt = asyncio.Event()
        self._t0 = time.monotonic()
        self._build_context(cfg)
        self._st = [_StationState() for _ in range(cfg["num_stations"])]

        srv_cfg = cfg["server"]
        hint = ("Usa host 0.0.0.0 (todas las interfaces de este PC). El puerto 502 "
                "en Windows necesita admin; si no, usa 1502.")
        try:
            self._server = ModbusTcpServer(
                self._context,
                address=(srv_cfg["host"], int(srv_cfg["port"])),
                ignore_missing_slaves=True,
            )
        except OSError as exc:
            msg = f"no se pudo crear el servidor en {srv_cfg['host']}:{srv_cfg['port']} ({exc}). {hint}"
            logger.error(msg)
            with self._lock:
                self._status["server_error"] = msg
            return

        server_task = asyncio.create_task(self._serve_forever())
        await asyncio.sleep(0.5)                    # deja que el bind falle si va a fallar
        if server_task.done():
            exc = server_task.exception()
            msg = f"no se pudo escuchar en {srv_cfg['host']}:{srv_cfg['port']} ({exc}). {hint}"
            logger.error(msg)
            with self._lock:
                self._status["server_error"] = msg
            return

        with self._lock:
            self._status.update(
                running=True, server_error=None,
                server_listen=f"{srv_cfg['host']}:{srv_cfg['port']}",
                gateway_target=f"{cfg['gateway']['host']}:{cfg['gateway']['port']}",
            )
        logger.info("PLC-SIM escuchando en %s:%s (Mapa B, Unit ID %s)",
                    srv_cfg["host"], srv_cfg["port"], srv_cfg["unit_id"])

        engine_task = asyncio.create_task(self._engine())
        await self._stop_evt.wait()

        engine_task.cancel()
        try:
            await engine_task
        except asyncio.CancelledError:
            pass
        if self._client is not None:
            try:
                self._client.close()
            except Exception:
                pass
            self._client = None
        for closer in (self._server.shutdown, self._server.server_close):
            try:
                await closer()
            except Exception:
                pass
        server_task.cancel()
        try:
            await server_task
        except (asyncio.CancelledError, Exception):
            pass
        logger.info("PLC-SIM detenido")

    # ----- contexto Modbus (Mapa B) ----------------------------------
    def _build_context(self, cfg: dict):
        n = cfg["num_stations"]
        hr_size = max(256, n * HR_STRIDE + 8, G_CONTRACT + 8)  # cubre estaciones + global
        di_size = max(64, n * DI_STRIDE + 8)
        co_size = max(64, n * CO_STRIDE + 8)
        slave = ModbusSlaveContext(
            di=ModbusSequentialDataBlock(0, [0] * di_size),
            co=ModbusSequentialDataBlock(0, [0] * co_size),
            hr=ModbusSequentialDataBlock(0, [0] * hr_size),
            ir=ModbusSequentialDataBlock(0, [0] * 8),   # v2: MAPA B ya no usa FC04
            zero_mode=True,
        )
        self._context = ModbusServerContext(slaves=slave, single=True)
        self._stamp = [0] * n            # sello de config por estacion (monotonico)

        # bloque global (HR 96..105) - marca y sellos iniciales
        self._ctx_set_hr(G_MARK, [MAPB_MARK, n, 0, 0, 0, 0, 0, 0,
                                  LOGIC_VERSION, CONTRACT_VERSION])
        # coil sirena AUTO segun default de cada estacion
        for s in range(n):
            auto = 1 if cfg["stations"][s].get("siren_auto_default", True) else 0
            self._ctx_set_co(s * CO_STRIDE + CO_SIREN_AUTO, [auto])
            self._publish_scale_block(s, cfg["stations"][s])

    # helpers de contexto (fc: 1 coil, 2 di, 3 hr, 4 ir)
    def _ctx_set_hr(self, addr, values):
        self._context[0].setValues(3, addr, values)

    def _ctx_get_hr(self, addr, count):
        return self._context[0].getValues(3, addr, count)

    def _ctx_set_ir(self, addr, values):
        self._context[0].setValues(4, addr, values)

    def _ctx_set_di(self, addr, values):
        self._context[0].setValues(2, addr, values)

    def _ctx_set_co(self, addr, values):
        self._context[0].setValues(1, addr, values)

    def _ctx_get_co(self, addr, count):
        return self._context[0].getValues(1, addr, count)

    def _publish_scale_block(self, s: int, stcfg: dict):
        lv = stcfg["scale"]["level"]
        fl = stcfg["scale"]["flow"]
        base = s * HR_STRIDE + HR_SCALE_BASE
        self._stamp[s] = (self._stamp[s] + 1) & U16
        self._ctx_set_hr(base, [
            _u16(lv["raw_min"]), _u16(lv["raw_max"]),
            _u16(lv["eng_min"]), _u16(lv["eng_max"]),
            _u16(fl["raw_min"]), _u16(fl["raw_max"]),
            _u16(fl["eng_min"]), _u16(fl["eng_max"]),
            _u16(lv.get("unit", 0)), _u16(fl.get("unit", 0)),
            _u16(lv.get("filter", 0)), self._stamp[s],
        ])

    # ----- motor -------------------------------------------------------
    async def _engine(self):
        while True:
            cfg = self.get_config()
            t_cycle = time.monotonic()
            try:
                await self._ensure_client(cfg)
                await self._cycle(cfg, t_cycle)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # pragma: no cover
                logger.exception("ciclo plc-sim fallo: %s", exc)
            period = max(0.05, cfg["gateway"]["poll_ms"] / 1000.0)
            await asyncio.sleep(period)

    async def _ensure_client(self, cfg):
        """Reconecta el cliente al gateway sin bloquear el ciclo si esta caido."""
        gw = cfg["gateway"]
        if AsyncModbusTcpClient is None:
            return
        want = (gw["host"], int(gw["port"]), float(gw["timeout_s"]))
        if self._client is not None and self._client_key != want:
            try:
                self._client.close()
            except Exception:
                pass
            self._client = None
        if self._client is None:
            self._client = AsyncModbusTcpClient(
                want[0], port=want[1], timeout=want[2],
                reconnect_delay=0, reconnect_delay_max=0, retries=0)
            self._client_key = want
            self._next_connect = 0.0
        if self._client.connected:
            return
        if time.monotonic() < self._next_connect:
            return
        self._next_connect = time.monotonic() + 2.0
        try:
            await asyncio.wait_for(self._client.connect(),
                                   timeout=max(0.3, float(gw["timeout_s"])))
        except (asyncio.TimeoutError, Exception):
            pass

    async def _read_node(self, cfg, slot):
        """Devuelve dict con el bloque crudo del nodo, o None si no hay lectura."""
        if self._client is None or not self._client.connected:
            return None
        base = slot * A_NODE_STRIDE
        gw_uid = cfg["gateway"]["unit_id"]
        try:
            rr = await asyncio.wait_for(
                self._client.read_input_registers(base, 11, slave=gw_uid),
                timeout=max(0.3, float(cfg["gateway"]["timeout_s"])))
        except (asyncio.TimeoutError, Exception):
            return None
        if rr.isError() or not hasattr(rr, "registers"):
            return None
        r = rr.registers
        return {
            "ai1": r[A_AI1], "ai2": r[A_AI2],
            "dibits": r[A_DIBITS], "relaybits": r[A_RELAYBITS],
            "link": r[A_LINK], "rssi": _to_int16(r[A_RSSI]),
            "age": r[A_AGE], "addr": r[A_ADDR], "fw": r[A_FW],
        }

    async def _write_siren(self, cfg, slot, on: bool):
        if self._client is None or not self._client.connected:
            return
        try:
            await asyncio.wait_for(
                self._client.write_coil(
                    slot * A_NODE_STRIDE + A_COIL_RELAY, bool(on),
                    slave=cfg["gateway"]["unit_id"]),
                timeout=max(0.3, float(cfg["gateway"]["timeout_s"])))
        except (asyncio.TimeoutError, Exception):
            pass

    async def _cycle(self, cfg, t_cycle):
        self._drain_ui_cmds()               # comandos inyectados desde la web
        n = cfg["num_stations"]
        gw_ok = self._client is not None and self._client.connected
        online_bits = 0
        alarm_or = 0
        st_status = []

        for s in range(n):
            stcfg = cfg["stations"][s]
            stt = self._st[s]
            lim = stcfg["alarm_limits"]
            slot = int(stcfg["node_slot"])

            raw = await self._read_node(cfg, slot)
            now = time.monotonic()
            alarms = 0

            if raw is not None:
                stt.last_ok_t = now
                stt.link = 1 if raw["link"] else 0
                stt.rssi = raw["rssi"]
                stt.age = raw["age"]
                stt.addr = raw["addr"]
                di = raw["dibits"]
                presostato = bool(di & (1 << 0))
                volt_local = bool(di & (1 << 1))
                tamper = bool(di & (1 << 2))
                spare4 = bool(di & (1 << 3))
                ai_level, ai_flow = raw["ai1"], raw["ai2"]
            else:
                stt.rderr += 1
                stt.link = 0
                # mantener ultimos digitales conocidos como "desconocidos" -> 0
                presostato = volt_local = tamper = spare4 = False
                ai_level = ai_flow = 0

            # --- escalado (contrato Seccion 5) ---
            # Solo con dato fresco. Si el nodo esta offline se retiene el ultimo
            # valor filtrado (STALE/LORA_LOSS ya cubren la ausencia de dato) y no
            # se generan falsas alarmas de sobre-rango.
            if raw is not None:
                margin = lim.get("overrange_margin_pct", 2)
                lvl_x100, b1 = scale_raw(ai_level, stcfg["scale"]["level"], margin)
                flw_x100, b2 = scale_raw(ai_flow, stcfg["scale"]["flow"], margin)
                alarms |= (b1 | b2)
                lvl_x100 = _ema(stt, "level_filt", lvl_x100,
                                stcfg["scale"]["level"].get("filter", 0))
                flw_x100 = _ema(stt, "flow_filt", flw_x100,
                                stcfg["scale"]["flow"].get("filter", 0))
            else:
                lvl_x100 = int(round(stt.level_filt)) if stt.level_filt else 0
                flw_x100 = int(round(stt.flow_filt)) if stt.flow_filt else 0

            # --- integracion de acumulados (los fabrica el LOGO!) ---
            self._integrate(stt, flw_x100, stcfg["scale"]["flow"].get("unit", 0),
                            cfg["gateway"]["poll_ms"] / 1000.0)

            # --- consumir comandos (coils Mapa B) ---
            self._consume_commands(s, stt, stcfg)

            # --- arbol de alarmas (contrato Seccion 4.4) ---
            if raw is not None:
                if lvl_x100 >= lim["level_hi_x100"]:
                    alarms |= ALM_LEVEL_HI
                if lvl_x100 <= lim["level_lo_x100"]:
                    alarms |= ALM_LEVEL_LO
                if lvl_x100 <= lim["level_lolo_x100"]:
                    alarms |= ALM_LEVEL_LOLO
                alarms |= _timed(
                    stt, "no_flow_since",
                    presostato and flw_x100 <= lim["no_flow_eps_x100"],
                    lim["no_flow_delay_s"], now, ALM_NO_FLOW)
                alarms |= _timed(
                    stt, "press_fail_since",
                    volt_local and not presostato,
                    lim["press_fail_delay_s"], now, ALM_PRESS_FAIL)
                if not volt_local:
                    alarms |= ALM_VOLT_LOSS
                if tamper:
                    alarms |= ALM_TAMPER
                age_stale = raw["age"] > lim["stale_s"]
            else:
                age_stale = True

            lora_bad = (now - stt.last_ok_t) if stt.last_ok_t else 9e9
            alarms |= _timed(stt, "lora_loss_since",
                             stt.link == 0,
                             lim["lora_loss_delay_s"], now, ALM_LORA_LOSS)
            if age_stale:
                alarms |= ALM_STALE

            stt.prev_alarms = stt.alarms
            stt.alarms = alarms

            # --- logica de sirena ---
            siren_on = self._siren_logic(s, stt, stcfg, alarms)
            if siren_on != stt.siren_cmd_last:
                await self._write_siren(cfg, slot, siren_on)
                stt.siren_cmd_last = siren_on
            stt.siren_on = siren_on

            # --- publicar bloque de estacion (Mapa B) ---
            fresh = (not age_stale) and raw is not None
            status_bits = (
                (1 << 0 if presostato else 0) |
                (1 << 1 if volt_local else 0) |
                (1 << 2 if tamper else 0) |
                (1 << 3 if spare4 else 0) |
                (1 << 4 if siren_on else 0) |
                (1 << 5 if stt.link else 0) |
                (1 << 6 if alarms else 0) |
                (1 << 7 if self._siren_auto(s) else 0)
            )
            hb = s * HR_STRIDE
            day10 = _split32(int(stt.day_m3 * 10), cfg["word_order_hi_first"])
            mon10 = _split32(int(stt.month_m3 * 10), cfg["word_order_hi_first"])
            self._ctx_set_hr(hb + HR_LEVEL, [
                _u16(lvl_x100), _u16(flw_x100),
                _u16(ai_level), _u16(ai_flow),
                day10[0], day10[1], mon10[0], mon10[1],
                _u16(status_bits), _u16(alarms),
                _u16(stt.rssi), _u16(stt.age),
                _u16(stt.addr), _u16(min(stt.rderr, U16)),
            ])
            self._ctx_set_di(s * DI_STRIDE, [
                presostato, volt_local, tamper, spare4,
                bool(stt.link), bool(alarms), bool(siren_on), bool(fresh),
            ])
            if stt.republish_scale:
                self._publish_scale_block(s, stcfg)
                stt.republish_scale = False

            if stt.link:
                online_bits |= (1 << s)
            alarm_or |= alarms
            st_status.append({
                "name": stcfg["name"],
                "node_slot": slot,
                "link": bool(stt.link),
                "rssi": stt.rssi,
                "age_s": stt.age,
                "level_x100": lvl_x100,
                "flow_x100": flw_x100,
                "level_raw": ai_level,
                "flow_raw": ai_flow,
                "day_m3": round(stt.day_m3, 3),
                "month_m3": round(stt.month_m3, 3),
                "alarms": alarms,
                "alarms_text": alarm_names(alarms),
                "status_bits": status_bits,
                "siren_on": siren_on,
                "siren_auto": self._siren_auto(s),
                "silenced": stt.silenced,
                "read_errors": stt.rderr,
            })

        # --- bloque global HR 97..105 (contrato Seccion 4.5 v2); HR 96 = marca ---
        uptime = int(time.monotonic() - self._t0)
        up = _split32(uptime, cfg["word_order_hi_first"])
        self._ctx_set_hr(G_NSTATIONS, [
            n,                               # 97 nº estaciones
            online_bits,                     # 98 estaciones en linea (bitfield)
            _u16(alarm_or),                  # 99 alarma general (OR)
            _u16(uptime & U16),              # 100 heartbeat (~1/s)
            up[0], up[1],                    # 101/102 uptime 32b (palabra alta primero)
            0,                               # 103 origen: 0 = SIM
            LOGIC_VERSION,                   # 104 version de logica
            CONTRACT_VERSION,                # 105 version de contrato
        ])

        with self._lock:
            self._status.update(
                running=True,
                gateway_connected=gw_ok,
                gateway_target=f"{cfg['gateway']['host']}:{cfg['gateway']['port']}",
                heartbeat=uptime & U16,
                uptime_s=uptime,
                stations=st_status,
            )

    # ----- sub-logica ------------------------------------------------
    def _siren_auto(self, s: int) -> bool:
        return bool(self._ctx_get_co(s * CO_STRIDE + CO_SIREN_AUTO, 1)[0])

    def _siren_logic(self, s, stt, stcfg, alarms) -> bool:
        base = s * CO_STRIDE
        manual_on = bool(self._ctx_get_co(base + CO_SIREN_MANUAL, 1)[0])
        auto = self._siren_auto(s)

        if stcfg.get("siren_on_any_alarm", True):
            alarm_active = alarms != 0
        else:
            alarm_active = (alarms & stcfg.get("siren_alarm_mask", 0)) != 0

        # una alarma NUEVA rearma la sirena silenciada
        new_bits = alarms & ~stt.prev_alarms
        if new_bits:
            stt.silenced = False
        if not alarm_active:
            stt.silenced = False

        if auto:
            return alarm_active and not stt.silenced
        return manual_on

    def _consume_commands(self, s, stt, stcfg):
        base = s * CO_STRIDE
        armed = bool(self._ctx_get_co(base + CO_ARM_RESET, 1)[0])

        if self._ctx_get_co(base + CO_SILENCE, 1)[0]:
            stt.silenced = True
            self._ctx_set_co(base + CO_SILENCE, [0])

        if self._ctx_get_co(base + CO_RESET_DAY, 1)[0]:
            if armed:
                stt.day_m3 = 0.0
            self._ctx_set_co(base + CO_RESET_DAY, [0])
        if self._ctx_get_co(base + CO_RESET_MONTH, 1)[0]:
            if armed:
                stt.month_m3 = 0.0
            self._ctx_set_co(base + CO_RESET_MONTH, [0])
        if armed:
            self._ctx_set_co(base + CO_ARM_RESET, [0])

        if self._ctx_get_co(base + CO_APPLY_SCALE, 1)[0]:
            self._apply_scale_from_regs(s, stcfg)
            self._ctx_set_co(base + CO_APPLY_SCALE, [0])

    def _apply_scale_from_regs(self, s, stcfg):
        """Coil cb+8: toma hb+20..31, valida y persiste (contrato Seccion 4.3)."""
        base = s * HR_STRIDE + HR_SCALE_BASE
        v = self._ctx_get_hr(base, 12)
        new_lv = {"raw_min": v[0], "raw_max": v[1],
                  "eng_min": _to_int16(v[2]), "eng_max": _to_int16(v[3]),
                  "unit": v[8], "filter": v[10]}
        new_fl = {"raw_min": v[4], "raw_max": v[5],
                  "eng_min": _to_int16(v[6]), "eng_max": _to_int16(v[7]),
                  "unit": v[9], "filter": stcfg["scale"]["flow"].get("filter", 0)}
        ok = (new_lv["raw_max"] > new_lv["raw_min"]
              and new_lv["eng_max"] != new_lv["eng_min"]
              and new_fl["raw_max"] > new_fl["raw_min"]
              and new_fl["eng_max"] != new_fl["eng_min"])
        if not ok:
            logger.warning("estacion %s: bloque de escalado invalido, se ignora", s)
            self._publish_scale_block(s, stcfg)   # re-publica lo vigente
            return
        with self._lock:
            self._cfg["stations"][s]["scale"]["level"].update(new_lv)
            self._cfg["stations"][s]["scale"]["flow"].update(new_fl)
            save_config(self._cfg)
        self._st[s].level_filt = None
        self._st[s].flow_filt = None
        self._publish_scale_block(s, self._cfg["stations"][s])
        logger.info("estacion %s: escalado aplicado y persistido", s)

    def _integrate(self, stt, flow_x100, unit, dt):
        today = date.today()
        if today.toordinal() != stt.day_key:
            stt.day_key = today.toordinal()
            stt.day_m3 = 0.0
        if (today.year, today.month) != stt.month_key:
            stt.month_key = (today.year, today.month)
            stt.month_m3 = 0.0
        q_m3s = (flow_x100 / 100.0) * _FLOW_TO_M3S.get(unit, _FLOW_TO_M3S[0])
        if q_m3s > 0:
            stt.day_m3 += q_m3s * dt
            stt.month_m3 += q_m3s * dt


# ----------------------------------------------------------------------------
# utilidades libres
# ----------------------------------------------------------------------------
def _to_int16(v: int) -> int:
    v &= U16
    return v - 0x10000 if v & 0x8000 else v


def _ema(stt, attr, value, filt):
    prev = getattr(stt, attr)
    if filt <= 0 or prev is None:
        setattr(stt, attr, float(value))
        return int(round(value))
    a = 1.0 - min(100, filt) / 101.0
    nv = prev + (value - prev) * a
    setattr(stt, attr, nv)
    return int(round(nv))


def _timed(stt, attr, condition, delay_s, now, bit):
    """Devuelve `bit` si `condition` lleva activa mas de `delay_s`."""
    since = getattr(stt, attr)
    if condition:
        if since is None:
            setattr(stt, attr, now)
            since = now
        if now - since >= delay_s:
            return bit
    else:
        setattr(stt, attr, None)
    return 0


def _deep_merge(dst: dict, patch: dict):
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _deep_merge(dst[k], v)
        else:
            dst[k] = v


_ALARM_NAMES = [
    (ALM_LEVEL_HI, "Nivel alto"),
    (ALM_LEVEL_LO, "Nivel bajo"),
    (ALM_LEVEL_LOLO, "Nivel muy bajo"),
    (ALM_NO_FLOW, "Sin caudal con presostato"),
    (ALM_PRESS_FAIL, "Falla de presostato"),
    (ALM_VOLT_LOSS, "Perdida de voltaje local"),
    (ALM_TAMPER, "Tamper / tapa abierta"),
    (ALM_LORA_LOSS, "Perdida de enlace LoRa"),
    (ALM_STALE, "Dato obsoleto"),
    (ALM_SCALE_BAD, "Config de escala invalida"),
    (ALM_OVERRANGE, "Sobre-rango de instrumento"),
]


def alarm_names(bits: int):
    return [name for m, name in _ALARM_NAMES if bits & m]


# singleton para app.py
plc_sim = PlcSimulator()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sim = PlcSimulator()
    res = sim.start()
    print("start:", res)
    if not res["ok"]:
        raise SystemExit(1)
    try:
        while True:
            time.sleep(2)
            stt = sim.get_status()
            gw = "OK" if stt["gateway_connected"] else "--"
            print(f"[hb {stt['heartbeat']:5d}] gw:{gw}  " + " | ".join(
                f"{s['name']}: N={s['level_x100']/100:.2f} Q={s['flow_x100']/100:.2f} "
                f"alm={s['alarms']:#06x} sir={'ON' if s['siren_on'] else 'off'}"
                for s in stt["stations"]))
    except KeyboardInterrupt:
        sim.stop()
        print("\ndetenido")
