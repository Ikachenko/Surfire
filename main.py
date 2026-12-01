
import os
import time
import threading
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic

import cv2
import numpy as np
from ultralytics import YOLO

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from contextlib import asynccontextmanager


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
MODEL_PATH = BASE_DIR / "models" / "model.pt"

# CAMERA IP ADDRESS
# Replace this with your phone's IP Webcam stream address.
CAMERA_URL = os.getenv(
    "SURFIRE_CAMERA_URL",
    "http://192.168.0.94:8080/video"
)

#YOLO INFERENCE CONFIG
YOLO_MODEL_CONFIDENCE = 0.15
IMAGE_SIZE = 416
INFERENCE_INTERVAL = 0.5

DETECTION_THRESHOLDS = {
    "fire": 0.35,
    "fire-smoke": 0.25
}

MIN_CONSECUTIVE_DETECTIONS = 1
DETECTION_CLEAR_DELAY = 3.0

consecutive_detections = {
    "fire": 0,
    "fire-smoke": 0
}

last_detection_seen = 0
# Prevent the same continuous detection from reopening
# an incident immediately after the operator marks it false.
detection_suppressed_until_clear = False

START_TIME = monotonic()

# RLock allows nested calls while shared state is locked.
lock = threading.RLock()
frame_lock = threading.Lock()

stop_event = threading.Event()

camera_thread = None
inference_thread = None

# Shared frames and annotations
latest_raw_frame = None
latest_jpeg = None
latest_detections = []

last_camera_log = 0

camera_state = {
    "status": "connecting",
    "message": "Waiting for camera connection",
    "model_loaded": False
}

def timestamp():
    return datetime.now(timezone.utc).isoformat()


# --------------------------------------------------
# NODE REGISTRY
# --------------------------------------------------

nodes = [
    {
        "id": "node-01",
        "name": "NODE 01",
        "sector": "Sector A",
        "location": "Prototype monitoring station",
        "status": "online",
        "camera_status": "connecting",
        "detection": "standby",
        "detection_class": None,
        "confidence": None,
        "gas_raw": None,
        "last_seen": timestamp(),
        "demo": True
    }
]

for i in range(2, 6):
    nodes.append({
        "id": f"node-{i:02d}",
        "name": f"NODE {i:02d}",
        "sector": f"Sector {chr(64 + i)}",
        "location": "Planned monitoring area",
        "status": "placeholder",
        "camera_status": "offline",
        "detection": "standby",
        "detection_class": None,
        "confidence": None,
        "gas_raw": None,
        "last_seen": None,
        "demo": False
    })


# --------------------------------------------------
# INCIDENTS AND LOGS
# --------------------------------------------------

incidents = []
logs = []

# --------------------------------------------------
# NODE COMMAND QUEUE
# --------------------------------------------------

pending_commands = {
    "node-01": None
}

def add_log(level, message, node_id=None):
    with lock:
        logs.insert(0, {
            "time": timestamp(),
            "level": level,
            "message": message,
            "node_id": node_id
        })

        del logs[200:]


add_log("INFO", "SurFire server initialized.")
add_log("INFO", "Node registry loaded: 1 prototype, 4 placeholders.")
add_log("INFO", "Camera and YOLO monitoring initialized.")


# --------------------------------------------------
# REQUEST MODELS
# --------------------------------------------------

class Telemetry(BaseModel):
    gas_raw: int = Field(ge=0, le=4095)

class CommandRequest(BaseModel):
    command: str = Field(
        pattern="^(pump_on|pump_off)$"
    )

class Detection(BaseModel):
    detected: bool
    detection_class: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)


# --------------------------------------------------
# HELPERS
# --------------------------------------------------

def find_node(node_id):
    for node in nodes:
        if node["id"] == node_id:
            return node

    raise HTTPException(status_code=404, detail="Node not found")


def get_runtime():
    return int(monotonic() - START_TIME)


