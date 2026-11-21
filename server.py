#!/usr/bin/env python3
"""
SPC Dashboard Server — AutoPrecision Manufacturing Pvt. Ltd.
Production-quality server with SQLite, SSE, background simulator.
"""

import os
import sys
import json
import math
import time
import queue
import random
import sqlite3
import threading
from datetime import datetime, date
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

# ── CONFIG ────────────────────────────────────────────────────────────────────
PORT = int(os.environ.get('PORT', 3001))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PUBLIC_DIR = os.path.join(BASE_DIR, 'public')
DB_PATH = os.path.join(BASE_DIR, 'spc_data.db')

MACHINES = {
    'GRD-01': {
        'nominal': 50.000, 'sigma': 0.010, 'drift': 0.002,
        'usl': 50.050, 'lsl': 49.950,
        'part': 'Bearing Outer Race', 'part_no': 'SCL-BR-001'
    },
    'GRD-02': {
        'nominal': 50.010, 'sigma': 0.013, 'drift': 0.005,
        'usl': 50.050, 'lsl': 49.950,
        'part': 'Valve Housing', 'part_no': 'SCL-VH-002'
    },
    'GRD-03': {
        'nominal': 50.015, 'sigma': 0.016, 'drift': 0.008,
        'usl': 50.050, 'lsl': 49.950,
        'part': 'Camshaft Bearing', 'part_no': 'SCL-CB-003'
    },
}

# ── SSE REGISTRY ──────────────────────────────────────────────────────────────
sse_lock = threading.Lock()
sse_clients = {m: [] for m in MACHINES}  # machine_id -> list of queues

# ── HELPERS ───────────────────────────────────────────────────────────────────

def gauss(mu, sigma):
    """Box-Muller transform — no scipy needed."""
    while True:
        u1 = random.random()
        u2 = random.random()
        if u1 > 0.0:
            break
    z = math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)
    return mu + sigma * z


def current_shift():
    h = datetime.now().hour
    if 6 <= h < 14:
        return 'A'
    elif 14 <= h < 22:
        return 'B'
    else:
        return 'C'


def today_str():
    return date.today().isoformat()


