def get_event_by_id(event_id: str) -> dict:
    """Fetch a single parking event by token_id or _id."""
    db = get_db()
    # Try by token_id first
    event = db.parking_records.find_one({"token_id": event_id})
    if not event:
        try:
            event = db.parking_records.find_one({"_id": ObjectId(event_id)})
        except Exception:
            return {}
    if not event:
        return {}
    # Format times for display
    if event.get("entry_time"):
        event["entry_time"] = event["entry_time"].strftime("%Y-%m-%d %H:%M:%S")
    if event.get("exit_time"):
        event["exit_time"] = event["exit_time"].strftime("%Y-%m-%d %H:%M:%S")
    return event
"""
MongoDB handler for vehicle access control system
Handles all database operations with MongoDB
"""

import os
import base64
from datetime import datetime
from typing import Optional, Tuple, Dict, Any, List
from pymongo import MongoClient, ReturnDocument
from pymongo.errors import PyMongoError
import gridfs
from bson import ObjectId

# MongoDB configuration
MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
MONGODB_DB = os.getenv("MONGODB_DB", "parking_system")

def get_mongo_client() -> MongoClient:
    """Get MongoDB client"""
    return MongoClient(MONGODB_URI)

def get_db():
    """Get database instance"""
    client = get_mongo_client()
    return client[MONGODB_DB]

def get_fs():
    """Get GridFS instance for file storage"""
    db = get_db()
    return gridfs.GridFS(db)

def initialize_slot_configuration():
    """Initialize slot configuration in MongoDB"""
    db = get_db()
    if not db.slot_config.find_one():
        default_config = {
            "compact": {"total": 20, "rate": 10, "occupied": 0},  # ₹10/hour for motorcycles
            "standard": {"total": 30, "rate": 30, "occupied": 0},  # ₹30/hour for cars
            "large": {"total": 10, "rate": 50, "occupied": 0}     # ₹50/hour for trucks/vans
        }
        db.slot_config.insert_one(default_config)

def get_slot_status():
    """Get current slot status for all vehicle types"""
    db = get_db()
    status = db.slot_config.find_one()
    if not status:
        initialize_slot_configuration()
        status = db.slot_config.find_one()
    return status

def update_slot_count(vehicle_size: str, increment: bool = True):
    """Update slot count for a specific vehicle size"""
    db = get_db()
    update_value = 1 if increment else -1
    db.slot_config.update_one(
        {},
        {"$inc": {f"{vehicle_size}.occupied": update_value}}
    )

def get_parking_rate(vehicle_size: str) -> int:
    """Get hourly parking rate for a vehicle size"""
    db = get_db()
    config = db.slot_config.find_one()
    return config.get(vehicle_size, {}).get("rate", 30)  # Default to standard rate

def ensure_indexes():
    """Create necessary indexes"""
    db = get_db()
    
    # Parking records indexes
    db.parking_records.create_index("token_id", unique=True)
    db.parking_records.create_index([("plate_number", 1), ("status", 1)])
    db.parking_records.create_index("entry_time")
    db.parking_records.create_index("status")
    
    # Slots indexes
    db.slots.create_index([("vehicle_type", 1), ("slot_id", 1)], unique=True)
    db.slots.create_index([("vehicle_type", 1), ("occupied", 1)])
    
    # Vehicle images indexes
    db.vehicle_images.create_index("detection_id")
    db.vehicle_images.create_index("plate_number")
    db.vehicle_images.create_index("timestamp")
    
    # Plate images indexes
    db.plate_images.create_index("detection_id")
    db.plate_images.create_index("plate_number")
    db.plate_images.create_index("timestamp")

def get_or_create_config() -> Dict[str, Any]:
    """Get or create configuration"""
    db = get_db()
    cfg = db.config.find_one({"_id": "parking_config"})
    if cfg:
        return cfg
    
    default_cfg = {
        "_id": "parking_config",
        "capacity": {"car": 15, "bike": 20},
        "occupied": {"car": 0, "bike": 0}
    }
    db.config.insert_one(default_cfg)
    return default_cfg

