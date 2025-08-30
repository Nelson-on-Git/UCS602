import os
import sqlite3
from flask import Flask, render_template, request, redirect, url_for, session, send_from_directory, flash
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from datetime import datetime

# Initialize the Flask application
app = Flask(__name__)
app.secret_key = 'your_super_secret_key_here'  # Change this to a random string in production

# --- Database Setup and Management ---
DATABASE = 'portal.db'
UPLOAD_FOLDER = 'uploads'
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

def get_db_connection():
    """Connect to the SQLite database."""
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    """Initialize the database with tables and sample data."""
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()

    # Create users table
    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL
        )
    ''')

    # Create subjects table
    c.execute('''
        CREATE TABLE IF NOT EXISTS subjects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_name TEXT UNIQUE NOT NULL
        )
    ''')

    # Create materials table
    c.execute('''
        CREATE TABLE IF NOT EXISTS materials (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file_name TEXT NOT NULL,
            subject_id INTEGER NOT NULL,
            uploaded_by TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            file_path TEXT NOT NULL,
            FOREIGN KEY (subject_id) REFERENCES subjects(id)
        )
    ''')
    
    # Check if a staff user and some subjects already exist to avoid duplicates
    c.execute("SELECT COUNT(*) FROM users WHERE role = 'staff'")
    if c.fetchone()[0] == 0:
        c.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)", 
                  ('staff', generate_password_hash('password'), 'staff'))
        c.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)", 
                  ('student', generate_password_hash('password'), 'student'))

    c.execute("SELECT COUNT(*) FROM subjects")
    if c.fetchone()[0] == 0:
        subjects_list = [
            'Web Application Development',
            'Operating System',
            'Computer Networks',
            'Soft Skills',
            'Fundamentals of Data Science'
        ]
        for subject in subjects_list:
            c.execute("INSERT INTO subjects (subject_name) VALUES (?)", (subject,))

    conn.commit()
    conn.close()

# Ensure the upload directory exists
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
init_db()

# --- Utility Functions ---
def get_user_role():
    """Get the current user's role from the session."""
    return session.get('role')

def is_staff():
    """Check if the current user is a staff member."""
    return get_user_role() == 'staff'

def is_student():
    """Check if the current user is a student."""
    return get_user_role() == 'student'

def get_all_subjects():
    """Retrieve all subjects from the database."""
    conn = get_db_connection()
    subjects = conn.execute('SELECT * FROM subjects').fetchall()
    conn.close()
    return subjects

# --- Routes ---
@app.route('/')
def home():
    """Redirects to the login page."""
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    """Handle user login and authentication."""
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        role = request.form['role']
        
        conn = get_db_connection()
        user = conn.execute('SELECT * FROM users WHERE username = ? AND role = ?', (username, role)).fetchone()
        conn.close()

        if user and check_password_hash(user['password'], password):
            session['logged_in'] = True
            session['username'] = user['username']
            session['role'] = user['role']
            flash('Login successful!', 'success')
            if user['role'] == 'staff':
                return redirect(url_for('staff_dashboard'))
            else:
                return redirect(url_for('student_dashboard'))
        else:
            flash('Invalid username or password.', 'error')
    
    return render_template('login.html')

@app.route('/logout')
def logout():
    """Log out the current user."""
    session.pop('logged_in', None)
    session.pop('username', None)
    session.pop('role', None)
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))

@app.route('/staff/dashboard', methods=['GET', 'POST'])
def staff_dashboard():
    """Staff dashboard for uploading materials."""
    if not is_staff():
        flash('Unauthorized access.', 'error')
        return redirect(url_for('login'))

    conn = get_db_connection()
    subjects = conn.execute('SELECT * FROM subjects').fetchall()
    materials = conn.execute('''
        SELECT m.id, m.file_name, s.subject_name, m.timestamp
        FROM materials m
        JOIN subjects s ON m.subject_id = s.id
        ORDER BY m.timestamp DESC
    ''').fetchall()
    conn.close()

    if request.method == 'POST':
        subject_id = request.form['subject']
        file = request.files['file']

        if file.filename == '':
            flash('No file selected.', 'error')
            return redirect(request.url)
        
        # Security check for allowed file types
        allowed_extensions = {'pdf', 'docx', 'txt', 'ppt', 'jpg', 'jpeg', 'png'}
        filename = secure_filename(file.filename)
        if '.' in filename and filename.rsplit('.', 1)[1].lower() in allowed_extensions:
            subject_name = next((s['subject_name'] for s in subjects if str(s['id']) == subject_id), None)
            if not subject_name:
                flash('Invalid subject.', 'error')
                return redirect(request.url)
            
            # Create subject-specific directory if it doesn't exist
            subject_folder = os.path.join(app.config['UPLOAD_FOLDER'], subject_name.replace(' ', '_'))
            os.makedirs(subject_folder, exist_ok=True)

            file_path = os.path.join(subject_folder, filename)
            file.save(file_path)

            conn = get_db_connection()
            conn.execute('''
                INSERT INTO materials (file_name, subject_id, uploaded_by, timestamp, file_path)
                VALUES (?, ?, ?, ?, ?)
            ''', (filename, subject_id, session['username'], datetime.now().strftime('%Y-%m-%d %H:%M:%S'), file_path))
            conn.commit()
            conn.close()

            flash('File uploaded successfully!', 'success')
            return redirect(url_for('staff_dashboard'))
        else:
            flash('Invalid file type. Allowed: PDF, DOCX, TXT, PPT, JPG, JPEG, PNG', 'error')
    
    return render_template('staff_dashboard.html', subjects=subjects, materials=materials)

@app.route('/student/dashboard')
def student_dashboard():
    """Student dashboard for browsing and downloading materials."""
    if not is_student():
        flash('Unauthorized access.', 'error')
        return redirect(url_for('login'))

    conn = get_db_connection()
    subjects_data = conn.execute('SELECT id, subject_name FROM subjects ORDER BY subject_name').fetchall()
    
    materials_by_subject = {}
    for subject in subjects_data:
        materials = conn.execute('''
            SELECT id, file_name, uploaded_by, timestamp, file_path
            FROM materials
            WHERE subject_id = ?
            ORDER BY timestamp DESC
        ''', (subject['id'],)).fetchall()
        materials_by_subject[subject['subject_name']] = materials
    
    conn.close()

    # Define icons for each subject
    subject_icons = {
        'Web Application Development': '🌐',
        'Operating System': '🖥️',
        'Computer Networks': '🔗',
        'Soft Skills': '🤝',
        'Fundamentals of Data Science': '📊'
    }

    return render_template('student_dashboard.html', 
                           materials_by_subject=materials_by_subject,
                           subject_icons=subject_icons)

@app.route('/download/<subject_name>/<filename>')
def download_file(subject_name, filename):
    """Serve a file for download."""
    safe_subject_name = secure_filename(subject_name)
    safe_filename = secure_filename(filename)
    return send_from_directory(
        os.path.join(app.config['UPLOAD_FOLDER'], safe_subject_name),
        safe_filename,
        as_attachment=True
    )

if __name__ == '__main__':
    app.run(debug=True)
