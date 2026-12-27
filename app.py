from flask import Flask, request, jsonify, session, send_from_directory
import sqlite3
import os
import re
from datetime import datetime
import hashlib

app = Flask(__name__, static_folder='static')
app.secret_key = os.environ.get('SECRET_KEY', 'hospital_secret_key_2024')

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'hospital.db')

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    
    c.execute('''CREATE TABLE IF NOT EXISTS doctors (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        specialty TEXT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        available INTEGER DEFAULT 1
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS appointments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_name TEXT NOT NULL,
        doctor_name TEXT NOT NULL,
        date TEXT NOT NULL,
        time TEXT NOT NULL,
        reason TEXT,
        status TEXT DEFAULT 'Pending',
        timestamp TEXT NOT NULL
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS lab_reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        patient_name TEXT NOT NULL,
        report_type TEXT NOT NULL,
        status TEXT DEFAULT 'Pending',
        result TEXT,
        date TEXT NOT NULL
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS feedback (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_name TEXT NOT NULL,
        rating INTEGER NOT NULL,
        comments TEXT,
        timestamp TEXT NOT NULL
    )''')
    
    # 10 doctors
    doctors = [
        ('Dr. Praveen',   'General Medicine',  'praveen',  hashlib.md5('praveen123'.encode()).hexdigest()),
        ('Dr. Gowtham',    'Cardiology',         'gowtham',   hashlib.md5('gowtham123'.encode()).hexdigest()),
        ('Dr. Saravanan',     'Orthopedics',        'saravanan',    hashlib.md5('saravanan123'.encode()).hexdigest()),
        ('Dr. Atchaya',     'Gynecology',         'atchaya',    hashlib.md5('atchaya123'.encode()).hexdigest()),
        ('Dr. Vinothini',    'Neurology',          'vinothini',   hashlib.md5('vinothini123'.encode()).hexdigest()),
        ('Dr. Nithiya',   'Dermatology',        'nithiya',  hashlib.md5('nithiya123'.encode()).hexdigest()),
        ('Dr. Dhanalakshmi',     'ENT',                'dhanalakshmi',    hashlib.md5('dhanalakshmi123'.encode()).hexdigest()),
        ('Dr. Devaki',     'Pediatrics',         'devaki',    hashlib.md5('devaki123'.encode()).hexdigest()),
        ('Dr. Geetha',     'Ophthalmology',      'geetha',    hashlib.md5('geetha123'.encode()).hexdigest()),
        ('Dr. Chokkalingam',   'Psychiatry',         'chokkalingam',  hashlib.md5('chokkalingam123'.encode()).hexdigest()),
    ]
    for d in doctors:
        try:
            c.execute('INSERT INTO doctors (name, specialty, username, password) VALUES (?,?,?,?)', d)
        except:
            pass
    
    conn.commit()
    conn.close()

AUTO_RESPONSES = {
    'appointment': 'You can book an appointment by clicking the "Book Appointment" button below, or ask me to schedule one for you! Our doctors are available Mon-Sat, 9AM-6PM.',
    'book': 'To book an appointment, please provide your name, preferred doctor, date and time. Click "Book Appointment" to get started!',
    'doctor': None,  # filled from the doctors table
    'availability': None,
    'lab': 'To check your lab report status, please provide your full name. You can also use the "Lab Report" button below.',
    'report': 'For lab report status, provide your registered name. Results are usually ready within 24-48 hours of the test.',
    'emergency': '🚨 EMERGENCY HELP 🚨\nCall immediately: 108 (Ambulance)\nHospital Emergency: 044-12345678\nOur emergency department is open 24/7. Do NOT wait - call 108 now!',
    'ambulance': '🚨 Call 108 immediately for ambulance service! Our hospital emergency line: 044-12345678. Open 24/7.',
    'timing': 'Hospital Timings:\n• OPD: Mon-Sat, 9AM-6PM\n• Emergency: 24/7\n• Lab: Mon-Sat, 8AM-4PM',
    'hours': 'Hospital Hours:\n• OPD: Mon-Sat, 9AM-6PM\n• Emergency: 24/7\n• Pharmacy: 8AM-8PM',
    'fee': 'Consultation Fees:\n• General Medicine: ₹300\n• Cardiology: ₹500\n• Orthopedics: ₹400\n• Neurology: ₹600\n• Gynecology: ₹450\n• Pediatrics: ₹350\nLab tests vary. Please contact reception for details.',
    'address': 'Hospital Address:\nLakshmi Hospital, Chengalpattu - 603001\nPhone: 044-12345678',
    'location': 'We are located at:\nLakshmi Hospital, Chengalpattu - 603001\nLandmark: Chengalpattu Main Road\nGoogle Maps: Search "Lakshmi Hospital Chengalpattu"',
    'covid': 'For COVID-19 related queries:\n• Testing available: Mon-Sat, 8AM-12PM\n• Vaccination: By appointment only\n• Helpline: 1800-112-545',
    'pharmacy': 'Our pharmacy is located on the ground floor, open 8AM-8PM daily. For prescriptions, please bring your doctor\'s prescription.',
    'thank': 'You\'re welcome! Is there anything else I can help you with?',
    'thanks': 'Happy to help! Feel free to ask if you need anything else.',
    'goodbye': 'Goodbye! Take care and stay healthy! 😊',
    'bye': 'Goodbye! Take care and stay healthy! 😊',
}

