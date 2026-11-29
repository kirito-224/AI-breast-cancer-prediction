from flask import Flask, request, render_template, make_response, session, url_for, redirect, jsonify
from flask_wtf.csrf import CSRFProtect
import io
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet
import datetime
import os
import sqlite3
import hashlib
import json
import threading
from werkzeug.security import generate_password_hash, check_password_hash
import re
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
import secrets
import time
import logging
from pathlib import Path
from urllib.parse import urlsplit
from werkzeug.exceptions import HTTPException
from dotenv import load_dotenv
from services.prediction_service import (
    DIAGNOSTIC_FEATURES,
    ModelLoadError,
    PredictionError,
    PredictionInputError,
    PredictionService,
)
from database import db as database
from repositories import prediction_repository
from services import history_service
from services.example_data_service import load_wdbc_example
from routes.api import api_v1, handle_http_error
from services.ai.ai_service import AIService
from services.ai.base_provider import ProviderConfigurationError
from services.ai.gemini_provider import GeminiProvider
from services.ai.rag.retriever import EducationalRetriever

load_dotenv(Path(__file__).with_name('.env'))


def _env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {'1', 'true', 'yes', 'on'}


APP_ENV = os.environ.get('APP_ENV', 'development').strip().lower()
if APP_ENV not in {'development', 'testing', 'production'}:
    raise RuntimeError('APP_ENV must be development, testing, or production.')
configured_secret = os.environ.get('SECRET_KEY')
if APP_ENV == 'production' and not configured_secret:
    raise RuntimeError('SECRET_KEY must be configured when APP_ENV=production.')

app = Flask(__name__, template_folder='templates')
logger = logging.getLogger(__name__)
app.config['DATABASE'] = os.environ.get(
    'APP_DATABASE_PATH', str(Path(__file__).with_name('users.db'))
)
app.secret_key = configured_secret or secrets.token_hex(32)
app.config.update(
    ENVIRONMENT=APP_ENV,
    DEBUG=(APP_ENV != 'production' and _env_bool('FLASK_DEBUG', default=(APP_ENV == 'development'))),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=_env_bool('SESSION_COOKIE_SECURE', default=(APP_ENV == 'production')),
    MAX_CONTENT_LENGTH=64 * 1024,
    MAX_FORM_MEMORY_SIZE=64 * 1024,
    MAX_FORM_PARTS=100,
    WTF_CSRF_CHECK_DEFAULT=False,
    API_PREDICT_RATE_LIMIT=10,
    API_PREDICT_RATE_WINDOW_SECONDS=60,
    API_AI_RATE_LIMIT=5,
    API_AI_RATE_WINDOW_SECONDS=60,
)
csrf = CSRFProtect(app)


@app.before_request
def enforce_web_form_csrf():
    # The versioned JSON API performs its own token check in the API blueprint.
    if request.path == '/api/v1' or request.path.startswith('/api/v1/'):
        return None
    if not app.config.get('WTF_CSRF_ENABLED', True):
        return None
    csrf.protect()

MAIL_SENDER = os.environ.get('MAIL_SENDER', '')
MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD', '')
MAIL_SENDER_NAME = os.environ.get('MAIL_SENDER_NAME', 'Breast Cancer Predictor')
MAIL_SERVER = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
MAIL_PORT = int(os.environ.get('MAIL_PORT', '587'))

_initialized_database_paths = set()
_database_init_lock = threading.Lock()


def init_db(db_path=None):
    """Initialize schema additively; existing account tables and records are preserved."""
    return database.init_db(db_path or app.config['DATABASE'])


@app.before_request
def ensure_database_initialized():
    path = str(Path(app.config['DATABASE']).resolve())
    with _database_init_lock:
        if path not in _initialized_database_paths:
            init_db(path)
            _initialized_database_paths.add(path)
    # Remove prediction payloads from legacy signed cookies without logging values.
    session.pop('prediction', None)
    session.pop('visualization_data', None)

