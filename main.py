import asyncio
import json
import logging
import os
import signal
from datetime import datetime

from audio_player import AudioPlayer
from config_loader import load_config
from gpio_io import GPIOManager
from gps_reader import GPSReader
from mqtt_client import MqttClient
from temp_reader import TempReader
from victron_reader import VictronReader

CONFIG_PATH = os.environ.get("IOT_DEVICE_CONFIG", "/etc/iot_device/config.yaml")


def now_ts():
    return datetime.utcnow().isoformat() + "Z"


async def main():
    config = load_config(CONFIG_PATH)

    log_cfg = config.get("logging", {})
    log_level = getattr(logging, log_cfg.get("level", "INFO").upper(), logging.INFO)
    log_file = log_cfg.get("log_file", "/var/log/iot_device.log")

    logging.basicConfig(
        level=log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(log_file)],
    )

    logger = logging.getLogger("iot_device")
    logger.info("Starting IoT edge device")

    telemetry_interval = config.get("telemetry_interval_s", 10)

    mqtt = MqttClient(config["mqtt"], logger)
    gpio = GPIOManager(config.get("gpio", {}), logger)
    audio = AudioPlayer(config.get("audio", {}), logger)
    gps = GPSReader(config.get("gps", {}), logger)
    temp = TempReader(config.get("temperature", {}), logger)
    victron = VictronReader(config.get("victron", {}), logger)

    state = {
        "inputs": gpio.get_inputs_state(),
        "outputs": gpio.get_outputs_state(),
        "gps": None,
        "temp_c": None,
        "victron": None,
    }

    stop_event = asyncio.Event()

    def _handle_signal(signum, frame):
        logger.info("Signal %s received, shutting down", signum)
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, _handle_signal)

    async def publish_event(event_type, details):
        payload = {"event": event_type, "ts": now_ts(), **details}
        await mqtt.publish_event(payload)

    async def on_input_change(name, value):
        state["inputs"][name] = value
        await publish_event("input_change", {"name": name, "value": value})

        call_button = config.get("gpio", {}).get("call_button")
        if call_button and name == call_button and value == 1:
            await publish_event("call_request", {"name": name})
            indicator = config.get("gpio", {}).get("call_indicator_output")
            if indicator:
                gpio.set_output(indicator, 1)
                state["outputs"][indicator] = 1

    async def gps_loop():
        async for data in gps.run():
            state["gps"] = data

    async def victron_loop():
        async for data in victron.run():
            state["victron"] = data

    async def temp_loop():
        async for temp_c in temp.run():
            state["temp_c"] = temp_c

    async def telemetry_loop():
        while not stop_event.is_set():
            payload = {
                "inputs": state["inputs"],
                "outputs": state["outputs"],
                "gps": state["gps"],
                "temp_c": state["temp_c"],
                "victron": state["victron"],
            }
            await mqtt.publish_telemetry(payload)
            await asyncio.sleep(telemetry_interval)

    async def cmd_loop():
        while not stop_event.is_set():
            topic, payload = await mqtt.get_message()
            if not topic:
                continue

            if topic.endswith("/cmd/set_output"):
                name = payload.get("name")
                value = int(payload.get("value", 0))
                try:
                    gpio.set_output(name, value)
                    state["outputs"][name] = value
                    await publish_event("output_set", {"name": name, "value": value})
                except Exception as exc:
                    await publish_event("error", {"message": str(exc)})

            elif topic.endswith("/cmd/play_wav"):
                filename = payload.get("file")
                if filename:
                    await audio.play(filename)

            elif topic.endswith("/cmd/show_message"):
                text = payload.get("text", "")
                logger.info("Show message: %s", text)
                await publish_event("message_shown", {"text": text})

            elif topic.endswith("/cmd/end_call"):
                indicator = config.get("gpio", {}).get("call_indicator_output")
                if indicator:
                    gpio.set_output(indicator, 0)
                    state["outputs"][indicator] = 0

    tasks = [
        asyncio.create_task(mqtt.run(stop_event)),
        asyncio.create_task(gpio.monitor_inputs(on_input_change, stop_event)),
        asyncio.create_task(telemetry_loop()),
        asyncio.create_task(cmd_loop()),
    ]

    if gps.enabled:
        tasks.append(asyncio.create_task(gps_loop()))
    if temp.enabled:
        tasks.append(asyncio.create_task(temp_loop()))
    if victron.enabled:
        tasks.append(asyncio.create_task(victron_loop()))

    await stop_event.wait()
    logger.info("Stopping tasks")

    for task in tasks:
        task.cancel()

    await mqtt.publish_status(False)
    await mqtt.close()
    gpio.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
