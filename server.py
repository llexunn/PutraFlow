"""StopLess local/LAN prototype server.

Starts student/driver pages; shares bookings, per-stop queue check-ins and road
hazards in SQLite. Dispatcher actions require a Supabase Auth login with the
"dispatcher" app role; students need no account.
"""
import datetime as dt
import json
import os
import sqlite3
import urllib.request
import urllib.error
import socket
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
# Put the database on Railway's attached persistent volume when available.
# Local development continues to use ~/.stopless_demo_data.
DATA_DIR = Path(os.environ.get('STOPLESS_DATA_DIR') or
                os.environ.get('RAILWAY_VOLUME_MOUNT_PATH') or
                (Path.home() / '.stopless_demo_data'))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB = DATA_DIR / 'bookings.sqlite3'
# Railway provides PORT, whereas local StopLess uses STOPLESS_PORT.
PORT = int(os.environ.get('PORT') or os.environ.get('STOPLESS_PORT', '8000'))

# --- Supabase Auth configuration (set via environment variables, never in code) ---
SUPABASE_URL = (os.environ.get('SUPABASE_URL') or '').rstrip('/')
# The publishable key (sb_publishable_...) is a PUBLIC identifier: it addresses
# the Supabase project from the browser and is not a secret. Supabase enforces
# real permissions server-side.
SUPABASE_PUBLISHABLE_KEY = os.environ.get('SUPABASE_PUBLISHABLE_KEY') or ''
# Supabase validates the caller's access token itself via /auth/v1/user.
# This works with ES256, RS256 and HS256 without custom cryptography or a
# service-role key. app_metadata is server-managed by Supabase administrators.
DISPATCHER_ROLE = 'dispatcher'
AUTH_TIMEOUT_SECONDS = 8
STOPS = {'KPZ', 'KTAG', 'PSAS', 'SAINS', 'FBMK', 'FSKTM', 'FSTM', 'SERUMPUN'}
STOP_ORDER = ['KPZ', 'SERUMPUN', 'FBMK', 'FSKTM', 'SAINS', 'PSAS', 'FSTM', 'KTAG']
QUEUE_TTL_SECONDS = 45 * 60  # unrefreshed check-ins expire
HAZARD_TTL_SECONDS = 2 * 60 * 60  # road alerts do not stay indefinitely
ROUTES = {'kpz': {'KPZ','SERUMPUN','FBMK','FSKTM','SAINS','PSAS','FSTM'}, 'serumpun': {'SERUMPUN','FBMK','FSKTM','SAINS','PSAS','FSTM','KTAG'}}


def connection():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    with connection() as c:
        c.execute('''CREATE TABLE IF NOT EXISTS queue_checkins (
            session_id TEXT PRIMARY KEY,
            stop_id TEXT NOT NULL,
            updated_at INTEGER NOT NULL
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS road_hazards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type TEXT NOT NULL,
            location TEXT NOT NULL,
            details TEXT NOT NULL DEFAULT '',
            session_id TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            cleared_at INTEGER
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS route_status (
            route_id TEXT PRIMARY KEY, stop_id TEXT NOT NULL, updated_at TEXT NOT NULL
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS bus_occupancy (
            bus_id TEXT PRIMARY KEY,
            passengers INTEGER NOT NULL,
            updated_at TEXT NOT NULL
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS student_occupancy_log (
            session_id TEXT PRIMARY KEY,
            last_change INTEGER NOT NULL
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event TEXT NOT NULL,
            date TEXT NOT NULL,
            time TEXT NOT NULL,
            passengers INTEGER NOT NULL,
            pickup TEXT NOT NULL,
            destination TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Pending',
            created_at TEXT NOT NULL
        )''')


def record(row):
    return dict(id=row['id'], event=row['event'], date=row['date'], time=row['time'],
                passengers=row['passengers'], pickup=row['pickup'], destination=row['destination'],
                notes=row['notes'], status=row['status'], createdAt=row['created_at'])