def set_capacity(car_capacity: Optional[int] = None, bike_capacity: Optional[int] = None) -> Dict[str, Any]:
    """Set parking capacity"""
    db = get_db()
    update: Dict[str, Any] = {}
    if car_capacity is not None:
        update["capacity.car"] = max(0, int(car_capacity))
    if bike_capacity is not None:
        update["capacity.bike"] = max(0, int(bike_capacity))
    if not update:
        return get_or_create_config()
    
    return db.config.find_one_and_update(
        {"_id": "parking_config"},
        {"$set": update},
        upsert=True,
        return_document=ReturnDocument.AFTER
    )

def get_slots() -> Dict[str, Any]:
    """Get slots information with size categories"""
    db = get_db()
    
    # Get actual slot statistics from the slots collection
    pipeline = [
        {
            "$group": {
                "_id": "$slot_size",
                "total": {"$sum": 1},
                "occupied": {"$sum": {"$cond": [{"$eq": ["$occupied", True]}, 1, 0]}},
                "available": {"$sum": {"$cond": [{"$eq": ["$occupied", False]}, 1, 0]}}
            }
        }
    ]
    
    slot_stats = list(db.slots.aggregate(pipeline))
    
    # Format for template compatibility
    capacity = {}
    occupied = {}
    available = {}
    
    for stat in slot_stats:
        size = stat["_id"]
        capacity[size] = stat["total"]
        occupied[size] = stat["occupied"]
        available[size] = stat["available"]
    
    return {
        "capacity": capacity,
        "occupied": occupied,
        "available": available
    }

def _adjust_occupied(vehicle_type: str, delta: int) -> Dict[str, Any]:
    """Adjust occupied count"""
    db = get_db()
    field_path = f"occupied.{vehicle_type}"
    cfg = get_or_create_config()
    capacity = int(cfg.get("capacity", {}).get(vehicle_type, 0))
    current = int(cfg.get("occupied", {}).get(vehicle_type, 0))
    new_value = max(0, min(capacity, current + delta))
    
    return db.config.find_one_and_update(
        {"_id": "parking_config"},
        {"$set": {field_path: new_value}},
        return_document=ReturnDocument.AFTER
    )

def _format_slot_id(vehicle_type: str, index: int) -> str:
    """Format slot ID"""
    prefix = 'C' if vehicle_type == 'car' else 'B'
    return f"{prefix}-{index:03d}"

def _assign_slot(vehicle_type: str, plate_number: str, token_id: str) -> Optional[str]:
    """Assign a slot to a vehicle"""
    db = get_db()
    cfg = get_or_create_config()
    capacity = int(cfg.get("capacity", {}).get(vehicle_type, 0))
    
    # Find available slot
    for i in range(1, capacity + 1):
        slot_id = _format_slot_id(vehicle_type, i)
        # Try to update an existing available slot
        result = db.slots.find_one_and_update(
            {"slot_id": slot_id, "vehicle_type": vehicle_type, "occupied": False},
            {
                "$set": {
                    "occupied": True,
                    "current_vehicle": plate_number,
                    "token_id": token_id
                }
            },
            return_document=ReturnDocument.AFTER
        )
        if result:
            return slot_id
    
    return None

