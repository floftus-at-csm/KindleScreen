from flask import Flask, render_template, jsonify, request, send_file, redirect, url_for
import os
import time
import hashlib
import math
from PIL import Image, ImageDraw, ImageFont
import io
import threading
import shutil
import subprocess
import sqlite3
import json
from datetime import datetime


def _load_font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()

try:
    import paho.mqtt.client as mqtt
    MQTT_AVAILABLE = True
except ImportError:
    MQTT_AVAILABLE = False

app = Flask(__name__)
UPLOAD_FOLDER = 'static/images'
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# Configuration defaults
DEFAULT_CONFIG = {
    "num_screens": 5,
    "orientation": "portrait", # or 'landscape'
    "transition_mode": "instant", # instant, cascade_left, cascade_right, center_out
    "transition_delay": 1.0, # seconds between screens for cascade
    "dither_mode": "grayscale", # grayscale, 1bit_floyd, 1bit_threshold, 1bit_bayer
    "display_mode": "art",         # art | sensor_map | sensor_graph
    "sensor_refresh_s": 10,        # kindle refresh cadence for sensor modes (seconds)
    "sensor_window_s": 3600,       # graph time window (seconds)
    "sensor_metric": "moisture_raw", # moisture_raw | temp_c
}

# Global state
app_config = DEFAULT_CONFIG.copy()

current_state = {
    "type": "image",        # 'image' or 'folder'
    "path": "default.png",  # filename or foldername
    "updated_at": 0,
    "start_time": 0,        # For animations
    "frame_duration": 5.0,  # Seconds per frame in folder mode
}

previous_state = current_state.copy()

def get_hash(state, screen_id):
    """Generates a hash representing the current frame for a specific screen."""
    # Logic to determine if we are in a transition
    active_state = state
    
    elapsed_since_update = time.time() - state['updated_at']
    delay = 0
    
    # Calculate delay based on transition mode
    if app_config['transition_mode'] == 'cascade_right': # 0 -> N
        delay = screen_id * app_config['transition_delay']
    elif app_config['transition_mode'] == 'cascade_left': # N -> 0
        delay = (app_config['num_screens'] - 1 - screen_id) * app_config['transition_delay']
    elif app_config['transition_mode'] == 'center_out':
        center = (app_config['num_screens'] - 1) / 2
        dist = abs(screen_id - center)
        delay = dist * app_config['transition_delay']
    
    if elapsed_since_update < delay:
        active_state = previous_state

    base = f"{active_state['type']}:{active_state['path']}:{screen_id}"
    
    if active_state['type'] == 'folder':
        # Calculate frame index
        # We use state['start_time'] but offset by delay if we want the animation to start later on that screen?
        # Or do we want them to be in sync but just start showing the sequence later?
        # Usually for 'folder' (animation), we want them synchronized in time (frame 1 at same time), 
        # or cascaded? 
        # Requirement: "sequencing animations" -> "cascading down". 
        # This implies the START of the animation is cascaded.
        
        # Adjust effective start time for this screen
        effective_start = active_state['start_time'] + delay
        frame_index = get_current_frame_index(active_state, effective_start)
        base += f":{frame_index}"
    else:
        base += f":{active_state['updated_at']}"
        
    return hashlib.md5(base.encode()).hexdigest(), active_state

def get_sorted_images(folder_path):
    try:
        files = [f for f in os.listdir(folder_path) if f.lower().endswith(('.png', '.jpg', '.jpeg'))]
        return sorted(files)
    except FileNotFoundError:
        return []

