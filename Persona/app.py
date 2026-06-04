from flask import Flask, render_template, Response, request, jsonify, redirect, session
import cv2
import time
from collections import Counter
import hashlib
import requests
import numpy as np
import os
from dotenv import load_dotenv
from pymongo import MongoClient

# --- BLOCKCHAIN CLASS ---
try:
    from blockchain import Blockchain
except ImportError:
    class Blockchain:
        def __init__(self): self.chain = []
        def add_block(self, data): self.chain.append(data)

# ================= ENV & DB SETUP =================
load_dotenv()
MONGO_URI = os.getenv("MONGO_URI")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")

client = MongoClient(MONGO_URI)
db = client["persona_db"]
users_collection = db["users"]
logs_collection = db["emotion_logs"]

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "fallback_secret")

# ================= INITIALIZATIONS =================
blockchain = Blockchain()
face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
smile_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_smile.xml')
eye_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_eye.xml')

camera = None
last_emotion = "neutral"
emotion_buffer = []
last_points_time = 0
POINT_COOLDOWN = 3 

def get_hash(data):
    return hashlib.sha256(str(data).encode()).hexdigest()

# ================= CAMERA & DETECTION =================
def start_camera():
    global camera
    if camera is not None:
        try: camera.release()
        except: pass
    for index in [0, 1, 2]:
        cap = cv2.VideoCapture(index, cv2.CAP_DSHOW) if os.name == 'nt' else cv2.VideoCapture(index)
        if cap.isOpened(): return cap
    return None

def generate_frames(user_email):
    global camera, last_emotion, emotion_buffer
    while True:
        if camera is None or not camera.isOpened():
            camera = start_camera()
            if camera is None:
                time.sleep(2)
                continue
        success, frame = camera.read()
        if not success or frame is None:
            if camera: camera.release()
            camera = None
            continue
        try:
            frame = cv2.flip(frame, 1)
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = face_cascade.detectMultiScale(gray, 1.3, 5)
            current_frame_emotion = "neutral"
            for (x, y, w, h) in faces:
                cv2.rectangle(frame, (x, y), (x+w, y+h), (168, 85, 247), 2)
                roi_gray = gray[y:y+h, x:x+w]
                smiles = smile_cascade.detectMultiScale(roi_gray, 1.5, 15)
                eyes = eye_cascade.detectMultiScale(roi_gray[0:int(h/2), 0:w], 1.1, 8)
                if len(smiles) > 0: current_frame_emotion = "happy"
                elif len(eyes) > 1: current_frame_emotion = "surprise"
                elif len(eyes) == 0: current_frame_emotion = "angry"
                else: current_frame_emotion = "neutral"
            emotion_buffer.append(current_frame_emotion)
            if len(emotion_buffer) > 5: emotion_buffer.pop(0)
            last_emotion = Counter(emotion_buffer).most_common(1)[0][0]
            award_points(last_emotion, user_email)
            ret, buffer = cv2.imencode('.jpg', frame)
            yield (b'--frame\r\n' b'Content-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')
        except: continue

# ================= MOOD & POINTS LOGIC =================

def award_points(current_emotion, email):
    global last_points_time
    if not email: return
    current_time = time.time()
    if current_time - last_points_time > POINT_COOLDOWN:
        user = users_collection.find_one({"email": email})
        if user:
            add_map = {"happy": 10, "neutral": 5, "surprise": 15, "sad": 3, "angry": 2}
            new_points = user.get("points", 0) + add_map.get(current_emotion, 1)
            users_collection.update_one({"email": email}, {"$set": {"points": new_points}})
            logs_collection.insert_one({"email": email, "emotion": current_emotion, "date": time.strftime("%Y-%m-%d"), "timestamp": current_time})
            last_points_time = current_time

# 🔥 NEW: MOOD SUBMISSION ROUTE (For Emojis)
@app.route('/submit_emotion', methods=['POST'])
def submit_emotion():
    if "user" not in session: return jsonify({"status": "error", "message": "Login required"}), 401
    email = session["user"]
    user = users_collection.find_one({"email": email})
    
    # Cooldown Check (24 Hours)
    last_submit = user.get("last_manual_emotion_time", 0)
    if time.time() - last_submit < 86400:
        return jsonify({"status": "error", "message": "Cooldown active! Check back later. ❤️"})

    data = request.get_json()
    emotion = data.get("emotion")
    
    # Log and Give Points
    logs_collection.insert_one({"email": email, "emotion": emotion, "date": time.strftime("%Y-%m-%d"), "timestamp": time.time(), "manual": True})
    users_collection.update_one({"email": email}, {"$set": {"last_manual_emotion_time": time.time()}, "$inc": {"points": 20}})
    
    return jsonify({"status": "ok"})

