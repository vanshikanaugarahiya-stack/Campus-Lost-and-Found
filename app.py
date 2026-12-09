"""
College Lost & Found System - Stage 2
Web-Based System for Efficient Recovery and Management of Misplaced Items.

Backend: Python Flask
Database: SQLite
"""

import hmac
import logging
import os
import re
import secrets
import uuid
from datetime import datetime
from functools import wraps
from urllib.parse import urlparse
from dotenv import load_dotenv
from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    send_from_directory,
    abort,
    make_response,
    session
)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

# Import database initialization and helper functions
from database.db import get_db_connection, init_db

# Import AI Smart Match engine (Stage 3)
from ai_matching import find_matches_for_lost_item

# Load environment variables from .env if present (local development)
load_dotenv()

# Initialize Flask application
app = Flask(__name__)

# Load Secret Key from environment variable (never hardcode secrets)
_env_secret_key = os.environ.get('SECRET_KEY', '').strip()
_is_production = os.environ.get('FLASK_ENV', '').strip().lower() == 'production'
if _env_secret_key:
    app.secret_key = _env_secret_key
elif _is_production:
    raise RuntimeError("SECRET_KEY environment variable must be set when FLASK_ENV=production.")
else:
    # Ephemeral cryptographically random key for single-process local runs without .env
    app.secret_key = secrets.token_hex(32)
    logging.warning("SECRET_KEY environment variable is not set; using an ephemeral random key for this process.")

# Disable Flask debug mode by default; enable only if explicitly requested via FLASK_DEBUG=true
DEBUG_MODE = os.environ.get('FLASK_DEBUG', 'false').strip().lower() in {'1', 'true', 'yes'}
app.config['DEBUG'] = DEBUG_MODE

# Secure session cookie defaults
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = os.environ.get('SESSION_COOKIE_SECURE', 'false').strip().lower() in {'1', 'true', 'yes'}

# Allowed admin item status values
ALLOWED_ITEM_STATUSES = {'Active', 'Claimed', 'Resolved'}

# Configure upload directory and allowed file types
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024  # Max upload size: 5MB

# Ensure upload directory exists
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# Standard campus categories for items
CATEGORIES = [
    'Electronics',
    'Documents/Cards',
    'Bags & Wallets',
    'Books & Notes',
    'Stationery',
    'Keys',
    'Personal Belongings',
    'Clothing & Accessories',
    'Other'
]

# Regular expression for email validation
EMAIL_REGEX = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


def allowed_file(filename):
    """
    Check if the uploaded file has a safe allowed image extension.
    Permits only JPG, JPEG, PNG, and WEBP formats.
    """
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def is_valid_email(email):
    """Validate that the email address follows a standard format."""
    return bool(EMAIL_REGEX.match(email))


def is_valid_date(date_str):
    """Validate that the date string is in YYYY-MM-DD format and is a valid calendar date."""
    try:
        datetime.strptime(date_str, '%Y-%m-%d')
        return True
    except (ValueError, TypeError):
        return False


def get_csrf_token():
    """Return a per-session CSRF token for protecting admin POST actions."""
    if '_csrf_token' not in session:
        session['_csrf_token'] = secrets.token_hex(32)
    return session['_csrf_token']


def validate_csrf_token():
    """Verify submitted CSRF token matches the current user session token."""
    session_token = session.get('_csrf_token', '')
    form_token = request.form.get('csrf_token', '')
    return bool(session_token and form_token and hmac.compare_digest(session_token, form_token))


def is_safe_redirect_url(target):
    """Ensure post-login redirect targets stay within the same local application."""
    if not target:
        return False
    parsed = urlparse(target)
    return parsed.scheme == '' and parsed.netloc == '' and target.startswith('/') and not target.startswith('//')


def verify_admin_credentials(username, password):
    """
    Verify administrator credentials against environment variables.
    Supports ADMIN_PASSWORD_HASH (recommended) or ADMIN_PASSWORD.
    """
    configured_user = os.environ.get('ADMIN_USERNAME', '').strip()
    configured_hash = os.environ.get('ADMIN_PASSWORD_HASH', '').strip()
    configured_plain = os.environ.get('ADMIN_PASSWORD', '').strip()

    if not configured_user or (not configured_hash and not configured_plain):
        return False, 'Admin login is not configured. Set ADMIN_USERNAME and ADMIN_PASSWORD (or ADMIN_PASSWORD_HASH) environment variables.'

    username_ok = hmac.compare_digest(username or '', configured_user)
    if configured_hash:
        password_ok = check_password_hash(configured_hash, password or '')
    else:
        password_ok = hmac.compare_digest(password or '', configured_plain)

    if username_ok and password_ok:
        return True, None
    return False, 'Invalid administrator username or password.'