# ── DATABASE ──────────────────────────────────────────────────────────────────

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS readings (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            machine_id  TEXT    NOT NULL,
            value       REAL    NOT NULL,
            status      TEXT    NOT NULL,   -- 'pass' | 'ng'
            shift       TEXT    NOT NULL,
            reading_date TEXT   NOT NULL,
            ts          TEXT    NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_readings_machine ON readings(machine_id);
        CREATE INDEX IF NOT EXISTS idx_readings_date    ON readings(reading_date);

        CREATE TABLE IF NOT EXISTS alerts (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            machine_id  TEXT    NOT NULL,
            severity    TEXT    NOT NULL,   -- 'critical' | 'warning' | 'info'
            message     TEXT    NOT NULL,
            acknowledged INTEGER NOT NULL DEFAULT 0,
            ts          TEXT    NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_alerts_machine ON alerts(machine_id);
    """)
    conn.commit()

    # Pre-populate 25 readings per machine if DB is empty
    for machine_id, cfg in MACHINES.items():
        row = conn.execute(
            "SELECT COUNT(*) as cnt FROM readings WHERE machine_id=?", (machine_id,)
        ).fetchone()
        if row['cnt'] == 0:
            _seed_readings(conn, machine_id, cfg, 25)

    conn.commit()
    conn.close()


def _seed_readings(conn, machine_id, cfg, n):
    """Insert n historical readings spread across today's shifts."""
    now = datetime.now()
    shifts = ['A', 'B', 'C']
    today = today_str()
    for i in range(n):
        # Simulate slight drift over time
        drift_factor = (i / max(n - 1, 1)) * cfg['drift']
        val = gauss(cfg['nominal'] + drift_factor, cfg['sigma'])
        val = round(val, 5)
        status = 'ng' if (val > cfg['usl'] or val < cfg['lsl']) else 'pass'
        shift = shifts[i % 3]
        ts = now.strftime('%Y-%m-%dT%H:%M:%S')
        conn.execute(
            "INSERT INTO readings (machine_id, value, status, shift, reading_date, ts) VALUES (?,?,?,?,?,?)",
            (machine_id, val, status, shift, today, ts)
        )
        if status == 'ng':
            conn.execute(
                "INSERT INTO alerts (machine_id, severity, message, ts) VALUES (?,?,?,?)",
                (machine_id, 'critical',
                 f"NG part detected on {machine_id}: value={val:.5f} (USL={cfg['usl']}, LSL={cfg['lsl']})", ts)
            )


def insert_reading(machine_id, val, status, shift):
    conn = get_db()
    today = today_str()
    ts = datetime.now().strftime('%Y-%m-%dT%H:%M:%S')
    cur = conn.execute(
        "INSERT INTO readings (machine_id, value, status, shift, reading_date, ts) VALUES (?,?,?,?,?,?)",
        (machine_id, val, status, shift, today, ts)
    )
    row_id = cur.lastrowid
    conn.commit()
    conn.close()
    return {'id': row_id, 'machine_id': machine_id, 'value': val,
            'status': status, 'shift': shift, 'reading_date': today, 'ts': ts}


def insert_alert(machine_id, severity, message):
    conn = get_db()
    ts = datetime.now().strftime('%Y-%m-%dT%H:%M:%S')
    cur = conn.execute(
        "INSERT INTO alerts (machine_id, severity, message, ts) VALUES (?,?,?,?)",
        (machine_id, severity, message, ts)
    )
    row_id = cur.lastrowid
    conn.commit()
    conn.close()
    return {'id': row_id, 'machine_id': machine_id, 'severity': severity,
            'message': message, 'acknowledged': 0, 'ts': ts}


def get_readings(machine_id, shift=None, reading_date=None):
    conn = get_db()
    query = "SELECT * FROM readings WHERE machine_id=?"
    params = [machine_id]
    if shift and shift != 'all':
        query += " AND shift=?"
        params.append(shift)
    if reading_date:
        query += " AND reading_date=?"
        params.append(reading_date)
    query += " ORDER BY id ASC LIMIT 200"
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_alerts(limit=50):
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM alerts ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def ack_alert(alert_id):
    conn = get_db()
    conn.execute("UPDATE alerts SET acknowledged=1 WHERE id=?", (alert_id,))
    conn.commit()
    conn.close()


def get_machine_summary(machine_id):
    conn = get_db()
    today = today_str()
    row = conn.execute(
        """SELECT COUNT(*) as total,
                  SUM(CASE WHEN status='ng' THEN 1 ELSE 0 END) as ng,
                  SUM(CASE WHEN status='pass' THEN 1 ELSE 0 END) as pass_cnt
           FROM readings WHERE machine_id=? AND reading_date=?""",
        (machine_id, today)
    ).fetchone()
    # Fetch last 30 readings for Cpk estimate
    vals = [r['value'] for r in conn.execute(
        "SELECT value FROM readings WHERE machine_id=? ORDER BY id DESC LIMIT 30",
        (machine_id,)
    ).fetchall()]
    conn.close()

    total = row['total'] or 0
    ng = row['ng'] or 0
    pass_cnt = row['pass_cnt'] or 0
    cfg = MACHINES[machine_id]

    cpk = _calc_cpk(vals, cfg['usl'], cfg['lsl']) if len(vals) >= 5 else None
    return {
        'machine_id': machine_id,
        'part': cfg['part'],
        'part_no': cfg['part_no'],
        'total': total,
        'ng': ng,
        'pass': pass_cnt,
        'pass_pct': round(pass_cnt / total * 100, 1) if total > 0 else 100.0,
        'cpk': cpk,
        'usl': cfg['usl'],
        'lsl': cfg['lsl'],
        'nominal': cfg['nominal'],
    }


def _calc_cpk(vals, usl, lsl):
    if len(vals) < 5:
        return None
    n = len(vals)
    mean = sum(vals) / n
    variance = sum((v - mean) ** 2 for v in vals) / (n - 1) if n > 1 else 0
    sigma = math.sqrt(variance) if variance > 0 else 1e-9
    cpu = (usl - mean) / (3 * sigma)
    cpl = (mean - lsl) / (3 * sigma)
    return round(min(cpu, cpl), 3)


# ── BACKGROUND SIMULATOR ──────────────────────────────────────────────────────

def _broadcast(machine_id, payload):
    data = json.dumps(payload)
    with sse_lock:
        dead = []
        for q in sse_clients.get(machine_id, []):
            try:
                q.put_nowait(data)
            except queue.Full:
                dead.append(q)
        for q in dead:
            sse_clients[machine_id].remove(q)


def simulator_thread():
    """Generate one reading per machine every 8 seconds."""
    time.sleep(2)  # Let server start first
    cycle = 0
    while True:
        for machine_id, cfg in MACHINES.items():
            try:
                cycle_drift = (cycle % 50) * (cfg['drift'] / 50)
                val = gauss(cfg['nominal'] + cycle_drift, cfg['sigma'])
                val = round(val, 5)
                status = 'ng' if (val > cfg['usl'] or val < cfg['lsl']) else 'pass'
                shift = current_shift()

                reading = insert_reading(machine_id, val, status, shift)

                alert_payload = None
                if status == 'ng':
                    alert = insert_alert(
                        machine_id, 'critical',
                        f"NG part on {machine_id}: {val:.5f}mm (USL={cfg['usl']}, LSL={cfg['lsl']})"
                    )
                    alert_payload = alert

                # Cpk check every 10 readings
                readings_today = get_readings(machine_id, reading_date=today_str())
                vals = [r['value'] for r in readings_today[-30:]]
                cpk = _calc_cpk(vals, cfg['usl'], cfg['lsl'])
                if cpk is not None and cpk < 1.33:
                    severity = 'critical' if cpk < 1.0 else 'warning'
                    alert = insert_alert(
                        machine_id, severity,
                        f"Cpk={cpk:.3f} on {machine_id} — {'Process out of control' if cpk < 1.0 else 'Monitor process'}"
                    )
                    alert_payload = alert

                broadcast_data = {
                    'type': 'reading',
                    'reading': reading,
                    'cpk': cpk,
                }
                if alert_payload:
                    broadcast_data['alert'] = alert_payload

                _broadcast(machine_id, broadcast_data)

            except Exception as e:
                print(f"[simulator] Error for {machine_id}: {e}", file=sys.stderr)

        cycle += 1
        time.sleep(8)


# ── HTTP HANDLER ──────────────────────────────────────────────────────────────

MIME = {
    '.html': 'text/html; charset=utf-8',
    '.css':  'text/css; charset=utf-8',
    '.js':   'application/javascript; charset=utf-8',
    '.ico':  'image/x-icon',
    '.png':  'image/png',
    '.svg':  'image/svg+xml',
}


class Handler(BaseHTTPRequestHandler):

    def log_message(self, fmt, *args):
        print(f"  [{datetime.now().strftime('%H:%M:%S')}] {self.address_string()} - {fmt % args}")

    # ── routing ──────────────────────────────────────────────────────────────

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == '/' or path == '/index.html':
            return self._serve_file('index.html')

        if path in ('/style.css', '/dashboard.js', '/demo-backend.js'):
            return self._serve_file(path.lstrip('/'))

        if path == '/api/readings':
            return self._api_readings(qs)

        if path == '/api/machines':
            return self._api_machines()

        if path == '/api/alerts':
            return self._api_alerts(qs)

        if path == '/api/stream':
            return self._api_stream(qs)

        self._send_json({'error': 'Not found'}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == '/api/alerts/ack':
            length = int(self.headers.get('Content-Length', 0))
            body = self.rfile.read(length)
            try:
                data = json.loads(body)
                ack_alert(int(data['id']))
                return self._send_json({'ok': True})
            except Exception as e:
                return self._send_json({'error': str(e)}, 400)

        self._send_json({'error': 'Not found'}, 404)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors_headers()
        self.end_headers()

    # ── static files ─────────────────────────────────────────────────────────

    def _serve_file(self, filename: str):
        filepath = os.path.join(PUBLIC_DIR, filename)
        if not os.path.exists(filepath):
            self._send_json({'error': 'File not found'}, 404)
            return
        ext = os.path.splitext(filename)[1]
        mime = MIME.get(ext, 'application/octet-stream')
        with open(filepath, 'rb') as f:
            data = f.read()
        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(data)))
        self._cors_headers()
        self.end_headers()
        self.wfile.write(data)

    # ── API endpoints ─────────────────────────────────────────────────────────

    def _api_readings(self, qs: dict):
        machine = qs.get('machine', ['GRD-01'])[0]
        shift = qs.get('shift', ['all'])[0]
        reading_date = qs.get('date', [today_str()])[0]
        if machine not in MACHINES:
            return self._send_json({'error': 'Unknown machine'}, 400)
        rows = get_readings(machine, shift if shift != 'all' else None, reading_date)
        self._send_json(rows)

    def _api_machines(self):
        summaries = [get_machine_summary(m) for m in MACHINES]
        self._send_json(summaries)

    def _api_alerts(self, qs: dict):
        limit = int(qs.get('limit', ['50'])[0])
        alerts = get_alerts(limit)
        self._send_json(alerts)

    def _api_stream(self, qs: dict):
        machine = qs.get('machine', ['GRD-01'])[0]
        if machine not in MACHINES:
            self._send_json({'error': 'Unknown machine'}, 400)
            return

        q = queue.Queue(maxsize=100)
        with sse_lock:
            sse_clients[machine].append(q)

        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('X-Accel-Buffering', 'no')
        self._cors_headers()
        self.end_headers()

        # Send initial comment to establish connection
        try:
            self.wfile.write(b': connected\n\n')
            self.wfile.flush()
        except Exception:
            with sse_lock:
                if q in sse_clients.get(machine, []):
                    sse_clients[machine].remove(q)
            return

        try:
            while True:
                try:
                    data = q.get(timeout=30)
                    msg = f'data: {data}\n\n'.encode('utf-8')
                    self.wfile.write(msg)
                    self.wfile.flush()
                except queue.Empty:
                    # Heartbeat
                    self.wfile.write(b': heartbeat\n\n')
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            with sse_lock:
                if q in sse_clients.get(machine, []):
                    sse_clients[machine].remove(q)

    # ── helpers ───────────────────────────────────────────────────────────────

    def _send_json(self, obj, status: int = 200):
        body = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self._cors_headers()
        self.end_headers()
        self.wfile.write(body)

    def _cors_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')


# ── MAIN ──────────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    print()
    print("  ╔══════════════════════════════════════════════════╗")
    print("  ║   AutoPrecision Manufacturing — SPC Dashboard v2.0║")
    print(f"  ║   Running at: http://localhost:{PORT}               ║")
    print("  ║   Press Ctrl+C to stop                          ║")
    print("  ╚══════════════════════════════════════════════════╝")
    print()

    print("  [DB] Initialising SQLite database …")
    init_db()
    print(f"  [DB] Ready — {DB_PATH}")

    sim = threading.Thread(target=simulator_thread, daemon=True, name='simulator')
    sim.start()
    print("  [SIM] Background simulator started (1 reading/machine/8 s)")
    print()

    server = HTTPServer(('0.0.0.0', PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  Server stopped.")
