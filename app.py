import sqlite3
import json
import re
import secrets
import hashlib
import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

# Permanent database path: Saves to the project directory on both Windows and Render
DB_FILE = "shop.db"

EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

sessions = {}

SAMPLE_PRODUCTS = [
    ("Wireless Headphones", "Over-ear, noise cancelling, 30hr battery", 2499.00, "🎧", "electronics"),
    ("Smart Watch", "Fitness tracking, heart rate, AMOLED display", 3999.00, "⌚", "electronics"),
    ("Mechanical Keyboard", "Hot-swappable switches, RGB backlight", 3299.00, "⌨️", "electronics"),
    ("Bluetooth Speaker", "Portable, 12hr playback, IPX7 rated", 1599.00, "🔊", "electronics"),
    ("4K Smart TV", "55-inch, HDR, voice control, streaming apps", 29999.00, "📺", "electronics"),
    ("Running Shoes", "Lightweight mesh, cushioned sole, trail-ready", 1899.00, "👟", "sports"),
    ("Yoga Mat", "Non-slip, eco-friendly rubber, 6mm thick", 799.00, "🧘", "sports"),
    ("Dumbbell Set", "Adjustable, 2-20kg, hexagonal design", 4499.00, "🏋️", "sports"),
    ("Cycling Helmet", "Safety certified, aerodynamic, lightweight", 1299.00, "🚴", "sports"),
    ("Tennis Racket", "Carbon fiber frame, professional grade", 2199.00, "🎾", "sports"),
    ("Backpack", "Water-resistant, laptop compartment, 25L", 1299.00, "🎒", "fashion"),
    ("Sunglasses", "UV400 protection, polarized lens", 799.00, "🕶️", "fashion"),
    ("Winter Jacket", "Thermal insulated, waterproof, comfortable fit", 3299.00, "🧥", "fashion"),
    ("Casual T-shirt", "100% cotton, breathable, multiple colors", 399.00, "👕", "fashion"),
    ("Coffee Maker", "Drip style, 1.5L capacity, auto shut-off", 2199.00, "☕", "home"),
    ("Blender", "1000W motor, 5 speed settings, dishwasher safe", 1599.00, "🔪", "home"),
    ("Desk Lamp", "LED, adjustable brightness, USB charging", 1199.00, "💡", "home"),
    ("Bed Pillow", "Memory foam, ergonomic, hypoallergenic", 899.00, "🛏️", "home"),
    ("LEGO Building Set", "500 pieces, castle theme, ages 8+", 1299.00, "🧱", "kids"),
    ("Remote Control Car", "Fast, 4WD, all-terrain, rechargeable", 1899.00, "🚗", "kids"),
    ("Board Game Collection", "Family pack, 5 games included", 999.00, "🎲", "kids"),
    ("Kids Bicycle", "20-inch wheels, training wheels included", 2499.00, "🚲", "kids"),
]

def hash_password(password, salt=None):
    if salt is None:
        salt = secrets.token_hex(16)
    digest = hashlib.sha256((salt + password).encode()).hexdigest()
    return digest, salt

def get_db():
    conn = sqlite3.connect(DB_FILE)
    conn.execute("""CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        salt TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL, description TEXT NOT NULL,
        price REAL NOT NULL, emoji TEXT NOT NULL, category TEXT NOT NULL)""")
    
    # Auto-seed products if database is new
    count = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    if count == 0:
        conn.executemany(
            "INSERT INTO products (name, description, price, emoji, category) VALUES (?, ?, ?, ?, ?)",
            SAMPLE_PRODUCTS)
        conn.commit()
    
    # AUTOMATIC USER REGISTRATION
    test_email = "vishalveerub@gmail.com"
    user_exists = conn.execute("SELECT id FROM users WHERE email = ?", (test_email,)).fetchone()
    if not user_exists:
        digest, salt = hash_password("yourpassword123")
        conn.execute("INSERT INTO users (email, password_hash, salt) VALUES (?, ?, ?)", (test_email, digest, salt))
        conn.commit()
        print(f"Registered default user: {test_email}")

    return conn