def admin_required(view_func):
    """Decorator to protect admin routes from unauthenticated access."""
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        if not session.get('is_admin'):
            flash('Administrator login is required to access the Admin Dashboard.', 'warning')
            next_target = request.full_path.rstrip('?') if request.method == 'GET' else url_for('admin_dashboard')
            return redirect(url_for('admin_login', next=next_target))
        return view_func(*args, **kwargs)
    return wrapper


def student_required(view_func):
    """Decorator to protect student-only routes using authenticated student session."""
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        student_id = session.get('student_id')
        if not student_id:
            flash('Please log in with your student account to continue.', 'warning')
            next_target = request.full_path.rstrip('?') if request.method == 'GET' else url_for('student_dashboard')
            return redirect(url_for('student_login', next=next_target))

        conn = get_db_connection()
        student = conn.execute("SELECT id, name, email FROM students WHERE id = ?", (student_id,)).fetchone()
        conn.close()
        if not student:
            session.pop('student_id', None)
            session.pop('student_name', None)
            session.pop('student_email', None)
            flash('Your student session is no longer valid. Please log in again.', 'warning')
            return redirect(url_for('student_login'))

        return view_func(*args, **kwargs)
    return wrapper


def report_access_required(view_func):
    """Require either a logged-in student or a logged-in admin to submit new reports."""
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        if not session.get('student_id') and not session.get('is_admin'):
            flash('Please log in or sign up as a student to submit a report.', 'warning')
            next_target = request.full_path.rstrip('?') if request.method == 'GET' else url_for('home')
            return redirect(url_for('student_login', next=next_target))
        return view_func(*args, **kwargs)
    return wrapper


def validate_item_form(form, item_type='lost', image_file=None):
    """Shared validation helper for lost/found item submission and editing."""
    title = form.get('title', '').strip()
    category = form.get('category', '').strip()
    location = form.get('location', '').strip()
    date_event = form.get('date_event', '').strip()
    description = form.get('description', '').strip()
    contact_name = form.get('contact_name', '').strip()
    contact_email = form.get('contact_email', '').strip()
    contact_phone = form.get('contact_phone', '').strip()
    item_custody = form.get('item_custody', '').strip() if item_type == 'found' else None
    verification_question = form.get('verification_question', '').strip() if item_type == 'found' else None

    errors = []
    if not title:
        errors.append('Item Title is required.')
    elif len(title) < 2:
        errors.append('Item Title must be at least 2 characters long.')

    if not category or category not in CATEGORIES:
        errors.append('Please select a valid item category from the list.')

    if not date_event:
        errors.append('Date is required.')
    elif not is_valid_date(date_event):
        errors.append('Please provide a valid date in YYYY-MM-DD format.')

    if not location:
        errors.append('Campus location is required.')

    if not description:
        errors.append('Item description is required.')

    if item_type == 'found' and not item_custody:
        errors.append('Current custody / whereabouts of the item is required (e.g. Kept with Finder, Deposited at Security).')

    if not contact_name:
        errors.append('Contact name is required.')

    if not contact_email:
        errors.append('Contact email is required.')
    elif not is_valid_email(contact_email):
        errors.append('Please enter a valid email address (e.g. student@college.edu).')

    has_image = bool(image_file and image_file.filename != '')
    if has_image and not allowed_file(image_file.filename):
        errors.append('Invalid image format. Allowed formats are: JPG, JPEG, PNG, WEBP.')

    cleaned = {
        'title': title,
        'category': category,
        'location': location,
        'date_event': date_event,
        'description': description,
        'contact_name': contact_name,
        'contact_email': contact_email,
        'contact_phone': contact_phone,
        'item_custody': item_custody,
        'verification_question': verification_question,
        'has_image': has_image,
    }
    return cleaned, errors


@app.context_processor
def inject_global_data():
    """Inject common variables (categories, current year, CSRF token, auth flags) into all templates."""
    return {
        'all_categories': CATEGORIES,
        'current_year': datetime.now().year,
        'csrf_token': get_csrf_token,
        'is_admin': bool(session.get('is_admin')),
        'is_student': bool(session.get('student_id')),
        'student_name': session.get('student_name', ''),
        'student_email': session.get('student_email', '')
    }


