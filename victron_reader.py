import asyncio

import serial_asyncio


class VictronReader:
    def __init__(self, cfg, logger):
        self.logger = logger.getChild("victron")
        self.cfg = cfg
        self.enabled = cfg.get("enabled", True)
        self.simulate = cfg.get("simulate", False)
        self.sim_interval = cfg.get("simulate_interval_s", 3)
        self.port = cfg.get("port", "/dev/ttyUSB0")
        self.baud = cfg.get("baud", 19200)

    def _parse_frame(self, frame_lines):
        data = {}
        for line in frame_lines:
            if "\t" not in line:
                continue
            key, value = line.split("\t", 1)
            data[key] = value

        def to_float(val, div):
            try:
                return float(val) / div
            except Exception:
                return None

        mapped = {
            "battery_v": to_float(data.get("V"), 1000),
            "battery_i": to_float(data.get("I"), 1000),
            "pv_v": to_float(data.get("VPV"), 1000),
            "pv_p": to_float(data.get("PPV"), 1),
            "load_i": to_float(data.get("IL"), 1000),
        }
        return mapped, data

    async def run(self):
        if not self.enabled:
            return

        if self.simulate:
            await self._simulate()
            return

        while True:
            try:
                reader, _ = await serial_asyncio.open_serial_connection(
                    url=self.port, baudrate=self.baud
                )
                frame_lines = []
                while True:
                    line = await reader.readline()
                    if not line:
                        continue
                    text = line.decode("ascii", errors="ignore").strip()
                    frame_lines.append(text)
                    if text.startswith("Checksum"):
                        mapped, raw = self._parse_frame(frame_lines)
                        payload = {
                            "mapped": mapped,
                            "raw": raw,
                            "raw_frame": "\n".join(frame_lines),
                        }
                        frame_lines = []
                        yield payload
            except Exception as exc:
                self.logger.warning("VE.Direct error: %s", exc)
                await asyncio.sleep(2)

    async def _simulate(self):
        pv_v = 18.2
        pv_p = 55.0
        batt_v = 12.6
        load_i = 1.2
        while True:
            pv_v += 0.1
            pv_p = max(0.0, pv_p + 1.5)
            batt_v = 12.4 + ((pv_p % 20) / 100.0)
            payload = {
                "mapped": {
                    "battery_v": round(batt_v, 3),
                    "battery_i": 2.1,
                    "pv_v": round(pv_v, 3),
                    "pv_p": round(pv_p, 2),
                    "load_i": round(load_i, 3),
                },
                "raw": {"V": str(int(batt_v * 1000)), "PPV": str(int(pv_p))},
                "raw_frame": "SIMULATED",
            }
            yield payload
            await asyncio.sleep(self.sim_interval)
