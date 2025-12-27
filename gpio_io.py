import asyncio
import time

try:
    import RPi.GPIO as GPIO
except Exception:  # pragma: no cover - hardware dependency
    GPIO = None


class GPIOManager:
    def __init__(self, cfg, logger):
        self.logger = logger.getChild("gpio")
        self.cfg = cfg
        self.inputs = cfg.get("inputs", [])
        self.outputs = cfg.get("outputs", [])
        self.poll_interval = cfg.get("poll_interval_ms", 50) / 1000.0
        self.debounce_ms = cfg.get("debounce_ms", 50)
        self.simulate = cfg.get("simulate", False) or GPIO is None
        self.sim_input_period = cfg.get("simulate_input_period_s", 5)
        self._input_state = {}
        self._output_state = {}

        if self.simulate:
            if GPIO is None:
                self.logger.warning("RPi.GPIO not available; GPIO simulation enabled")
            else:
                self.logger.warning("GPIO simulate mode enabled")
            for out_cfg in self.outputs:
                self._output_state[out_cfg["name"]] = int(out_cfg.get("initial", 0))
            for in_cfg in self.inputs:
                self._input_state[in_cfg["name"]] = 1
            return

        GPIO.setmode(GPIO.BCM)
        GPIO.setwarnings(False)

        for out_cfg in self.outputs:
            pin = out_cfg["pin"]
            initial = int(out_cfg.get("initial", 0))
            GPIO.setup(pin, GPIO.OUT, initial=GPIO.HIGH if initial else GPIO.LOW)
            self._output_state[out_cfg["name"]] = initial

        for in_cfg in self.inputs:
            pin = in_cfg["pin"]
            pull = in_cfg.get("pull", "up").lower()
            pud = GPIO.PUD_UP if pull == "up" else GPIO.PUD_DOWN
            GPIO.setup(pin, GPIO.IN, pull_up_down=pud)
            val = 1 if GPIO.input(pin) else 0
            self._input_state[in_cfg["name"]] = val

    def get_inputs_state(self):
        return dict(self._input_state)

    def get_outputs_state(self):
        return dict(self._output_state)

    def set_output(self, name, value):
        if self.simulate:
            if name not in self._output_state:
                raise ValueError(f"Unknown output: {name}")
            self._output_state[name] = int(value)
            return
        output = next((o for o in self.outputs if o["name"] == name), None)
        if not output:
            raise ValueError(f"Unknown output: {name}")
        pin = output["pin"]
        GPIO.output(pin, GPIO.HIGH if value else GPIO.LOW)
        self._output_state[name] = int(value)

    async def monitor_inputs(self, callback, stop_event):
        if self.simulate:
            await self._simulate_inputs(callback, stop_event)
            return

        last_read = {name: val for name, val in self._input_state.items()}
        last_change = {name: time.monotonic() for name in self._input_state}
        stable = dict(self._input_state)

        while not stop_event.is_set():
            for in_cfg in self.inputs:
                name = in_cfg["name"]
                pin = in_cfg["pin"]
                val = 1 if GPIO.input(pin) else 0
                if val != last_read[name]:
                    last_read[name] = val
                    last_change[name] = time.monotonic()

                if val != stable[name]:
                    elapsed_ms = (time.monotonic() - last_change[name]) * 1000.0
                    if elapsed_ms >= self.debounce_ms:
                        stable[name] = val
                        self._input_state[name] = val
                        await callback(name, val)

            await asyncio.sleep(self.poll_interval)

    def cleanup(self):
        if GPIO and not self.simulate:
            GPIO.cleanup()

    async def _simulate_inputs(self, callback, stop_event):
        if not self.inputs:
            return

        idx = 0
        while not stop_event.is_set():
            name = self.inputs[idx % len(self.inputs)]["name"]
            new_val = 0 if self._input_state.get(name, 1) else 1
            self._input_state[name] = new_val
            await callback(name, new_val)
            idx += 1
            await asyncio.sleep(self.sim_input_period)