# ============================================================================
# ROUTE 1: Home Page
# ============================================================================
@app.route('/')
def home():
    """
    Landing page with Hero section, search, real-time database statistics,
    how-it-works workflow, and preview of recent reports.
    """
    conn = get_db_connection()

    # Aggregate live statistics from SQLite database
    total_items = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    total_lost = conn.execute("SELECT COUNT(*) FROM items WHERE type = 'lost' AND status = 'Active'").fetchone()[0]
    total_found = conn.execute("SELECT COUNT(*) FROM items WHERE type = 'found' AND status = 'Active'").fetchone()[0]
    total_resolved = conn.execute("SELECT COUNT(*) FROM items WHERE status IN ('Claimed', 'Resolved')").fetchone()[0]

    # Fetch recent active lost items (latest 3, newest first)
    recent_lost = conn.execute(
        "SELECT * FROM items WHERE type = 'lost' AND status = 'Active' ORDER BY id DESC LIMIT 3"
    ).fetchall()

    # Fetch recent active found items (latest 3, newest first)
    recent_found = conn.execute(
        "SELECT * FROM items WHERE type = 'found' AND status = 'Active' ORDER BY id DESC LIMIT 3"
    ).fetchall()

    conn.close()

    stats = {
        'total': total_items,
        'lost': total_lost,
        'found': total_found,
        'resolved': total_resolved
    }

    return render_template(
        'index.html',
        stats=stats,
        recent_lost=recent_lost,
        recent_found=recent_found
    )


# ============================================================================
# ROUTE 2: Browse Lost Items
# ============================================================================
@app.route('/lost-items')
def lost_items():
    """
    Browse and search all reported lost items with category and text filters.
    Newly submitted items appear first (ORDER BY id DESC).
    """
    query = request.args.get('q', '').strip()
    category = request.args.get('category', '').strip()

    conn = get_db_connection()

    # Build parameterized dynamic SQL query based on filters
    sql = "SELECT * FROM items WHERE type = 'lost'"
    params = []

    if query:
        sql += " AND (title LIKE ? OR description LIKE ? OR location LIKE ?)"
        wildcard = f"%{query}%"
        params.extend([wildcard, wildcard, wildcard])

    if category:
        sql += " AND category = ?"
        params.append(category)

    # Order by newest reports first
    sql += " ORDER BY id DESC"

    items = conn.execute(sql, params).fetchall()
    conn.close()

    return render_template(
        'lost_items.html',
        items=items,
        search_query=query,
        selected_category=category
    )


# ============================================================================
# ROUTE 3: Browse Found Items
# ============================================================================
@app.route('/found-items')
def found_items():
    """
    Browse and search all reported found items with category and text filters.
    Newly submitted items appear first (ORDER BY id DESC).
    """
    query = request.args.get('q', '').strip()
    category = request.args.get('category', '').strip()

    conn = get_db_connection()

    # Build parameterized dynamic SQL query based on filters
    sql = "SELECT * FROM items WHERE type = 'found'"
    params = []

    if query:
        sql += " AND (title LIKE ? OR description LIKE ? OR location LIKE ?)"
        wildcard = f"%{query}%"
        params.extend([wildcard, wildcard, wildcard])

    if category:
        sql += " AND category = ?"
        params.append(category)

    # Order by newest reports first
    sql += " ORDER BY id DESC"

    items = conn.execute(sql, params).fetchall()
    conn.close()

    return render_template(
        'found_items.html',
        items=items,
        search_query=query,
        selected_category=category
    )


