import asyncio

import pynmea2
import serial_asyncio


class GPSReader:
    def __init__(self, cfg, logger):
        self.logger = logger.getChild("gps")
        self.cfg = cfg
        self.enabled = cfg.get("enabled", True)
        self.simulate = cfg.get("simulate", False)
        self.sim_interval = cfg.get("simulate_interval_s", 2)
        self.port = cfg.get("port", "/dev/serial0")
        self.baud = cfg.get("baud", 9600)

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
                while True:
                    line = await reader.readline()
                    if not line:
                        continue
                    try:
                        msg = pynmea2.parse(line.decode("ascii", errors="ignore"))
                    except Exception:
                        continue

                    data = None
                    if msg.sentence_type == "RMC" and msg.status == "A":
                        data = {
                            "lat": msg.latitude,
                            "lon": msg.longitude,
                            "speed_knots": float(msg.spd_over_grnd or 0),
                            "ts": msg.timestamp.isoformat() if msg.timestamp else None,
                        }
                    elif msg.sentence_type == "GGA" and msg.gps_qual != 0:
                        data = {
                            "lat": msg.latitude,
                            "lon": msg.longitude,
                            "alt_m": float(msg.altitude or 0),
                            "ts": msg.timestamp.isoformat() if msg.timestamp else None,
                        }

                    if data:
                        yield data
            except Exception as exc:
                self.logger.warning("GPS error: %s", exc)
                await asyncio.sleep(2)

    async def _simulate(self):
        lat = 37.4219999
        lon = -122.0840575
        speed = 0.0
        while True:
            speed = (speed + 1.2) % 30
            yield {
                "lat": lat,
                "lon": lon,
                "speed_knots": round(speed, 2),
                "ts": None,
            }
            await asyncio.sleep(self.sim_interval)