def get_current_frame_index(state, start_time_override=None):
    full_path = os.path.join(app.config['UPLOAD_FOLDER'], state['path'])
    images = get_sorted_images(full_path)
    if not images:
        return 0
    
    t_start = start_time_override if start_time_override else state['start_time']
    elapsed = time.time() - t_start
    if elapsed < 0: elapsed = 0 # Not started yet for this screen
    
    current_idx = int(elapsed // state['frame_duration']) % len(images)
    return current_idx

def get_current_image_path(state, screen_id=0):
    """Returns absolute path to the current source image. 
       Now accounts for screen_id specific timing effectively via state passed in."""
    
    # Note: The state passed here should be the 'active_state' returned by get_hash logic
    # But get_render calls this directly. We need to reproduce the logic or pass it.
    
    if state['type'] == 'folder':
        full_dir = os.path.join(app.config['UPLOAD_FOLDER'], state['path'])
        images = get_sorted_images(full_dir)
        if not images:
            return None
            
        # We need to know the effective start time again to pick the right frame
        # Duplicate logic from get_hash for simplicity or refactor.
        # Let's perform the delay calc here too:
        elapsed_since_update = time.time() - state['updated_at'] # wait, this assumes 'state' is the global current_state?
        # If we are rendering 'previous_state', the timing for that might be old... 
        # Actually if get_hash returned previous_state, we just want to show that. 
        # If previous_state was a folder, we continue its animation? 
        # Simplification: If rendering previous state, just render it based on its original start time.
        
        # But wait, get_render needs to know WHICH state to render.
        pass
        
    return os.path.join(app.config['UPLOAD_FOLDER'], state['path'])


@app.route('/')
def index():
    # List files and folders
    items = []
    root = app.config['UPLOAD_FOLDER']
    for entry in os.listdir(root):
        if entry.startswith('.'): continue
        path = os.path.join(root, entry)
        if os.path.isdir(path):
            count = len(get_sorted_images(path))
            if count > 0:
                items.append({"type": "folder", "name": entry, "count": count})
        elif entry.lower().endswith(('.png', '.jpg', '.jpeg')):
             items.append({"type": "image", "name": entry})
             
    items.sort(key=lambda x: (x['type'] != 'folder', x['name']))
    return render_template('index.html', items=items, current=current_state, config=app_config)

@app.route('/api/status')
def get_status():
    screen_id = int(request.args.get('id', 0))
    mode = app_config.get('display_mode', 'art')
    if mode in ('sensor_map', 'sensor_graph'):
        refresh = max(1, int(app_config.get('sensor_refresh_s', 10)))
        bucket = int(time.time() // refresh)
        parts = [
            mode, str(screen_id), str(bucket),
            str(app_config.get('num_screens')),
            str(app_config.get('orientation')),
            str(app_config.get('sensor_window_s')),
            str(app_config.get('sensor_metric')),
            str(app_config.get('dither_mode')),
        ]
        if mode == 'sensor_graph':
            loc = get_assigned_sensor_for_screen(screen_id)
            parts.append((loc or {}).get('device_id', 'none'))
        h = hashlib.md5(':'.join(parts).encode()).hexdigest()
        return jsonify({"hash": h, "updated_at": time.time()})
    hash_val, _ = get_hash(current_state, screen_id)
    return jsonify({
        "hash": hash_val,
        "updated_at": current_state['updated_at']
    })

@app.route('/api/render')
def get_render():
    screen_id = int(request.args.get('id', 0))
    print(f"Request for Render: Screen ID {screen_id} from {request.remote_addr}")

    mode = app_config.get('display_mode', 'art')
    if mode in ('sensor_map', 'sensor_graph'):
        num_screens = int(app_config.get('num_screens', 5))
        orientation = app_config.get('orientation', 'portrait')
        try:
            if mode == 'sensor_graph':
                img = render_sensor_graph_for_screen(screen_id, orientation)
            else:
                img = render_sensor_map_for_screen(screen_id, num_screens, orientation)
            img = _apply_dither(img, app_config.get('dither_mode', 'grayscale'))
            buf = io.BytesIO()
            img.save(buf, 'PNG')
            buf.seek(0)
            return send_file(buf, mimetype='image/png')
        except Exception as e:
            print(f"[render sensor/{mode}] {e}")
            return str(e), 500

    # Determine which state corresponds to this screen right now
    _, active_state = get_hash(current_state, screen_id)
    
    source_path = ""
    
    if active_state['type'] == 'folder':
        full_dir = os.path.join(app.config['UPLOAD_FOLDER'], active_state['path'])
        images = get_sorted_images(full_dir)
        if not images:
            return "Empty folder", 404
            
        # Calc delay again to get right frame
        delay = 0
        # If this is the NEW state, apply delay. If it's OLD state (previous), minimal delay logic applies?
        # Actually if we fell back to previous_state, it means we haven't started new one.
        # previous_state logic:
        if active_state == current_state:
             if app_config['transition_mode'] == 'cascade_right':
                delay = screen_id * app_config['transition_delay']
             elif app_config['transition_mode'] == 'cascade_left':
                delay = (app_config['num_screens'] - 1 - screen_id) * app_config['transition_delay']
             elif app_config['transition_mode'] == 'center_out':
                center = (app_config['num_screens'] - 1) / 2
                dist = abs(screen_id - center)
                delay = dist * app_config['transition_delay']

        effective_start = active_state['start_time'] + delay
        idx = get_current_frame_index(active_state, effective_start)
        source_path = os.path.join(full_dir, images[idx])
    else:
        source_path = os.path.join(app.config['UPLOAD_FOLDER'], active_state['path'])

    if not source_path or not os.path.exists(source_path):
        return "Image not found", 404
        
    try:
        img = Image.open(source_path)
        
        # Calculate crop details based on Config
        orientation = app_config.get('orientation', 'portrait')
        num_screens = int(app_config.get('num_screens', 3))
        
        # Screen physical dims
        KINDLE_W = 600
        KINDLE_H = 800
        
        if orientation == 'landscape':
            # Side-by-Side (Horizontal Row)
            # Image spans Across width: (600 * N) x 800
            total_w = KINDLE_W * num_screens
            total_h = KINDLE_H
            
            # Crop window for this screen
            left = screen_id * KINDLE_W
            top = 0
            right = left + KINDLE_W
            bottom = KINDLE_H
            
            target_size = (KINDLE_W, KINDLE_H)
            
        else: # portrait
            # Vertical Stack
            # Image spans Vertically: 800 x (600 * N)
            # Stacked on top of each other.
            
            chunk_w = KINDLE_H # 800
            chunk_h = KINDLE_W # 600
            
            total_w = chunk_w
            total_h = chunk_h * num_screens
            
            # Vertical stack: screen_id 0 is top
            left = 0
            top = screen_id * chunk_h
            right = chunk_w
            bottom = top + chunk_h
            
            target_size = (chunk_w, chunk_h)

        # Force resize to fit configuration (Splits image across ALL screens)
        # This ensures the image is split across the number of screens configured
        resize_filter = Image.Resampling.LANCZOS if hasattr(Image, 'Resampling') else Image.LANCZOS
        img = img.resize((total_w, total_h), resize_filter)
        
        # Create canvas of target size (the chunk size)
        canvas = Image.new('L', target_size, 255)
        
        # Crop from resized source
        src_crop = img.crop((left, top, right, bottom))
        canvas.paste(src_crop, (0, 0))
            
        final_img = canvas
        
        if orientation == 'portrait':
            # Rotate for display on portrait device (which is physically landscape/wide in the stack)
            # User requested 180 rotation adjustment.
            final_img = final_img.rotate(90, expand=True) 
            # 800x600 -> 600x800
            # Verify sizing: 800x600 rotated 90 deg becomes 600x800. Correct.

        dither_mode = app_config.get('dither_mode', 'grayscale')
        
        if dither_mode == '1bit_floyd':
             final_img = final_img.convert('1', dither=Image.Dither.FLOYDSTEINBERG)
        elif dither_mode == '1bit_threshold':
             final_img = final_img.convert('1', dither=Image.Dither.NONE)
        # Adding Bayer support manually since older Pillow might not have Image.Dither.ORDERED readily exposed/configurable
        # But for now let's just use these two common ones.
        else:
             final_img = final_img.convert('L')
             
        img_io = io.BytesIO()
        final_img.save(img_io, 'PNG')
        img_io.seek(0)
        
        return send_file(img_io, mimetype='image/png')
        
    except Exception as e:
        print(e)
        return str(e), 500

@app.route('/api/config', methods=['POST'])
def update_config():
    global app_config
    data = request.json
    for key in DEFAULT_CONFIG:
        if key in data:
            app_config[key] = data[key]
    # Trigger refresh
    global current_state
    current_state['updated_at'] = time.time() # Force update
    return jsonify({"status": "ok", "config": app_config})

@app.route('/api/set', methods=['POST'])
def set_current():
    global previous_state
    data = request.json
    path = data.get('path')
    type_ = data.get('type')
    
    if path and type_:
        # Save current as previous
        previous_state = current_state.copy()
        
        current_state['path'] = path
        current_state['type'] = type_
        current_state['updated_at'] = time.time()
        current_state['start_time'] = time.time()
        
        if 'duration' in data:
            current_state['frame_duration'] = float(data['duration'])
            
        return jsonify({"status": "ok", "current": current_state})
    return jsonify({"status": "error"}), 400

@app.route('/delete', methods=['POST'])
def delete_item():
    path = request.form.get('path')
    type_ = request.form.get('type')
    full_path = os.path.join(app.config['UPLOAD_FOLDER'], path)
    
    if os.path.exists(full_path):
        if type_ == 'folder':
            shutil.rmtree(full_path)
        else:
            os.remove(full_path)
    
    return redirect(url_for('index'))

@app.route('/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        return 'No file part'
    file = request.files['file']
    if file.filename == '':
        return 'No selected file'
    if file:
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], file.filename))
        return redirect(url_for('index'))