# ============================================================================
# ROUTE 4: Report Lost Item
# ============================================================================
@app.route('/report-lost', methods=['GET', 'POST'])
@report_access_required
def report_lost():
    """
    Form to report a misplaced or lost item on campus.
    Validates all inputs, saves image to uploads/, and records entry in SQLite.
    """
    if request.method == 'POST':
        if not validate_csrf_token():
            flash('Security validation failed (invalid CSRF token). Please try again.', 'danger')
            return render_template('report_lost.html', form_data=request.form), 403

        image_file = request.files.get('image')
        cleaned, errors = validate_item_form(request.form, item_type='lost', image_file=image_file)

        # If validation failed, display clear error messages and retain entered values
        if errors:
            for err in errors:
                flash(err, 'danger')
            return render_template('report_lost.html', form_data=request.form), 400

        # Process and save safe image upload
        image_filename = None
        if cleaned['has_image']:
            original_filename = secure_filename(image_file.filename)
            ext = original_filename.rsplit('.', 1)[1].lower() if '.' in original_filename else 'jpg'
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            unique_id = uuid.uuid4().hex[:6]
            image_filename = f"lost_{timestamp}_{unique_id}.{ext}"
            image_file.save(os.path.join(app.config['UPLOAD_FOLDER'], image_filename))

        # Associate report with logged-in student (None if submitted by admin without student session)
        student_id = session.get('student_id')

        # Insert record into database using parameterized query
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO items (
                type, title, category, location, date_event, description,
                image_filename, contact_name, contact_email, contact_phone,
                item_custody, verification_question, status, student_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                'lost', cleaned['title'], cleaned['category'], cleaned['location'],
                cleaned['date_event'], cleaned['description'], image_filename,
                cleaned['contact_name'], cleaned['contact_email'], cleaned['contact_phone'],
                None, None, 'Active', student_id
            )
        )
        new_item_id = cursor.lastrowid

        # Stage 3 AI Smart Match: Check for immediate potential matches among active found reports
        active_found_rows = conn.execute(
            "SELECT * FROM items WHERE type = 'found' AND status = 'Active'"
        ).fetchall()
        active_found_items = [dict(r) for r in active_found_rows]
        new_lost_dict = {
            'id': new_item_id,
            'type': 'lost',
            'title': cleaned['title'],
            'category': cleaned['category'],
            'location': cleaned['location'],
            'date_event': cleaned['date_event'],
            'description': cleaned['description']
        }
        initial_matches = find_matches_for_lost_item(new_lost_dict, active_found_items, threshold=50, top_k=3)

        conn.commit()
        conn.close()

        if initial_matches:
            top_score = initial_matches[0]['score']
            flash(
                f"Your lost report has been submitted! AI Smart Match identified {len(initial_matches)} potential match(es) (up to {top_score}% match). Check the AI Smart Matches section below!",
                'success'
            )
        else:
            flash('Your lost item report has been successfully submitted! Students and campus staff can now see your listing.', 'success')

        return redirect(url_for('item_detail', item_id=new_item_id))

    return render_template('report_lost.html', form_data={})


# ============================================================================
# ROUTE 5: Report Found Item
# ============================================================================
@app.route('/report-found', methods=['GET', 'POST'])
@report_access_required
def report_found():
    """
    Form to report an item found on campus.
    Captures custody info and an ownership verification question to protect claimants.
    """
    if request.method == 'POST':
        if not validate_csrf_token():
            flash('Security validation failed (invalid CSRF token). Please try again.', 'danger')
            return render_template('report_found.html', form_data=request.form), 403

        image_file = request.files.get('image')
        cleaned, errors = validate_item_form(request.form, item_type='found', image_file=image_file)

        # If validation failed, display clear error messages and retain entered values
        if errors:
            for err in errors:
                flash(err, 'danger')
            return render_template('report_found.html', form_data=request.form), 400

        # Process and save safe image upload
        image_filename = None
        if cleaned['has_image']:
            original_filename = secure_filename(image_file.filename)
            ext = original_filename.rsplit('.', 1)[1].lower() if '.' in original_filename else 'jpg'
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            unique_id = uuid.uuid4().hex[:6]
            image_filename = f"found_{timestamp}_{unique_id}.{ext}"
            image_file.save(os.path.join(app.config['UPLOAD_FOLDER'], image_filename))

        # Associate report with logged-in student (None if submitted by admin without student session)
        student_id = session.get('student_id')

        # Insert record into database using parameterized query
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO items (
                type, title, category, location, date_event, description,
                image_filename, contact_name, contact_email, contact_phone,
                item_custody, verification_question, status, student_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                'found', cleaned['title'], cleaned['category'], cleaned['location'],
                cleaned['date_event'], cleaned['description'], image_filename,
                cleaned['contact_name'], cleaned['contact_email'], cleaned['contact_phone'],
                cleaned['item_custody'], cleaned['verification_question'], 'Active', student_id
            )
        )
        new_item_id = cursor.lastrowid
        conn.commit()
        conn.close()

        flash('Thank you for helping the campus community! Your found item report has been registered successfully.', 'success')
        return redirect(url_for('item_detail', item_id=new_item_id))

    return render_template('report_found.html', form_data={})


# ============================================================================
# ROUTE 6: Item Details Page
# ============================================================================
@app.route('/item/<int:item_id>')
def item_detail(item_id):
    """
    Display comprehensive details for a specific lost or found item.
    Shows image, location, dates, custody details, verification question,
    and reporter contact information.
    """
    conn = get_db_connection()
    item = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()

    # Get up to 3 related items in the same category
    related_items = []
    potential_matches = []

    if item:
        related_items = conn.execute(
            "SELECT * FROM items WHERE category = ? AND id != ? LIMIT 3",
            (item['category'], item_id)
        ).fetchall()

        # Stage 3: AI-Based Lost-Found Smart Match
        # If this is a lost item, compare against all active found items
        if item['type'] == 'lost':
            active_found_rows = conn.execute(
                "SELECT * FROM items WHERE type = 'found' AND status = 'Active' ORDER BY id DESC"
            ).fetchall()
            active_found_items = [dict(r) for r in active_found_rows]
            potential_matches = find_matches_for_lost_item(
                dict(item),
                active_found_items,
                threshold=50,
                top_k=5
            )

    conn.close()

    if item is None:
        abort(404)

    return render_template(
        'item_detail.html',
        item=item,
        related_items=related_items,
        potential_matches=potential_matches
    )


