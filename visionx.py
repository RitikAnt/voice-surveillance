import threading
import time
import cv2
import mediapipe as mp
import sounddevice as sd
import numpy as np
from vosk import Model, KaldiRecognizer
import json
import pyttsx3
import winsound
import requests
import os
import logging
import queue
from flask import Flask, Response, render_template_string

# ================= CONFIGURATION =================
VOSK_MODEL_PATH = r"D:\camera_voice_assistant\model1"
NTFY_TOPIC = "my_custom_camera" 

# ================= INIT =================
app = Flask(__name__)

mp_drawing = mp.solutions.drawing_utils
mp_pose = mp.solutions.pose

face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
eye_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_eye.xml")

# Global States
mode = "normal"
paused = False
alert_enabled = True 
last_frame = None
prev_person_count = 0
last_alert_time = 0
alert_interval = 4
current_person_count = 0

# Anti-Spam Timer
last_command_time = 0
COMMAND_COOLDOWN = 3 

# ================= AUDIO QUEUE SYSTEM =================
speech_queue = queue.Queue()

def tts_worker():
    engine = pyttsx3.init()
    engine.setProperty('rate', 160)
    while True:
        text = speech_queue.get()
        if text is None: break
        try:
            engine.say(text)
            engine.runAndWait()
        except:
            pass
        speech_queue.task_done()

def speak(text):
    speech_queue.put(text)

# ================= NOTIFICATION FUNCTION =================
def send_phone_notification(count):
    message = f"🚨 THREAT DETECTED: {count} persons in the frame!"
    try:
        response = requests.post(
            f"https://ntfy.sh/{NTFY_TOPIC}",
            data=message.encode('utf-8'),
            headers={
                "Title": "VISION-X ALERT", 
                "Priority": "high", 
                "Tags": "warning,rotating_light"
            },
            timeout=5
        )
        if response.status_code == 200:
            print(f"📱 Phone Notification Sent Successfully! (Topic: {NTFY_TOPIC})")
        else:
            print(f"⚠️ Notification Failed: {response.status_code} - {response.text}")
    except Exception as e:
        print(f"❌ Internet/Ntfy Error: {e}")

