"""MQTT payload and Home Assistant discovery."""
import asyncio
import json
from datetime import datetime, timezone

import pytest

from sphygmo.model import Measurement
from sphygmo.sinks.mqtt import STATUS_FLAGS, MqttSink, discovery, node_id, payload


def reading(**kw):
    base = dict(systolic=128, diastolic=77, pulse=None, mean_arterial=None,
                measured_at=datetime(2026, 1, 2, 3, 4, 5),
                received_at=datetime(2026, 1, 2, 2, 4, 6, tzinfo=timezone.utc),
                driver="bluetooth_bps", user=2, device_id="SN:12/34")
    return Measurement(**(base | kw))


def test_missing_values_stay_empty():
    p = payload(reading(status={"irregular_pulse": True}))
    assert p["pulse"] is None and p["mean_arterial"] is None
    assert p["status"] == {k: (True if k == "irregular_pulse" else None) for k in STATUS_FLAGS}


def test_measured_at_gets_a_zone():
    assert datetime.fromisoformat(payload(reading())["measured_at"]).tzinfo is not None
    assert payload(reading(measured_at=None))["measured_at"] is None


def test_one_device_per_monitor_and_user():
    assert node_id(reading()) == "sphygmo_sn_12_34_2"
    assert node_id(reading(user=None, device_id=None)) == "sphygmo_bluetooth_bps_0"


def test_discovery_has_every_field_even_if_unreported():
    topic, config = discovery(reading())
    assert topic == "homeassistant/device/sphygmo_sn_12_34_2/config"
    c = config["components"]
    assert set(c) == {"systolic", "diastolic", "mean_arterial", "pulse", "measured_at", *STATUS_FLAGS}
    assert c["pulse"]["unit_of_measurement"] == "bpm" and c["pulse"]["force_update"]
    assert c["irregular_pulse"]["value_template"] == "{{ value_json.status.irregular_pulse }}"
    assert len({v["unique_id"] for v in c.values()}) == len(c)


class FakeClient:
    def __init__(self):
        self.sent = []

    def publish(self, topic, data, qos, retain):
        self.sent.append((topic, json.loads(data), qos, retain))


def test_announces_once_then_publishes_state():
    client = FakeClient()
    sink = MqttSink("mqtt://broker", client=client)
    asyncio.run(sink.write(reading()))
    asyncio.run(sink.write(reading(systolic=130)))
    topics = [t for t, *_ in client.sent]
    assert topics == ["homeassistant/device/sphygmo_sn_12_34_2/config",
                      "sphygmo/sphygmo_sn_12_34_2/state", "sphygmo/sphygmo_sn_12_34_2/state"]
    assert client.sent[-1][1]["systolic"] == 130
    assert all(qos == 1 and retain for _, _, qos, retain in client.sent)


@pytest.mark.parametrize("url", ["http://broker", "mqtt://", "broker:1883"])
def test_rejects_bad_urls(url):
    with pytest.raises(ValueError):
        MqttSink(url, client=FakeClient())


def test_fields_a_driver_never_reports_start_disabled():
    reports = frozenset({"systolic", "diastolic", "mean_arterial", "pulse", "measured_at"})
    c = discovery(reading(), reports)[1]["components"]
    assert [k for k, v in c.items() if v.get("enabled_by_default") is False] == list(STATUS_FLAGS)
    assert not any("enabled_by_default" in v for v in discovery(reading())[1]["components"].values())


def test_unit_follows_the_device():
    c = discovery(reading(unit="kPa"))[1]["components"]
    assert c["systolic"]["unit_of_measurement"] == "kPa" and c["pulse"]["unit_of_measurement"] == "bpm"


def test_sink_looks_up_the_driver():
    client = FakeClient()
    sink = MqttSink("mqtt://broker", {"bluetooth_bps": frozenset({"systolic"})}, client=client)
    asyncio.run(sink.write(reading()))
    assert client.sent[0][1]["components"]["pulse"]["enabled_by_default"] is False