# ============================================================================
# STUDENT AUTHENTICATION & DASHBOARD ROUTES (Signup / Login / Dashboard)
# ============================================================================
@app.route('/student/signup', methods=['GET', 'POST'])
def student_signup():
    """Register a new student account with hashed password stored in SQLite."""
    if session.get('student_id'):
        return redirect(url_for('student_dashboard'))

    if request.method == 'POST':
        if not validate_csrf_token():
            flash('Security validation failed (invalid CSRF token). Please try again.', 'danger')
            return render_template('student_signup.html', form_data=request.form), 403

        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')

        errors = []
        if not name:
            errors.append('Full name is required.')
        elif len(name) < 2:
            errors.append('Name must be at least 2 characters long.')

        if not email:
            errors.append('College email address is required.')
        elif not is_valid_email(email):
            errors.append('Please enter a valid email address (e.g. student@college.edu).')

        if not password:
            errors.append('Password is required.')
        elif len(password) < 6:
            errors.append('Password must be at least 6 characters long.')

        if not confirm_password:
            errors.append('Please confirm your password.')
        elif password != confirm_password:
            errors.append('Passwords do not match.')

        conn = get_db_connection()
        if not errors:
            existing = conn.execute("SELECT id FROM students WHERE email = ?", (email,)).fetchone()
            if existing:
                errors.append('An account with this email already exists. Please log in instead.')

        if errors:
            conn.close()
            for err in errors:
                flash(err, 'danger')
            return render_template('student_signup.html', form_data=request.form), 400

        password_hash = generate_password_hash(password)
        conn.execute(
            "INSERT INTO students (name, email, password_hash) VALUES (?, ?, ?)",
            (name, email, password_hash)
        )
        conn.commit()
        conn.close()

        flash('Student account created successfully! Please log in with your email and password.', 'success')
        return redirect(url_for('student_login'))

    return render_template('student_signup.html', form_data={})


@app.route('/student/login', methods=['GET', 'POST'])
def student_login():
    """Authenticate an existing student against the SQLite students table."""
    if session.get('student_id'):
        return redirect(url_for('student_dashboard'))

    next_url = request.args.get('next', '') or request.form.get('next', '')

    if request.method == 'POST':
        if not validate_csrf_token():
            flash('Security validation failed (invalid CSRF token). Please try again.', 'danger')
            return render_template('student_login.html', next_url=next_url), 403

        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')

        if not email or not password:
            flash('Please enter both your email address and password.', 'danger')
            return render_template('student_login.html', next_url=next_url, email=email), 400

        conn = get_db_connection()
        student = conn.execute("SELECT * FROM students WHERE email = ?", (email,)).fetchone()
        conn.close()

        if not student or not check_password_hash(student['password_hash'], password):
            flash('Invalid student email or password.', 'danger')
            return render_template('student_login.html', next_url=next_url, email=email), 401

        # Set student session keys independently of admin session
        session['student_id'] = student['id']
        session['student_name'] = student['name']
        session['student_email'] = student['email']
        session['_csrf_token'] = secrets.token_hex(32)

        flash(f"Welcome back, {student['name']}!", 'success')
        if is_safe_redirect_url(next_url):
            return redirect(next_url)
        return redirect(url_for('student_dashboard'))

    return render_template('student_login.html', next_url=next_url)


@app.route('/student/logout', methods=['POST'])
@student_required
def student_logout():
    """Sign out of the current student session without affecting admin session."""
    if not validate_csrf_token():
        flash('Invalid security token.', 'danger')
        return redirect(url_for('student_dashboard'))

    session.pop('student_id', None)
    session.pop('student_name', None)
    session.pop('student_email', None)
    session['_csrf_token'] = secrets.token_hex(32)
    flash('You have been logged out of your student account.', 'info')
    return redirect(url_for('home'))