@app.route('/upload_video', methods=['POST'])
def upload_video():
    if 'file' not in request.files:
        return 'No file'
    file = request.files['file']
    name = request.form.get('name') or file.filename.split('.')[0]
    
    if file:
        # Save temp video
        video_path = os.path.join(app.config['UPLOAD_FOLDER'], file.filename)
        file.save(video_path)
        
        # Create output folder
        out_folder = os.path.join(app.config['UPLOAD_FOLDER'], name)
        os.makedirs(out_folder, exist_ok=True)
        
        # Extract 1 frame per second via ffmpeg
        out_pattern = os.path.join(out_folder, "frame_%04d.jpg")
        subprocess.run(
            ["ffmpeg", "-y", "-i", video_path, "-vf", "fps=1",
             "-start_number", "0", out_pattern],
            check=True,
        )
        os.remove(video_path)
        
    return redirect(url_for('index'))

@app.route('/create_folder', methods=['POST'])
def create_folder():
    name = request.form.get('name')
    if name:
        os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], name), exist_ok=True)
    return redirect(url_for('index'))

@app.route('/upload_to_folder/<foldername>', methods=['POST'])
def upload_to_folder(foldername):
    if 'file' not in request.files:
        return 'No file'
    file = request.files['file']
    if file:
        save_path = os.path.join(app.config['UPLOAD_FOLDER'], foldername, file.filename)
        file.save(save_path)
    return redirect(url_for('index'))

