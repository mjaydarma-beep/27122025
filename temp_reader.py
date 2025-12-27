import asyncio
import glob


class TempReader:
    def __init__(self, cfg, logger):
        self.logger = logger.getChild("temp")
        self.cfg = cfg
        self.enabled = cfg.get("enabled", True)
        self.simulate = cfg.get("simulate", False)
        self.interval = cfg.get("interval_s", 10)
        self.base_path = cfg.get("w1_base", "/sys/bus/w1/devices")
        self.sensor_id = cfg.get("sensor_id")

    def _find_sensor(self):
        if self.sensor_id:
            return f"{self.base_path}/{self.sensor_id}/w1_slave"
        devices = glob.glob(f"{self.base_path}/28-*/w1_slave")
        return devices[0] if devices else None

    def _read_temp(self, path):
        with open(path, "r", encoding="ascii") as f:
            lines = f.read().strip().split("\n")
        if len(lines) < 2 or "YES" not in lines[0]:
            return None
        parts = lines[1].split("t=")
        if len(parts) != 2:
            return None
        return round(float(parts[1]) / 1000.0, 2)

    async def run(self):
        if not self.enabled:
            return

        if self.simulate:
            await self._simulate()
            return

        while True:
            path = self._find_sensor()
            if not path:
                self.logger.warning("DS18B20 sensor not found")
            else:
                temp_c = self._read_temp(path)
                if temp_c is not None:
                    yield temp_c
            await asyncio.sleep(self.interval)

    async def _simulate(self):
        temp_c = 24.0
        while True:
            temp_c += 0.1
            if temp_c > 30.0:
                temp_c = 24.0
            yield round(temp_c, 2)
            await asyncio.sleep(self.interval)