prediction_service = PredictionService(Path(__file__).parent / 'models' / 'model.pkl')
_model_metadata_path = Path(__file__).parent / 'models' / 'model_metadata.json'
try:
    _model_metadata = json.loads(_model_metadata_path.read_text(encoding='utf-8'))
    _model_name = _model_metadata.get('model_name', 'model')
except (OSError, ValueError):
    _model_name = 'model'
_model_hash = hashlib.sha256(prediction_service.model_path.read_bytes()).hexdigest()[:12]
PREDICTION_MODEL_VERSION = f'{_model_name}:{_model_hash}'
app.extensions['prediction_service'] = prediction_service
app.extensions['prediction_model_version'] = PREDICTION_MODEL_VERSION
_ai_sources_path = Path(__file__).parent / 'services' / 'ai' / 'rag' / 'sources.json'
_ai_retriever = EducationalRetriever(_ai_sources_path)
try:
    _ai_provider = GeminiProvider() if os.environ.get('GEMINI_API_KEY') else None
except ProviderConfigurationError:
    # Keep the rest of the application available if AI is misconfigured.
    logger.warning('Generative AI provider configuration is unavailable.')
    _ai_provider = None
app.extensions['ai_service'] = AIService(_ai_retriever, _ai_provider)
csrf.exempt(api_v1)  # API endpoints use their existing session-bound X-CSRF-Token check.
app.register_blueprint(api_v1)


@app.errorhandler(HTTPException)
def handle_api_routing_error(exc):
    # Flask cannot associate routing-time 404/405 errors with a blueprint when
    # no endpoint matched, so normalize those only under the API prefix.
    if request.path == '/api/v1' or request.path.startswith('/api/v1/'):
        return handle_http_error(exc)
    return exc.get_response()


@app.after_request
def prevent_api_response_caching(response):
    # Covers Flask-generated OPTIONS and routing-time error responses as well
    # as responses created through the common JSON helper.
    if request.path == '/api/v1' or request.path.startswith('/api/v1/'):
        response.headers['Cache-Control'] = 'private, no-store'
    return response

# Authentication Helper Functions
def is_valid_email(email):
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return re.match(pattern, email) is not None

def is_strong_password(password):
    # At least 8 characters, 1 uppercase, 1 lowercase, 1 number
    return len(password) >= 8 and any(c.isupper() for c in password) and any(c.islower() for c in password) and any(c.isdigit() for c in password)

def get_user_by_email(email):
    with database.connection(app.config['DATABASE']) as conn:
        row = database.execute_query(
            conn, 'SELECT * FROM users WHERE email = ?', (email,)
        ).fetchone()
    return tuple(row) if row else None