def get_summary():
    active_nodes = sum(
        node["status"] == "online" for node in nodes
    )

    active_incidents = sum(
        incident["status"] in {
            "potential",
            "risk",
            "confirmed"
        }
        for incident in incidents
    )

    resolved_incidents = sum(
        incident["status"] == "resolved"
        for incident in incidents
    )

    return {
        "active_nodes": active_nodes,
        "active_incidents": active_incidents,
        "total_nodes": len(nodes),
        "resolved_incidents": resolved_incidents,
        "runtime": get_runtime()
    }

def register_detection(node, detection):
    node_id = node["id"]
    detection_class = detection["class"]
    confidence = detection["confidence"]

    new_status = (
        "risk" if detection_class == "fire"
        else "potential"
    )

    existing = next(
        (
            item for item in incidents
            if item["node_id"] == node_id
            and item["status"] in {
                "potential",
                "risk",
                "confirmed"
            }
        ),
        None
    )

    if existing:
        # Upgrade potential to risk when fire is qualified.
        if (
            existing["status"] == "potential"
            and new_status == "risk"
        ):
            existing["status"] = "risk"
            existing["detection_class"] = detection_class
            existing["confidence"] = confidence

            add_log(
                "WARNING",
                f"Incident #{existing['id']} escalated to RISK.",
                node_id
            )

        elif existing["status"] in {"risk", "confirmed"}:
            existing["confidence"] = confidence

        return existing

    incident_id = max(
        (item["id"] for item in incidents),
        default=0
    ) + 1

    incident = {
        "id": incident_id,
        "node_id": node_id,
        "node_name": node["name"],
        "sector": node["sector"],
        "time": timestamp(),
        "detection_class": detection_class,
        "confidence": confidence,
        "gas_raw": node["gas_raw"],
        "status": new_status,
        "confirmed_time": None,
        "resolved_time": None,
        "false_alarm_time": None,
        "demo": False
    }

    incidents.insert(0, incident)

    add_log(
        "WARNING",
        f"{new_status.upper()} detection: "
        f"{detection_class} ({confidence:.1%})",
        node_id
    )

    return incident

# --------------------------------------------------
# YOLO DETECTION PROCESSING
# --------------------------------------------------

def process_yolo_result(result):
    global last_detection_seen, detection_suppressed_until_clear

    best_by_class = {
        "fire": None,
        "fire-smoke": None
    }

    if result.boxes is not None:
        for box in result.boxes:
            class_id = int(box.cls[0])
            class_name = result.names[class_id]
            confidence = float(box.conf[0])

            if class_name not in DETECTION_THRESHOLDS:
                continue

            threshold = DETECTION_THRESHOLDS[class_name]

            if confidence < threshold:
                continue

            current_best = best_by_class[class_name]

            if (
                current_best is None
                or confidence > current_best["confidence"]
            ):
                best_by_class[class_name] = {
                    "class": class_name,
                    "confidence": confidence
                }

    with lock:
        node = find_node("node-01")

        # Count consecutive qualifying detections independently.
        for class_name in DETECTION_THRESHOLDS:
            if best_by_class[class_name] is not None:
                consecutive_detections[class_name] += 1
            else:
                consecutive_detections[class_name] = 0

        qualified_fire = (
            consecutive_detections["fire"]
            >= MIN_CONSECUTIVE_DETECTIONS
        )

        qualified_smoke = (
            consecutive_detections["fire-smoke"]
            >= MIN_CONSECUTIVE_DETECTIONS
        )

        # Fire takes priority over fire-smoke.
        if qualified_fire:
            best_detection = best_by_class["fire"]
        elif qualified_smoke:
            best_detection = best_by_class["fire-smoke"]
        else:
            best_detection = None

        newly_qualified = (
            qualified_fire
            and consecutive_detections["fire"]
            == MIN_CONSECUTIVE_DETECTIONS
        ) or (
            not qualified_fire
            and qualified_smoke
            and consecutive_detections["fire-smoke"]
            == MIN_CONSECUTIVE_DETECTIONS
        )

        # After a false alarm, wait for the detection to disappear
        # before allowing another automatic incident.
        if detection_suppressed_until_clear:
            if best_detection is None:
                detection_suppressed_until_clear = False
            else:
                for class_name in consecutive_detections:
                    consecutive_detections[class_name] = 0

                best_detection = None
                newly_qualified = False

        if best_detection:
            last_detection_seen = monotonic()

            node["detection"] = "warning"
            node["detection_class"] = best_detection["class"]
            node["confidence"] = best_detection["confidence"]
            node["last_seen"] = timestamp()
            node["demo"] = False

        if newly_qualified:
            register_detection(node, best_detection)
        elif (
            last_detection_seen > 0
            and monotonic() - last_detection_seen
            > DETECTION_CLEAR_DELAY
        ):
            if node["detection"] != "standby":
                node["detection"] = "standby"
                node["detection_class"] = None
                node["confidence"] = None

                add_log(
                    "INFO",
                    "Detection cleared. Node returned to standby.",
                    "node-01"
                )

            last_detection_seen = 0