def doctor_list_reply():
    conn = get_db()
    rows = conn.execute('SELECT name, specialty FROM doctors WHERE available=1 ORDER BY id').fetchall()
    conn.close()
    lines = '\n'.join(f"• {r['name']}  - {r['specialty']}" for r in rows)
    return f'Our available doctors:\n{lines}\nAll available Mon-Sat, 9AM-6PM.'

GREETING_REPLY = ('Hello! 👋 Welcome to Aksheyaa Hospital. I can help you with:\n'
                  '• Book appointments\n• Check doctor availability\n'
                  '• Lab report status\n• Emergency help\nHow can I assist you today?')

# Matches hi, hii, hello, helo, hey, vanakkam, good morning...
GREETING_PATTERN = re.compile(
    r'\b(hi+|hai+|hel+o+|hey+|va+nakkam|good\s*(morning|afternoon|evening))\b|வணக்கம்',
    re.IGNORECASE)

# ---------------- Trained TF-IDF model ----------------
MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'hospital_chatbot_model.pkl')
SIMILARITY_THRESHOLD = 0.20

def load_model():
    try:
        import joblib
        from sklearn.metrics.pairwise import cosine_similarity
        data = joblib.load(MODEL_PATH)
        model = {
            'tfidf': data['tfidf_vectorizer'],
            'vectors': data['question_vectors'],
            'responses': list(data['doctor_responses']),
            'similarity': cosine_similarity,
        }
        print('Chatbot model loaded')
        return model
    except Exception as e:
        print(f'WARNING: chatbot model not loaded ({type(e).__name__}: {e})')
        return None

MODEL = load_model()

def get_model_response(question):
    if MODEL is None or not question:
        return None
    user_vector = MODEL['tfidf'].transform([question])
    similarities = MODEL['similarity'](user_vector, MODEL['vectors'])
    best = similarities.argmax()
    if similarities[0][best] < SIMILARITY_THRESHOLD:
        return None
    return str(MODEL['responses'][best])

def get_keyword_response(message):
    msg_lower = message.lower()
    for keyword, response in AUTO_RESPONSES.items():
        # \b = keyword must start a word ("lab" should not match "available")
        if re.search(r'\b' + keyword, msg_lower):
            return response if response is not None else doctor_list_reply()
    return None

def get_bot_reply(message):
    # 1. Emergencies always get the emergency numbers
    if re.search(r'\b(emergency|ambulance)', message, re.IGNORECASE):
        return get_keyword_response('emergency')

    # What is left of the message after removing greeting words
    question = GREETING_PATTERN.sub(' ', message).strip(' ,.!?-')
    greeted = bool(GREETING_PATTERN.search(message))

    # 2. Only a greeting ("hi", "hello doctor")
    if greeted and question.lower() in ('', 'sir', 'madam', 'doctor', 'there'):
        return GREETING_REPLY

    # 3. Short hospital queries (the quick buttons): timings, fees, location...
    keyword_reply = get_keyword_response(question)
    if keyword_reply and len(question.split()) <= 4:
        return keyword_reply

    # 4. The trained model, then keywords, as fallbacks
    return (get_model_response(question)
            or keyword_reply
            or (GREETING_REPLY if greeted else None)
            or "Sorry, I couldn't find a suitable answer. Please book an appointment "
               "to consult a doctor, or call us at 044-12345678.")

def make_username(name):
    # "Dr. Arun Kumar" -> "arunkumar"
    name = re.sub(r'^\s*dr(\.|\s)\s*', '', name.strip(), flags=re.IGNORECASE)
    return re.sub(r"[\s.\-_']+", '', name).lower()

def auto_update_appointment_status(c):
    now = datetime.now()
    c.execute("SELECT id, date, time FROM appointments WHERE status='Pending'")
    rows = c.fetchall()
    for row in rows:
        try:
            appt_dt_str = f"{row['date']} {row['time']}"
            try:
                appt_dt = datetime.strptime(appt_dt_str, '%Y-%m-%d %I:%M %p')
            except:
                try:
                    appt_dt = datetime.strptime(appt_dt_str, '%Y-%m-%d %H:%M')
                except:
                    continue
            if now > appt_dt:
                c.execute("UPDATE appointments SET status='Done' WHERE id=?", (row['id'],))
        except:
            pass

@app.route('/')
def index():
    return send_from_directory('static', 'index.html')

@app.route('/admin')
def admin():
    return send_from_directory('static', 'admin.html')

@app.route('/api/chat', methods=['POST'])
def chat():
    message = request.json.get('message', '')
    message = message.strip()
    if not message:
        return jsonify({'reply': 'Please enter your question.'})
    reply = get_bot_reply(message)
    return jsonify({'reply': reply})

