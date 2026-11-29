"""Publish measurements over MQTT, with Home Assistant discovery.

Every field of the Bluetooth Blood Pressure Measurement characteristic (0x2A35) gets an
entity, whether or not the device reports it; missing values show as unknown.
"""
from __future__ import annotations

import json
import logging
import os
import re
from urllib.parse import urlsplit

from .. import __version__
from ..model import Measurement

log = logging.getLogger(__name__)

DISCOVERY_PREFIX = "homeassistant"
PASSWORD_ENV = "SPHYGMO_MQTT_PASSWORD"

# Status flags of 0x2A35, as named in Measurement.status
STATUS_FLAGS = {
    "body_movement": "Body movement",
    "cuff_loose": "Cuff too loose",
    "irregular_pulse": "Irregular pulse",
    "pulse_out_of_range": "Pulse out of range",
    "improper_position": "Improper measurement position",
}

SENSORS = {
    "systolic": ("Systolic", "mmHg"),
    "diastolic": ("Diastolic", "mmHg"),
    "mean_arterial": ("Mean arterial pressure", "mmHg"),
    "pulse": ("Pulse", "bpm"),
}


def node_id(m: Measurement) -> str:
    """One Home Assistant device per monitor and user slot."""
    raw = f"{m.device_id or m.driver}_{m.user or 0}"
    return "sphygmo_" + re.sub(r"[^A-Za-z0-9_-]", "_", raw).lower()


def state_topic(m: Measurement) -> str:
    return f"sphygmo/{node_id(m)}/state"


def payload(m: Measurement) -> dict:
    """Flat record; every status flag present, None where the device says nothing."""
    d = m.to_dict()
    if m.measured_at is not None:
        # The device clock has no zone; take the receiver's
        d["measured_at"] = m.measured_at.astimezone().isoformat()
    d["status"] = {k: m.status.get(k) for k in STATUS_FLAGS}
    return d


def discovery(m: Measurement, reports: frozenset[str] | None = None) -> tuple[str, dict]:
    """Fields outside `reports` exist but start disabled; the user can enable them."""
    node = node_id(m)
    user = f"user {m.user}" if m.user else "no user"
    components: dict = {}
    for key, (name, unit) in SENSORS.items():
        components[key] = {
            "platform": "sensor", "name": name, "unique_id": f"{node}_{key}",
            "unit_of_measurement": m.unit if unit == "mmHg" else unit, "state_class": "measurement",
            # Two equal readings in a row are still two readings
            "force_update": True,
            "value_template": f"{{{{ value_json.{key} }}}}",
        }
    components["measured_at"] = {
        "platform": "sensor", "name": "Measured at", "unique_id": f"{node}_measured_at",
        "device_class": "timestamp", "value_template": "{{ value_json.measured_at }}",
    }
    for key, name in STATUS_FLAGS.items():
        components[key] = {
            "platform": "binary_sensor", "name": name, "unique_id": f"{node}_{key}",
            "device_class": "problem", "payload_on": "True", "payload_off": "False",
            "value_template": f"{{{{ value_json.status.{key} }}}}",
        }
    if reports is not None:
        for key, component in components.items():
            if key not in reports:
                component["enabled_by_default"] = False
    config = {
        "device": {"identifiers": [node], "name": f"Blood pressure ({user})", "model": m.driver,
                   "serial_number": m.device_id},
        "origin": {"name": "sphygmo", "sw_version": __version__,
                   "support_url": "https://github.com/aeble/sphygmo"},
        "state_topic": state_topic(m),
        "components": components,
    }
    return f"{DISCOVERY_PREFIX}/device/{node}/config", config


class MqttSink:
    """Best effort: the JSONL file is the record. The client reconnects on its own and
    queues messages while the broker is away."""

    def __init__(self, url: str, reports: dict[str, frozenset[str] | None] | None = None, client=None):
        u = urlsplit(url)
        if u.scheme not in ("mqtt", "mqtts") or not u.hostname:
            raise ValueError(f"expected mqtt://[user@]host[:port] or mqtts://..., got {url!r}")
        if client is None:
            import paho.mqtt.client as paho
            client = paho.Client(paho.CallbackAPIVersion.VERSION2, client_id="sphygmo")
            if u.scheme == "mqtts":
                client.tls_set()
            if u.username:
                client.username_pw_set(u.username, os.environ.get(PASSWORD_ENV))
            client.connect_async(u.hostname, u.port or (8883 if u.scheme == "mqtts" else 1883))
            client.loop_start()
        self.client = client
        self.reports = reports or {}
        self.announced: set[str] = set()

    def _publish(self, topic: str, data: dict) -> None:
        self.client.publish(topic, json.dumps(data, ensure_ascii=False), qos=1, retain=True)

    async def write(self, m: Measurement) -> None:
        node = node_id(m)
        if node not in self.announced:
            self._publish(*discovery(m, self.reports.get(m.driver)))
            self.announced.add(node)
        self._publish(state_topic(m), payload(m))