# ============================================================
# Sensor data: SQLite storage + MQTT + HTTP ingest
# ============================================================

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sensors.db')
SITE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'site.geojson')
_db_lock = threading.Lock()

MQTT_HOST = os.environ.get('MQTT_HOST', '127.0.0.1')
MQTT_PORT = int(os.environ.get('MQTT_PORT', '1883'))
MQTT_TOPIC = 'sensors/+/readings'


def init_sensor_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute('''
            CREATE TABLE IF NOT EXISTS readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT NOT NULL,
                device_timestamp TEXT,
                moisture_raw INTEGER,
                temp_c REAL,
                received_at TEXT NOT NULL
            )
        ''')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_readings_received ON readings(received_at DESC)')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_readings_device ON readings(device_id, id DESC)')
        conn.execute('''
            CREATE TABLE IF NOT EXISTS sensor_locations (
                device_id TEXT PRIMARY KEY,
                display_name TEXT,
                lat REAL NOT NULL,
                lon REAL NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        ''')


def load_site_geojson():
    if not os.path.exists(SITE_PATH):
        return {"type": "FeatureCollection", "features": []}
    try:
        with open(SITE_PATH, 'r') as f:
            return json.load(f)
    except Exception as e:
        print(f"[site] failed to read {SITE_PATH}: {e}")
        return {"type": "FeatureCollection", "features": []}


def save_site_geojson(data):
    with open(SITE_PATH, 'w') as f:
        json.dump(data, f, indent=2)


def list_sensor_locations():
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        locs = conn.execute(
            'SELECT device_id, display_name, lat, lon FROM sensor_locations ORDER BY device_id'
        ).fetchall()
        latest = conn.execute('''
            SELECT r.device_id, r.moisture_raw, r.temp_c, r.device_timestamp, r.received_at
            FROM readings r
            JOIN (SELECT device_id, MAX(id) AS max_id FROM readings GROUP BY device_id) m
              ON r.id = m.max_id
        ''').fetchall()
        latest_by = {r['device_id']: dict(r) for r in latest}
        out = []
        for row in locs:
            d = dict(row)
            d['latest'] = latest_by.get(d['device_id'])
            out.append(d)
        return out


def get_reading_history(device_id, window_s):
    cutoff = datetime.utcnow().timestamp() - float(window_s)
    cutoff_iso = datetime.utcfromtimestamp(cutoff).isoformat(timespec='seconds') + 'Z'
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            'SELECT moisture_raw, temp_c, received_at FROM readings '
            'WHERE device_id = ? AND received_at >= ? ORDER BY id ASC',
            (device_id, cutoff_iso),
        ).fetchall()
        return [dict(r) for r in rows]


def get_assigned_sensor_for_screen(screen_id):
    locs = list_sensor_locations()
    if not locs:
        return None
    return locs[screen_id % len(locs)]


