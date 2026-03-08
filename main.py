from datetime import datetime
import certifi
from bson import ObjectId
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pymongo import MongoClient, DESCENDING
from pydantic import BaseModel

# =========================
# MongoDB
# =========================

MONGO_URI = "mongodb+srv://jithma:raspberrypi@cluster0.l00a4b4.mongodb.net/?retryWrites=true&w=majority&appName=Cluster0"

client = MongoClient(
    MONGO_URI,
    tls=True,
    tlsCAFile=certifi.where()
)

db = client["EmergencyDB"]

accident_details = db["accident_details"]
emergency_accident_details = db["emergency_accident_details"]
emergency_teams_details = db["emergency_teams_details"]

# =========================
# FastAPI
# =========================

app = FastAPI(title="ANZEN Emergency Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# =========================
# Models
# =========================

class RegisterRequest(BaseModel):
    organization_type: str
    organization_name: str
    city: str
    contact_number: str
    password: str


class LoginRequest(BaseModel):
    contact_number: str
    password: str


class AcknowledgeRequest(BaseModel):
    acknowledged_by: str


# =========================
# Helpers
# =========================

def convert_datetime(value):
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def serialize_doc(doc):

    lat = doc.get("latitude")
    lng = doc.get("longitude")

    return {
        "id": str(doc["_id"]),
        "vehicle_id": doc.get("vehicle_id"),
        "driver_name": doc.get("driver_name"),
        "phone_number": doc.get("phone_number"),
        "severity": doc.get("severity"),
        "passenger_count": doc.get("passenger_count"),
        "location": doc.get("location"),
        "latitude": lat,
        "longitude": lng,
        "map_url": f"https://www.google.com/maps?q={lat},{lng}" if lat and lng else None,
        "timestamp": convert_datetime(doc.get("timestamp")),
        "acknowledged": doc.get("acknowledged", False),
        "acknowledged_by": doc.get("acknowledged_by"),
        "acknowledged_at": convert_datetime(doc.get("acknowledged_at")),
    }


def serialize_team(doc):
    return {
        "id": str(doc["_id"]),
        "organization_type": doc.get("organization_type"),
        "organization_name": doc.get("organization_name"),
        "city": doc.get("city"),
        "contact_number": doc.get("contact_number"),
        "created_at": convert_datetime(doc.get("created_at")),
    }


# =========================
# Root
# =========================

@app.get("/")
def root():
    return {"message": "ANZEN backend running"}

# =========================
# Health
# =========================

@app.get("/health")
def health():
    client.admin.command("ping")
    return {"status": "ok"}

# =========================
# Register
# =========================

@app.post("/register")
def register(payload: RegisterRequest):

    existing = emergency_teams_details.find_one(
        {"contact_number": payload.contact_number}
    )

    if existing:
        raise HTTPException(status_code=400, detail="Contact already registered")

    doc = {
        "organization_type": payload.organization_type,
        "organization_name": payload.organization_name,
        "city": payload.city,
        "contact_number": payload.contact_number,
        "password": payload.password,
        "created_at": datetime.now()
    }

    result = emergency_teams_details.insert_one(doc)

    user = emergency_teams_details.find_one({"_id": result.inserted_id})

    return {
        "ok": True,
        "user": serialize_team(user)
    }

# =========================
# Login
# =========================

@app.post("/login")
def login(payload: LoginRequest):

    user = emergency_teams_details.find_one({
        "contact_number": payload.contact_number,
        "password": payload.password
    })

    if not user:
        raise HTTPException(status_code=401, detail="Invalid login")

    role = user["organization_type"]

    redirect = "/login"

    if role == "Police":
        redirect = "/police-dashboard"

    if role == "Hospital":
        redirect = "/hospital-dashboard"

    return {
        "ok": True,
        "user": serialize_team(user),
        "redirect_to": redirect
    }

# =========================
# Latest Alert
# =========================

@app.get("/alerts/latest")
def latest_alert():

    latest = accident_details.find_one(
        {"acknowledged": {"$ne": True}},
        sort=[("timestamp", DESCENDING)]
    )

    if not latest:
        return {"alert": None}

    return {"alert": serialize_doc(latest)}

# =========================
# Acknowledge Alert
# =========================

@app.post("/alerts/{alert_id}/acknowledge")
def acknowledge(alert_id: str, payload: AcknowledgeRequest):

    try:
        obj_id = ObjectId(alert_id)
    except:
        raise HTTPException(status_code=400, detail="Invalid ID")

    alert = accident_details.find_one({"_id": obj_id})

    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")

    now = datetime.now()

    accident_details.update_one(
        {"_id": obj_id},
        {
            "$set": {
                "acknowledged": True,
                "acknowledged_by": payload.acknowledged_by,
                "acknowledged_at": now
            }
        }
    )

    alert = accident_details.find_one({"_id": obj_id})

    emergency_doc = serialize_doc(alert)

    emergency_doc["original_alert_id"] = emergency_doc["id"]
    emergency_doc["acknowledged_at"] = convert_datetime(now)

    emergency_accident_details.insert_one(emergency_doc)

    return {"ok": True, "message": "Alert acknowledged"}

# =========================
# All Alerts
# =========================

@app.get("/alerts/all")
def all_alerts():

    docs = accident_details.find().sort("timestamp", DESCENDING)

    return {
        "alerts": [serialize_doc(doc) for doc in docs]
    }

# =========================
# Emergency Accidents
# =========================

@app.get("/emergency-accidents")
def emergency_accidents():

    docs = emergency_accident_details.find().sort(
        "acknowledged_at",
        DESCENDING
    )

    result = []

    for doc in docs:
        doc["_id"] = str(doc["_id"])
        doc["timestamp"] = convert_datetime(doc.get("timestamp"))
        doc["acknowledged_at"] = convert_datetime(doc.get("acknowledged_at"))
        result.append(doc)

    return {"data": result}

# =========================
# Run
# =========================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=5000, reload=True)