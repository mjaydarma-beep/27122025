import asyncio
import json
import logging
from datetime import datetime

from asyncio_mqtt import Client, MqttError, Will


def now_ts():
    return datetime.utcnow().isoformat() + "Z"


class MqttClient:
    def __init__(self, cfg, logger):
        self.logger = logger.getChild("mqtt")
        self.cfg = cfg
        self.base = f"{cfg['topic_prefix']}/{cfg['hub_id']}/{cfg['device_id']}"
        self.status_topic = f"{self.base}/status"
        self.telemetry_topic = f"{self.base}/telemetry"
        self.event_topic = f"{self.base}/event"
        self.cmd_topics = [
            f"{self.base}/cmd/set_output",
            f"{self.base}/cmd/play_wav",
            f"{self.base}/cmd/show_message",
            f"{self.base}/cmd/end_call",
        ]
        self._queue = asyncio.Queue()
        self._client = None
        self._connected = asyncio.Event()

    def _make_client(self):
        will_payload = json.dumps({"online": False, "ts": now_ts()})
        will = Will(self.status_topic, will_payload, qos=1, retain=True)
        return Client(
            hostname=self.cfg["broker"],
            port=self.cfg.get("port", 1883),
            client_id=self.cfg.get("client_id"),
            keepalive=self.cfg.get("keepalive", 30),
            will=will,
        )

    async def run(self, stop_event):
        backoff = 1
        while not stop_event.is_set():
            try:
                async with self._make_client() as client:
                    self._client = client
                    for topic in self.cmd_topics:
                        await client.subscribe(topic, qos=1)

                    await self.publish_status(True)
                    self._connected.set()
                    self.logger.info("MQTT connected")

                    async with client.unfiltered_messages() as messages:
                        async for message in messages:
                            try:
                                payload = json.loads(message.payload.decode("utf-8"))
                            except Exception:
                                payload = {}
                            await self._queue.put((message.topic, payload))
            except MqttError as exc:
                self._connected.clear()
                self.logger.warning("MQTT error: %s", exc)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 30)

    async def publish_status(self, online):
        payload = json.dumps({"online": online, "ts": now_ts()})
        await self.publish(self.status_topic, payload, retain=True)

    async def publish_telemetry(self, data):
        payload = json.dumps(data)
        await self.publish(self.telemetry_topic, payload, retain=False)

    async def publish_event(self, data):
        payload = json.dumps(data)
        await self.publish(self.event_topic, payload, retain=False)

    async def publish(self, topic, payload, retain=False):
        if not self._client:
            return
        try:
            await self._client.publish(topic, payload, qos=1, retain=retain)
        except MqttError as exc:
            self.logger.warning("Publish failed: %s", exc)

    async def get_message(self):
        return await self._queue.get()

    async def close(self):
        self._client = None