def store_reading(device_id, payload, source):
    received_at = datetime.utcnow().isoformat(timespec='seconds') + 'Z'
    moisture = payload.get('moisture_raw')
    temp = payload.get('temp_c')
    ts = payload.get('timestamp')
    with _db_lock:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute(
                'INSERT INTO readings (device_id, device_timestamp, moisture_raw, temp_c, received_at) VALUES (?, ?, ?, ?, ?)',
                (device_id, ts, moisture, temp, received_at),
            )
    print(f"[sensor/{source}] {device_id}: moisture={moisture} temp_c={temp}")


def _on_mqtt_connect(client, userdata, flags, rc):
    if rc == 0:
        print(f"[mqtt] connected to {MQTT_HOST}:{MQTT_PORT}, subscribing to {MQTT_TOPIC}")
        client.subscribe(MQTT_TOPIC)
    else:
        print(f"[mqtt] connect failed rc={rc}")


def _on_mqtt_message(client, userdata, msg):
    try:
        payload = json.loads(msg.payload.decode('utf-8'))
        parts = msg.topic.split('/')
        device_id = parts[1] if len(parts) >= 2 else payload.get('device_id', 'unknown')
        store_reading(device_id, payload, source='mqtt')
    except Exception as e:
        print(f"[mqtt] bad message on {msg.topic}: {e}")


def start_mqtt_subscriber():
    if not MQTT_AVAILABLE:
        print("[mqtt] paho-mqtt not installed; HTTP fallback still accepts /api/sensors")
        return
    client = mqtt.Client()
    client.on_connect = _on_mqtt_connect
    client.on_message = _on_mqtt_message

    def _run():
        while True:
            try:
                client.connect(MQTT_HOST, MQTT_PORT, 60)
                client.loop_forever()
            except Exception as e:
                print(f"[mqtt] subscriber error: {e} — retrying in 5s")
                time.sleep(5)

    threading.Thread(target=_run, daemon=True).start()


@app.route('/api/sensors', methods=['POST'])
def ingest_sensor_http():
    data = request.get_json(silent=True) or {}
    device_id = data.get('device_id', 'unknown')
    store_reading(device_id, data, source='http')
    return jsonify({"status": "ok"})


@app.route('/api/sensors/latest')
def sensors_latest():
    device_id = request.args.get('device_id')
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        if device_id:
            row = conn.execute(
                'SELECT * FROM readings WHERE device_id = ? ORDER BY id DESC LIMIT 1',
                (device_id,),
            ).fetchone()
            return jsonify(dict(row) if row else {})
        rows = conn.execute('''
            SELECT r.* FROM readings r
            JOIN (SELECT device_id, MAX(id) AS max_id FROM readings GROUP BY device_id) m
            ON r.id = m.max_id
            ORDER BY r.device_id
        ''').fetchall()
        return jsonify([dict(r) for r in rows])


@app.route('/api/site', methods=['GET'])
def api_site_get():
    return jsonify(load_site_geojson())


@app.route('/api/site', methods=['POST'])
def api_site_post():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or data.get('type') not in ('FeatureCollection', 'Feature'):
        return jsonify({"status": "error", "error": "expected GeoJSON FeatureCollection or Feature"}), 400
    save_site_geojson(data)
    return jsonify({"status": "ok"})


@app.route('/api/sensors/locations', methods=['GET'])
def api_sensors_locations_get():
    return jsonify(list_sensor_locations())


@app.route('/api/sensors/locations', methods=['POST'])
def api_sensors_locations_post():
    data = request.get_json(silent=True) or {}
    device_id = (data.get('device_id') or '').strip()
    try:
        lat = float(data['lat'])
        lon = float(data['lon'])
    except (KeyError, TypeError, ValueError):
        return jsonify({"status": "error", "error": "lat/lon required"}), 400
    if not device_id:
        return jsonify({"status": "error", "error": "device_id required"}), 400
    name = (data.get('display_name') or device_id).strip()
    now = datetime.utcnow().isoformat(timespec='seconds') + 'Z'
    with _db_lock:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute('''
                INSERT INTO sensor_locations (device_id, display_name, lat, lon, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(device_id) DO UPDATE SET
                    display_name=excluded.display_name,
                    lat=excluded.lat,
                    lon=excluded.lon,
                    updated_at=excluded.updated_at
            ''', (device_id, name, lat, lon, now, now))
    return jsonify({"status": "ok"})


@app.route('/api/sensors/locations', methods=['DELETE'])
def api_sensors_locations_delete():
    device_id = (request.args.get('device_id') or '').strip()
    if not device_id:
        return jsonify({"status": "error", "error": "device_id required"}), 400
    with _db_lock:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute('DELETE FROM sensor_locations WHERE device_id = ?', (device_id,))
    return jsonify({"status": "ok"})