class Handler(BaseHTTPRequestHandler):

    def _send_json(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {}

    def _get_token_email(self):
        token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
        return sessions.get(token)

    def serve_file(self, filename, content_type):
        try:
            # Strip path manipulations to stay safe within the project folder
            safe_filename = os.path.basename(filename)
            if not os.path.exists(safe_filename):
                self._send_json(404, {"error": f"File '{safe_filename}' not found"})
                return
            with open(safe_filename, "rb") as f:
                content = f.read()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(content)
        except Exception as e:
            self._send_json(500, {"error": str(e)})

    def do_OPTIONS(self):
        self._send_json(200, {})

    def do_GET(self):
        # Route API requests
        if self.path == "/api/me":
            self.handle_me()
        elif self.path == "/api/products":
            self.handle_products()
        elif self.path == "/api/categories":
            self.handle_categories()
        else:
            # Clean up the path (remove query strings like ?v=1)
            clean_path = self.path.split("?")[0]
            
            # Default root path to index.html
            if clean_path in ["/", "/index.html"]:
                self.serve_file("index.html", "text/html")
                return

            # Dict mapping file extensions to MIME types
            mime_types = {
                ".html": "text/html",
                ".css": "text/css",
                ".js": "application/javascript",
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".gif": "image/gif",
                ".svg": "image/svg+xml",
                ".ico": "image/x-icon"
            }
            
            filename = clean_path.lstrip("/")
            _, ext = os.path.splitext(filename.lower())
            
            # Dynamically serve any matching asset files in your directory
            if ext in mime_types and os.path.exists(filename):
                self.serve_file(filename, mime_types[ext])
            else:
                self._send_json(404, {"error": f"Path '{clean_path}' not found"})

    def do_POST(self):
        data = self._read_json()
        if self.path == "/api/register":
            self.handle_register(data)
        elif self.path == "/api/login":
            self.handle_login(data)
        elif self.path == "/api/logout":
            self.handle_logout(data)
        else:
            self._send_json(404, {"error": "Not found"})

    def handle_register(self, data):
        email = (data.get("email") or "").strip().lower()
        password = data.get("password") or ""
        if not EMAIL_PATTERN.match(email):
            self._send_json(400, {"error": "Invalid email address"})
            return
        if len(password) < 6:
            self._send_json(400, {"error": "Password must be at least 6 characters"})
            return
        conn = get_db()
        if conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone():
            conn.close()
            self._send_json(409, {"error": "An account with this email already exists"})
            return
        digest, salt = hash_password(password)
        conn.execute("INSERT INTO users (email, password_hash, salt) VALUES (?, ?, ?)", (email, digest, salt))
        conn.commit()
        conn.close()
        self._send_json(201, {"message": "Account created successfully"})

    def handle_login(self, data):
        email = (data.get("email") or "").strip().lower()
        password = data.get("password") or ""
        if not EMAIL_PATTERN.match(email):
            self._send_json(400, {"error": "Invalid email address"})
            return
        if len(password) < 6:
            self._send_json(400, {"error": "Password must be at least 6 characters"})
            return
        conn = get_db()
        row = conn.execute("SELECT password_hash, salt FROM users WHERE email = ?", (email,)).fetchone()
        conn.close()
        if not row:
            self._send_json(401, {"error": "Incorrect email or password"})
            return
        stored_hash, salt = row
        check_hash, _ = hash_password(password, salt)
        if check_hash != stored_hash:
            self._send_json(401, {"error": "Incorrect email or password"})
            return
        token = secrets.token_hex(24)
        sessions[token] = email
        self._send_json(200, {"message": "Signed in successfully", "email": email, "token": token})

    def handle_logout(self, data):
        sessions.pop(data.get("token"), None)
        self._send_json(200, {"message": "Signed out"})

    def handle_me(self):
        email = self._get_token_email()
        if not email:
            self._send_json(401, {"error": "Not signed in"})
            return
        self._send_json(200, {"email": email})

    def handle_products(self):
        if not self._get_token_email():
            self._send_json(401, {"error": "Not signed in"})
            return
        conn = get_db()
        rows = conn.execute("SELECT id, name, description, price, emoji, category FROM products").fetchall()
        conn.close()
        self._send_json(200, {"products": [
            {"id": r[0], "name": r[1], "description": r[2], "price": r[3], "emoji": r[4], "category": r[5]}
            for r in rows]})

    def handle_categories(self):
        if not self._get_token_email():
            self._send_json(401, {"error": "Not signed in"})
            return
        conn = get_db()
        rows = conn.execute("SELECT DISTINCT category FROM products ORDER BY category").fetchall()
        conn.close()
        self._send_json(200, {"categories": ["all"] + [r[0] for r in rows]})

    def log_message(self, format, *args):
        pass

if __name__ == "__main__":
    # Ensure database is initialized
    get_db().close()
    
    # Retrieve port dynamically assigned by Render (or fallback to 5000 locally)
    port = int(os.environ.get("PORT", 5000))
    server = HTTPServer(("0.0.0.0", port), Handler)
    print(f"Server running on port {port}")
    server.serve_forever()