# ================= VISION-X PREMIUM HTML DASHBOARD =================
HTML_PAGE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>VisionX | See Beyond The Frame</title>
    <link href="https://fonts.googleapis.com/css2?family=Orbitron:wght@500;700;900&family=Rajdhani:wght@500;700&display=swap" rel="stylesheet">
    <style>
        body {
            background-color: #050505;
            background-image: radial-gradient(circle at 50% 50%, #111 0%, #000 100%);
            color: #fff;
            font-family: 'Rajdhani', sans-serif;
            margin: 0;
            padding: 0;
            min-height: 100vh;
            display: flex;
            flex-direction: column;
            align-items: center;
        }

        .header {
            width: 100%;
            padding: 30px 0;
            text-align: center;
            background: rgba(0, 0, 0, 0.8);
            border-bottom: 2px solid #00ffcc;
            box-shadow: 0 0 20px rgba(0, 255, 204, 0.2);
            margin-bottom: 40px;
        }
        .header h1 {
            font-family: 'Orbitron', sans-serif;
            margin: 0;
            font-size: 3.5rem;
            color: #ffffff;
            text-shadow: 0 0 10px #00ffcc, 0 0 20px #00ffcc;
            letter-spacing: 4px;
        }
        .tagline {
            color: #00ffcc;
            font-size: 1.2rem;
            letter-spacing: 6px;
            text-transform: uppercase;
            margin-top: 10px;
            font-weight: 700;
        }

        .container {
            display: flex;
            flex-direction: row;
            flex-wrap: wrap;
            gap: 30px;
            justify-content: center;
            width: 95%;
            max-width: 1400px;
        }

        .camera-section {
            flex: 1 1 700px;
            position: relative;
        }
        .camera-frame {
            border: 2px solid #333;
            border-radius: 10px;
            padding: 10px;
            background: rgba(20, 20, 20, 0.8);
            box-shadow: inset 0 0 20px #000;
        }
        .camera-frame img {
            width: 100%;
            border-radius: 5px;
            display: block;
        }
        
        .controls-section {
            flex: 1 1 350px;
            background: rgba(15, 15, 20, 0.9);
            border: 1px solid #333;
            border-radius: 10px;
            padding: 25px;
            box-shadow: 0 10px 30px rgba(0,0,0,0.5);
        }
        .controls-section h2 {
            font-family: 'Orbitron', sans-serif;
            color: #ff3366;
            margin-top: 0;
            border-bottom: 1px solid #333;
            padding-bottom: 15px;
            font-size: 1.5rem;
        }

        .cmd-group { margin-bottom: 25px; }
        .cmd-title {
            color: #888;
            font-size: 0.9rem;
            text-transform: uppercase;
            letter-spacing: 2px;
            margin-bottom: 10px;
        }
        .cmd-box {
            background: #111;
            border-left: 3px solid #00ffcc;
            padding: 12px 15px;
            border-radius: 4px;
            font-size: 1.1rem;
            font-weight: 700;
            letter-spacing: 1px;
            transition: 0.3s;
        }
        .cmd-box:hover { background: #1a1a1a; border-left-color: #ff3366; transform: translateX(5px); }
        .cmd-box span { color: #00ffcc; }
        .cmd-box.alert span { color: #ff3366; }
    </style>
</head>
<body>
    <div class="header">
        <h1>VisionX</h1>
        <div class="tagline">See Beyond The Frame</div>
    </div>
    
    <div class="container">
        <div class="camera-section">
            <div class="camera-frame">
                <img src="{{ url_for('video_feed') }}" alt="VisionX Live Feed">
            </div>
        </div>

        <div class="controls-section">
            <h2>VOICE TERMINAL</h2>
            
            <div class="cmd-group">
                <div class="cmd-title">Vision Control</div>
                <div class="cmd-box">Say <span>"Pause"</span> or <span>"Resume"</span></div>
            </div>
            
            <div class="cmd-group">
                <div class="cmd-title">Target Tracking</div>
                <div class="cmd-box">Say <span>"Tracking On"</span> or <span>"Tracking Off"</span></div>
            </div>
            
            <div class="cmd-group">
                <div class="cmd-title">Surveillance Action</div>
                <div class="cmd-box">Say <span>"Screenshot"</span> or <span>"Capture"</span></div>
            </div>
            
            <div class="cmd-group">
                <div class="cmd-title">Security Alarms</div>
                <div class="cmd-box alert">Say <span>"Mute"</span> or <span>"Alert On"</span></div>
            </div>

            <div class="cmd-group">
                <div class="cmd-title">System Status</div>
                <div class="cmd-box">Say <span>"Status"</span> or <span>"Stop"</span></div> 
            </div>
        </div>
    </div>
</body>
</html>
"""

# ================= SMART VOICE HANDLER =================
def handle_command(text):
    global paused, mode, alert_enabled, current_person_count, last_frame, last_command_time
    text = text.lower()
    
    now = time.time()
    
    if "pause" in text and now - last_command_time > COMMAND_COOLDOWN:
        paused = True
        speak("Visuals frozen.") 
        last_command_time = now
        
    elif "resume" in text and now - last_command_time > COMMAND_COOLDOWN:
        paused = False
        speak("Visuals active.") 
        last_command_time = now
    
    elif ("tracking on" in text or "start tracking" in text) and now - last_command_time > COMMAND_COOLDOWN:
        mode = "tracking"
        speak("Target lock engaged.")
        last_command_time = now
        
    elif ("tracking off" in text or "stop tracking" in text or "normal" in text) and now - last_command_time > COMMAND_COOLDOWN:
        mode = "normal"
        speak("Target lock disabled.")
        last_command_time = now
    
    elif ("screenshot" in text or "capture" in text) and now - last_command_time > COMMAND_COOLDOWN:
        if last_frame is not None:
            ts = int(time.time())
            cv2.imwrite(f"VisionX_Shot_{ts}.png", last_frame)
            speak("Image secured.") 
            print(f"📸 VisionX Image Captured: VisionX_Shot_{ts}.png")
            last_command_time = now
            
    elif ("status" in text or "report" in text) and now - last_command_time > COMMAND_COOLDOWN:
        speak(f"I see {current_person_count} persons.")
        last_command_time = now
        
    elif "mute" in text and now - last_command_time > COMMAND_COOLDOWN:
        alert_enabled = False
        speak("Silent mode on.")
        last_command_time = now
        
    elif ("alert on" in text or "unmute" in text) and now - last_command_time > COMMAND_COOLDOWN:
        alert_enabled = True
        speak("Alarms active.")
        last_command_time = now
        
    elif ("stop" in text or "exit" in text) and now - last_command_time > COMMAND_COOLDOWN:
        speak("VisionX System stopping. Goodbye.")
        time.sleep(2)
        os._exit(0)

# ================= SPEECH THREAD =================
def speech_thread():
    try:
        model = Model(VOSK_MODEL_PATH)
        rec = KaldiRecognizer(model, 16000)
        with sd.InputStream(samplerate=16000, blocksize=8000, dtype='int16', channels=1) as stream:
            print("🎤 VisionX Audio Core Online...")
            while True:
                data, overflowed = stream.read(4000)
                if rec.AcceptWaveform(bytes(data)):
                    res = json.loads(rec.Result())
                    cmd = res.get("text", "")
                    if cmd:
                        print(f"🎙️ Voice Input: {cmd}")
                        handle_command(cmd)
    except Exception as e:
        print(f"❌ Speech Error: {e}")

# ================= VIDEO PROCESSING =================
def generate_frames():
    global last_frame, prev_person_count, last_alert_time, alert_enabled, current_person_count, mode, paused
    cap = cv2.VideoCapture(0)

    with mp_pose.Pose(min_detection_confidence=0.5) as pose:
        while True:
            if paused:
                time.sleep(0.1)
                continue

            ret, frame = cap.read()
            if not ret: break

            last_frame = frame.copy()
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = face_cascade.detectMultiScale(gray, 1.2, 5)
            current_person_count = len(faces)

            # Draw Faces Logic
            for (x, y, w, h) in faces:
                if current_person_count <= 1:
                    box_color = (0, 255, 0) 
                    cv2.rectangle(frame, (x,y), (x+w,y+h), box_color, 2)
                    cv2.putText(frame, "SAFE", (x, y-10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, box_color, 2)
                else:
                    box_color = (0, 0, 255) 
                    cv2.rectangle(frame, (x,y), (x+w,y+h), box_color, 3)
                    cv2.putText(frame, "THREAT!", (x, y-10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, box_color, 2)

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = pose.process(rgb)
            if results.pose_landmarks:
                mp_drawing.draw_landmarks(frame, results.pose_landmarks, mp_pose.POSE_CONNECTIONS)

            # Tracking
            if mode == "tracking" and current_person_count > 0:
                x, y, w, h = faces[0]
                p = 40
                y1, y2 = max(0, y-p), min(frame.shape[0], y+h+p)
                x1, x2 = max(0, x-p), min(frame.shape[1], x+w+p)
                frame = cv2.resize(frame[y1:y2, x1:x2], (640, 480))

            # Auto Alerts
            now = time.time()
            if current_person_count > 1:
                cv2.rectangle(frame, (0,0), (frame.shape[1]-1, frame.shape[0]-1), (0,0,255), 15)

                if alert_enabled and (now - last_alert_time) > alert_interval:
                    threading.Thread(target=winsound.Beep, args=(1000, 500), daemon=True).start()
                    speak("Warning, Multiple persons detected")
                    
                    threading.Thread(target=send_phone_notification, args=(current_person_count,), daemon=True).start()
                    
                    cv2.imwrite(f"VisionX_Alert_{int(now)}.png", last_frame)
                    last_alert_time = now

            # Dashboard Overlay Text
            mode_text = "TRACKING ON" if mode == "tracking" else "NORMAL"
            alert_text = "MUTED" if not alert_enabled else "ACTIVE"
            info_color = (0, 0, 255) if current_person_count > 1 else (0, 255, 255)
            
            cv2.putText(frame, f"VISIONX | MODE: {mode_text} | ALERTS: {alert_text} | COUNT: {current_person_count}", 
                        (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, info_color, 2)

            _, buffer = cv2.imencode('.jpg', frame)
            yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')

# ================= RUN =================
@app.route('/')
def index(): return render_template_string(HTML_PAGE)

@app.route('/video_feed')
def video_feed(): return Response(generate_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')

if __name__ == "__main__":
    threading.Thread(target=tts_worker, daemon=True).start()
    threading.Thread(target=speech_thread, daemon=True).start()
    log = logging.getLogger('werkzeug')
    log.setLevel(logging.ERROR)
    
    print("\n" + "="*50)
    print("🚀 VISION-X CORE DEPLOYED SUCCESSFULLY! 🚀")
    print("👉 OPEN DASHBOARD: http://127.0.0.1:5000")
    print("="*50 + "\n")
    
    app.run(host='0.0.0.0', port=5000, threaded=True)