def vehicle_entry_mongo(plate_number: str, vehicle_type: str, vehicle_size: Optional[str] = None) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Vehicle entry with MongoDB and size categories"""
    db = get_db()
    ensure_indexes()
    
    # Check if vehicle is already parked
    active = db.parking_records.find_one({"plate_number": plate_number, "status": "IN"})
    if active:
        return None, None, f"⚠️ Vehicle {plate_number} is already parked in slot {active['slot_id']}. Please use the exit option if you want to leave."
    
    # Determine vehicle size if not provided
    if vehicle_size is None:
        vehicle_size = determine_vehicle_size(vehicle_type)
    
    from uuid import uuid4
    token_id = str(uuid4())[:8]
    
    # Find available slot based on size
    slot_id = _assign_slot_by_size(vehicle_size, plate_number, token_id)
    if not slot_id:
        return None, None, f"No available {vehicle_size} slots for {vehicle_type}"
    
    # Get slot info for billing
    slot_info = db.slots.find_one({"slot_id": slot_id})
    hourly_rate = slot_info.get("hourly_rate", 30) if slot_info else 30
    
    # Create parking record
    doc = {
        "plate_number": plate_number,
        "vehicle_type": vehicle_type,
        "vehicle_size": vehicle_size,
        "slot_size": slot_info.get("slot_size", vehicle_size) if slot_info else vehicle_size,
        "hourly_rate": hourly_rate,
        "token_id": token_id,
        "entry_time": datetime.now(),
        "exit_time": None,
        "status": "IN",
        "bill_amount": None,
        "slot_id": slot_id,
    }
    
    try:
        db.parking_records.insert_one(doc)
        return token_id, slot_id, None
    except PyMongoError as e:
        return None, None, f"Database error: {str(e)}"

def determine_vehicle_size(vehicle_type: str) -> str:
    """Determine vehicle size category based on vehicle type"""
    compact_vehicles = ["motorcycle", "scooter", "bike", "small_car"]
    large_vehicles = ["truck", "van", "bus", "large_vehicle"]
    
    vehicle_type_lower = vehicle_type.lower()
    
    if vehicle_type_lower in compact_vehicles:
        return "compact"
    elif vehicle_type_lower in large_vehicles:
        return "large"
    else:
        return "standard"  # Default for cars, SUVs, etc.

def _assign_slot_by_size(vehicle_size: str, plate_number: str, token_id: str) -> Optional[str]:
    """Assign a slot based on vehicle size category"""
    db = get_db()
    
    # Find available slot of the specified size
    available_slot = db.slots.find_one_and_update(
        {
            "slot_size": vehicle_size,
            "occupied": False
        },
        {
            "$set": {
                "occupied": True,
                "current_vehicle": plate_number,
                "token_id": token_id
            }
        },
        return_document=ReturnDocument.AFTER
    )
    
    return available_slot["slot_id"] if available_slot else None

def vehicle_exit_mongo(plate_number: str) -> Tuple[Optional[str], Optional[float], Optional[str], Optional[str]]:
    """Vehicle exit with MongoDB and dynamic pricing"""
    db = get_db()
    
    # Find active parking record
    record = db.parking_records.find_one({"plate_number": plate_number, "status": "IN"})
    if not record:
        return None, None, None, f"⚠️ Vehicle {plate_number} is not currently parked. Please check the plate number or use the entry option if you want to park."
    
    # Calculate bill with dynamic pricing
    entry_time = record["entry_time"]
    exit_time = datetime.now()
    duration = (exit_time - entry_time).total_seconds() / 3600  # hours
    
    # Get hourly rate from record or default based on size
    hourly_rate = record.get("hourly_rate")
    if not hourly_rate:
        # Fallback to size-based pricing
        vehicle_size = record.get("vehicle_size", "standard")
        size_rates = {"compact": 10, "standard": 30, "large": 50}
        hourly_rate = size_rates.get(vehicle_size, 30)
    
    bill = max(hourly_rate, hourly_rate * duration)  # minimum 1 hour charge
    
    # Update record
    db.parking_records.update_one(
        {"_id": record["_id"]},
        {
            "$set": {
                "exit_time": exit_time,
                "status": "OUT",
                "bill_amount": bill,
                "duration_hours": duration
            }
        }
    )
    
    # Free up slot
    db.slots.update_one(
        {"slot_id": record["slot_id"]},
        {
            "$set": {
                "occupied": False,
                "current_vehicle": None,
                "token_id": None
            }
        }
    )
    
    return record["token_id"], bill, record["slot_id"], None

def vehicle_forcible_exit_mongo(plate_number: str) -> Tuple[Optional[str], Optional[float], Optional[str], Optional[str]]:
    """Forcible vehicle exit with MongoDB (Admin function)"""
    db = get_db()
    
    # Find active parking record
    record = db.parking_records.find_one({"plate_number": plate_number, "status": "IN"})
    if not record:
        return None, None, None, f"⚠️ Vehicle {plate_number} is not currently parked. Please check the plate number."
    
    # Calculate bill
    entry_time = record["entry_time"]
    exit_time = datetime.now()
    duration = (exit_time - entry_time).total_seconds() / 3600  # hours
    
    # Billing rates
    rate = 30 if record["vehicle_type"] == "car" else 15  # per hour
    bill = max(rate, rate * duration)  # minimum 1 hour charge
    
    # Update record with forcible exit flag
    db.parking_records.update_one(
        {"_id": record["_id"]},
        {
            "$set": {
                "exit_time": exit_time,
                "status": "OUT",
                "bill_amount": bill,
                "forcible_exit": True,
                "exit_type": "ADMIN_FORCED"
            }
        }
    )
    
    # Free up slot
    db.slots.update_one(
        {"slot_id": record["slot_id"]},
        {
            "$set": {
                "occupied": False,
                "current_vehicle": None,
                "token_id": None
            }
        }
    )
    
    # Adjust occupied count
    _adjust_occupied(record["vehicle_type"], -1)
    
    return record["token_id"], bill, record["slot_id"], None

def get_currently_parked_vehicles() -> List[Dict[str, Any]]:
    """Get list of all currently parked vehicles for admin forcible exit"""
    db = get_db()
    records = db.parking_records.find(
        {"status": "IN"}
    ).sort("entry_time", -1)
    
    vehicles = []
    for record in records:
        try:
            entry_time = record.get("entry_time")
            duration_hours = 0
            if entry_time:
                duration_seconds = (datetime.now() - entry_time).total_seconds()
                duration_hours = duration_seconds / 3600
            
            # Get hourly rate information
            hourly_rate = record.get("hourly_rate", 30)
            vehicle_type = record.get("vehicle_type", "unknown").upper()
            slot_size = record.get("slot_size", "standard").upper()
            
            # Determine pricing description
            if slot_size == "COMPACT":
                pricing_desc = "₹10/hour (Compact)"
            elif slot_size == "STANDARD":
                pricing_desc = "₹30/hour (Standard)"
            elif slot_size == "LARGE":
                pricing_desc = "₹50/hour (Large)"
            else:
                pricing_desc = f"₹{hourly_rate}/hour"
            
            vehicles.append({
                "plate_number": record.get("plate_number"),
                "vehicle_type": vehicle_type,
                "slot_id": record.get("slot_id"),
                "entry_time": entry_time.strftime("%Y-%m-%d %H:%M:%S") if entry_time else "Unknown",
                "duration_hours": round(duration_hours, 2),
                "token_id": record.get("token_id"),
                "hourly_rate": hourly_rate,
                "pricing_desc": pricing_desc
            })
        except Exception as e:
            print(f"Error processing record: {e}")
            continue
    
    return vehicles

def list_available_slots(vehicle_type: str):
    """List available slots"""
    db = get_db()
    
    # Determine the correct slot size for the vehicle type
    slot_size = determine_vehicle_size(vehicle_type)
    
    slots = db.slots.find({
        "slot_size": slot_size,
        "occupied": False
    })
    
    return [{"slot_number": slot["slot_id"], "slot_type": slot_size.upper()} for slot in slots]

def get_parking_status():
    """Get parking status"""
    db = get_db()
    
    # Get slots status
    pipeline = [
        {
            "$group": {
                "_id": "$vehicle_type",
                "total": {"$sum": 1},
                "occupied": {"$sum": {"$cond": [{"$eq": ["$occupied", True]}, 1, 0]}},
                "available": {"$sum": {"$cond": [{"$eq": ["$occupied", False]}, 1, 0]}}
            }
        }
    ]
    
    slots = list(db.slots.aggregate(pipeline))
    
    # Get total vehicles
    total_vehicles = db.parking_records.count_documents({"status": "IN"})
    
    return slots, total_vehicles

def get_active(limit: int = 100):
    """Get active parking records"""
    db = get_db()
    records = db.parking_records.find(
        {"status": "IN"}
    ).sort("entry_time", -1).limit(limit)
    
    return [
        {
            "plate_number": record["plate_number"],
            "vehicle_type": record["vehicle_type"],
            "slot_id": record["slot_id"],
            "entry_time": record["entry_time"].isoformat(),
            "token_id": record["token_id"]
        }
        for record in records
    ]

def get_history(limit: int = 100):
    """Get parking history"""
    db = get_db()
    records = db.parking_records.find(
        {"status": "OUT"}
    ).sort("exit_time", -1).limit(limit)
    
    out = []
    for record in records:
        try:
            out.append({
                "plate_number": record.get("plate_number"),
                "vehicle_type": record.get("vehicle_type"),
                "slot_id": record.get("slot_id", ""),
                "entry_time": record.get("entry_time").isoformat() if record.get("entry_time") else None,
                "exit_time": record.get("exit_time").isoformat() if record.get("exit_time") else None,
                "bill_amount": record.get("bill_amount", 0.0)
            })
        except Exception:
            continue
    return out

def ensure_slots_seeded():
    """Ensure slots are seeded with size categories"""
    db = get_db()
    cfg = get_or_create_config()
    
    # Check if slots exist
    existing_slots = db.slots.count_documents({})
    if existing_slots > 0:
        return
    
    # Create slots with different sizes
    slots = []
    
    # Compact slots (Motorcycles, Scooters, Small Cars) - 10 slots
    for i in range(1, 11):
        slots.append({
            "slot_id": f"COMPACT-{i:03d}",
            "vehicle_type": "compact",
            "slot_size": "compact",
            "max_vehicle_types": ["motorcycle", "scooter", "small_car"],
            "occupied": False,
            "current_vehicle": None,
            "token_id": None,
            "hourly_rate": 10,
            "created_at": datetime.now()
        })
    
    # Standard slots (Regular Cars, SUVs) - 15 slots
    for i in range(1, 16):
        slots.append({
            "slot_id": f"STANDARD-{i:03d}",
            "vehicle_type": "standard",
            "slot_size": "standard",
            "max_vehicle_types": ["car", "suv", "sedan", "hatchback"],
            "occupied": False,
            "current_vehicle": None,
            "token_id": None,
            "hourly_rate": 30,
            "created_at": datetime.now()
        })
    
    # Large slots (Trucks, Vans, Large Vehicles) - 5 slots
    for i in range(1, 6):
        slots.append({
            "slot_id": f"LARGE-{i:03d}",
            "vehicle_type": "large",
            "slot_size": "large",
            "max_vehicle_types": ["truck", "van", "bus", "large_vehicle"],
            "occupied": False,
            "current_vehicle": None,
            "token_id": None,
            "hourly_rate": 50,
            "created_at": datetime.now()
        })
    
    if slots:
        db.slots.insert_many(slots)
        print(f"✅ Seeded {len(slots)} slots with size categories:")
        print(f"   - Compact slots: 10 (₹10/hour)")
        print(f"   - Standard slots: 15 (₹30/hour)")
        print(f"   - Large slots: 5 (₹50/hour)")

def list_slots():
    """List all slots with size categories"""
    db = get_db()
    slots = db.slots.find().sort("slot_id", 1)
    
    return [
        {
            "slot_number": slot["slot_id"],
            "slot_type": slot.get("slot_size", "standard").upper(),
            "vehicle_type": slot.get("vehicle_type", "standard").upper(),
            "is_available": not slot["occupied"],
            "current_vehicle": slot.get("current_vehicle"),
            "hourly_rate": slot.get("hourly_rate", 30),
            "max_vehicle_types": slot.get("max_vehicle_types", [])
        }
        for slot in slots
    ]

def reserve_specific_slot(plate_number: str, vehicle_type: str, slot_number: str):
    """Reserve specific slot"""
    db = get_db()
    
    # Check if slot exists and is available (don't filter by vehicle_type)
    slot = db.slots.find_one({"slot_id": slot_number})
    if not slot:
        return None, None, f"Slot {slot_number} not found"
    
    if slot["occupied"]:
        return None, None, f"Slot {slot_number} is already occupied"
    
    # Validate vehicle type compatibility with slot type
    slot_type = slot.get("slot_size", "standard").lower()
    vehicle_size = determine_vehicle_size(vehicle_type)
    
    # Check if vehicle can use this slot type
    compatible = False
    if vehicle_size == "compact" and slot_type in ["compact", "standard", "large"]:  # Bikes can use larger slots
        compatible = True
    elif vehicle_size == "standard" and slot_type in ["standard", "large"]:  # Cars can use larger slots
        compatible = True
    elif vehicle_size == "large" and slot_type == "large":  # Trucks need large slots
        compatible = True
    
    if not compatible:
        return None, None, f"Vehicle type {vehicle_type} is not compatible with slot {slot_number} (slot type: {slot_type})"
    
    # Check if vehicle is already parked
    existing = db.parking_records.find_one({"plate_number": plate_number, "status": "IN"})
    if existing:
        return None, None, f"⚠️ Vehicle {plate_number} is already parked in slot {existing['slot_id']}. Please use the exit option if you want to leave."
    
    # Create token and entry record
    from uuid import uuid4
    token_id = str(uuid4())[:8]
    
    # Create parking record
    doc = {
        "plate_number": plate_number,
        "vehicle_type": vehicle_type,
        "vehicle_size": vehicle_size,
        "slot_size": slot_type,
        "token_id": token_id,
        "entry_time": datetime.now(),
        "exit_time": None,
        "status": "IN",
        "bill_amount": None,
        "slot_id": slot_number,
    }
    
    try:
        db.parking_records.insert_one(doc)
        
        # Update slot as occupied
        db.slots.update_one(
            {"slot_id": slot_number},
            {
                "$set": {
                    "occupied": True,
                    "current_vehicle": plate_number,
                    "token_id": token_id
                }
            }
        )
        
        # Update occupied count for the original vehicle type categories
        original_vehicle_type = "car" if vehicle_size == "standard" else "bike" if vehicle_size == "compact" else "truck"
        _adjust_occupied(original_vehicle_type, 1)
        
        return token_id, slot_number, None
        
    except PyMongoError as e:
        return None, None, f"Database error: {str(e)}"

# Image storage functions
def store_vehicle_image(vehicle_image_data: bytes, detection_id: str, plate_number: str, vehicle_type: str) -> str:
    """Store vehicle image in MongoDB GridFS"""
    fs = get_fs()
    
    # Store image in GridFS
    file_id = fs.put(
        vehicle_image_data,
        filename=f"vehicle_{detection_id}_{plate_number}.jpg",
        detection_id=detection_id,
        plate_number=plate_number,
        vehicle_type=vehicle_type,
        timestamp=datetime.now()
    )
    
    # Store metadata in collection
    db = get_db()
    db.vehicle_images.insert_one({
        "file_id": file_id,
        "detection_id": detection_id,
        "plate_number": plate_number,
        "vehicle_type": vehicle_type,
        "timestamp": datetime.now(),
        "filename": f"vehicle_{detection_id}_{plate_number}.jpg"
    })
    
    return str(file_id)

def store_plate_image(plate_image_data: bytes, detection_id: str, plate_number: str) -> str:
    """Store plate image in MongoDB GridFS"""
    fs = get_fs()
    
    # Store image in GridFS
    file_id = fs.put(
        plate_image_data,
        filename=f"plate_{detection_id}_{plate_number}.jpg",
        detection_id=detection_id,
        plate_number=plate_number,
        timestamp=datetime.now()
    )
    
    # Store metadata in collection
    db = get_db()
    db.plate_images.insert_one({
        "file_id": file_id,
        "detection_id": detection_id,
        "plate_number": plate_number,
        "timestamp": datetime.now(),
        "filename": f"plate_{detection_id}_{plate_number}.jpg"
    })
    
    return str(file_id)

def get_vehicle_image(file_id: str) -> bytes:
    """Retrieve vehicle image from MongoDB GridFS"""
    fs = get_fs()
    return fs.get(ObjectId(file_id)).read()

def get_plate_image(file_id: str) -> bytes:
    """Retrieve plate image from MongoDB GridFS"""
    fs = get_fs()
    return fs.get(ObjectId(file_id)).read()

def get_detection_images(detection_id: str) -> Dict[str, Any]:
    """Get all images for a detection"""
    db = get_db()
    
    vehicle_img = db.vehicle_images.find_one({"detection_id": detection_id})
    plate_img = db.plate_images.find_one({"detection_id": detection_id})
    
    result = {"detection_id": detection_id}
    
    if vehicle_img:
        result["vehicle_image_id"] = str(vehicle_img["file_id"])
        result["vehicle_filename"] = vehicle_img["filename"]
    
    if plate_img:
        result["plate_image_id"] = str(plate_img["file_id"])
        result["plate_filename"] = plate_img["filename"]
    
    return result

def get_recent_detections(limit: int = 10) -> List[Dict[str, Any]]:
    """Get recent detections with images"""
    db = get_db()
    
    detections = db.vehicle_images.find().sort("timestamp", -1).limit(limit)
    
    result = []
    for detection in detections:
        detection_data = {
            "detection_id": detection["detection_id"],
            "plate_number": detection["plate_number"],
            "vehicle_type": detection["vehicle_type"],
            "timestamp": detection["timestamp"],
            "vehicle_image_id": str(detection["file_id"]),
            "vehicle_filename": detection["filename"]
        }
        
        # Get corresponding plate image
        plate_img = db.plate_images.find_one({"detection_id": detection["detection_id"]})
        if plate_img:
            detection_data["plate_image_id"] = str(plate_img["file_id"])
            detection_data["plate_filename"] = plate_img["filename"]
        
        result.append(detection_data)
    
    return result

def get_recent_activity(limit: int = 20) -> List[Dict[str, Any]]:
    """Get combined recent activity (entries and exits)"""
    db = get_db()
    activity = []
    
    # Get recent entries
    entries = db.parking_records.find().sort("entry_time", -1).limit(limit)
    for entry in entries:
        activity.append({
            "type": "entry",
            "timestamp": entry["entry_time"],
            "plate_number": entry["plate_number"],
            "vehicle_type": entry.get("vehicle_type", "car"),
            "slot_id": entry["slot_id"],
            "time_ago": _calculate_time_ago(entry["entry_time"])
        })
        
    # Get recent exits
    exits = db.parking_records.find({"status": "OUT"}).sort("exit_time", -1).limit(limit)
    for exit_rec in exits:
        if exit_rec.get("exit_time"):
            activity.append({
                "type": "exit",
                "timestamp": exit_rec["exit_time"],
                "plate_number": exit_rec["plate_number"],
                "slot_id": exit_rec["slot_id"],
                "bill_amount": exit_rec.get("bill_amount", 0),
                "time_ago": _calculate_time_ago(exit_rec["exit_time"])
            })
            
    # Sort by timestamp descending
    activity.sort(key=lambda x: x["timestamp"], reverse=True)
    return activity[:limit]

def _calculate_time_ago(timestamp: datetime) -> str:
    """Calculate friendly time ago string"""
    if not timestamp:
        return ""
    
    now = datetime.utcnow()
    diff = now - timestamp
    
    seconds = diff.total_seconds()
    
    if seconds < 60:
        return "Just now"
    elif seconds < 3600:
        minutes = int(seconds / 60)
        return f"{minutes}m ago"
    elif seconds < 86400:
        hours = int(seconds / 3600)
        return f"{hours}h ago"
    else:
        days = int(seconds / 86400)
        return f"{days}d ago"

def mark_payment_as_paid(token_id: str) -> bool:
    """Mark a parking record as PAID"""
    db = get_db()
    
    # Try updating by token_id
    result = db.parking_records.update_one(
        {"token_id": token_id},
        {
            "$set": {
                "payment_status": "PAID",
                "payment_time": datetime.now()
            }
        }
    )
    
    return result.modified_count > 0


def update_payment_with_razorpay(token_id: str, razorpay_order_id: str, razorpay_payment_id: str, razorpay_signature: str) -> bool:
    """Update parking record with Razorpay payment details"""
    db = get_db()
    
    result = db.parking_records.update_one(
        {"token_id": token_id},
        {
            "$set": {
                "payment_status": "PAID",
                "payment_method": "RAZORPAY",
                "razorpay_order_id": razorpay_order_id,
                "razorpay_payment_id": razorpay_payment_id,
                "razorpay_signature": razorpay_signature,
                "payment_time": datetime.now()
            }
        }
    )
    
    return result.modified_count > 0


def create_razorpay_order_record(token_id: str, razorpay_order_id: str, amount: float) -> bool:
    """Store Razorpay order details in parking record"""
    db = get_db()
    
    result = db.parking_records.update_one(
        {"token_id": token_id},
        {
            "$set": {
                "razorpay_order_id": razorpay_order_id,
                "razorpay_order_amount": amount,
                "razorpay_order_created_at": datetime.now(),
                "payment_status": "PENDING"
            }
        }
    )
    
    return result.modified_count > 0

