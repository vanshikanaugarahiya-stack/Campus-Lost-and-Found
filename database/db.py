"""
Database helper module for the College Lost & Found System.
Handles SQLite connection, schema initialization, and sample data seeding.
"""

import os
import sqlite3

# Define database file path inside the database directory
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, 'database', 'lost_and_found.db')
SCHEMA_PATH = os.path.join(BASE_DIR, 'database', 'schema.sql')


def get_db_connection():
    """Establish and return a connection to the SQLite database with row factory."""
    conn = sqlite3.connect(DB_PATH)
    # Enable accessing columns by name like a dictionary (e.g., row['title'])
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Initialize database tables from schema.sql, migrate columns safely, and seed sample data if empty."""
    conn = get_db_connection()
    cursor = conn.cursor()

    # Create tables that don't exist yet (students, items)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_students_email ON students(email)")

    # Check if items table already exists before running full schema.sql
    # (prevents creating index on student_id before ALTER TABLE adds it on legacy DBs)
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='items'")
    items_exists = cursor.fetchone() is not None

    if not items_exists:
        with open(SCHEMA_PATH, 'r', encoding='utf-8') as f:
            cursor.executescript(f.read())
    else:
        # Non-destructive migration for existing databases: add student_id if missing
        cursor.execute("PRAGMA table_info(items)")
        existing_columns = {row['name'] for row in cursor.fetchall()}
        if 'student_id' not in existing_columns:
            cursor.execute("ALTER TABLE items ADD COLUMN student_id INTEGER REFERENCES students(id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_items_student_id ON items(student_id)")
        conn.commit()

    # Check if table already has data
    cursor.execute("SELECT COUNT(*) AS count FROM items")
    count = cursor.fetchone()['count']

    # Seed initial sample records so the web app displays realistic data out of the box
    if count == 0:
        sample_items = [
            # Lost items
            (
                'lost',
                'Silver MacBook Air M2 (13-inch)',
                'Electronics',
                'Central Library Reading Hall (2nd floor)',
                '2026-11-12',
                'Silver laptop in a grey felt sleeve. Has a Python sticker on lid and a minor scratch on the top-right corner.',
                None,
                'Rahul Sharma',
                'rahul.cs22@college.edu',
                '+91 98765 43210',
                None,
                None,
                'Active'
            ),
            (
                'lost',
                'Student ID Card & Metro Pass',
                'Documents/Cards',
                'Campus Cafeteria near Counter 2',
                '2026-11-13',
                '3rd Year CSE ID card (Roll: 22BCS045) inside a clear lanyard sleeve together with a blue Metro Smart Card.',
                None,
                'Priya Patel',
                'priya.p@college.edu',
                '+91 98111 22334',
                None,
                None,
                'Active'
            ),
            (
                'lost',
                'Casio FX-991CW Scientific Calculator',
                'Stationery',
                'Block C, Room 204 (Maths Lab)',
                '2026-11-10',
                'Black scientific calculator with slide cover. Name "A. Kumar" faintly written on back cover in white ink.',
                None,
                'Amit Kumar',
                'amit.k@college.edu',
                '+91 98222 33445',
                None,
                None,
                'Active'
            ),
            (
                'lost',
                'Set of 3 Keys with Marvel Keychain',
                'Keys',
                'Sports Complex / Basketball Court',
                '2026-11-14',
                'Hostel room key and two bike keys attached to an iron Captain America shield metal keychain.',
                None,
                'Siddharth Verma',
                'sid.v@college.edu',
                '+91 98333 44556',
                None,
                None,
                'Active'
            ),
            # Found items
            (
                'found',
                'Black Noise ColorFit Smartwatch',
                'Electronics',
                'Auditorium Annex, Row F',
                '2026-11-11',
                'Found after the tech symposium. Black silicone strap, battery level around 40% when turned on.',
                None,
                'Campus Security Desk',
                'security@college.edu',
                '+91 98990 00001',
                'Security Desk - Main Gate 1',
                'What custom watch face image or Bluetooth pairing name is set?',
                'Active'
            ),
            (
                'found',
                'Fastrack Blue Stainless Steel Bottle (750ml)',
                'Personal Belongings',
                'Open Air Theatre (OAT) Steps',
                '2026-11-13',
                'Blue metallic water bottle with a small dent at bottom rim. Clean condition.',
                None,
                'Sneha Rao',
                'sneha.rao@college.edu',
                '+91 98444 55667',
                'Kept with Finder (Sneha, 2nd Year ECE)',
                'What is the color of the rubber seal ring inside the cap?',
                'Active'
            ),
            (
                'found',
                'Brown Leather Wildhorn Wallet',
                'Bags & Wallets',
                'College Bus Stop near Gate 2',
                '2026-11-12',
                'Found on the bench. Contains some currency notes, bus pass, and supermarket discount card.',
                None,
                'Proctor Office',
                'proctor@college.edu',
                '+91 98000 11223',
                'Dean of Students / Proctor Office (Admin Block Room 102)',
                'What is the exact name printed on the membership card inside?',
                'Active'
            ),
            (
                'found',
                'Data Structures Textbook (Karumanchi)',
                'Books & Notes',
                'Mechanical Dept Library Lounge',
                '2026-11-10',
                'Data Structures and Algorithms Made Easy book with yellow highlighter marks in Chapter 4.',
                None,
                'Vikas Yadav',
                'vikas.y@college.edu',
                '+91 98555 66778',
                'Kept with Finder (Vikas, Room 312 Boys Hostel)',
                'What personal initials or handwritten notes are on page 1?',
                'Active'
            ),
            (
                'found',
                'Casio Scientific Calculator (fx-991EX ClassWiz)',
                'Stationery',
                'Block C, Room 204 (Maths Lab)',
                '2026-11-11',
                'Black Casio scientific calculator with sliding hard cover. Left on table 4.',
                None,
                'Security Desk - Block C',
                'security.blockc@college.edu',
                '+91 98990 00002',
                'Block C Staff Room / Security Desk',
                'What name or marks are written on the back cover?',
                'Active'
            ),
        ]

        cursor.executemany(
            """
            INSERT INTO items (
                type, title, category, location, date_event, description,
                image_filename, contact_name, contact_email, contact_phone,
                item_custody, verification_question, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            sample_items
        )
        conn.commit()

    conn.close()


if __name__ == '__main__':
    # Initialize the database when run directly
    init_db()
    print("Database initialized successfully at:", DB_PATH)
