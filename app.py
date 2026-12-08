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
from werkzeug.security import check_password_hash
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


@app.context_processor
def inject_global_data():
    """Inject common variables (categories, current year, CSRF token, auth flag) into all templates."""
    return {
        'all_categories': CATEGORIES,
        'current_year': datetime.now().year,
        'csrf_token': get_csrf_token,
        'is_admin': bool(session.get('is_admin'))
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
def report_lost():
    """
    Form to report a misplaced or lost item on campus.
    Validates all inputs, saves image to uploads/, and records entry in SQLite.
    """
    if request.method == 'POST':
        # Retrieve and sanitize input fields
        title = request.form.get('title', '').strip()
        category = request.form.get('category', '').strip()
        location = request.form.get('location', '').strip()
        date_event = request.form.get('date_event', '').strip()
        description = request.form.get('description', '').strip()
        contact_name = request.form.get('contact_name', '').strip()
        contact_email = request.form.get('contact_email', '').strip()
        contact_phone = request.form.get('contact_phone', '').strip()

        # Comprehensive server-side validation
        errors = []
        if not title:
            errors.append('Item Title is required.')
        elif len(title) < 2:
            errors.append('Item Title must be at least 2 characters long.')

        if not category or category not in CATEGORIES:
            errors.append('Please select a valid item category from the list.')

        if not date_event:
            errors.append('Date lost is required.')
        elif not is_valid_date(date_event):
            errors.append('Please provide a valid date in YYYY-MM-DD format.')

        if not location:
            errors.append('Campus location where the item was lost is required.')

        if not description:
            errors.append('Detailed item description is required.')

        if not contact_name:
            errors.append('Your name is required.')

        if not contact_email:
            errors.append('Contact email is required.')
        elif not is_valid_email(contact_email):
            errors.append('Please enter a valid email address (e.g. student@college.edu).')

        # Check optional uploaded image
        image_file = request.files.get('image')
        has_image = image_file and image_file.filename != ''
        if has_image and not allowed_file(image_file.filename):
            errors.append('Invalid image format. Allowed formats are: JPG, JPEG, PNG, WEBP.')

        # If validation failed, display clear error messages and retain entered values
        if errors:
            for err in errors:
                flash(err, 'danger')
            return render_template('report_lost.html', form_data=request.form), 400

        # Process and save safe image upload
        image_filename = None
        if has_image:
            original_filename = secure_filename(image_file.filename)
            ext = original_filename.rsplit('.', 1)[1].lower() if '.' in original_filename else 'jpg'
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            unique_id = uuid.uuid4().hex[:6]
            image_filename = f"lost_{timestamp}_{unique_id}.{ext}"
            image_file.save(os.path.join(app.config['UPLOAD_FOLDER'], image_filename))

        # Insert record into database using parameterized query
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO items (
                type, title, category, location, date_event, description,
                image_filename, contact_name, contact_email, contact_phone,
                item_custody, verification_question, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                'lost', title, category, location, date_event, description,
                image_filename, contact_name, contact_email, contact_phone,
                None, None, 'Active'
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
            'title': title,
            'category': category,
            'location': location,
            'date_event': date_event,
            'description': description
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
def report_found():
    """
    Form to report an item found on campus.
    Captures custody info and an ownership verification question to protect claimants.
    """
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        category = request.form.get('category', '').strip()
        location = request.form.get('location', '').strip()
        date_event = request.form.get('date_event', '').strip()
        description = request.form.get('description', '').strip()
        item_custody = request.form.get('item_custody', '').strip()
        verification_question = request.form.get('verification_question', '').strip()
        contact_name = request.form.get('contact_name', '').strip()
        contact_email = request.form.get('contact_email', '').strip()
        contact_phone = request.form.get('contact_phone', '').strip()

        # Comprehensive server-side validation
        errors = []
        if not title:
            errors.append('Item Title / Name is required.')
        elif len(title) < 2:
            errors.append('Item Title must be at least 2 characters long.')

        if not category or category not in CATEGORIES:
            errors.append('Please select a valid item category from the list.')

        if not date_event:
            errors.append('Date found is required.')
        elif not is_valid_date(date_event):
            errors.append('Please provide a valid date in YYYY-MM-DD format.')

        if not location:
            errors.append('Campus location where the item was found is required.')

        if not description:
            errors.append('Item description is required.')

        if not item_custody:
            errors.append('Current custody / whereabouts of the item is required (e.g. Kept with Finder, Deposited at Security).')

        if not contact_name:
            errors.append('Finder name is required.')

        if not contact_email:
            errors.append('Contact email is required.')
        elif not is_valid_email(contact_email):
            errors.append('Please enter a valid email address (e.g. finder@college.edu).')

        # Check optional uploaded image
        image_file = request.files.get('image')
        has_image = image_file and image_file.filename != ''
        if has_image and not allowed_file(image_file.filename):
            errors.append('Invalid image format. Allowed formats are: JPG, JPEG, PNG, WEBP.')

        # If validation failed, display clear error messages and retain entered values
        if errors:
            for err in errors:
                flash(err, 'danger')
            return render_template('report_found.html', form_data=request.form), 400

        # Process and save safe image upload
        image_filename = None
        if has_image:
            original_filename = secure_filename(image_file.filename)
            ext = original_filename.rsplit('.', 1)[1].lower() if '.' in original_filename else 'jpg'
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            unique_id = uuid.uuid4().hex[:6]
            image_filename = f"found_{timestamp}_{unique_id}.{ext}"
            image_file.save(os.path.join(app.config['UPLOAD_FOLDER'], image_filename))

        # Insert record into database using parameterized query
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO items (
                type, title, category, location, date_event, description,
                image_filename, contact_name, contact_email, contact_phone,
                item_custody, verification_question, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                'found', title, category, location, date_event, description,
                image_filename, contact_name, contact_email, contact_phone,
                item_custody, verification_question, 'Active'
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

        # Rotate session state on successful login
        session.clear()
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