# --------------------------------------------------
# CAMERA AND YOLO BACKGROUND WORKER
# --------------------------------------------------

def inference_worker():
    global latest_raw_frame, latest_detections

    try:
        if not MODEL_PATH.exists():
            raise FileNotFoundError(
                f"YOLO model not found: {MODEL_PATH}"
            )

        model = YOLO(str(MODEL_PATH))

        with lock:
            camera_state["model_loaded"] = True

        add_log("INFO", "YOLO model loaded successfully.")

        print("SurFire: YOLO model loaded.")
        print("Model classes:", model.names)

    except Exception as error:
        print("YOLO model loading failed:", error)
        add_log("ERROR", f"YOLO model loading failed: {error}")

        with lock:
            camera_state["model_loaded"] = False

        return

    while not stop_event.is_set():

        if stop_event.wait(INFERENCE_INTERVAL):
            break

        with frame_lock:
            if latest_raw_frame is None:
                continue

            frame = latest_raw_frame.copy()

        try:
            results = model.predict(
                source=frame,
                imgsz=IMAGE_SIZE,
                conf=YOLO_MODEL_CONFIDENCE,
                verbose=False
            )

            result = results[0]
            detections = []

            if result.boxes is not None:
                for box in result.boxes:
                    class_id = int(box.cls[0])
                    class_name = result.names[class_id]
                    confidence = float(box.conf[0])

                    if class_name not in DETECTION_THRESHOLDS:
                        continue

                    if confidence < DETECTION_THRESHOLDS[class_name]:
                        continue

                    x1, y1, x2, y2 = map(
                        int,
                        box.xyxy[0].tolist()
                    )

                    detections.append({
                        "box": (x1, y1, x2, y2),
                        "class": class_name,
                        "confidence": confidence
                    })

            with frame_lock:
                latest_detections = detections

            process_yolo_result(result)

        except Exception as error:
            print("YOLO inference error:", error)

    print("SurFire: Inference worker stopped.")