def utc_now_epoch():
    return int(dt.datetime.now(dt.timezone.utc).timestamp())


def valid_session(value):
    return isinstance(value, str) and 12 <= len(value) <= 100 and all(c.isalnum() or c in '-_' for c in value)


def prune_expired(c, now):
    c.execute('DELETE FROM queue_checkins WHERE updated_at < ?', (now - QUEUE_TTL_SECONDS,))
    # Old hazards remain in the database for the demo audit, but never appear as active.


# ---------------------------------------------------------------------------
# Authentication: delegate token verification to SUPABASE AUTH.
#
# The browser signs in through the official Supabase JavaScript SDK and sends
# its access token to StopLess. The server calls its own Supabase project's
# HTTPS /auth/v1/user endpoint with that bearer token + publishable key.
# Supabase verifies the access token. We then check the *returned* user's
# app_metadata.role server-side; no client claims or user-input roles are trusted.
#
# This works for Supabase projects that issue ES256, RS256 or legacy HS256
# tokens. Network failures fail closed (no dispatcher action is authorized).
# ---------------------------------------------------------------------------


def verify_dispatcher(auth_header):
    """Return (identity, reason). Never include tokens or credentials in errors."""
    if not (SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY):
        return None, 'not_configured'
    if not isinstance(auth_header, str) or not auth_header.lower().startswith('bearer '):
        return None, 'missing_token'
    token = auth_header.split(None, 1)[1].strip()
    if not token or any(c.isspace() for c in token) or len(token) > 8192:
        return None, 'invalid_token'

    req = urllib.request.Request(
        f'{SUPABASE_URL}/auth/v1/user',
        headers={
            'apikey': SUPABASE_PUBLISHABLE_KEY,
            'Authorization': 'Bearer ' + token,
            'Accept': 'application/json',
        },
        method='GET',
    )
    try:
        # HTTPS certificate verification is enabled by urllib's default context.
        with urllib.request.urlopen(req, timeout=AUTH_TIMEOUT_SECONDS) as resp:
            user = json.load(resp)
    except urllib.error.HTTPError as exc:
        if exc.code in (400, 401, 403):
            return None, 'invalid_token'
        return None, 'auth_unavailable'
    except (urllib.error.URLError, TimeoutError, socket.timeout, OSError,
            ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None, 'auth_unavailable'

    if not isinstance(user, dict) or not user.get('id'):
        return None, 'invalid_user'
    if (user.get('app_metadata') or {}).get('role') != DISPATCHER_ROLE:
        return None, 'missing_dispatcher_role'
    identity = user.get('email') or str(user['id'])
    return str(identity), 'ok'


def dispatcher_identity(auth_header):
    """For legacy callers that only need the authenticated identity."""
    identity, _reason = verify_dispatcher(auth_header)
    return identity


def queue_snapshot():
    now = utc_now_epoch()
    with connection() as c:
        prune_expired(c, now)
        rows = c.execute('SELECT stop_id, COUNT(*) AS n FROM queue_checkins GROUP BY stop_id').fetchall()
    counts = {stop: 0 for stop in STOP_ORDER}
    for r in rows:
        counts[r['stop_id']] = r['n']
    return {'counts': counts, 'total': sum(counts.values()), 'ttlMinutes': QUEUE_TTL_SECONDS // 60,
            'sampledAt': dt.datetime.fromtimestamp(now, dt.timezone.utc).isoformat(timespec='seconds')}


BUS_CAPACITY = 50

def occupancy_snapshot():
    with connection() as c:
        rows = c.execute('SELECT bus_id, passengers, updated_at FROM bus_occupancy').fetchall()
    buses = {r['bus_id']: {'passengers': r['passengers'], 'updatedAt': r['updated_at']} for r in rows}
    return {'capacity': BUS_CAPACITY, 'buses': buses or {'bus1': {'passengers': 0, 'updatedAt': None}}}


def set_occupancy(bus_id, passengers):
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
    with connection() as c:
        c.execute('''INSERT INTO bus_occupancy(bus_id, passengers, updated_at) VALUES(?,?,?)
            ON CONFLICT(bus_id) DO UPDATE SET passengers=excluded.passengers,
            updated_at=excluded.updated_at''', (bus_id, passengers, now))
    return now


STUDENT_OCCUPANCY_COOLDOWN_SECONDS = 30

def apply_student_occupancy_delta(session_id, delta):
    """±1 per validated anonymous session. The cooldown guards only boardings (+1),
    so a passenger who boards and immediately exits is never blocked, while a
    single device still cannot spam the count upward."""
    now = utc_now_epoch()
    with connection() as c:
        if delta > 0:
            row = c.execute('SELECT last_change FROM student_occupancy_log WHERE session_id=?',
                            (session_id,)).fetchone()
            if row and now - row['last_change'] < STUDENT_OCCUPANCY_COOLDOWN_SECONDS:
                return False
        passengers_row = c.execute('SELECT passengers FROM bus_occupancy WHERE bus_id=?', ('bus1',)).fetchone()
        current = passengers_row['passengers'] if passengers_row else 0
        passengers = max(0, min(BUS_CAPACITY, current + delta))
        c.execute('''INSERT INTO bus_occupancy(bus_id, passengers, updated_at) VALUES(?,?,?)
            ON CONFLICT(bus_id) DO UPDATE SET passengers=excluded.passengers,
            updated_at=excluded.updated_at''', ('bus1', passengers,
            dt.datetime.fromtimestamp(now, dt.timezone.utc).isoformat(timespec='seconds')))
        if delta > 0:
            c.execute('''INSERT INTO student_occupancy_log(session_id, last_change) VALUES(?,?)
                ON CONFLICT(session_id) DO UPDATE SET last_change=excluded.last_change''',
                (session_id, now))
    return True


def hazard_snapshot():
    now = utc_now_epoch()
    with connection() as c:
        rows = c.execute('''SELECT id, type, location, details, created_at
            FROM road_hazards WHERE cleared_at IS NULL AND created_at >= ?
            ORDER BY created_at DESC LIMIT 40''', (now - HAZARD_TTL_SECONDS,)).fetchall()
    return [{'id': r['id'], 'type': r['type'], 'location': r['location'], 'details': r['details'],
             'createdAt': dt.datetime.fromtimestamp(r['created_at'], dt.timezone.utc).isoformat(timespec='seconds')}
            for r in rows]


class StopLessHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def send_json(self, obj, status=200):
        raw = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def require_dispatcher(self):
        identity, reason = verify_dispatcher(self.headers.get('Authorization', ''))
        if identity:
            return True
        status = 503 if reason == 'auth_unavailable' else 401
        message = ('Supabase authentication service is temporarily unavailable'
                   if status == 503 else 'Verified dispatcher sign-in required')
        self.send_json({'error': message, 'reason': reason}, status)
        return False

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == '/api/health':
            return self.send_json({'ok': True, 'prototype': True})
        if path == '/api/occupancy':
            return self.send_json(occupancy_snapshot())
        if path == '/api/config':
            # Public values only: the project URL and publishable key are
            # identifiers, not secrets. The service-role key is NEVER exposed.
            return self.send_json({'supabaseUrl': SUPABASE_URL, 'supabasePublishableKey': SUPABASE_PUBLISHABLE_KEY})
        if path == '/api/auth/session':
            who, reason = verify_dispatcher(self.headers.get('Authorization', ''))
            status = 503 if reason == 'auth_unavailable' else 200
            return self.send_json({'authenticated': bool(who),
                                   'role': DISPATCHER_ROLE if who else None,
                                   'email': who, 'reason': reason}, status)
        if path == '/api/queue':
            return self.send_json(queue_snapshot())
        if path == '/api/hazards':
            return self.send_json(hazard_snapshot())
        if path == '/api/route-status':
            with connection() as c:
                rows=c.execute('SELECT * FROM route_status').fetchall()
            return self.send_json({r['route_id']: {'stop':r['stop_id'],'updatedAt':r['updated_at']} for r in rows})
        if path == '/api/bookings':
            with connection() as c:
                rows = c.execute('SELECT * FROM bookings ORDER BY id DESC LIMIT 100').fetchall()
            return self.send_json([record(r) for r in rows])
        if path == '/':
            self.path = '/index-v2.html'
        # The public server must not expose source code, setup files, .git, or
        # other local project files through SimpleHTTPRequestHandler.
        elif path not in ('/index-v2.html', '/driver-v2.html'):
            return self.send_error(404, 'Not found')
        return super().do_GET()

    def do_HEAD(self):
        # Protect the same paths when callers use HEAD rather than GET.
        if urlsplit(self.path).path not in ('/', '/index-v2.html', '/driver-v2.html'):
            return self.send_error(404, 'Not found')
        if urlsplit(self.path).path == '/':
            self.path = '/index-v2.html'
        return super().do_HEAD()

    def get_payload(self):
        try:
            n = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            return None
        if n < 1 or n > 8192:
            return None
        try:
            value = json.loads(self.rfile.read(n))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        return value if isinstance(value, dict) else None

    def do_POST(self):
        path = urlsplit(self.path).path
        if path == '/api/occupancy':
            # Dispatcher-only: verified Supabase Auth JWT with the dispatcher role.
            if not self.require_dispatcher():
                return
            b = self.get_payload()
            if not b:
                return self.send_json({'error': 'Invalid JSON request'}, 400)
            bus_id = str(b.get('busId', 'bus1')).strip() or 'bus1'
            delta = b.get('delta')
            if delta is not None:
                try:
                    delta = int(delta)
                except (ValueError, TypeError):
                    return self.send_json({'error': 'delta must be an integer'}, 400)
                with connection() as c:
                    row = c.execute('SELECT passengers FROM bus_occupancy WHERE bus_id=?', (bus_id,)).fetchone()
                current = row['passengers'] if row else 0
                passengers = current + delta
            else:
                try:
                    passengers = int(b.get('passengers', 0))
                except (ValueError, TypeError):
                    return self.send_json({'error': 'passengers must be an integer'}, 400)
            if not 0 <= passengers <= BUS_CAPACITY:
                return self.send_json({'error': f'Occupancy must be between 0 and {BUS_CAPACITY}'}, 400)
            set_occupancy(bus_id, passengers)
            return self.send_json(occupancy_snapshot())
        if path == '/api/occupancy/student':
            b = self.get_payload()
            if b is None or not valid_session(b.get('sessionId')):
                return self.send_json({'error': 'Invalid anonymous session ID'}, 400)
            try:
                delta = int(b.get('delta', 0))
            except (ValueError, TypeError):
                return self.send_json({'error': 'delta must be an integer'}, 400)
            if delta not in (-1, 1):
                return self.send_json({'error': 'Student changes are limited to -1 or +1'}, 400)
            accepted = apply_student_occupancy_delta(b['sessionId'], delta)
            snapshot = occupancy_snapshot()
            snapshot['accepted'] = accepted
            if not accepted:
                snapshot['error'] = f'One boarding update per {STUDENT_OCCUPANCY_COOLDOWN_SECONDS} seconds'
            return self.send_json(snapshot, 200 if accepted else 429)
        if path in {'/api/queue/checkin', '/api/queue/checkout'}:
            body = self.get_payload()
            if body is None or not valid_session(body.get('sessionId')):
                return self.send_json({'error': 'Invalid anonymous session ID'}, 400)
            sid = body['sessionId']
            if path.endswith('/checkin'):
                stop = str(body.get('stopId', '')).upper()
                if stop == 'KTP': stop = 'KPZ'
                if stop not in STOPS:
                    return self.send_json({'error': 'Select a valid UPM stop'}, 400)
                with connection() as c:
                    prune_expired(c, utc_now_epoch())
                    c.execute('''INSERT INTO queue_checkins(session_id, stop_id, updated_at)
                        VALUES(?,?,?) ON CONFLICT(session_id) DO UPDATE SET
                        stop_id=excluded.stop_id, updated_at=excluded.updated_at''',
                        (sid, stop, utc_now_epoch()))
            else:
                with connection() as c:
                    c.execute('DELETE FROM queue_checkins WHERE session_id=?', (sid,))
            return self.send_json({'ok': True, 'queue': queue_snapshot()})
        if path == '/api/hazards':
            body = self.get_payload()
            if body is None or not valid_session(body.get('sessionId')):
                return self.send_json({'error': 'Invalid anonymous session ID'}, 400)
            hazard_type = str(body.get('type', '')).strip()
            location = str(body.get('location', '')).strip().upper()
            details = str(body.get('details', '')).strip()
            if hazard_type not in {'Fallen Tree', 'Road Closure'}:
                return self.send_json({'error': 'Unknown road obstacle type'}, 400)
            if location == 'KTP': location = 'KPZ'
            if location not in STOPS or len(details) > 180:
                return self.send_json({'error': 'Choose a stop and keep details under 180 characters'}, 400)
            now = utc_now_epoch()
            with connection() as c:
                duplicate = c.execute('''SELECT id FROM road_hazards
                    WHERE session_id=? AND type=? AND location=? AND cleared_at IS NULL
                      AND created_at>=?''', (body['sessionId'], hazard_type, location, now - 120)).fetchone()
                if duplicate:
                    return self.send_json({'ok': True, 'id': duplicate['id'], 'duplicate': True, 'hazards': hazard_snapshot()})
                cur = c.execute('''INSERT INTO road_hazards(type, location, details, session_id, created_at)
                    VALUES(?,?,?,?,?)''', (hazard_type, location, details, body['sessionId'], now))
                new_id = cur.lastrowid
            return self.send_json({'ok': True, 'id': new_id, 'hazards': hazard_snapshot()}, 201)
        if path == '/api/route-status':
            if not self.require_dispatcher():
                return
            b=self.get_payload()
            if not b: return self.send_json({'error':'Invalid JSON'},400)
            route_id=b.get('routeId');stop=b.get('stop')
            if stop == 'KTP': stop = 'KPZ'  # KTP and KPZ are the same stop
            if route_id not in ROUTES or stop not in ROUTES[route_id]:
                return self.send_json({'error':'Unknown route or stop'},400)
            now=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
            with connection() as c:
                c.execute('INSERT INTO route_status (route_id,stop_id,updated_at) VALUES (?,?,?) ON CONFLICT(route_id) DO UPDATE SET stop_id=excluded.stop_id,updated_at=excluded.updated_at',(route_id,stop,now))
            return self.send_json({'ok':True,'updatedAt':now})
        if urlsplit(self.path).path != '/api/bookings':
            return self.send_json({'error': 'Unknown endpoint'}, 404)
        b = self.get_payload()
        if b is None:
            return self.send_json({'error': 'Invalid JSON request'}, 400)
        event = str(b.get('event', '')).strip()
        date = str(b.get('date', '')).strip()
        time = str(b.get('time', '')).strip()
        pickup = str(b.get('pickup', '')).strip().upper()
        destination = str(b.get('destination', '')).strip().upper()
        if pickup == 'KTP': pickup = 'KPZ'
        if destination == 'KTP': destination = 'KPZ'
        notes = str(b.get('notes', '')).strip()
        try:
            passengers = int(b.get('passengers', 0))
        except (ValueError, TypeError):
            passengers = 0
        if not 1 <= len(event) <= 90:
            return self.send_json({'error': 'Event name is required (up to 90 characters)'}, 400)
        if pickup not in STOPS or destination not in STOPS or pickup == destination:
            return self.send_json({'error': 'Choose two different listed UPM stops'}, 400)
        if not 1 <= passengers <= 250:
            return self.send_json({'error': 'Passengers must be between 1 and 250'}, 400)
        if len(notes) > 240:
            return self.send_json({'error': 'Notes must be under 240 characters'}, 400)
        try:
            dt.datetime.strptime(date + ' ' + time, '%Y-%m-%d %H:%M')
        except ValueError:
            return self.send_json({'error': 'Provide a valid date and time'}, 400)
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
        with connection() as c:
            cur = c.execute('''INSERT INTO bookings
            (event,date,time,passengers,pickup,destination,notes,status,created_at)
            VALUES (?,?,?,?,?,?,?,'Pending',?)''',
            (event, date, time, passengers, pickup, destination, notes, now))
            id_ = cur.lastrowid
        return self.send_json({'id': id_, 'status': 'Pending'}, 201)

    def do_PATCH(self):
        path = urlsplit(self.path).path
        if path.startswith('/api/hazards/'):
            if not self.require_dispatcher():
                return
            try:
                hazard_id = int(path.split('/')[-1])
            except ValueError:
                return self.send_json({'error': 'Invalid report ID'}, 400)
            body = self.get_payload()
            if not body or body.get('status') != 'Cleared':
                return self.send_json({'error': 'Status must be Cleared'}, 400)
            with connection() as c:
                change = c.execute('''UPDATE road_hazards SET cleared_at=?
                    WHERE id=? AND cleared_at IS NULL''', (utc_now_epoch(), hazard_id))
                if change.rowcount == 0:
                    return self.send_json({'error': 'Report already cleared or not found'}, 409)
            return self.send_json({'ok': True})
        if not path.startswith('/api/bookings/'):
            return self.send_json({'error': 'Unknown endpoint'}, 404)
        if not self.require_dispatcher():
            return
        try:
            booking_id = int(path.split('/')[-1])
        except ValueError:
            return self.send_json({'error': 'Invalid booking ID'}, 400)
        b = self.get_payload()
        if not b or b.get('status') not in {'Accepted', 'Declined'}:
            return self.send_json({'error': 'Status must be Accepted or Declined'}, 400)
        with connection() as c:
            cur = c.execute("UPDATE bookings SET status = ? WHERE id = ? AND status='Pending'",
                            (b['status'], booking_id))
            if cur.rowcount != 1:
                return self.send_json({'error': 'Booking not found or already processed'}, 409)
        return self.send_json({'ok': True, 'status': b['status']})


if __name__ == '__main__':
    init_db()
    print('\nStopLess campus demo server')
    print(f'  Student: http://localhost:{PORT}/index-v2.html')
    print(f'  Driver:  http://localhost:{PORT}/driver-v2.html')
    if SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY:
        print('  Dispatcher auth: Supabase Auth (server validates access via HTTPS /auth/v1/user).')
    else:
        print('  Dispatcher auth: NOT CONFIGURED — dispatcher actions will be refused.')
        print('  Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY (see SETUP.md).')
    if os.environ.get('RAILWAY_ENVIRONMENT_ID') and not (os.environ.get('RAILWAY_VOLUME_MOUNT_PATH') or os.environ.get('STOPLESS_DATA_DIR')):
        print('  WARNING: No persistent volume found. Booking data may disappear on redeploy!')
    print(f'  Database directory: {DATA_DIR}')
    print('  Student pages work without any account.')
    print('  WARNING: Local/LAN prototype; do not expose on the public internet without HTTPS and review.')
    print('  For phones: connect to the same Wi-Fi and use your computer LAN IP instead of localhost.')
    print('  Press Ctrl+C to stop.\n')
    ThreadingHTTPServer(('0.0.0.0', PORT), StopLessHandler).serve_forever()
