from flask import Flask, request, render_template, make_response, session, url_for, redirect, jsonify
import io
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet
import datetime
import os
import sqlite3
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
from services.prediction_service import (
    DIAGNOSTIC_FEATURES,
    ModelLoadError,
    PredictionError,
    PredictionInputError,
    PredictionService,
)

app = Flask(__name__, template_folder='templates')
logger = logging.getLogger(__name__)
app.secret_key = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=os.environ.get('SESSION_COOKIE_SECURE', 'false').lower() == 'true',
)

MAIL_SENDER = os.environ.get('MAIL_SENDER', '')
MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD', '')
MAIL_SENDER_NAME = os.environ.get('MAIL_SENDER_NAME', 'Breast Cancer Predictor')
MAIL_SERVER = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
MAIL_PORT = int(os.environ.get('MAIL_PORT', '587'))

# Initialize database
def init_db():
    conn = sqlite3.connect('users.db')
    cursor = conn.cursor()
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    # Create password reset tokens table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS password_resets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        token TEXT NOT NULL,
        expires_at TIMESTAMP NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users (id)
    )
    ''')
    
    conn.commit()
    conn.close()

# Create database if it doesn't exist
init_db()

prediction_service = PredictionService(Path(__file__).with_name('model.pkl'))

# Authentication Helper Functions
def is_valid_email(email):
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return re.match(pattern, email) is not None

def is_strong_password(password):
    # At least 8 characters, 1 uppercase, 1 lowercase, 1 number
    return len(password) >= 8 and any(c.isupper() for c in password) and any(c.islower() for c in password) and any(c.isdigit() for c in password)

def get_user_by_email(email):
    conn = sqlite3.connect('users.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM users WHERE email = ?', (email,))
    user = cursor.fetchone()
    conn.close()
    return user

def login_required(view):
    def wrapped_view(**kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login', next=request.url))
        return view(**kwargs)
    wrapped_view.__name__ = view.__name__
    return wrapped_view

# Password Reset Functions
def generate_reset_token(user_id):
    # Generate a secure token
    token = secrets.token_urlsafe(32)
    
    # Set expiration time (1 hour from now)
    expires_at = datetime.datetime.now() + datetime.timedelta(hours=1)
    
    # Store token in database
    conn = sqlite3.connect('users.db')
    cursor = conn.cursor()
    cursor.execute(
        'INSERT INTO password_resets (user_id, token, expires_at) VALUES (?, ?, ?)',
        (user_id, token, expires_at)
    )
    conn.commit()
    conn.close()
    
    return token

def verify_reset_token(token):
    conn = sqlite3.connect('users.db')
    cursor = conn.cursor()
    
    # Get the token record
    cursor.execute('''
        SELECT user_id, expires_at 
        FROM password_resets 
        WHERE token = ? AND expires_at > ?
    ''', (token, datetime.datetime.now()))
    
    result = cursor.fetchone()
    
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
        conn = sqlite3.connect('users.db')
        cursor = conn.cursor()
        cursor.execute(
            'INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, ?)',
            (name, email, generate_password_hash(password), role)
        )
        conn.commit()
        conn.close()
        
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
        if next_url:
            return redirect(next_url)
        return redirect(url_for('tool'))
    
    success = request.args.get('success')
    return render_template('login.html', success=success)

@app.route('/logout')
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
        conn = sqlite3.connect('users.db')
        cursor = conn.cursor()
        cursor.execute('UPDATE users SET password = ? WHERE id = ?', (generate_password_hash(password), user_id))
        
        # Delete used token
        cursor.execute('DELETE FROM password_resets WHERE token = ?', (token,))
        
        conn.commit()
        conn.close()
        
        return redirect(url_for('login', success='Your password has been reset successfully. Please log in with your new password.'))
    
    return render_template('reset_password.html', token=token)

@app.route('/tool')
@login_required
def tool():
    return render_template('index.html', 
                          user_name=session.get('user_name'),
                          user_role=session.get('user_role'))

@app.route('/predict', methods=['POST'])
@login_required
def predict():
    session.pop('prediction', None)
    session.pop('visualization_data', None)
    form_data = request.form.to_dict()
    diagnostic_input = {name: request.form.get(name) for name in DIAGNOSTIC_FEATURES}

    try:
        prediction_result = prediction_service.predict(diagnostic_input)
    except PredictionInputError as exc:
        return render_template(
            'index.html',
            warning_message=str(exc),
            form_data=form_data,
            user_name=session.get('user_name'),
            user_role=session.get('user_role'),
            patient_name=request.form.get('patient_name'),
            patient_age=request.form.get('patient_age'),
            patient_gender=request.form.get('patient_gender'),
            patient_contact=request.form.get('patient_contact'),
            patient_blood=request.form.get('patient_blood'),
            patient_email=request.form.get('patient_email'),
        ), 400
    except ModelLoadError:
        logger.exception("Prediction model is unavailable.")
        return render_template(
            'index.html',
            warning_message="Prediction is temporarily unavailable because the model could not be loaded.",
            form_data=form_data,
            user_name=session.get('user_name'),
            user_role=session.get('user_role'),
        ), 503
    except PredictionError:
        logger.exception("Prediction failed while processing validated diagnostic input.")
        return render_template(
            'index.html',
            warning_message="The model could not process this input. Please review the measurements and try again.",
            form_data=form_data,
            user_name=session.get('user_name'),
            user_role=session.get('user_role'),
        ), 500

    result = "Malignant (M)" if prediction_result['predicted_class'] == 'M' else "Benign (B)"
    confidence = prediction_result['confidence']
    features = prediction_result['features']
    patient_details = {
        'name': request.form.get('patient_name'),
        'age': request.form.get('patient_age'),
        'gender': request.form.get('patient_gender'),
        'contact': request.form.get('patient_contact'),
        'blood_group': request.form.get('patient_blood'),
        'email': request.form.get('patient_email')
    }

    session['prediction'] = {
        'result': result,
        'confidence': f'{confidence:.2%}',
        'probabilities': prediction_result['probabilities'],
        'patient': patient_details,
        'features': list(features.values()),
        'timestamp': datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        'doctor': session.get('user_name')
    }

    visualization_data = {name: features[name] for name in (
        'radius_worst', 'area_worst', 'perimeter_worst', 'concave_points_mean',
        'concavity_worst', 'compactness_worst', 'texture_worst', 'area_mean'
    )}
    session['visualization_data'] = visualization_data

    return render_template(
        'index.html',
        prediction_text=f'Breast Cancer Prediction: {result}',
        confidence=f'Confidence: {confidence:.2%}',
        warning_message=None,
        patient_name=patient_details['name'],
        patient_age=patient_details['age'],
        patient_gender=patient_details['gender'],
        patient_contact=patient_details['contact'],
        patient_blood=patient_details['blood_group'],
        patient_email=patient_details['email'],
        user_name=session.get('user_name'),
        user_role=session.get('user_role'),
        form_data=form_data,
        visualization_data=visualization_data,
    )

@app.route('/generate_pdf')
@login_required
def generate_pdf():
    # Get prediction results from session
    prediction_data = session.get('prediction', {})
    
    # Get patient details from session instead of query parameters
    patient_details = prediction_data.get('patient', {})
    patient_name = patient_details.get('name', request.args.get('name', 'N/A'))
    patient_age = patient_details.get('age', request.args.get('age', 'N/A'))
    patient_gender = patient_details.get('gender', request.args.get('gender', 'N/A'))
    patient_contact = patient_details.get('contact', request.args.get('contact', 'N/A'))
    patient_blood = patient_details.get('blood_group', request.args.get('blood', 'N/A'))
    patient_email = patient_details.get('email', request.args.get('email', 'N/A'))
    
    # Get prediction results
    result = prediction_data.get('result', 'N/A')
    confidence = prediction_data.get('confidence', 'N/A')
    timestamp = prediction_data.get('timestamp', datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    doctor_name = prediction_data.get('doctor', session.get('user_name', 'N/A'))
    
    # Create a PDF buffer
    buffer = io.BytesIO()
    
    # Create the PDF document
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    styles = getSampleStyleSheet()
    elements = []
    
    # Add title
    title_style = styles['Title']
    elements.append(Paragraph("Breast Cancer Prediction Report", title_style))
    elements.append(Spacer(1, 20))
    
    # Add timestamp and doctor info
    elements.append(Paragraph(f"Report Generated: {timestamp}", styles['Normal']))
    elements.append(Paragraph(f"Generated By: {doctor_name}", styles['Normal']))
    elements.append(Spacer(1, 20))
    
    # Add patient information
    elements.append(Paragraph("Patient Information", styles['Heading2']))
    patient_data = [
        ["Name:", patient_name],
        ["Age:", patient_age],
        ["Gender:", patient_gender],
        ["Contact:", patient_contact],
        ["Blood Group:", patient_blood],
        ["Email:", patient_email]
    ]
    
    patient_table = Table(patient_data, colWidths=[100, 300])
    patient_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), colors.lightgrey),
        ('TEXTCOLOR', (0, 0), (0, -1), colors.black),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('GRID', (0, 0), (-1, -1), 1, colors.black)
    ]))
    elements.append(patient_table)
    elements.append(Spacer(1, 20))
    
    # Add prediction results
    elements.append(Paragraph("Prediction Results", styles['Heading2']))
    
    # Set color based on result
    result_color = colors.red if "Malignant" in result else colors.green
    
    prediction_data = [
        ["Diagnosis:", result],
        ["Confidence:", confidence]
    ]
    
    prediction_table = Table(prediction_data, colWidths=[100, 300])
    prediction_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), colors.lightgrey),
        ('TEXTCOLOR', (0, 0), (0, -1), colors.black),
        ('TEXTCOLOR', (1, 0), (1, 0), result_color),  # Color the result
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('GRID', (0, 0), (-1, -1), 1, colors.black)
    ]))
    elements.append(prediction_table)
    elements.append(Spacer(1, 20))
    
    # Add disclaimer
    elements.append(Paragraph("Disclaimer", styles['Heading3']))
    elements.append(Paragraph(
        "This report is generated based on machine learning predictions and should be reviewed by a healthcare professional. "
        "The prediction is not a definitive diagnosis and should be used only as a supporting tool for medical professionals.",
        styles['Normal']
    ))
    
    # Build the PDF
    doc.build(elements)
    
    # Get the PDF value from the buffer
    pdf_value = buffer.getvalue()
    buffer.close()
    
    # Create response
    response = make_response(pdf_value)
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = f'attachment; filename=breast_cancer_report_{patient_name.replace(" ", "_")}.pdf'
    
    return response

@app.route('/send_email_report', methods=['POST'])
@login_required
def send_email_report():
    try:
        # Get prediction results from session
        prediction_data = session.get('prediction', {})
        
        if not prediction_data:
            return jsonify({"success": False, "message": "No prediction data available. Please make a prediction first."}), 400
        
        # Get patient details
        patient_details = prediction_data.get('patient', {})
        patient_email = patient_details.get('email')
        patient_name = patient_details.get('name')
        
        if not patient_email:
            return jsonify({"success": False, "message": "Patient email not provided. Please include patient email."}), 400
        
        # Generate PDF
        try:
            pdf_data = generate_pdf_data()
        except Exception:
            logger.error("Report PDF generation failed.")
            return jsonify({"success": False, "message": "Failed to generate the report PDF."}), 500
        
        if not MAIL_SENDER or not MAIL_PASSWORD:
            return jsonify({"success": False, "message": "Email delivery is not configured on this server."}), 503
        
        # Prepare email
        message = MIMEMultipart()
        message['From'] = f"{MAIL_SENDER_NAME} <{MAIL_SENDER}>"
        message['To'] = patient_email
        message['Subject'] = f"Breast Cancer Prediction Report - {patient_name}"
        
        # Email body
        doctor_name = prediction_data.get('doctor', 'Your doctor')
        result = prediction_data.get('result', '')
        is_malignant = "Malignant" in result
        
        email_body = f"""
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
            <div style="max-width: 600px; margin: 0 auto; padding: 20px; border-left: 5px solid {'#e74c3c' if is_malignant else '#27ae60'};">
                <h2 style="color: #2c3e50;">Breast Cancer Prediction Report</h2>
                <p>Dear {patient_name},</p>
                <p>Please find attached your breast cancer prediction report as prepared by Dr. {doctor_name}.</p>
                <p>The prediction result indicates: <strong style="color: {'#e74c3c' if is_malignant else '#27ae60'};">{result}</strong></p>
                <p style="font-size: 0.9em; color: #7f8c8d; margin-top: 30px; border-top: 1px solid #eee; padding-top: 15px;">
                    This is an automated message. Please do not reply to this email.<br>
                    For any concerns regarding your report, please contact your healthcare provider.
                </p>
            </div>
        </body>
        </html>
        """
        
        # Attach HTML content
        message.attach(MIMEText(email_body, 'html'))
        
        # Attach PDF
        attachment = MIMEApplication(pdf_data)
        attachment.add_header('Content-Disposition', 'attachment', 
                             filename=f"breast_cancer_report_{patient_name.replace(' ', '_')}.pdf")
        message.attach(attachment)
        
        # Send email
        try:
            # Connect to SMTP server and send email
            with smtplib.SMTP(MAIL_SERVER, MAIL_PORT) as server:
                server.starttls()
                server.login(MAIL_SENDER, MAIL_PASSWORD)
                server.send_message(message)
            
            # Log successful email
            # Return success response
            return jsonify({
                "success": True, 
                "message": f"Report sent to {patient_email} successfully"
            }), 200
            
        except Exception:
            logger.error("Report email delivery failed.")
            return jsonify({"success": False, "message": "Failed to send the report email."}), 500
            
    except Exception:
        logger.error("Report email request failed.")
        return jsonify({"success": False, "message": "An error occurred while sending the email. Please try again."}), 500

def generate_pdf_data():
    """Generate PDF data for email attachment"""
    # Get prediction results from session
    prediction_data = session.get('prediction', {})
    
    # Get patient details from session
    patient_details = prediction_data.get('patient', {})
    patient_name = patient_details.get('name', 'N/A')
    patient_age = patient_details.get('age', 'N/A')
    patient_gender = patient_details.get('gender', 'N/A')
    patient_contact = patient_details.get('contact', 'N/A')
    patient_blood = patient_details.get('blood_group', 'N/A')
    patient_email = patient_details.get('email', 'N/A')
    
    # Get prediction results
    result = prediction_data.get('result', 'N/A')
    confidence = prediction_data.get('confidence', 'N/A')
    timestamp = prediction_data.get('timestamp', datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    doctor_name = prediction_data.get('doctor', 'N/A')
    
    # Create a PDF buffer
    buffer = io.BytesIO()
    
    # Create the PDF document
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    styles = getSampleStyleSheet()
    elements = []
    
    # Add title
    title_style = styles['Title']
    elements.append(Paragraph("Breast Cancer Prediction Report", title_style))
    elements.append(Spacer(1, 20))
    
    # Add timestamp and doctor info
    elements.append(Paragraph(f"Report Generated: {timestamp}", styles['Normal']))
    elements.append(Paragraph(f"Generated By: Dr. {doctor_name}", styles['Normal']))
    elements.append(Spacer(1, 20))
    
    # Add patient information
    elements.append(Paragraph("Patient Information", styles['Heading2']))
    patient_data = [
        ["Name:", patient_name],
        ["Age:", patient_age],
        ["Gender:", patient_gender],
        ["Contact:", patient_contact],
        ["Blood Group:", patient_blood],
        ["Email:", patient_email]
    ]
    
    patient_table = Table(patient_data, colWidths=[100, 300])
    patient_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), colors.lightgrey),
        ('TEXTCOLOR', (0, 0), (0, -1), colors.black),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('GRID', (0, 0), (-1, -1), 1, colors.black)
    ]))
    elements.append(patient_table)
    elements.append(Spacer(1, 20))
    
    # Add prediction results
    elements.append(Paragraph("Prediction Results", styles['Heading2']))
    
    # Set color based on result
    result_color = colors.red if "Malignant" in result else colors.green
    
    prediction_data = [
        ["Diagnosis:", result],
        ["Confidence:", confidence]
    ]
    
    prediction_table = Table(prediction_data, colWidths=[100, 300])
    prediction_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), colors.lightgrey),
        ('TEXTCOLOR', (0, 0), (0, -1), colors.black),
        ('TEXTCOLOR', (1, 0), (1, 0), result_color),  # Color the result
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('GRID', (0, 0), (-1, -1), 1, colors.black)
    ]))
    elements.append(prediction_table)
    elements.append(Spacer(1, 20))
    
    # Add disclaimer
    elements.append(Paragraph("Disclaimer", styles['Heading3']))
    elements.append(Paragraph(
        "This report is generated based on machine learning predictions and should be reviewed by a healthcare professional. "
        "The prediction is not a definitive diagnosis and should be used only as a supporting tool for medical professionals.",
        styles['Normal']
    ))
    
    # Build the PDF
    doc.build(elements)
    
    # Get the PDF value from the buffer
    pdf_value = buffer.getvalue()
    buffer.close()
    
    return pdf_value

@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    # Get user information
    user_id = session.get('user_id')
    conn = sqlite3.connect('users.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM users WHERE id = ?', (user_id,))
    user = cursor.fetchone()
    conn.close()
    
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
            conn = sqlite3.connect('users.db')
            cursor = conn.cursor()
            
            # Update name and email
            cursor.execute('UPDATE users SET name = ?, email = ? WHERE id = ?', (name, email, user_id))
            
            # Update password if provided
            if new_password:
                hashed_password = generate_password_hash(new_password)
                cursor.execute('UPDATE users SET password = ? WHERE id = ?', (hashed_password, user_id))
            
            conn.commit()
            conn.close()
            
            # Update session data
            session['user_name'] = name
            session['user_email'] = email
            
            message = 'Profile updated successfully'
            
            # Refresh user data
            conn = sqlite3.connect('users.db')
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM users WHERE id = ?', (user_id,))
            user = cursor.fetchone()
            conn.close()
    
    return render_template('profile.html', 
                          user_name=user[1], 
                          user_email=user[2], 
                          user_role=user[4], 
                          user_created=user[5],
                          message=message,
                          error=error)

if __name__ == '__main__':
    app.run(debug=True)
