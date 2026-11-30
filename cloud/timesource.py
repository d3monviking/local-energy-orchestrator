"""cloud/timesource.py — what time it is, for the cloud's scheduled jobs.

LEO_TIME=system   the system clock: how it runs for real.
LEO_TIME=mqtt     the last tick the clock service published (leo/clock/tick, retained): the simulation's time,
                  so the same jobs can be exercised at accelerated speed against the simulated world.
"""

from __future__ import annotations

import os
import threading
from datetime import datetime, timezone
from typing import Optional

import pandas as pd


class SystemTime:
    def now(self) -> Optional[pd.Timestamp]:
        return pd.Timestamp(datetime.now(timezone.utc))


class MqttTime:
    def __init__(self, host: str, port: int = 1883, topic: str = "leo/clock/tick") -> None:
        import paho.mqtt.client as mqtt
        self._t: Optional[pd.Timestamp] = None
        self._lock = threading.Lock()
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="leo-cloud-time")
        c.on_connect = lambda cl, *a: cl.subscribe(topic, 1)
        c.on_message = self._on_message
        c.reconnect_delay_set(1, 10)
        c.connect_async(host, port, keepalive=30)
        c.loop_start()
        self._c = c

    def _on_message(self, client, userdata, msg) -> None:
        try:
            t = pd.Timestamp(msg.payload.decode().strip().strip('"'))
        except ValueError:
            return
        if t.tzinfo is None:
            return
        with self._lock:
            self._t = t.tz_convert("UTC")

    def now(self) -> Optional[pd.Timestamp]:
        with self._lock:
            return self._t


def make_time_source():
    mode = os.environ.get("LEO_TIME", "mqtt")
    if mode == "system":
        return SystemTime()
    if mode == "mqtt":
        return MqttTime(os.environ.get("MQTT_HOST", "localhost"), int(os.environ.get("MQTT_PORT", "1883")))
    raise ValueError(f"LEO_TIME must be 'system' or 'mqtt', not {mode!r}")