def login_required(view):
    def wrapped_view(**kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login', next=request.url))
        return view(**kwargs)
    wrapped_view.__name__ = view.__name__
    return wrapped_view


def _safe_local_redirect(target):
    """Accept only same-site absolute paths for post-login navigation."""
    if not isinstance(target, str) or not target.startswith('/') or target.startswith('//') or '\\' in target:
        return False
    parsed = urlsplit(target)
    return not parsed.scheme and not parsed.netloc and not any(ord(char) < 32 for char in target)

# Password Reset Functions
def generate_reset_token(user_id):
    # Generate a secure token
    token = secrets.token_urlsafe(32)
    
    # Set expiration time (1 hour from now)
    expires_at = datetime.datetime.now() + datetime.timedelta(hours=1)
    
    # Store token in database
    with database.transaction(app.config['DATABASE']) as conn:
        database.execute_query(
            conn,
            'INSERT INTO password_resets (user_id, token, expires_at) VALUES (?, ?, ?)',
            (user_id, token, expires_at),
        )
    
    return token

def verify_reset_token(token):
    with database.connection(app.config['DATABASE']) as conn:
        result = database.execute_query(conn, '''
        SELECT user_id, expires_at 
        FROM password_resets 
        WHERE token = ? AND expires_at > ?
    ''', (token, datetime.datetime.now())).fetchone()
    
    if result:
        user_id, expires_at = result
        return user_id
    
    return None

def send_reset_email(email, token):
    # Get user information
    user = get_user_by_email(email)
    if not user:
        return False
    
    if not MAIL_SENDER or not MAIL_PASSWORD:
        logger.warning("Password reset email is not configured.")
        return False
    
    # Create reset link
    reset_link = url_for('reset_password', token=token, _external=True)
    
    # Prepare email
    message = MIMEMultipart()
    message['From'] = f"{MAIL_SENDER_NAME} <{MAIL_SENDER}>"
    message['To'] = email
    message['Subject'] = "Password Reset Request - Breast Cancer Predictor"
    
    # Email body
    email_body = f"""
    <html>
    <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
        <div style="max-width: 600px; margin: 0 auto; padding: 20px; border-left: 5px solid #3498db;">
            <h2 style="color: #2c3e50;">Password Reset Request</h2>
            <p>Hello {user[1]},</p>
            <p>We received a request to reset your password for the Breast Cancer Predictor application.</p>
            <p>To reset your password, please click the button below:</p>
            <p style="text-align: center; margin: 30px 0;">
                <a href="{reset_link}" style="background-color: #3498db; color: white; padding: 12px 24px; text-decoration: none; border-radius: 4px; display: inline-block;">Reset Password</a>
            </p>
            <p>This link will expire in 1 hour.</p>
            <p>If you did not request a password reset, please ignore this email or contact support if you have concerns.</p>
            <p style="font-size: 0.9em; color: #7f8c8d; margin-top: 30px; border-top: 1px solid #eee; padding-top: 15px;">
                This is an automated message. Please do not reply to this email.
            </p>
        </div>
    </body>
    </html>
    """
    
    # Attach HTML content
    message.attach(MIMEText(email_body, 'html'))
    
    # Send email
    try:
        # Connect to SMTP server and send email
        with smtplib.SMTP(MAIL_SERVER, MAIL_PORT) as server:
            server.starttls()
            server.login(MAIL_SENDER, MAIL_PASSWORD)
            server.send_message(message)
        
        return True
        
    except Exception:
        logger.error("Password reset email delivery failed.")
        return False

# Routes
@app.route('/')
def home():
    return render_template('landing.html', 
                           user_name=session.get('user_name'),
                           user_role=session.get('user_role'))

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        name = request.form.get('name')
        email = request.form.get('email')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        role = request.form.get('role')
        terms = request.form.get('terms')
        
        # Validation
        if not name or not email or not password or not confirm_password or not role:
            return render_template('signup.html', error='All fields are required')
        
        if not is_valid_email(email):
            return render_template('signup.html', error='Please enter a valid email address')
        
        if password != confirm_password:
            return render_template('signup.html', error='Passwords do not match')
        
        if not is_strong_password(password):
            return render_template('signup.html', error='Password must be at least 8 characters long and include uppercase, lowercase, and numbers')
        
        if not terms:
            return render_template('signup.html', error='You must agree to the Terms of Service')
        
        # Check if user already exists
        existing_user = get_user_by_email(email)
        if existing_user:
            return render_template('signup.html', error='Email is already registered')
        
        # Create the user
        with database.transaction(app.config['DATABASE']) as conn:
            database.execute_query(
                conn,
                'INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, ?)',
                (name, email, generate_password_hash(password), role),
            )
        
        return redirect(url_for('login', success='Account created successfully! Please log in.'))
    
    return render_template('signup.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        remember = request.form.get('remember')
        
        # Validation
        if not email or not password:
            return render_template('login.html', error='Please enter both email and password')
        
        # Check user credentials
        user = get_user_by_email(email)
        if not user or not check_password_hash(user[3], password):
            return render_template('login.html', error='Invalid email or password')
        
        # Log in user
        session.clear()
        session['user_id'] = user[0]
        session['user_name'] = user[1]
        session['user_email'] = user[2]
        session['user_role'] = user[4]
        
        # Set session expiration
        if remember:
            session.permanent = True  # Will expire after 31 days by default
        
        next_url = request.args.get('next')
        if _safe_local_redirect(next_url):
            return redirect(next_url)
        return redirect(url_for('tool'))
    
    success = request.args.get('success')
    return render_template('login.html', success=success)

@app.route('/logout', methods=['POST'])
def logout():
    session.clear()
    return redirect(url_for('home'))

# Forgot Password Routes
@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = request.form.get('email')
        
        # Validation
        if not email:
            return render_template('forgot_password.html', error='Please enter your email address')
        
        if not is_valid_email(email):
            return render_template('forgot_password.html', error='Please enter a valid email address')
        
        # Check if user exists
        user = get_user_by_email(email)
        if not user:
            # For security reasons, don't reveal if the email exists or not
            return render_template('forgot_password.html', success='If your email is registered, you will receive a password reset link shortly.')
        
        # Generate reset token
        token = generate_reset_token(user[0])
        
        # Send reset email
        if send_reset_email(email, token):
            return render_template('forgot_password.html', success='If your email is registered, you will receive a password reset link shortly.')
        else:
            return render_template('forgot_password.html', error='Failed to send reset email. Please try again later.')
    
    return render_template('forgot_password.html')

@app.route('/reset-password', methods=['GET', 'POST'])
def reset_password():
    # Get token from query parameters or form
    token = request.args.get('token') or request.form.get('token')
    
    if not token:
        return redirect(url_for('login'))
    
    # Verify token
    user_id = verify_reset_token(token)
    if not user_id:
        return render_template('reset_password.html', error='Invalid or expired reset link. Please request a new one.', token=token)
    
    if request.method == 'POST':
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        
        # Validation
        if not password or not confirm_password:
            return render_template('reset_password.html', error='Please enter both password fields', token=token)
        
        if password != confirm_password:
            return render_template('reset_password.html', error='Passwords do not match', token=token)
        
        if not is_strong_password(password):
            return render_template('reset_password.html', error='Password must be at least 8 characters long and include uppercase, lowercase, and numbers', token=token)
        
        # Update password
        with database.transaction(app.config['DATABASE']) as conn:
            database.execute_query(
                conn,
                'UPDATE users SET password = ? WHERE id = ?',
                (generate_password_hash(password), user_id),
            )
            database.execute_query(conn, 'DELETE FROM password_resets WHERE token = ?', (token,))
        
        return redirect(url_for('login', success='Your password has been reset successfully. Please log in with your new password.'))
    
    return render_template('reset_password.html', token=token)

@app.route('/tool')
@login_required
def tool():
    return render_template('index.html', 
                          user_name=session.get('user_name'),
                          user_role=session.get('user_role'),
                          example_features=_wdbc_example_features())


@app.route('/assistant')
@login_required
def assistant_page():
    return render_template(
        'assistant.html',
        user_name=session.get('user_name'),
        user_role=session.get('user_role'),
    )


@app.route('/history')
@login_required
def prediction_history_page():
    return render_template(
        'history.html',
        user_name=session.get('user_name'),
        user_role=session.get('user_role'),
    )


def _wdbc_example_features():
    try:
        return load_wdbc_example()
    except (OSError, ValueError):
        logger.exception("Bundled WDBC demo example is unavailable.")
        return None

@app.route('/predict', methods=['POST'])
@login_required
def predict():
    session.pop('last_prediction_id', None)
    form_data = request.form.to_dict()
    diagnostic_input = {name: request.form.get(name) for name in DIAGNOSTIC_FEATURES}
    example_features = _wdbc_example_features()

    try:
        prediction_result = prediction_service.predict(diagnostic_input)
    except PredictionInputError as exc:
        return render_template(
            'index.html', warning_message=str(exc), form_data=form_data,
            user_name=session.get('user_name'), user_role=session.get('user_role'),
            patient_name=request.form.get('patient_name'),
            patient_age=request.form.get('patient_age'),
            patient_gender=request.form.get('patient_gender'),
            patient_contact=request.form.get('patient_contact'),
            patient_blood=request.form.get('patient_blood'),
            patient_email=request.form.get('patient_email'),
            example_features=example_features,
        ), 400
    except ModelLoadError:
        logger.exception("Prediction model is unavailable.")
        return render_template(
            'index.html', warning_message="Prediction is temporarily unavailable because the model could not be loaded.",
            form_data=form_data, user_name=session.get('user_name'), user_role=session.get('user_role'),
            example_features=example_features,
        ), 503
    except PredictionError:
        logger.exception("Prediction failed while processing validated diagnostic input.")
        return render_template(
            'index.html', warning_message="The model could not process this input. Please review the measurements and try again.",
            form_data=form_data, user_name=session.get('user_name'), user_role=session.get('user_role'),
            example_features=example_features,
        ), 500

    predicted_class = prediction_result['predicted_class']
    result = "Malignant (M)" if predicted_class == 'M' else "Benign (B)"
    confidence = prediction_result['confidence']
    features = prediction_result['features']
    supplied_email = request.form.get('patient_email', '').strip()
    recipient_email = supplied_email if supplied_email and is_valid_email(supplied_email) else None

    try:
        saved_prediction = prediction_repository.create_prediction(
            user_id=int(session['user_id']),
            diagnosis=predicted_class,
            confidence=confidence,
            features=features,
            model_version=PREDICTION_MODEL_VERSION,
            recipient_email=recipient_email,
            db_path=app.config['DATABASE'],
        )
    except (sqlite3.Error, prediction_repository.PredictionRepositoryError):
        logger.error("Prediction persistence failed.")
        return render_template(
            'index.html', warning_message="The prediction could not be saved. Please try again.",
            form_data=form_data, user_name=session.get('user_name'), user_role=session.get('user_role'),
            patient_name=request.form.get('patient_name'),
            patient_age=request.form.get('patient_age'),
            patient_gender=request.form.get('patient_gender'),
            patient_contact=request.form.get('patient_contact'),
            patient_blood=request.form.get('patient_blood'),
            patient_email=request.form.get('patient_email'),
            example_features=example_features,
        ), 500

    prediction_id = int(saved_prediction['id'])
    session['last_prediction_id'] = prediction_id
    visualization_data = {name: features[name] for name in (
        'radius_worst', 'area_worst', 'perimeter_worst', 'concave_points_mean',
        'concavity_worst', 'compactness_worst', 'texture_worst', 'area_mean'
    )}

    response = make_response(render_template(
        'index.html',
        prediction_text=f'Breast Cancer Prediction: {result}',
        confidence=f'Confidence: {confidence:.2%}',
        warning_message=None,
        patient_name=request.form.get('patient_name'),
        patient_age=request.form.get('patient_age'),
        patient_gender=request.form.get('patient_gender'),
        patient_contact=request.form.get('patient_contact'),
        patient_blood=request.form.get('patient_blood'),
        patient_email=request.form.get('patient_email'),
        user_name=session.get('user_name'),
        user_role=session.get('user_role'),
        form_data=form_data,
        visualization_data=visualization_data,
        prediction_id=prediction_id,
        example_features=example_features,
    ))
    response.headers['X-Prediction-ID'] = str(prediction_id)
    return response

def _prediction_id_from_request(payload=None):
    payload = payload or {}
    raw_id = payload.get('prediction_id') or request.args.get('prediction_id') or session.get('last_prediction_id')
    try:
        prediction_id = int(raw_id)
    except (TypeError, ValueError):
        return None
    return prediction_id if prediction_id > 0 else None


def generate_pdf_data(prediction_data, generated_by='N/A'):
    """Build the existing ReportLab report from a user-owned database record."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    styles = getSampleStyleSheet()
    elements = []

    elements.append(Paragraph("Breast Cancer Prediction Report", styles['Title']))
    elements.append(Spacer(1, 20))
    elements.append(Paragraph(f"Report Generated: {prediction_data['created_at']}", styles['Normal']))
    elements.append(Paragraph(f"Generated By: {generated_by}", styles['Normal']))
    elements.append(Spacer(1, 20))

    # Keep the existing report table layout without persisting patient identifiers.
    elements.append(Paragraph("Patient Information", styles['Heading2']))
    patient_data = [
        ["Name:", "Not stored"],
        ["Age:", "Not stored"],
        ["Gender:", "Not stored"],
        ["Contact:", "Not stored"],
        ["Blood Group:", "Not stored"],
        ["Email:", "Not stored"],
    ]
    patient_table = Table(patient_data, colWidths=[100, 300])
    patient_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), colors.lightgrey),
        ('TEXTCOLOR', (0, 0), (0, -1), colors.black),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
    ]))
    elements.append(patient_table)
    elements.append(Spacer(1, 20))

    result = "Malignant (M)" if prediction_data['diagnosis'] == 'M' else "Benign (B)"
    result_color = colors.red if prediction_data['diagnosis'] == 'M' else colors.green
    elements.append(Paragraph("Prediction Results", styles['Heading2']))
    prediction_table = Table([
        ["Prediction ID:", str(prediction_data['id'])],
        ["Diagnosis:", result],
        ["Confidence:", f"{float(prediction_data['confidence']):.2%}"],
        ["Model:", prediction_data.get('model_version') or "N/A"],
    ], colWidths=[100, 300])
    prediction_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), colors.lightgrey),
        ('TEXTCOLOR', (0, 0), (0, -1), colors.black),
        ('TEXTCOLOR', (1, 1), (1, 1), result_color),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
    ]))
    elements.append(prediction_table)
    elements.append(Spacer(1, 20))
    elements.append(Paragraph("Disclaimer", styles['Heading3']))
    elements.append(Paragraph(
        "This report is generated based on machine learning predictions and should be reviewed by a healthcare professional. "
        "The prediction is not a definitive diagnosis and should be used only as a supporting tool for medical professionals.",
        styles['Normal'],
    ))
    doc.build(elements)
    pdf_value = buffer.getvalue()
    buffer.close()
    return pdf_value


@app.route('/generate_pdf')
@login_required
def generate_pdf():
    prediction_id = _prediction_id_from_request()
    if prediction_id is None:
        return "Prediction not found.", 404
    prediction_data = history_service.get_prediction_details(
        int(session['user_id']), prediction_id, db_path=app.config['DATABASE']
    )
    if prediction_data is None:
        return "Prediction not found.", 404

    pdf_value = generate_pdf_data(prediction_data, session.get('user_name', 'N/A'))
    response = make_response(pdf_value)
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = f'attachment; filename=prediction_report_{prediction_id}.pdf'
    return response


@app.route('/send_email_report', methods=['POST'])
@login_required
def send_email_report():
    payload = request.get_json(silent=True) or request.form.to_dict()
    prediction_id = _prediction_id_from_request(payload)
    if prediction_id is None:
        return jsonify({"success": False, "message": "Prediction not found."}), 404

    prediction_data = history_service.get_prediction_details(
        int(session['user_id']), prediction_id, db_path=app.config['DATABASE']
    )
    if prediction_data is None:
        return jsonify({"success": False, "message": "Prediction not found."}), 404

    # Resolve the mail recipient only after the owner-scoped detail lookup;
    # the address is intentionally excluded from history and PDF payloads.
    mail_record = prediction_repository.get_prediction_by_id(
        prediction_id, int(session['user_id']), db_path=app.config['DATABASE']
    )
    recipient_email = payload.get('patient_email') or (mail_record or {}).get('recipient_email')
    if not recipient_email or not is_valid_email(recipient_email):
        return jsonify({"success": False, "message": "A valid report recipient email is required."}), 400
    if not MAIL_SENDER or not MAIL_PASSWORD:
        return jsonify({"success": False, "message": "Email delivery is not configured on this server."}), 503

    result = "Malignant (M)" if prediction_data['diagnosis'] == 'M' else "Benign (B)"
    color = '#e74c3c' if prediction_data['diagnosis'] == 'M' else '#27ae60'
    message = MIMEMultipart()
    message['From'] = f"{MAIL_SENDER_NAME} <{MAIL_SENDER}>"
    message['To'] = recipient_email
    message['Subject'] = "Breast Cancer Prediction Report"
    email_body = f"""
    <html><body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
      <div style="max-width: 600px; margin: 0 auto; padding: 20px; border-left: 5px solid {color};">
        <h2 style="color: #2c3e50;">Breast Cancer Prediction Report</h2>
        <p>Please find your saved prediction report attached.</p>
        <p>The prediction result indicates: <strong style="color: {color};">{result}</strong></p>
        <p>This educational prediction is not a definitive diagnosis. Please discuss it with a healthcare professional.</p>
      </div>
    </body></html>
    """
    message.attach(MIMEText(email_body, 'html'))
    attachment = MIMEApplication(generate_pdf_data(prediction_data, session.get('user_name', 'N/A')))
    attachment.add_header('Content-Disposition', 'attachment', filename=f"prediction_report_{prediction_id}.pdf")
    message.attach(attachment)

    try:
        with smtplib.SMTP(MAIL_SERVER, MAIL_PORT) as server:
            server.starttls()
            server.login(MAIL_SENDER, MAIL_PASSWORD)
            server.send_message(message)
    except Exception:
        logger.error("Report email delivery failed.")
        return jsonify({"success": False, "message": "Failed to send the report email."}), 500

    return jsonify({"success": True, "message": "Report sent successfully."}), 200

@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    # Get user information
    user_id = session.get('user_id')
    with database.connection(app.config['DATABASE']) as conn:
        row = database.execute_query(conn, 'SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
    user = tuple(row) if row else None
    if user is None:
        session.clear()
        return redirect(url_for('login'))
    
    # Handle form submission for profile update
    message = None
    error = None
    
    if request.method == 'POST':
        # Get form data
        name = request.form.get('name')
        email = request.form.get('email')
        current_password = request.form.get('current_password')
        new_password = request.form.get('new_password')
        confirm_password = request.form.get('confirm_password')
        
        # Basic validation
        if not name or not email:
            error = 'Name and email are required fields'
        elif not is_valid_email(email):
            error = 'Please enter a valid email address'
        elif email != user[2] and get_user_by_email(email):  # Check if new email is already used
            error = 'This email is already registered with another account'
        elif current_password and not check_password_hash(user[3], current_password):
            error = 'Current password is incorrect'
        elif new_password and not confirm_password:
            error = 'Please confirm your new password'
        elif new_password and new_password != confirm_password:
            error = 'New passwords do not match'
        elif new_password and not is_strong_password(new_password):
            error = 'New password must be at least 8 characters long and include uppercase, lowercase, and numbers'
        else:
            # Update user information
            with database.transaction(app.config['DATABASE']) as conn:
                database.execute_query(
                    conn, 'UPDATE users SET name = ?, email = ? WHERE id = ?', (name, email, user_id)
                )
                if new_password:
                    database.execute_query(
                        conn,
                        'UPDATE users SET password = ? WHERE id = ?',
                        (generate_password_hash(new_password), user_id),
                    )
            
            # Update session data
            session['user_name'] = name
            session['user_email'] = email
            
            message = 'Profile updated successfully'
            
            # Refresh user data
            with database.connection(app.config['DATABASE']) as conn:
                row = database.execute_query(conn, 'SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
            user = tuple(row) if row else None
    
    return render_template('profile.html', 
                          user_name=user[1], 
                          user_email=user[2], 
                          user_role=user[4], 
                          user_created=user[5],
                          message=message,
                          error=error)

if __name__ == '__main__':
    init_db()
    app.run(debug=app.config['DEBUG'])