@app.route('/student/dashboard')
@student_required
def student_dashboard():
    """
    Student-only dashboard displaying ONLY the logged-in student's
    submitted lost and found reports, their status, and dynamic
    AI Smart Matches for the student's active lost items.
    """
    student_id = session['student_id']
    type_filter = request.args.get('type', 'all')
    status_filter = request.args.get('status', 'all')

    conn = get_db_connection()

    # Fetch all reports belonging ONLY to the logged-in student in one query
    all_student_rows = conn.execute(
        "SELECT * FROM items WHERE student_id = ? ORDER BY id DESC",
        (student_id,)
    ).fetchall()

    # Compute personal metrics and extract active lost reports in Python
    total_reports = len(all_student_rows)
    active_lost = sum(1 for r in all_student_rows if r['type'] == 'lost' and r['status'] == 'Active')
    active_found = sum(1 for r in all_student_rows if r['type'] == 'found' and r['status'] == 'Active')
    resolved_reports = sum(1 for r in all_student_rows if r['status'] in ('Claimed', 'Resolved'))

    # Apply requested UI filters for the student's reports table
    my_items = [
        r for r in all_student_rows
        if (type_filter not in {'lost', 'found'} or r['type'] == type_filter)
        and (status_filter not in ALLOWED_ITEM_STATUSES or r['status'] == status_filter)
    ]

    # Dynamically find potential matches for the student's active lost items
    student_active_lost = [
        dict(r) for r in all_student_rows
        if r['type'] == 'lost' and r['status'] == 'Active'
    ]

    potential_matches = []
    if student_active_lost:
        # Only match against active found reports submitted by registered students
        active_found_rows = conn.execute(
            "SELECT * FROM items WHERE type = 'found' AND status = 'Active' AND student_id IS NOT NULL ORDER BY id DESC"
        ).fetchall()
        active_found_items = [dict(r) for r in active_found_rows]

        # Deduplicate by found_item_id, keeping the highest-scoring match
        best_by_found_id = {}
        for lost_item in student_active_lost:
            matches = find_matches_for_lost_item(
                lost_item,
                active_found_items,
                threshold=50,
                top_k=5
            )
            for m in matches:
                found_item = m['found_item']
                found_id = found_item['id']
                existing = best_by_found_id.get(found_id)
                if existing is None or m['score'] > existing['score']:
                    # Only include safe preview fields (no finder contact details)
                    best_by_found_id[found_id] = {
                        'lost_item_id': lost_item['id'],
                        'lost_item_title': lost_item['title'],
                        'found_item_id': found_id,
                        'found_item_title': found_item['title'],
                        'found_item_category': found_item['category'],
                        'found_item_location': found_item['location'],
                        'found_item_image': found_item['image_filename'],
                        'score': m['score'],
                        'match_label': m['match_label'],
                        'badge_color': m['badge_color'],
                        'factors': m['factors'],
                    }

        potential_matches = sorted(
            best_by_found_id.values(),
            key=lambda x: (x['score'], x['found_item_id']),
            reverse=True
        )

    conn.close()

    metrics = {
        'total': total_reports,
        'active_lost': active_lost,
        'active_found': active_found,
        'resolved': resolved_reports
    }

    return render_template(
        'student_dashboard.html',
        items=my_items,
        metrics=metrics,
        potential_matches=potential_matches,
        current_type=type_filter,
        current_status=status_filter
    )


@app.route('/student/report/<int:item_id>/edit', methods=['GET', 'POST'])
@student_required
def student_edit_report(item_id):
    """Allow a student to edit ONLY their own submitted report."""
    conn = get_db_connection()
    item = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()

    if item is None:
        conn.close()
        abort(404)

    # Strictly prevent viewing or modifying other students' reports
    if item['student_id'] != session['student_id']:
        conn.close()
        abort(403)

    if request.method == 'POST':
        if not validate_csrf_token():
            conn.close()
            flash('Security validation failed (invalid CSRF token).', 'danger')
            return render_template('student_edit_report.html', item=item, form_data=request.form), 403

        image_file = request.files.get('image')
        cleaned, errors = validate_item_form(request.form, item_type=item['type'], image_file=image_file)

        if errors:
            conn.close()
            for err in errors:
                flash(err, 'danger')
            return render_template('student_edit_report.html', item=item, form_data=request.form), 400

        image_filename = item['image_filename']
        if cleaned['has_image']:
            original_filename = secure_filename(image_file.filename)
            ext = original_filename.rsplit('.', 1)[1].lower() if '.' in original_filename else 'jpg'
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            unique_id = uuid.uuid4().hex[:6]
            image_filename = f"{item['type']}_{timestamp}_{unique_id}.{ext}"
            image_file.save(os.path.join(app.config['UPLOAD_FOLDER'], image_filename))

        conn.execute(
            """
            UPDATE items
            SET title = ?, category = ?, location = ?, date_event = ?, description = ?,
                image_filename = ?, contact_name = ?, contact_email = ?, contact_phone = ?,
                item_custody = ?, verification_question = ?
            WHERE id = ? AND student_id = ?
            """,
            (
                cleaned['title'], cleaned['category'], cleaned['location'],
                cleaned['date_event'], cleaned['description'], image_filename,
                cleaned['contact_name'], cleaned['contact_email'], cleaned['contact_phone'],
                cleaned['item_custody'], cleaned['verification_question'],
                item_id, session['student_id']
            )
        )
        conn.commit()
        conn.close()
        flash(f"Your report #{item_id} has been updated.", 'success')
        return redirect(url_for('student_dashboard'))

    conn.close()
    return render_template('student_edit_report.html', item=item, form_data=dict(item))