# 🔥 NEW: COOLDOWN CHECK ROUTE
@app.route('/emotion_cooldown')
def emotion_cooldown():
    if "user" not in session: return jsonify({"time_remaining": 0})
    user = users_collection.find_one({"email": session["user"]})
    last_submit = user.get("last_manual_emotion_time", 0)
    elapsed = time.time() - last_submit
    remaining = max(0, 86400 - int(elapsed))
    return jsonify({"time_remaining": remaining})

# ================= OTHER ROUTES =================

@app.route('/')
def index():
    if "user" not in session: return render_template('login.html')
    email = session["user"]
    user = users_collection.find_one({"email": email})
    today = time.strftime("%Y-%m-%d")
    if user.get("last_login_date", "") != today:
        users_collection.update_one({"email": email}, {"$set": {"streak": user.get("streak", 0) + 1, "last_login_date": today}})
    return render_template('index.html')

@app.route('/video')
def video():
    user_email = session.get("user")
    return Response(generate_frames(user_email), mimetype='multipart/x-mixed-replace; boundary=frame')

@app.route('/get_data')
def get_data():
    if "user" not in session: return jsonify({"error": "unauthorized"}), 401
    user = users_collection.find_one({"email": session["user"]})
    return jsonify({"points": user.get("points", 0), "emotion": last_emotion, "streak": user.get("streak", 0)})

@app.route('/add_points', methods=['POST'])
def add_points_manual():
    if "user" not in session: return jsonify({"error": "unauthorized"}), 401
    email = session["user"]
    users_collection.update_one({"email": email}, {"$inc": {"points": 10}})
    new_user = users_collection.find_one({"email": email})
    return jsonify({"points": new_user.get("points")})

@app.route('/analytics_data')
def analytics_data():
    if "user" not in session: return jsonify({"labels": [], "values": []})
    email = session["user"]
    logs = list(logs_collection.find({"email": email}))
    dist = dict(Counter([log['emotion'] for log in logs]))
    return jsonify({"labels": list(dist.keys()), "values": list(dist.values())})

@app.route('/analytics')
def analytics():
    if "user" not in session: return redirect('/login')
    return render_template("analytics.html")

@app.route('/profile')
def profile():
    if "user" not in session: return redirect('/login')
    user = users_collection.find_one({"email": session["user"]})
    return render_template("profile.html", username=user.get("username"), email=user.get("email"), achievements=user.get("achievements", []), points=user.get("points", 0))

@app.route('/chat')
def chat():
    return render_template('chat.html') if "user" in session else redirect('/login')

@app.route('/ai_chat', methods=['POST'])
def ai_chat():
    if "user" not in session: return jsonify({"reply": "Session expired."}), 401
    data = request.get_json(silent=True) or {}
    user_msg = data.get("message", "")
    msg_hash = get_hash(user_msg)
    blockchain.add_block({"hash": msg_hash, "msg": user_msg})
    try:
        response = requests.post(url="https://openrouter.ai/api/v1/chat/completions", headers={"Authorization": f"Bearer {OPENROUTER_API_KEY}"}, json={"model": "openai/gpt-3.5-turbo", "messages": [{"role": "system", "content": "You are Persona AI."}, {"role": "user", "content": user_msg}]})
        return jsonify({"reply": response.json().get("choices", [{}])[0].get("message", {}).get("content", "AI Error")})
    except: return jsonify({"reply": "AI Error"})

@app.route('/login', methods=["GET", "POST"])
def login():
    if request.method == "GET": return render_template("login.html")
    data = request.get_json(silent=True) or {}
    user = users_collection.find_one({"email": data.get("email")})
    if user and user["password"] == data.get("password"):
        session["user"] = user["email"]
        return jsonify({"msg": "Login success"})
    return jsonify({"msg": "Invalid credentials"}), 401

@app.route('/signup', methods=["GET", "POST"])
def signup():
    if request.method == "GET": return render_template("signup.html")
    data = request.get_json(silent=True) or {}
    email = data.get("email")
    if users_collection.find_one({"email": email}): return jsonify({"msg": "Exists"}), 400
    users_collection.insert_one({"email": email, "password": data.get("password"), "username": data.get("username"), "points": 0, "streak": 0, "achievements": [], "last_login_date": ""})
    return jsonify({"msg": "User created"})

@app.route('/logout')
def logout():
    session.clear()
    return redirect("/login")

if __name__ == "__main__":
    app.run(debug=True, use_reloader=False, port=5001)