def camera_worker():
    global latest_raw_frame, latest_jpeg
    global latest_detections, last_camera_log
    global last_detection_seen

    while not stop_event.is_set():
        cap = None

        try:
            print("SurFire: Connecting to IP Webcam...")

            cap = cv2.VideoCapture(
                CAMERA_URL,
                cv2.CAP_FFMPEG
            )

            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

            if not cap.isOpened():
                raise RuntimeError("Could not open IP Webcam stream")

            with lock:
                camera_state["status"] = "online"
                camera_state["message"] = "Camera connected"
                find_node("node-01")["camera_status"] = "online"

            add_log(
                "INFO",
                "IP Webcam connected successfully.",
                "node-01"
            )

            print("SurFire: Camera connected.")

            while not stop_event.is_set():
                success, frame = cap.read()

                if not success:
                    raise RuntimeError("Camera stream disconnected")

                # Rotate camera image 180 degrees
                frame = cv2.rotate(frame, cv2.ROTATE_180)

                with frame_lock:
                    latest_raw_frame = frame.copy()
                    detections = list(latest_detections)

                for detection in detections:
                    x1, y1, x2, y2 = detection["box"]

                    label = (
                        f'{detection["class"]} '
                        f'{detection["confidence"]:.1%}'
                    )

                    cv2.rectangle(
                        frame,
                        (x1, y1),
                        (x2, y2),
                        (0, 220, 80),
                        2
                    )

                    cv2.putText(
                        frame,
                        label,
                        (x1, max(y1 - 10, 20)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.6,
                        (0, 220, 80),
                        2
                    )

                success, encoded = cv2.imencode(
                    ".jpg",
                    frame,
                    [int(cv2.IMWRITE_JPEG_QUALITY), 75]
                )

                if success:
                    with frame_lock:
                        latest_jpeg = encoded.tobytes()

                with lock:
                    find_node("node-01")["last_seen"] = timestamp()

        except Exception as error:
            with lock:
                camera_state["status"] = "offline"
                camera_state["message"] = str(error)

                node = find_node("node-01")
                node["camera_status"] = "offline"

                # RESET LIVE DETECTION STATE
                node["detection"] = "standby"
                node["detection_class"] = None
                node["confidence"] = None

                last_detection_seen = 0

                for class_name in consecutive_detections:
                    consecutive_detections[class_name] = 0

                add_log(
                    "INFO",
                    "Camera disconnected. Detection reset.",
                    "node-01"
                )

                if monotonic() - last_camera_log > 10:
                    add_log(
                        "WARNING",
                        f"Camera unavailable: {error}",
                        "node-01"
                    )
                    last_camera_log = monotonic()

            with frame_lock:
                latest_raw_frame = None
                latest_jpeg = None
                latest_detections = []

            print("SurFire camera:", error)

        finally:
            if cap is not None:
                cap.release()

        if not stop_event.is_set():
            stop_event.wait(3)

    print("SurFire: Camera worker stopped.")


def start_monitoring():
    global camera_thread, inference_thread

    stop_event.clear()

    camera_thread = threading.Thread(
        target=camera_worker,
        daemon=True
    )

    inference_thread = threading.Thread(
        target=inference_worker,
        daemon=True
    )

    camera_thread.start()
    inference_thread.start()

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    start_monitoring()

    yield

    # Shutdown
    stop_event.set()

    if camera_thread and camera_thread.is_alive():
        camera_thread.join(timeout=3)

    if inference_thread and inference_thread.is_alive():
        inference_thread.join(timeout=3)

app = FastAPI(
    title="SurFire",
    description="Forest Fire Detection and Early Warning System",
    version="0.2.0",
    lifespan=lifespan
)

app.mount(
    "/static",
    StaticFiles(directory=STATIC_DIR),
    name="static"
)

# --------------------------------------------------
# VIDEO STREAM
# --------------------------------------------------

waiting_frame = np.zeros((360, 640, 3), dtype=np.uint8)

cv2.putText(
    waiting_frame,
    "SURFIRE - WAITING FOR CAMERA",
    (65, 180),
    cv2.FONT_HERSHEY_SIMPLEX,
    0.8,
    (150, 180, 150),
    2
)

_, waiting_jpeg = cv2.imencode(".jpg", waiting_frame)
WAITING_JPEG = waiting_jpeg.tobytes()


def generate_video():
    while True:
        with frame_lock:
            frame = latest_jpeg

        if frame is None:
            frame = WAITING_JPEG

        yield (
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n\r\n"
            + frame
            + b"\r\n"
        )

        time.sleep(0.05)


@app.get("/video_feed")
def video_feed():
    return StreamingResponse(
        generate_video(),
        media_type="multipart/x-mixed-replace; boundary=frame"
    )


@app.get("/api/camera/status")
def get_camera_status():
    with lock:
        return camera_state.copy()
    
    if camera_state["status"] != "online":
        return


# --------------------------------------------------
# DASHBOARD PAGE
# --------------------------------------------------

@app.get("/")
def dashboard():
    return FileResponse(STATIC_DIR / "index.html")


# --------------------------------------------------
# DASHBOARD API
# --------------------------------------------------

@app.get("/api/state")
def get_state():
    with lock:
        return {
            "summary": get_summary(),
            "nodes": nodes,
            "incidents": incidents,
            "logs": logs,
            "server_time": timestamp()
        }


@app.get("/api/health")
def health():
    return {
        "status": "online",
        "runtime": get_runtime()
    }


# --------------------------------------------------
# ESP32 TELEMETRY API
# --------------------------------------------------

@app.post("/api/nodes/{node_id}/telemetry")
def receive_telemetry(node_id: str, data: Telemetry):
    with lock:
        node = find_node(node_id)

        if node["status"] == "placeholder":
            raise HTTPException(
                status_code=400,
                detail="Cannot send telemetry to a placeholder node"
            )

        node["gas_raw"] = data.gas_raw
        node["last_seen"] = timestamp()
        node["demo"] = False

        add_log(
            "INFO",
            f"MQ-2 telemetry received: {data.gas_raw}",
            node_id
        )

        return {
            "success": True,
            "message": "Telemetry received"
        }

# --------------------------------------------------
# ESP32 COMMAND API
# --------------------------------------------------

@app.post("/api/nodes/{node_id}/commands")
def queue_command(node_id: str, data: CommandRequest):

    with lock:
        node = find_node(node_id)

        if node["status"] == "placeholder":
            raise HTTPException(
                status_code=400,
                detail="Cannot send commands to a placeholder node"
            )

        if node_id not in pending_commands:
            raise HTTPException(
                status_code=400,
                detail="Command queue unavailable for this node"
            )

        if pending_commands[node_id] is not None:
            raise HTTPException(
                status_code=409,
                detail="A command is already pending"
            )

        pending_commands[node_id] = data.command

        add_log(
            "INFO",
            f"Command queued: {data.command}",
            node_id
        )

        return {
            "success": True,
            "message": "Command queued",
            "command": data.command
        }


@app.get("/api/nodes/{node_id}/commands/next")
def get_next_command(node_id: str):

    with lock:
        find_node(node_id)

        if node_id not in pending_commands:
            raise HTTPException(
                status_code=400,
                detail="Command queue unavailable for this node"
            )

        command = pending_commands[node_id]

        # Consume the command once it is retrieved.
        pending_commands[node_id] = None

        if command is not None:
            add_log(
                "INFO",
                f"Command delivered: {command}",
                node_id
            )

        return {
            "command": command
        }

# --------------------------------------------------
# MANUAL DETECTION API
# --------------------------------------------------

@app.post("/api/nodes/{node_id}/detection")
def receive_detection(node_id: str, data: Detection):
    global last_detection_seen, detection_suppressed_until_clear
    
    with lock:
        node = find_node(node_id)

        if node["status"] == "placeholder":
            raise HTTPException(
                status_code=400,
                detail="Placeholder node"
            )

        if not data.detected:

            detection_suppressed_until_clear = False

            if node_id == "node-01":
                for class_name in consecutive_detections:
                    consecutive_detections[class_name] = 0

                last_detection_seen = 0

            node["detection"] = "standby"
            node["detection_class"] = None
            node["confidence"] = None

            add_log("INFO", "Detection cleared.", node_id)

            return {
                "success": True,
                "status": "standby"
            }

        if data.detection_class not in DETECTION_THRESHOLDS:
            raise HTTPException(
                status_code=400,
                detail="Unsupported detection class"
            )

        if data.confidence is None:
            raise HTTPException(
                status_code=400,
                detail="Confidence is required"
            )

        threshold = DETECTION_THRESHOLDS[data.detection_class]

        if data.confidence < threshold:
            return {
                "success": True,
                "qualified": False,
                "message": "Confidence below threshold"
            }

        if node_id != "node-01":
            raise HTTPException(
                status_code=400,
                detail="Only Node 01 currently supports detection testing"
            )

        # Manual test requests represent a new test event.
        detection_suppressed_until_clear = False

        # Reset the other class and count this detection.
        for class_name in consecutive_detections:
            if class_name != data.detection_class:
                consecutive_detections[class_name] = 0

        consecutive_detections[data.detection_class] += 1

        count = consecutive_detections[data.detection_class]

        if count < MIN_CONSECUTIVE_DETECTIONS:
            return {
                "success": True,
                "qualified": False,
                "consecutive_detections": count,
                "required": MIN_CONSECUTIVE_DETECTIONS
            }

        last_detection_seen = monotonic()

        node["detection"] = "warning"
        node["detection_class"] = data.detection_class
        node["confidence"] = data.confidence
        node["last_seen"] = timestamp()
        node["demo"] = False

        # Register only when the threshold is reached.
        if count == MIN_CONSECUTIVE_DETECTIONS:
            incident = register_detection(
                node,
                {
                    "class": data.detection_class,
                    "confidence": data.confidence
                }
            )
        else:
            incident = next(
                (
                    item for item in incidents
                    if item["node_id"] == node_id
                    and item["status"] in {
                        "potential",
                        "risk",
                        "confirmed"
                    }
                ),
                None
            )

        return {
            "success": True,
            "qualified": True,
            "status": incident["status"] if incident else "standby",
            "incident_id": incident["id"] if incident else None
        }

# --------------------------------------------------
# INCIDENT RESOLUTION API
# --------------------------------------------------

@app.post("/api/incidents/{incident_id}/false-alarm")
def mark_false_alarm(incident_id: int):
    global last_detection_seen
    global detection_suppressed_until_clear

    with lock:
        incident = next(
            (
                item for item in incidents
                if item["id"] == incident_id
            ),
            None
        )

        if incident is None:
            raise HTTPException(
                status_code=404,
                detail="Incident not found"
            )

        if incident["status"] == "false_alarm":
            return {
                "success": True,
                "message": "Already marked as false alarm"
            }

        if incident["status"] != "risk":
            raise HTTPException(
                status_code=400,
                detail="Only risk incidents can be marked as false alarms"
            )

        incident["status"] = "false_alarm"
        incident["false_alarm_time"] = timestamp()

        node = find_node(incident["node_id"])

        node["detection"] = "standby"
        node["detection_class"] = None
        node["confidence"] = None

        if incident["node_id"] == "node-01":
            for class_name in consecutive_detections:
                consecutive_detections[class_name] = 0

            last_detection_seen = 0
            detection_suppressed_until_clear = True

        add_log(
            "INFO",
            f"Incident #{incident_id} marked as FALSE ALARM by operator.",
            incident["node_id"]
        )

        return {
            "success": True,
            "status": "false_alarm"
        }

@app.post("/api/incidents/{incident_id}/confirm")
def confirm_incident(incident_id: int):
    with lock:
        incident = next(
            (item for item in incidents if item["id"] == incident_id),
            None
        )

        if incident is None:
            raise HTTPException(
                status_code=404,
                detail="Incident not found"
            )

        if incident["status"] == "confirmed":
            return {
                "success": True,
                "message": "Incident already confirmed"
            }

        if incident["status"] != "risk":
            raise HTTPException(
                status_code=400,
                detail="Only risk incidents can be confirmed"
            )

        incident["status"] = "confirmed"
        incident["confirmed_time"] = timestamp()

        add_log(
            "WARNING",
            f"Incident #{incident_id} confirmed by operator.",
            incident["node_id"]
        )

        return {
            "success": True,
            "status": "confirmed"
        }

@app.post("/api/incidents/{incident_id}/resolve")
def resolve_incident(incident_id: int):
    with lock:
        incident = next(
            (item for item in incidents if item["id"] == incident_id),
            None
        )

        if incident is None:
            raise HTTPException(
                status_code=404,
                detail="Incident not found"
            )

        if incident["status"] == "resolved":
            return {
                "success": True,
                "message": "Already resolved"
            }

        if incident["status"] != "confirmed":
            raise HTTPException(
                status_code=400,
                detail="Only confirmed incidents can be resolved"
            )

        incident["status"] = "resolved"
        incident["resolved_time"] = timestamp()

        node = find_node(incident["node_id"])

        node["detection"] = "standby"
        node["detection_class"] = None
        node["confidence"] = None

        add_log(
            "INFO",
            f"Incident #{incident_id} marked resolved by operator.",
            incident["node_id"]
        )

        return {
            "success": True,
            "status": "resolved"
        }