@app.route('/student/report/<int:item_id>/resolve', methods=['POST'])
@student_required
def student_resolve_report(item_id):
    """Allow a student to mark ONLY their own report as Resolved or Active."""
    if not validate_csrf_token():
        flash('Security validation failed (invalid CSRF token).', 'danger')
        return redirect(url_for('student_dashboard'))

    conn = get_db_connection()
    item = conn.execute("SELECT id, student_id FROM items WHERE id = ?", (item_id,)).fetchone()
    if item is None:
        conn.close()
        abort(404)

    if item['student_id'] != session['student_id']:
        conn.close()
        abort(403)

    new_status = request.form.get('status', 'Resolved').strip()
    if new_status not in {'Active', 'Resolved'}:
        conn.close()
        flash('Invalid status update.', 'danger')
        return redirect(url_for('student_dashboard'))

    conn.execute(
        "UPDATE items SET status = ? WHERE id = ? AND student_id = ?",
        (new_status, item_id, session['student_id'])
    )
    conn.commit()
    conn.close()
    flash(f"Report #{item_id} marked as '{new_status}'.", 'success')
    return redirect(url_for('student_dashboard'))


@app.route('/student/report/<int:item_id>/delete', methods=['POST'])
@student_required
def student_delete_report(item_id):
    """Allow a student to delete ONLY their own report."""
    if not validate_csrf_token():
        flash('Security validation failed (invalid CSRF token).', 'danger')
        return redirect(url_for('student_dashboard'))

    conn = get_db_connection()
    item = conn.execute("SELECT id, student_id FROM items WHERE id = ?", (item_id,)).fetchone()
    if item is None:
        conn.close()
        abort(404)

    if item['student_id'] != session['student_id']:
        conn.close()
        abort(403)

    conn.execute(
        "DELETE FROM items WHERE id = ? AND student_id = ?",
        (item_id, session['student_id'])
    )
    conn.commit()
    conn.close()
    flash(f"Report #{item_id} has been deleted.", 'info')
    return redirect(url_for('student_dashboard'))


# ============================================================================
# ADMIN AUTHENTICATION ROUTES (Login / Logout)
# ============================================================================
@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    """Authenticate campus proctor / administrator using environment-configured credentials."""
    if session.get('is_admin'):
        return redirect(url_for('admin_dashboard'))

    next_url = request.args.get('next', '') or request.form.get('next', '')

    if request.method == 'POST':
        if not validate_csrf_token():
            flash('Security validation failed (invalid CSRF token). Please try again.', 'danger')
            return render_template('admin_login.html', next_url=next_url), 403

        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        ok, error_msg = verify_admin_credentials(username, password)
        if not ok:
            flash(error_msg, 'danger')
            return render_template('admin_login.html', next_url=next_url, username=username), 401

        # Update admin session keys without disturbing student session
        session['is_admin'] = True
        session['admin_username'] = username
        session['_csrf_token'] = secrets.token_hex(32)

        flash('Signed in to the Admin Dashboard.', 'success')
        if is_safe_redirect_url(next_url):
            return redirect(next_url)
        return redirect(url_for('admin_dashboard'))

    return render_template('admin_login.html', next_url=next_url)


@app.route('/admin/logout', methods=['POST'])
@admin_required
def admin_logout():
    """Sign out of the administrator session."""
    if not validate_csrf_token():
        flash('Invalid security token.', 'danger')
        return redirect(url_for('admin_dashboard'))

    session.pop('is_admin', None)
    session.pop('admin_username', None)
    session.pop('_csrf_token', None)
    flash('You have been logged out of the Admin Dashboard.', 'info')
    return redirect(url_for('home'))


