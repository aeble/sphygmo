# Home Assistant over MQTT

```bash
uv tool install 'sphygmo[mqtt]'
export SPHYGMO_MQTT_PASSWORD=...
sphygmo --jsonl ~/measurements.jsonl --mqtt mqtt://sphygmo@broker:1883
```

Tested with the Mosquitto add-on of Home Assistant, where a plain Home Assistant user
(local network only, no admin) works as the broker account. On macOS the password can come
from the keychain; see [macos.md](macos.md).

Use `mqtts://` for TLS (default port 8883). The JSONL file stays the record: sphygmo writes
it first, and a broker that is down only delays the MQTT side. The client reconnects on its
own.

On the first reading from a monitor, sphygmo announces it through MQTT discovery. Home
Assistant then shows one device per monitor and user slot, named "Blood pressure (user 1)"
and so on. Nothing needs to be set up in Home Assistant besides the MQTT integration.

## Entities

Every field of the Bluetooth Blood Pressure Measurement characteristic (0x2A35) gets an
entity, whether or not the monitor reports it. A field the monitor leaves out shows as
unknown, and a different monitor with more fields fits the same scheme. Fields a driver
knows its device never sends (the status flags of the visomat, for example) start disabled;
enable them in Home Assistant if you want them anyway. Home Assistant applies this only when
it first creates an entity.

Home Assistant has no category for health data. A label such as "Health" on these entities
(and on sleep or heart rate sensors from other integrations) groups them for filtering and
dashboards.

| Entity | Payload field | 0x2A35 | LOINC |
|:---|:---|:---|:---|
| Systolic (mmHg) | `systolic` | Systolic | 8480-6 |
| Diastolic (mmHg) | `diastolic` | Diastolic | 8462-4 |
| Mean arterial pressure (mmHg) | `mean_arterial` | Mean Arterial Pressure | 8478-0 |
| Pulse (bpm) | `pulse` | Pulse Rate | 8867-4 |
| Measured at | `measured_at` | Time Stamp | |
| Body movement | `status.body_movement` | Measurement Status bit 0 | |
| Cuff too loose | `status.cuff_loose` | Measurement Status bit 1 | |
| Irregular pulse | `status.irregular_pulse` | Measurement Status bit 2 | |
| Pulse out of range | `status.pulse_out_of_range` | Measurement Status bits 3–4 | |
| Improper measurement position | `status.improper_position` | Measurement Status bit 5 | |

The LOINC codes are those of the HL7 FHIR blood pressure profile (panel 85354-9). Home
Assistant has no device class for blood pressure, so the sensors have a unit and
`state_class: measurement` for long-term statistics, but no device class. Status flags are
binary sensors of class `problem`.

Home Assistant records a value when it arrives. `measured_at` carries the time from the
monitor's clock, in the receiver's time zone.

## Topics

| Topic | Content |
|:---|:---|
| `homeassistant/device/sphygmo_<serial>_<user>/config` | discovery, retained |
| `sphygmo/sphygmo_<serial>_<user>/state` | the latest reading as JSON, retained |

The state payload is the JSONL record with every status flag present, `null` where the
monitor says nothing:

```json
{"systolic": 128, "diastolic": 77, "pulse": 65, "mean_arterial": 94,
 "measured_at": "2026-01-02T08:15:00+01:00", "received_at": "2026-01-02T07:15:02+00:00",
 "driver": "transtek_7809", "unit": "mmHg", "user": 1, "device_id": "<serial>",
 "status": {"body_movement": null, "cuff_loose": null, "irregular_pulse": null,
            "pulse_out_of_range": null, "improper_position": null}, "raw": "..."}
```

Readings are health data. Give sphygmo its own broker account, and restrict who can read
`sphygmo/#` if other clients share the broker.