@app.route('/api/book_appointment', methods=['POST'])
def book_appointment():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute('''INSERT INTO appointments (user_name, doctor_name, date, time, reason, timestamp)
                 VALUES (?,?,?,?,?,?)''',
              (data['user_name'], data['doctor_name'], data['date'], data['time'],
               data.get('reason', ''), datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': f'Appointment booked with {data["doctor_name"]} on {data["date"]} at {data["time"]}!'})

@app.route('/api/lab_report', methods=['GET'])
def lab_report():
    name = request.args.get('name', '')
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT * FROM lab_reports WHERE patient_name LIKE ?', (f'%{name}%',))
    rows = c.fetchall()
    conn.close()
    if rows:
        reports = [{'patient': r['patient_name'], 'type': r['report_type'], 
                    'status': r['status'], 'result': r['result'], 'date': r['date']} for r in rows]
        return jsonify({'found': True, 'reports': reports})
    return jsonify({'found': False, 'message': 'No reports found for this name.'})

@app.route('/api/doctors', methods=['GET'])
def get_doctors():
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT id, name, specialty, available FROM doctors')
    rows = c.fetchall()
    conn.close()
    return jsonify({'doctors': [{'id': r['id'], 'name': r['name'], 'specialty': r['specialty'], 'available': r['available']} for r in rows]})

@app.route('/api/feedback', methods=['POST'])
def submit_feedback():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute('INSERT INTO feedback (user_name, rating, comments, timestamp) VALUES (?,?,?,?)',
              (data.get('user_name', 'Anonymous'), data.get('rating', 5),
               data.get('comments', ''), datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
    conn.commit()
    conn.close()
    return jsonify({'success': True})

@app.route('/api/admin/signup', methods=['POST'])
def admin_signup():
    data = request.json or {}
    name = ' '.join(data.get('name', '').split())
    specialty = ' '.join(data.get('specialty', '').split())
    password = data.get('password', '')
    username = make_username(name)

    if not username or not specialty or not password:
        return jsonify({'success': False, 'message': 'Please fill in name, specialization and password.'})
    if len(password) < 6:
        return jsonify({'success': False, 'message': 'Password must be at least 6 characters.'})

    full_name = 'Dr. ' + re.sub(r'^dr(\.|\s)\s*', '', name, flags=re.IGNORECASE)
    conn = get_db()
    try:
        # Appointments are matched by doctor name, so two doctors cannot share one
        existing = conn.execute('SELECT name, username FROM doctors').fetchall()
        if any(username in (r['username'], make_username(r['name'])) for r in existing):
            return jsonify({'success': False, 'message': 'A doctor with this name is already registered. Add an initial, e.g. "Arun K".'})
        conn.execute('INSERT INTO doctors (name, specialty, username, password) VALUES (?,?,?,?)',
                     (full_name, specialty, username, hashlib.md5(password.encode()).hexdigest()))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'name': full_name, 'username': username})

@app.route('/api/admin/login', methods=['POST'])
def admin_login():
    data = request.json
    username = make_username(data.get('username', ''))
    password = hashlib.md5(data.get('password', '').encode()).hexdigest()
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT * FROM doctors WHERE username=? AND password=?', (username, password))
    doc = c.fetchone()
    conn.close()
    if doc:
        session['doctor_id'] = doc['id']
        session['doctor_name'] = doc['name']
        return jsonify({'success': True, 'name': doc['name'], 'specialty': doc['specialty']})
    return jsonify({'success': False, 'message': 'Invalid username or password'})

@app.route('/api/admin/logout', methods=['POST'])
def admin_logout():
    session.clear()
    return jsonify({'success': True})

@app.route('/api/admin/appointments', methods=['GET'])
def get_appointments():
    if 'doctor_name' not in session:
        return jsonify({'message': 'Please log in'}), 401
    conn = get_db()
    c = conn.cursor()
    auto_update_appointment_status(c)
    conn.commit()
    c.execute('SELECT * FROM appointments WHERE doctor_name=? ORDER BY timestamp DESC',
              (session['doctor_name'],))
    rows = c.fetchall()
    conn.close()
    appts = [{'id': r['id'], 'user_name': r['user_name'], 'doctor_name': r['doctor_name'],
               'date': r['date'], 'time': r['time'], 'reason': r['reason'], 'status': r['status']} for r in rows]
    return jsonify({'appointments': appts})

@app.route('/api/admin/toggle_availability', methods=['POST'])
def toggle_availability():
    if 'doctor_id' not in session:
        return jsonify({'message': 'Please log in'}), 401
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute('UPDATE doctors SET available=? WHERE id=?', (data['available'], data['doctor_id']))
    conn.commit()
    conn.close()
    return jsonify({'success': True})

@app.route('/api/admin/feedback', methods=['GET'])
def get_feedback():
    if 'doctor_name' not in session:
        return jsonify({'message': 'Please log in'}), 401
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT * FROM feedback ORDER BY timestamp DESC')
    rows = c.fetchall()
    conn.close()
    feedbacks = [{'id': r['id'], 'user_name': r['user_name'], 'rating': r['rating'],
                  'comments': r['comments'], 'timestamp': r['timestamp']} for r in rows]
    return jsonify({'feedbacks': feedbacks})

if __name__ == '__main__':
    init_db()
    app.run(debug=True, port=5000)