@app.route('/api/sensors/devices')
def api_sensor_devices():
    """Distinct device_ids seen in readings — helps populate the 'add sensor' UI."""
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            'SELECT device_id, COUNT(*) AS n, MAX(received_at) AS last_seen '
            'FROM readings GROUP BY device_id ORDER BY last_seen DESC'
        ).fetchall()
        return jsonify([{"device_id": r[0], "count": r[1], "last_seen": r[2]} for r in rows])


@app.route('/api/sensors/history')
def sensors_history():
    device_id = request.args.get('device_id')
    limit = max(1, min(int(request.args.get('limit', 100)), 1000))
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        if device_id:
            rows = conn.execute(
                'SELECT * FROM readings WHERE device_id = ? ORDER BY id DESC LIMIT ?',
                (device_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                'SELECT * FROM readings ORDER BY id DESC LIMIT ?',
                (limit,),
            ).fetchall()
        return jsonify([dict(r) for r in rows])


# ============================================================
# Sensor-mode rendering (map + per-sensor time-series) for Kindles
# ============================================================

def _compute_site_bbox(geojson, locs, pad=0.1):
    lons, lats = [], []

    def _walk(coords, depth):
        if depth == 0:
            lons.append(coords[0])
            lats.append(coords[1])
        else:
            for c in coords:
                _walk(c, depth - 1)

    for feat in (geojson or {}).get('features', []):
        geom = feat.get('geometry', {}) or {}
        gtype = geom.get('type')
        coords = geom.get('coordinates', [])
        depth = {'Point': 0, 'LineString': 1, 'Polygon': 2, 'MultiPolygon': 3}.get(gtype)
        if depth is None or not coords:
            continue
        _walk(coords, depth)
    for loc in locs or []:
        lons.append(loc['lon']); lats.append(loc['lat'])
    if not lons:
        return None
    min_lon, max_lon = min(lons), max(lons)
    min_lat, max_lat = min(lats), max(lats)
    dlon = (max_lon - min_lon) or 1e-4
    dlat = (max_lat - min_lat) or 1e-4
    return {
        'min_lon': min_lon - dlon * pad, 'max_lon': max_lon + dlon * pad,
        'min_lat': min_lat - dlat * pad, 'max_lat': max_lat + dlat * pad,
    }


def _project_lonlat(lon, lat, bbox, cw, ch):
    dlon = bbox['max_lon'] - bbox['min_lon']
    dlat = bbox['max_lat'] - bbox['min_lat']
    lat_mid = (bbox['min_lat'] + bbox['max_lat']) / 2
    lon_stretch = max(0.1, math.cos(math.radians(lat_mid)))
    eff_dlon = dlon * lon_stretch
    scale = min(cw / eff_dlon, ch / dlat)
    pw = eff_dlon * scale
    ph = dlat * scale
    dx = (cw - pw) / 2
    dy = (ch - ph) / 2
    x = dx + (lon - bbox['min_lon']) * lon_stretch * scale
    y = ch - dy - (lat - bbox['min_lat']) * scale
    return x, y


def _iter_polygons(geojson):
    for feat in (geojson or {}).get('features', []):
        geom = feat.get('geometry', {}) or {}
        gtype = geom.get('type')
        coords = geom.get('coordinates', [])
        if gtype == 'Polygon':
            yield coords
        elif gtype == 'MultiPolygon':
            for p in coords:
                yield p


def render_sensor_map_source(num_screens, orientation):
    # Content is always drawn onto a tall 800 × (600*N) canvas so the site polygon
    # fills the long axis of the array. In landscape config (Kindles in a horizontal
    # row), rotate the finished content 90° CCW so it spans the row; in portrait
    # config it's already aligned with the vertical stack.
    content_w, content_h = 800, 600 * num_screens
    img = Image.new('L', (content_w, content_h), 245)
    draw = ImageDraw.Draw(img)

    geojson = load_site_geojson()
    locs = list_sensor_locations()
    bbox = _compute_site_bbox(geojson, locs, pad=0.1)

    title_font = _load_font(48)
    label_font = _load_font(28)
    val_font = _load_font(44)

    if bbox is not None:
        for poly in _iter_polygons(geojson):
            for ring in poly:
                pts = [_project_lonlat(pt[0], pt[1], bbox, content_w, content_h) for pt in ring]
                if len(pts) >= 3:
                    draw.polygon(pts, fill=225)
                    for i in range(len(pts) - 1):
                        draw.line([pts[i], pts[i + 1]], fill=20, width=3)

        metric = app_config.get('sensor_metric', 'moisture_raw')
        for loc in locs:
            x, y = _project_lonlat(loc['lon'], loc['lat'], bbox, content_w, content_h)
            r = 16
            draw.ellipse((x - r - 5, y - r - 5, x + r + 5, y + r + 5), fill=255, outline=0, width=2)
            draw.ellipse((x - r, y - r, x + r, y + r), fill=0)
            name = loc.get('display_name') or loc['device_id']
            latest = loc.get('latest') or {}
            if metric == 'temp_c' and latest.get('temp_c') is not None:
                val_str = f"{latest['temp_c']:.1f}C"
            elif latest.get('moisture_raw') is not None:
                val_str = str(latest['moisture_raw'])
            else:
                val_str = "--"
            draw.text((x + r + 10, y - 22), name, fill=30, font=label_font)
            draw.text((x + r + 10, y + 6), val_str, fill=0, font=val_font)
    else:
        draw.text((30, 30), "NO SITE GEOMETRY", fill=40, font=title_font)
        draw.text((30, 90), "POST a GeoJSON FeatureCollection to /api/site", fill=90, font=label_font)

    if orientation == 'landscape':
        img = img.rotate(90, expand=True)  # 800×(600N) → (600N)×800

    # Header strip sits on the final canvas so text reads naturally in both orientations.
    final_w, final_h = img.size
    header_draw = ImageDraw.Draw(img)
    header_draw.rectangle((0, 0, final_w, 48), fill=30)
    hdr_font = _load_font(28)
    ts = datetime.now().strftime('%H:%M:%S')
    n = len(locs)
    header_draw.text((12, 10), f"SENSOR MAP  |  {n} PINS  |  {ts}", fill=240, font=hdr_font)
    return img


def render_sensor_map_for_screen(screen_id, num_screens, orientation):
    source = render_sensor_map_source(num_screens, orientation)
    if orientation == 'landscape':
        return source.crop((screen_id * 600, 0, (screen_id + 1) * 600, 800))
    chunk = source.crop((0, screen_id * 600, 800, (screen_id + 1) * 600))
    return chunk.rotate(90, expand=True)


def _draw_graph(img, screen_id, layout):
    """Draw a sensor graph onto `img`. layout is 'landscape' (800x600 content, title+value side-by-side)
    or 'portrait' (600x800 content, title+value stacked)."""
    cw, ch = img.size
    draw = ImageDraw.Draw(img)

    def _measure_w(text, font):
        try:
            return draw.textlength(text, font=font)
        except AttributeError:
            bbox = draw.textbbox((0, 0), text, font=font)
            return bbox[2] - bbox[0]

    def _fit_font(text, max_w, start_size, min_size):
        size = start_size
        while size > min_size:
            f = _load_font(size)
            if _measure_w(text, f) <= max_w:
                return f
            size -= 4
        return _load_font(min_size)

    title_font = _load_font(40 if layout == 'landscape' else 34)
    small_font = _load_font(22)
    meta_font = _load_font(20)
    MARGIN = 22

    loc = get_assigned_sensor_for_screen(screen_id)
    if loc is None:
        draw.text((MARGIN, MARGIN), "NO SENSOR ASSIGNED", fill=30, font=title_font)
        draw.text((MARGIN, MARGIN + 60),
                  f"Screen {screen_id} — add a pin in the web UI.",
                  fill=80, font=small_font)
        return

    metric = app_config.get('sensor_metric', 'moisture_raw')
    window_s = int(app_config.get('sensor_window_s', 3600))
    history = get_reading_history(loc['device_id'], window_s)

    name = (loc.get('display_name') or loc['device_id']).upper()
    latest = loc.get('latest') or {}
    if metric == 'temp_c':
        v = latest.get('temp_c')
        val_str = f"{v:.1f}C" if v is not None else "--"
    else:
        v = latest.get('moisture_raw')
        val_str = str(v) if v is not None else "--"
    meta_str = f"ID: {loc['device_id']}  WINDOW: {window_s // 60}m  METRIC: {metric}"

    if layout == 'landscape':
        # 800x600: title top-left, value big on the right
        draw.text((MARGIN, 12), name, fill=10, font=title_font)
        draw.text((MARGIN, 58), meta_str, fill=90, font=meta_font)
        name_w = _measure_w(name, title_font)
        val_budget = cw - (MARGIN + name_w + 24) - MARGIN
        big_font = _fit_font(val_str, max(80, val_budget), start_size=88, min_size=36)
        val_w = _measure_w(val_str, big_font)
        draw.text((cw - val_w - MARGIN, 8), val_str, fill=0, font=big_font)
        chart_top = 118
    else:
        # 600x800: stack title, value, chart vertically
        title_font = _fit_font(name, cw - 2 * MARGIN, start_size=40, min_size=24)
        draw.text((MARGIN, 14), name, fill=10, font=title_font)
        draw.text((MARGIN, 60), meta_str, fill=90, font=meta_font)
        big_font = _fit_font(val_str, cw - 2 * MARGIN, start_size=140, min_size=48)
        val_w = _measure_w(val_str, big_font)
        # Center the big value horizontally
        draw.text(((cw - val_w) / 2, 96), val_str, fill=0, font=big_font)
        chart_top = 260

    left = MARGIN + 40
    right = cw - MARGIN
    top = chart_top
    bottom = ch - 44
    draw.rectangle((left, top, right, bottom), outline=60, width=2)

    pts = []
    for row in history:
        val = row.get(metric)
        ts = row.get('received_at')
        if val is None or not ts:
            continue
        try:
            t = datetime.fromisoformat(ts.replace('Z', '+00:00')).timestamp()
        except Exception:
            continue
        pts.append((t, float(val)))

    if len(pts) < 2:
        draw.text((left + 20, (top + bottom) // 2 - 12),
                  "collecting data...", fill=100, font=small_font)
    else:
        t0 = pts[0][0]
        t1 = pts[-1][0]
        dt = max(1.0, t1 - t0)
        ys = [v for _, v in pts]
        vmin, vmax = min(ys), max(ys)
        if vmax - vmin < 1e-6:
            vmax = vmin + 1
        plot_w = right - left
        plot_h = bottom - top
        plotted = [
            (left + (t - t0) / dt * plot_w,
             bottom - (v - vmin) / (vmax - vmin) * plot_h)
            for t, v in pts
        ]
        draw.line(plotted, fill=0, width=3)
        px, py = plotted[-1]
        draw.ellipse((px - 6, py - 6, px + 6, py + 6), fill=0)
        draw.text((MARGIN, top - 4), f"{vmax:.1f}", fill=60, font=small_font)
        draw.text((MARGIN, bottom - 20), f"{vmin:.1f}", fill=60, font=small_font)
        draw.text((left + 6, bottom + 8),
                  f"{len(pts)} samples / {window_s // 60}m",
                  fill=90, font=small_font)

    ts_now = datetime.now().strftime('%H:%M:%S')
    ts_w = _measure_w(ts_now, small_font)
    draw.text((cw - ts_w - MARGIN, ch - 26), ts_now, fill=90, font=small_font)


def render_sensor_graph_for_screen(screen_id, orientation):
    if orientation == 'portrait':
        # Kindles mounted sideways: draw landscape content, rotate to 600x800 for Kindle.
        img = Image.new('L', (800, 600), 250)
        _draw_graph(img, screen_id, layout='landscape')
        return img.rotate(90, expand=True)
    # Landscape config: Kindles upright — native 600x800 portrait layout.
    img = Image.new('L', (600, 800), 250)
    _draw_graph(img, screen_id, layout='portrait')
    return img


def _apply_dither(img, mode):
    if mode == '1bit_floyd':
        return img.convert('1', dither=Image.Dither.FLOYDSTEINBERG)
    if mode == '1bit_threshold':
        return img.convert('1', dither=Image.Dither.NONE)
    return img.convert('L')


init_sensor_db()


if __name__ == '__main__':
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

    if not os.path.exists(os.path.join(app.config['UPLOAD_FOLDER'], 'default.png')):
        # Create a dummy image
        img = Image.new('L', (1800, 800), 200)
        # Draw some text/lines
        from PIL import ImageDraw
        d = ImageDraw.Draw(img)
        d.text((10, 10), "Default Image - 1800x800", fill=0)
        d.line((600, 0, 600, 800), fill=0, width=5)
        d.line((1200, 0, 1200, 800), fill=0, width=5)
        img.save(os.path.join(app.config['UPLOAD_FOLDER'], 'default.png'))

    debug_mode = True
    # Avoid starting the MQTT subscriber twice under the Flask reloader:
    # when debug+reloader is active, only the child process has WERKZEUG_RUN_MAIN=true.
    if not debug_mode or os.environ.get('WERKZEUG_RUN_MAIN') == 'true':
        start_mqtt_subscriber()

    app.run(host='0.0.0.0', port=5005, debug=debug_mode)
