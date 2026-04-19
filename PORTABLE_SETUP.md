# Portable Setup: Running the Controller on an Android Phone

This guide sets up a LineageOS phone as a **self-contained network + controller** so the Kindle art installation works anywhere, without relying on the local Wi-Fi. The phone hosts a Wi-Fi hotspot that the Kindles join, and runs the Flask controller in Termux.

The phone's hotspot gateway IP is stable (typically `192.168.43.1`), so the Kindles only need to be configured once.

---

## Prerequisites

- Android phone running LineageOS
- [Termux](https://f-droid.org/en/packages/com.termux/) installed (from F-Droid — the Play Store version is outdated)
- [Termux:API](https://f-droid.org/en/packages/com.termux.api/) (optional, for wake-lock helpers)
- Jailbroken Kindle 4th gen with KUAL + USBNetwork
- A laptop on the same network (for initial SSH setup only)

---

## 1. Enable SSH into Termux

On the phone, open Termux and run:

```bash
pkg update && pkg upgrade -y
pkg install openssh -y
passwd                    # set a password
sshd                      # start the SSH daemon (port 8022)
whoami                    # note the username
ip addr show wlan0        # note the phone's current IP
```

From your laptop:

```bash
ssh -p 8022 <username>@<phone-ip>
# e.g. ssh -p 8022 192.168.0.6
```

> To auto-start `sshd` when Termux opens, add `sshd` to `~/.bashrc`.

---

## 2. Install the Controller in Termux

Over SSH into the phone:

```bash
pkg install python git ffmpeg libjpeg-turbo -y
pkg install libpng zlib freetype littlecms libtiff libwebp
pkg install mosquitto -y
pip install flask requests Pillow paho-mqtt

# Clone or copy the controller
git clone <your-repo> ~/KindleScreen
cd ~/KindleScreen/solution/controller
```

> Video uploads use `ffmpeg` (installed above) to extract 1 frame/second.
> We deliberately avoid `opencv-python` because it has no Termux wheel and
> building from source on the phone takes hours and usually fails.

Keep Termux alive in the background:

```bash
termux-wake-lock
```

Also disable battery optimization for Termux:
**Settings → Apps → Termux → Battery → Unrestricted**

---

## 3. Configure the Wi-Fi Hotspot

On LineageOS:

1. **Settings → Network & Internet → Hotspot & tethering → Wi-Fi hotspot**
2. Set:
   - **Name (SSID):** e.g. `kindle-net`
   - **Password:** something the Kindles can type
   - **Band:** `2.4 GHz only` (Kindle 4 cannot see 5 GHz)
   - **AP isolation / client isolation:** **OFF** (so devices can reach each other)
3. (Optional) Enable **"Allow Wi-Fi hotspot while connected to Wi-Fi"** if you want internet passthrough. Not required — the controller is fully local.
4. Turn the hotspot on.

### Find the hotspot's gateway IP

In Termux:

```bash
ip addr show | grep -A2 "ap0\|wlan1\|rndis"
```

Look for the `inet` line — typically `192.168.43.1/24`. **This is the IP the Kindles will talk to.**

---

## 4. Connect the Kindles

On each Kindle:

1. **Settings → Wi-Fi → Join `kindle-net`** (the hotspot SSID).
2. Verify it got an IP via the phone: in Termux run `ip neigh` — each connected Kindle appears with its IP and MAC.

Update each Kindle's controller IP:

```bash
# solution/kindle-extension/bin/display_loop.sh
CONTROLLER_IP="192.168.43.1"
```

(This only has to be done **once**, since the hotspot gateway is stable.)

---

## 5. Run the Controller

In Termux (over SSH or directly):

```bash
cd ~/KindleScreen/solution/controller
python server.py
```

From a Kindle (via USBNetwork SSH) or any other device on the hotspot, test:

```bash
ping 192.168.43.1
curl http://192.168.43.1:5005
```

Open the web UI from the phone's browser at `http://localhost:5005`, or from a laptop joined to the hotspot at `http://192.168.43.1:5005`.

> The controller listens on **port 5005**, not 5000.

---

## 6. Sensor Ingest (MQTT Broker)

ESP32 sensor devices publish readings over MQTT on the hotspot. Mosquitto runs on the phone and the Flask controller subscribes to it and stores rows in `controller/sensors.db` (SQLite). If MQTT is unreachable, devices can fall back to `POST http://192.168.43.1:5005/api/sensors`.

### Configure Mosquitto to accept LAN clients

By default Termux's Mosquitto only listens on localhost and rejects anonymous clients. Create a config:

```bash
mkdir -p $PREFIX/etc/mosquitto
cat > $PREFIX/etc/mosquitto/mosquitto.conf <<'EOF'
listener 1883 0.0.0.0
allow_anonymous true
persistence false
EOF
```

Run it (foreground, for testing):

```bash
mosquitto -c $PREFIX/etc/mosquitto/mosquitto.conf -v
```

Or in the background:

```bash
mosquitto -c $PREFIX/etc/mosquitto/mosquitto.conf -d
```

### Topics

ESP32 publishes JSON to `sensors/<device_id>/readings`, e.g. `sensors/sensor_01/readings`:

```json
{"device_id":"sensor_01","timestamp":"2026-04-19 14:22:03","moisture_raw":2145,"temp_c":19.7}
```

### Sensor endpoints (Flask)

- `POST /api/sensors` — HTTP fallback ingest (same JSON shape)
- `GET /api/sensors/latest` — latest reading per device
- `GET /api/sensors/latest?device_id=sensor_01` — latest for one device
- `GET /api/sensors/history?device_id=sensor_01&limit=200` — most recent N rows

Quick sanity check from the phone:

```bash
# publish a fake reading
mosquitto_pub -h 127.0.0.1 -t sensors/sensor_test/readings \
  -m '{"device_id":"sensor_test","moisture_raw":1234,"temp_c":22.5}'

# confirm it landed
curl http://127.0.0.1:5005/api/sensors/latest
```

The web UI's **SENSORS** panel polls `/api/sensors/latest` every 2 seconds.

---

## 7. Testing Checklist

| Check | Command / Action | Expected |
|-------|------------------|----------|
| SSH works | `ssh -p 8022 user@phone-ip` | Termux shell |
| Hotspot up | Toggle in LineageOS settings | Status bar icon |
| Kindle joined | `ip neigh` in Termux | Kindle IP + MAC visible |
| Kindle → phone reachable | `ping 192.168.43.1` from Kindle | Replies |
| Controller reachable | `curl http://192.168.43.1:5005` from Kindle | HTML response |
| Display loop works | Launch from KUAL | Image renders |
| MQTT broker up | `mosquitto_sub -h 127.0.0.1 -t 'sensors/#' -v` in Termux | Stays connected, prints messages |
| Sensor ingest (MQTT) | Publish a test message (see §6) | Row appears via `/api/sensors/latest` |
| Sensor ingest (HTTP) | `curl -X POST -H 'content-type: application/json' -d '{"device_id":"t","moisture_raw":1,"temp_c":2}' http://127.0.0.1:5005/api/sensors` | `{"status":"ok"}` |

---

## Troubleshooting

- **Kindle can't reach the phone** → hotspot has client/AP isolation on. Turn it off in LineageOS hotspot advanced settings.
- **Hotspot keeps dropping** → battery optimization is killing Termux or the hotspot. Unrestrict Termux and keep the phone plugged in.
- **`Pillow` install fails** → install `libjpeg-turbo` and `zlib` via `pkg` first, then `pip install Pillow`.
- **Gateway IP is different** → some ROMs use `192.168.49.1` or similar. Check `ip addr` and update `CONTROLLER_IP` accordingly.
- **Kindle can see hotspot but won't connect** → confirm 2.4 GHz only, and WPA2 (not WPA3).
- **Server unreachable from Kindle but `ping` works** → Flask is bound to `127.0.0.1`. Run with `app.run(host="0.0.0.0", port=5005)`.
- **Video upload fails with `ffmpeg: not found`** → `pkg install ffmpeg` in Termux.
- **ESP32 can't connect to MQTT** → Mosquitto is localhost-only by default. Make sure the config from §6 includes `listener 1883 0.0.0.0` and `allow_anonymous true`, and that you started it with `-c` pointing at that config.
- **No sensor data in the web UI** → check `mosquitto_sub -h 127.0.0.1 -t 'sensors/#' -v` in Termux — if messages arrive but the UI stays empty, the Flask subscriber probably failed to import `paho.mqtt` (check `pip install paho-mqtt`).

---

## Going Further

- **Fixed Kindle IPs:** LineageOS hotspot DHCP leases are not easily reservable. Since only the *gateway* IP matters for the Kindles, this doesn't matter in practice.
- **Auto-start on boot:** use [Termux:Boot](https://f-droid.org/en/packages/com.termux.boot/) to launch `sshd` + the controller when the phone powers on.
- **Internet passthrough:** use mobile data while the hotspot is active, or enable LineageOS's "hotspot while connected to Wi-Fi" option if present.