# ============================================================================
# ROUTE 7: Admin Dashboard Page
# ============================================================================
@app.route('/admin')
@admin_required
def admin_dashboard():
    """
    College Proctor / Administrative overview to review, filter,
    track, and resolve all lost & found items.
    """
    status_filter = request.args.get('status', 'all')
    type_filter = request.args.get('type', 'all')

    conn = get_db_connection()

    # Live metrics from SQLite database
    total_items = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    active_lost = conn.execute("SELECT COUNT(*) FROM items WHERE type = 'lost' AND status = 'Active'").fetchone()[0]
    active_found = conn.execute("SELECT COUNT(*) FROM items WHERE type = 'found' AND status = 'Active'").fetchone()[0]
    resolved_items = conn.execute("SELECT COUNT(*) FROM items WHERE status IN ('Claimed', 'Resolved')").fetchone()[0]

    # Query items list based on filter
    sql = "SELECT * FROM items WHERE 1=1"
    params = []

    if status_filter != 'all':
        sql += " AND status = ?"
        params.append(status_filter)

    if type_filter != 'all':
        sql += " AND type = ?"
        params.append(type_filter)

    sql += " ORDER BY id DESC"

    items = conn.execute(sql, params).fetchall()
    conn.close()

    metrics = {
        'total': total_items,
        'active_lost': active_lost,
        'active_found': active_found,
        'resolved': resolved_items
    }

    return render_template(
        'admin.html',
        items=items,
        metrics=metrics,
        current_status=status_filter,
        current_type=type_filter
    )


# Admin action to toggle status (e.g. mark as Resolved / Claimed)
@app.route('/admin/resolve/<int:item_id>', methods=['POST'])
@admin_required
def admin_resolve(item_id):
    """Mark an item as Resolved, Claimed, or Active."""
    if not validate_csrf_token():
        flash('Security validation failed (invalid CSRF token).', 'danger')
        return redirect(url_for('admin_dashboard'))

    new_status = request.form.get('status', 'Resolved').strip()
    if new_status not in ALLOWED_ITEM_STATUSES:
        flash('Invalid status value.', 'danger')
        return redirect(url_for('admin_dashboard'))

    conn = get_db_connection()
    conn.execute("UPDATE items SET status = ? WHERE id = ?", (new_status, item_id))
    conn.commit()
    conn.close()
    flash(f"Item #{item_id} status updated to '{new_status}'.", 'success')
    return redirect(url_for('admin_dashboard'))


# Admin action to delete an item record
@app.route('/admin/delete/<int:item_id>', methods=['POST'])
@admin_required
def admin_delete(item_id):
    """Delete an item record from the database."""
    if not validate_csrf_token():
        flash('Security validation failed (invalid CSRF token).', 'danger')
        return redirect(url_for('admin_dashboard'))

    conn = get_db_connection()
    conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
    conn.commit()
    conn.close()
    flash(f"Item #{item_id} has been deleted successfully.", 'info')
    return redirect(url_for('admin_dashboard'))


# ============================================================================
# ROUTE: Serve Uploaded Files
# ============================================================================
@app.route('/uploads/<filename>')
def uploaded_file(filename):
    """Serve uploaded images securely from uploads directory."""
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)


# ============================================================================
# PWA ROUTES (Manifest, Service Worker, Offline Page)
# ============================================================================
@app.route('/manifest.json')
def manifest():
    """Serve the Web App Manifest with the proper MIME type at root scope."""
    response = make_response(
        send_from_directory(app.static_folder, 'manifest.json', mimetype='application/manifest+json')
    )
    response.headers['Cache-Control'] = 'no-cache'
    return response


@app.route('/sw.js')
def service_worker():
    """Serve the Service Worker from root scope so it controls all routes."""
    response = make_response(
        send_from_directory(app.static_folder, 'sw.js', mimetype='application/javascript')
    )
    response.headers['Service-Worker-Allowed'] = '/'
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    return response


@app.route('/offline')
def offline():
    """Serve offline fallback page when the user has no network connectivity."""
    return render_template('offline.html')


# ============================================================================
# ERROR HANDLERS
# ============================================================================
@app.errorhandler(413)
def request_entity_too_large(e):
    """Handle files exceeding max allowed upload size (5MB)."""
    flash('File size is too large! Maximum allowed upload size is 5MB.', 'danger')
    return redirect(request.url)


@app.errorhandler(403)
def forbidden_error(e):
    """Custom 403 Forbidden error page."""
    return render_template('403.html'), 403


@app.errorhandler(404)
def page_not_found(e):
    """Custom 404 error page."""
    return render_template('404.html'), 404


@app.errorhandler(500)
def internal_server_error(e):
    """Custom 500 error page."""
    return render_template('500.html'), 500


# Ensure SQLite schema is initialized even when started via WSGI (gunicorn / waitress)
init_db()

# Application entry point
if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    host = os.environ.get('HOST', '127.0.0.1')
    app.run(host=host, port=port, debug=DEBUG_MODE)
