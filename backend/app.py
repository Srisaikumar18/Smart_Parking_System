from flask import Flask, render_template, Response, jsonify, request, redirect, url_for, send_file
import cv2
import threading
import time
import os
import io
import numpy as np
from datetime import datetime
from dotenv import load_dotenv
import qrcode
import razorpay
import hmac
import hashlib

# Import backend modules
import database_config as db
# Import specific functions that might not be in database_config wrapper
from mongodb_handler import get_recent_detections, get_vehicle_image, get_plate_image, get_currently_parked_vehicles, get_recent_activity, vehicle_forcible_exit_mongo, update_payment_with_razorpay, create_razorpay_order_record

from video_detector import detector, start_video_detection, stop_video_detection, get_detector_status

# Load environment variables
load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "supersecretkey")

# Initialize Razorpay client
razorpay_client = razorpay.Client(auth=(os.getenv("RAZORPAY_KEY_ID"), os.getenv("RAZORPAY_KEY_SECRET")))
RAZORPAY_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET")

# Ensure upload directories exist
os.makedirs(os.path.join("static", "uploads"), exist_ok=True)
os.makedirs(os.path.join("static", "captured_plates"), exist_ok=True)
os.makedirs(os.path.join("static", "cropped"), exist_ok=True)

# Initialize database
try:
    db.ensure_slots_seeded()
    print("✅ Database initialized")
except Exception as e:
    print(f"⚠️ Database initialization warning: {e}")

# Global variables
video_thread = None

def process_media_file(filepath, vehicle_type='car'):
    """
    Process either an image or video file to detect license plates.
    Returns: (plate_number, plate_image_filename, vehicle_type_detected, error_message)
    """
    try:
        # Check if file is a video
        video_extensions = ['.mp4', '.avi', '.mov', '.mkv', '.flv', '.wmv', '.webm']
        file_ext = os.path.splitext(filepath)[1].lower()
        
        is_video = file_ext in video_extensions
        
        if is_video:
            # Process video file
            cap = cv2.VideoCapture(filepath)
            if not cap.isOpened():
                return None, None, vehicle_type, "Could not open video file"
            
            best_plate = None
            best_confidence = 0
            best_frame = None
            best_vehicle_type = vehicle_type
            
            frame_count = 0
            max_frames = 30  # Process up to 30 frames
            skip_frames = 5  # Process every 5th frame for efficiency
            
            while frame_count < max_frames:
                ret, frame = cap.read()
                if not ret:
                    break
                
                # Skip frames for efficiency
                if frame_count % skip_frames != 0:
                    frame_count += 1
                    continue
                
                # Detect vehicles and plates in this frame
                frame_with_det, vehicles, plates = detector.detect_vehicles_and_plates(frame)
                
                if plates and len(plates) > 0:
                    # Sort by confidence
                    plates.sort(key=lambda x: x['confidence'], reverse=True)
                    current_plate = plates[0]
                    
                    if current_plate['confidence'] > best_confidence:
                        best_confidence = current_plate['confidence']
                        best_plate = current_plate
                        best_frame = frame.copy()
                        
                        # Update vehicle type if detected
                        if vehicles and len(vehicles) > 0:
                            vehicles.sort(key=lambda x: x['confidence'], reverse=True)
                            best_vehicle_type = vehicles[0]['type']
                
                frame_count += 1
            
            cap.release()
            
            if best_plate is None:
                return None, None, vehicle_type, "No license plate detected in video"
            
            # Save the best frame's plate crop
            x1, y1, x2, y2 = best_plate['bbox']
            crop = best_frame[y1:y2, x1:x2]
            plate_image_filename = None
            
            if crop.size > 0:
                plate_image_filename = f"plate_{int(time.time())}.jpg"
                cv2.imwrite(os.path.join("static", "cropped", plate_image_filename), crop)
            
            return best_plate['text'], plate_image_filename, best_vehicle_type, None
            
        else:
            # Process image file
            img = cv2.imread(filepath)
            if img is None:
                return None, None, vehicle_type, "Could not read uploaded image"
            
            # Use detector
            frame_with_det, vehicles, plates = detector.detect_vehicles_and_plates(img)
            
            plate_number = None
            plate_image_filename = None
            detected_vehicle_type = vehicle_type
            
            if plates and len(plates) > 0:
                # Sort by confidence
                plates.sort(key=lambda x: x['confidence'], reverse=True)
                best_plate = plates[0]
                plate_number = best_plate['text']
                
                # Save cropped plate for display
                x1, y1, x2, y2 = best_plate['bbox']
                crop = img[y1:y2, x1:x2]
                if crop.size > 0:
                    plate_image_filename = f"plate_{int(time.time())}.jpg"
                    cv2.imwrite(os.path.join("static", "cropped", plate_image_filename), crop)
            
            if vehicles and len(vehicles) > 0:
                # Find vehicle matching plate location or largest/most confident
                vehicles.sort(key=lambda x: x['confidence'], reverse=True)
                detected_vehicle_type = vehicles[0]['type']
            
            if not plate_number:
                return None, None, vehicle_type, "No license plate detected"
            
            return plate_number, plate_image_filename, detected_vehicle_type, None
            
    except Exception as e:
        print(f"Error processing media file: {e}")
        return None, None, vehicle_type, f"Processing error: {str(e)}"

def generate_payment_qr(amount, vehicle_info, token_id):
    """Generate UPI QR code for payment"""
    # UPI URL format: upi://pay?pa=<payee_vpa>&pn=<payee_name>&am=<amount>&tn=<note>
    # Using a dummy UPI ID for demonstration
    upi_id = "srisaikumarssk21@oksbi" 
    note = f"Parking {vehicle_info} {token_id}"
    
    upi_url = f"upi://pay?pa={upi_id}&pn=SmartPark&am={amount}&tn={note}"
    
    qr = qrcode.QRCode(version=1, box_size=10, border=5)
    qr.add_data(upi_url)
    qr.make(fit=True)
    
    img = qr.make_image(fill_color="black", back_color="white")
    
    # Save to file
    filename = f"qr_{token_id}_{int(time.time())}.png"
    filepath = os.path.join("static", "uploads", filename)
    img.save(filepath)
    
    return filename

# --- Web Routes ---

@app.route('/')
def index():
    """Main dashboard page"""
    try:
        slots, total_vehicles = db.get_parking_status()
        # For the slots grid in index.html
        all_slots = db.list_slots()
        
        recent_detections = db.get_active(limit=5)
        return render_template('index.html', 
                             slots=slots, 
                             all_slots=all_slots,
                             current_vehicles=total_vehicles,
                             recent_detections=recent_detections)
    except Exception as e:
        print(f"Error rendering index: {e}")
        return render_template('index.html', error=str(e))

@app.route('/admin')
def admin():
    """Admin dashboard"""
    return render_template('admin.html')

@app.route('/dashboard')
def dashboard():
    """Alternative dashboard view"""
    return render_template('dashboard.html')

@app.route('/live_entry')
def live_entry():
    """Live vehicle entry page"""
    return render_template('live_entry.html')

@app.route('/video_detection')
def video_detection_page():
    """Video detection control page"""
    return render_template('video_detection.html')

@app.route('/history')
def history():
    """Parking history page"""
    history_data = db.get_history(limit=50)
    return render_template('history.html', history=history_data)

@app.route('/exit')
def exit_page():
    """Vehicle exit page (GET) or manual exit processing (POST is handled differently below if needed)"""
    return render_template('vehicle_exit.html')

@app.route('/admin/entry', methods=['POST'])
def admin_vehicle_entry():
    """Handle Manual Entry from Admin Panel - Process uploaded image or video"""
    try:
        if 'image' not in request.files:
            return jsonify({"status": "error", "message": "No image uploaded"}), 400
            
        file = request.files['image']
        if file.filename == '':
            return jsonify({"status": "error", "message": "No file selected"}), 400

        # Get vehicle type and size from form
        vehicle_type = request.form.get('vehicle_type', 'car')
        vehicle_size = request.form.get('vehicle_size', 'standard')

        # Save uploaded file
        file_ext = os.path.splitext(file.filename)[1].lower()
        filename = f"admin_upload_{int(time.time())}{file_ext}"
        filepath = os.path.join("static", "uploads", filename)
        file.save(filepath)

        # Process media file (image or video)
        plate_number, plate_image_filename, detected_vehicle_type, error = process_media_file(filepath, vehicle_type)

        if error or not plate_number:
            return jsonify({"status": "error", "message": error or "No license plate detected. Please try again or ensure the plate is visible."}), 400

        # Use detected vehicle type if available
        if detected_vehicle_type:
            vehicle_type = detected_vehicle_type

        # Process entry
        token_id, slot_id, error = db.vehicle_entry_mongo(plate_number, vehicle_type)
        
        if error:
            return jsonify({"status": "error", "message": error}), 400
            
        return jsonify({
            "status": "success",
            "message": f"Vehicle {plate_number} parked in slot {slot_id}",
            "token_id": token_id,
            "slot_id": slot_id,
            "plate_number": plate_number,
            "vehicle_type": vehicle_type,
            "plate_image": plate_image_filename
        })

    except Exception as e:
        print(f"Error in admin vehicle entry: {e}")
        return jsonify({"status": "error", "message": f"Processing error: {str(e)}"}), 500

@app.route('/admin/exit', methods=['POST'])
def admin_vehicle_exit():
    """Handle Manual Exit from Admin Panel - Process uploaded image or video"""
    try:
        if 'image' not in request.files:
            return jsonify({"status": "error", "message": "No image uploaded"}), 400
            
        file = request.files['image']
        if file.filename == '':
            return jsonify({"status": "error", "message": "No file selected"}), 400

        file_ext = os.path.splitext(file.filename)[1].lower()
        filename = f"admin_exit_upload_{int(time.time())}{file_ext}"
        filepath = os.path.join("static", "uploads", filename)
        file.save(filepath)

        # Process media file (image or video)
        plate_number, plate_image_filename, _, error = process_media_file(filepath)

        if error or not plate_number:
            return jsonify({"status": "error", "message": error or "No license plate detected for exit"}), 400

        # Process Exit
        token_id, bill_amount, slot_id, error = db.vehicle_exit_mongo(plate_number)

        if error:
            return jsonify({"status": "error", "message": error}), 400

        # Return success with payment page link
        payment_url = url_for('payment_page', token=token_id, _external=True)
        
        return jsonify({
            "status": "success",
            "message": f"Vehicle {plate_number} exited from slot {slot_id}. Payment required.",
            "plate_number": plate_number,
            "token_id": token_id,
            "slot_id": slot_id,
            "bill_amount": bill_amount,
            "plate_image": plate_image_filename,
            "payment_url": payment_url,
            "requires_payment": True
        })

    except Exception as e:
        print(f"Error in admin vehicle exit: {e}")
        return jsonify({"status": "error", "message": f"Error processing exit: {str(e)}"}), 500

@app.route('/payment')
def payment_page():
    """Payment page with Razorpay integration"""
    token_id = request.args.get('token')
    if not token_id:
        return redirect(url_for('index'))
    
    # Get the parking record
    record = db.get_event_by_id(token_id)
    if not record:
        return render_template('index.html', warning="Payment record not found")
    
    # Check if already paid
    if record.get('payment_status') == 'PAID':
        return redirect(url_for('receipt_page', token_id=token_id))
    
    # Calculate bill details
    plate_number = record.get('plate_number', 'Unknown')
    slot_id = record.get('slot_id', 'Unknown')
    bill_amount = record.get('bill_amount', 0)
    entry_time = record.get('entry_time', 'Unknown')
    exit_time = record.get('exit_time', 'Unknown')
    
    # Calculate duration
    duration = 0
    if 'duration_hours' in record:
        duration = record['duration_hours']
    
    # UPI ID for payment (fallback)
    upi_id = "srisaikumarssk21@oksbi"
    
    # Generate QR code for fallback payment
    qr_filename = generate_payment_qr(bill_amount, plate_number, token_id)
    
    # Get Razorpay key for frontend
    razorpay_key_id = os.getenv("RAZORPAY_KEY_ID")
    
    return render_template('payment.html', 
                         token_id=token_id,
                         plate_number=plate_number,
                         slot_id=slot_id,
                         bill_amount=bill_amount,
                         entry_time=entry_time,
                         exit_time=exit_time,
                         duration=duration,
                         upi_id=upi_id,
                         qr_filename=qr_filename,
                         razorpay_key_id=razorpay_key_id)

@app.route('/api/create_razorpay_order', methods=['POST'])
def create_razorpay_order():
    """Create a Razorpay order for payment"""
    try:
        data = request.get_json()
        token_id = data.get('token_id')
        
        if not token_id:
            return jsonify({"success": False, "message": "Token ID required"}), 400
        
        # Get parking record
        record = db.get_event_by_id(token_id)
        if not record:
            return jsonify({"success": False, "message": "Parking record not found"}), 404
        
        # Check if already paid
        if record.get('payment_status') == 'PAID':
            return jsonify({"success": False, "message": "Payment already completed"}), 400
        
        bill_amount = record.get('bill_amount', 0)
        plate_number = record.get('plate_number', 'Unknown')
        
        # Convert amount to paise (Razorpay uses smallest currency unit)
        amount_in_paise = int(bill_amount * 100)
        
        # Create Razorpay order
        razorpay_order = razorpay_client.order.create({
            "amount": amount_in_paise,
            "currency": "INR",
            "receipt": token_id,
            "notes": {
                "token_id": token_id,
                "plate_number": plate_number,
                "slot_id": record.get('slot_id', 'Unknown')
            }
        })
        
        # Store order details in database
        create_razorpay_order_record(token_id, razorpay_order['id'], bill_amount)
        
        print(f"✅ Razorpay order created: {razorpay_order['id']} for token: {token_id}")
        
        return jsonify({
            "success": True,
            "order_id": razorpay_order['id'],
            "amount": amount_in_paise,
            "currency": "INR",
            "token_id": token_id
        })
        
    except Exception as e:
        print(f"❌ Error creating Razorpay order: {e}")
        return jsonify({"success": False, "message": str(e)}), 500

@app.route('/payment_success')
def payment_success_page():
    """Payment success page - only accessible after payment verification"""
    token_id = request.args.get('token_id')
    if not token_id:
        return redirect(url_for('index'))
    
    # Verify payment was actually made
    record = db.get_event_by_id(token_id)
    if not record or record.get('payment_status') != 'PAID':
        return redirect(url_for('payment_page') + f'?token={token_id}')
    
    # Payment verified, redirect to receipt
    return redirect(url_for('receipt_page', token_id=token_id))

# --- Form Actions (for index.html) ---

@app.route('/book_slot', methods=['POST'])
def book_slot():
    """Handle Manual Entry - Process uploaded image or video"""
    try:
        if 'image' not in request.files:
            return redirect(url_for('index'))
            
        file = request.files['image']
        if file.filename == '':
            return redirect(url_for('index'))

        # Save uploaded file
        file_ext = os.path.splitext(file.filename)[1].lower()
        filename = f"upload_{int(time.time())}{file_ext}"
        filepath = os.path.join("static", "uploads", filename)
        file.save(filepath)

        # Process media file (image or video)
        plate_number, plate_image_filename, vehicle_type, error = process_media_file(filepath, 'car')

        if error or not plate_number:
            return render_template('index.html', 
                                 warning=error or "No license plate detected. Please try again or ensure the plate is visible.", 
                                 slots=db.get_parking_status()[0], 
                                 all_slots=db.list_slots())

        # Get available slots
        available_slots = db.list_available_slots(vehicle_type)

        return render_template('index.html',
                             plate_detected=True,
                             plate_number=plate_number,
                             vehicle_type=vehicle_type,
                             plate_image=plate_image_filename,
                             available_slots=available_slots,
                             slots=db.get_parking_status()[0],
                             all_slots=db.list_slots())

    except Exception as e:
        print(f"Error in book_slot: {e}")
        return render_template('index.html', 
                             warning=f"Processing error: {str(e)}", 
                             slots=db.get_parking_status()[0], 
                             all_slots=db.list_slots())

@app.route('/confirm_booking', methods=['POST'])
def confirm_booking():
    """Finalize booking after slot selection"""
    try:
        plate_number = request.form.get('plate_number')
        vehicle_type = request.form.get('vehicle_type')
        slot_id = request.form.get('slot_id')

        if not all([plate_number, vehicle_type, slot_id]):
            return redirect(url_for('index'))

        token_id, reserved_slot, error = db.reserve_specific_slot(plate_number, vehicle_type, slot_id)

        slots_status = db.get_parking_status()[0]
        all_slots = db.list_slots()

        if error:
            return render_template('index.html', booking_error=error, slots=slots_status, all_slots=all_slots)

        # Get pricing info
        slot_data = next((s for s in all_slots if s['slot_number'] == reserved_slot), None)
        pricing = f"₹{slot_data['hourly_rate']}/hour" if slot_data else "Standard Rate"

        return render_template('index.html', 
                             booking_success=True,
                             action="entry",
                             token_id=token_id,
                             slot_id=reserved_slot,
                             plate_number=plate_number,
                             vehicle_type=vehicle_type,
                             entry_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                             pricing_info=pricing,
                             slots=slots_status,
                             all_slots=all_slots)

    except Exception as e:
        return render_template('index.html', booking_error=str(e), slots=db.get_parking_status()[0], all_slots=db.list_slots())

@app.route('/exit', methods=['POST']) # Handle the POST form from index.html
def handle_exit_form():
    """Handle Manual Exit - Process uploaded image or video"""
    try:
        if 'image' not in request.files:
            return redirect(url_for('index'))
            
        file = request.files['image']
        if file.filename == '':
            return redirect(url_for('index'))

        file_ext = os.path.splitext(file.filename)[1].lower()
        filename = f"exit_upload_{int(time.time())}{file_ext}"
        filepath = os.path.join("static", "uploads", filename)
        file.save(filepath)

        # Process media file (image or video)
        plate_number, plate_image_filename, _, error = process_media_file(filepath)
        
        slots_status = db.get_parking_status()[0]
        all_slots = db.list_slots()

        if error or not plate_number:
            return render_template('index.html', 
                                 warning=error or "No license plate detected for exit.", 
                                 slots=slots_status, 
                                 all_slots=all_slots)

        # Process Exit
        token_id, bill_amount, slot_id, error = db.vehicle_exit_mongo(plate_number)

        if error:
            return render_template('index.html', warning=error, slots=slots_status, all_slots=all_slots, plate_number=plate_number)

        # Redirect to payment page instead of showing QR directly
        return redirect(url_for('payment_page') + f'?token={token_id}')

    except Exception as e:
        return render_template('index.html', warning=f"Error processing exit: {str(e)}", slots=db.get_parking_status()[0], all_slots=db.list_slots())

# --- Video Streaming Routes ---

@app.route('/video_feed')
def video_feed():
    """Video streaming route"""
    return Response(detector.generate_frames(),
                    mimetype='multipart/x-mixed-replace; boundary=frame')

@app.route('/api/start_detection', methods=['POST'])
@app.route('/start_detection', methods=['POST']) # Alias for convenient JS access
def start_detection():
    """Start video detection"""
    global video_thread
    try:
        if not detector.is_detecting:
            video_thread = start_video_detection()
            return jsonify({"status": "success", "message": "Detection started"})
        return jsonify({"status": "warning", "message": "Detection already running"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/stop_detection', methods=['POST'])
@app.route('/stop_detection', methods=['POST']) # Alias
def stop_detection():
    """Stop video detection"""
    try:
        stop_video_detection()
        return jsonify({"status": "success", "message": "Detection stopped"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/detector_status')
@app.route('/detection_status') # Alias
def detector_status_api():
    """Get detector status"""
    status = get_detector_status()
    # Enriched status with recent detections for the frontend polling
    try:
        recent = get_recent_detections(limit=5)
        # Transform detections to match frontend expectation if needed, 
        # or just pass them if they match.
        # Frontend expects: recent_detections array
        # Backend get_recent_detections returns dict with 'plate_number', 'vehicle_type', 'timestamp' etc.
        # Frontend JS (video_detection.html line 270) passes data.recent_detections to updateDetectionLog
        # updateDetectionLog expects: { plate: {text}, vehicle: {type, confidence}, timestamp }
        # BUT get_recent_detections returns db records. 
        # The detector.recent_detections_deque holds the live objects.
        
        # We should merge live info from detector
        live_detections = detector.get_recent_detections(limit=5)
        status['recent_detections'] = live_detections
    except Exception as e:
        print(f"Status update error: {e}")
    
    return jsonify(status)

@app.route('/process_detection', methods=['POST'])
def process_detection_api():
    """Process a detection from the video feed (Manual trigger from UI)"""
    try:
        data = request.json
        plate_number = data.get('plate_number')
        vehicle_type = data.get('vehicle_type', 'car')
        
        if not plate_number:
            return jsonify({"status": "error", "message": "Plate number required"}), 400
            
        token_id, slot_id, error = db.vehicle_entry_mongo(plate_number, vehicle_type)
        
        if error:
            return jsonify({"status": "error", "message": error}), 400
            
        return jsonify({
            "status": "success",
            "message": f"Vehicle parked in slot {slot_id}",
            "token_id": token_id,
            "slot_id": slot_id,
            "plate_number": plate_number,
            "vehicle_type": vehicle_type
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

# --- API Routes ---

@app.route('/api/entry', methods=['POST'])
def vehicle_entry():
    """Handle vehicle entry"""
    try:
        data = request.json
        plate_number = data.get('plate_number')
        vehicle_type = data.get('vehicle_type', 'car')
        
        if not plate_number:
            return jsonify({"status": "error", "message": "Plate number required"}), 400
            
        token_id, slot_id, error = db.vehicle_entry_mongo(plate_number, vehicle_type)
        
        if error:
            return jsonify({"status": "error", "message": error}), 400
            
        return jsonify({
            "status": "success",
            "message": f"Vehicle parked in slot {slot_id}",
            "token_id": token_id,
            "slot_id": slot_id
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/exit', methods=['POST'])
def vehicle_exit():
    """Handle vehicle exit"""
    try:
        data = request.json
        plate_number = data.get('plate_number')
        
        if not plate_number:
            return jsonify({"status": "error", "message": "Plate number required"}), 400
            
        token_id, bill_amount, slot_id, error = db.vehicle_exit_mongo(plate_number)
        
        if error:
            return jsonify({"status": "error", "message": error}), 400
            
        return jsonify({
            "status": "success",
            "message": f"Vehicle exited from slot {slot_id}",
            "bill_amount": bill_amount,
            "token_id": token_id
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/slots')
@app.route('/api/live_slots') # Alias for index.html
def get_slots():
    """Get all slots status"""
    try:
        slots = db.list_slots()
        return jsonify({"status": "success", "slots": slots})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/reserve', methods=['POST'])
def reserve_slot():
    """Reserve a specific slot"""
    try:
        data = request.json
        plate_number = data.get('plate_number')
        vehicle_type = data.get('vehicle_type')
        slot_id = data.get('slot_id')
        
        if not all([plate_number, vehicle_type, slot_id]):
            return jsonify({"status": "error", "message": "Missing required fields"}), 400
            
        token_id, reserved_slot, error = db.reserve_specific_slot(plate_number, vehicle_type, slot_id)
        
        if error:
            return jsonify({"status": "error", "message": error}), 400
            
        return jsonify({
            "status": "success",
            "message": f"Slot {reserved_slot} reserved successfully",
            "token_id": token_id
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/stats')
def get_stats():
    """Get dashboard statistics"""
    try:
        slots, total_vehicles = db.get_parking_status()
        return jsonify({
            "slots": slots,
            "total_vehicles": total_vehicles
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

# --- Image Serving Routes ---

@app.route('/api/recent_detections')
def recent_detections_api_db():
    """Get recent detections from DB (with image IDs)"""
    try:
        detections = get_recent_detections(limit=10)
        return jsonify(detections)
    except Exception as e:
        print(f"Error getting recent detections: {e}")
        return jsonify([])

@app.route('/api/parked_vehicles')
def parked_vehicles_api():
    """Get currently parked vehicles for admin panel"""
    try:
        vehicles = get_currently_parked_vehicles()
        return jsonify({"status": "success", "vehicles": vehicles})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/recent_activity')
def recent_activity_api():
    """Get recent activity for admin panel"""
    try:
        limit = int(request.args.get('limit', 20))
        activities = get_recent_activity(limit=limit)
        return jsonify({"status": "success", "activities": activities})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/forcible_exit', methods=['POST'])
def forcible_exit_api():
    """Forcible exit for admin panel"""
    try:
        plate_number = request.form.get('plate_number')
        if not plate_number:
             return jsonify({"status": "error", "message": "Plate number required"}), 400
             
        token_id, bill_amount, slot_id, error = vehicle_forcible_exit_mongo(plate_number)
        
        if error:
            return jsonify({"status": "error", "message": error}), 400
            
        return jsonify({
            "status": "success",
            "message": "Forcible exit successful",
            "plate_number": plate_number,
            "slot_id": slot_id,
            "bill_amount": bill_amount,
            "token_id": token_id
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/vehicle_image/<file_id>')
def serve_vehicle_image(file_id):
    """Serve vehicle image from GridFS"""
    try:
        image_data = get_vehicle_image(file_id)
        return Response(image_data, mimetype='image/jpeg')
    except Exception as e:
        return jsonify({"error": str(e)}), 404

@app.route('/api/plate_image/<file_id>')
def serve_plate_image(file_id):
    """Serve plate image from GridFS"""
    try:
        image_data = get_plate_image(file_id)
        return Response(image_data, mimetype='image/jpeg')
    except Exception as e:
        return jsonify({"error": str(e)}), 404

@app.route('/receipt/<token_id>')
def receipt_page(token_id):
    """Serve receipt page"""
    try:
        record = db.get_event_by_id(token_id)
        if not record:
             return render_template('index.html', warning="Receipt not found")
        
        return render_template('receipt.html', record=record, now=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    except Exception as e:
        return render_template('index.html', warning=f"Error loading receipt: {e}")


PAYMENT_STATUS = {}

@app.route('/check_payment/<token_id>')
def check_payment_status(token_id):
    """
    Check real payment status.
    Returns False until the payment is marked as received.
    """
    try:
        # First check in-memory cache
        is_paid = PAYMENT_STATUS.get(token_id, False)
        
        # If not in cache, check database
        if not is_paid:
            record = db.get_event_by_id(token_id)
            if record and record.get("payment_status") == "PAID":
                is_paid = True
                PAYMENT_STATUS[token_id] = True # Cache it
                print(f"✅ Payment verified from DB for token: {token_id}")
            else:
                print(f"⏳ Payment pending for token: {token_id}, status: {record.get('payment_status', 'NOT SET') if record else 'NO RECORD'}")
                
        return jsonify({"paid": is_paid, "token_id": token_id})
    except Exception as e:
        print(f"❌ Error checking payment status: {e}")
        return jsonify({"error": str(e), "paid": False})

@app.route('/razorpay_webhook', methods=['POST'])
def razorpay_webhook():
    """
    Razorpay webhook endpoint to handle payment events.
    This is called by Razorpay when payment status changes.
    """
    try:
        # Get webhook data
        webhook_body = request.get_data(as_text=True)
        webhook_signature = request.headers.get('X-Razorpay-Signature')
        
        print(f"📥 Received Razorpay webhook")
        print(f"Signature: {webhook_signature}")
        
        # Verify webhook signature
        if not verify_razorpay_signature(webhook_body, webhook_signature):
            print("❌ Invalid webhook signature")
            return jsonify({"status": "error", "message": "Invalid signature"}), 400
        
        # Parse webhook data
        webhook_data = request.get_json()
        event = webhook_data.get('event')
        
        print(f"📋 Webhook event: {event}")
        
        # Handle payment.captured event
        if event == 'payment.captured':
            payment_entity = webhook_data.get('payload', {}).get('payment', {}).get('entity', {})
            
            order_id = payment_entity.get('order_id')
            payment_id = payment_entity.get('id')
            amount = payment_entity.get('amount', 0) / 100  # Convert from paise to rupees
            status = payment_entity.get('status')
            
            print(f"💳 Payment captured:")
            print(f"   Order ID: {order_id}")
            print(f"   Payment ID: {payment_id}")
            print(f"   Amount: ₹{amount}")
            print(f"   Status: {status}")
            
            # Get token_id from order notes
            try:
                order_details = razorpay_client.order.fetch(order_id)
                token_id = order_details.get('receipt')
                
                print(f"🎫 Token ID: {token_id}")
                
                # Update payment status in database
                success = update_payment_with_razorpay(
                    token_id=token_id,
                    razorpay_order_id=order_id,
                    razorpay_payment_id=payment_id,
                    razorpay_signature=webhook_signature
                )
                
                if success:
                    # Update in-memory cache
                    PAYMENT_STATUS[token_id] = True
                    print(f"✅ Payment verified and updated for token: {token_id}")
                else:
                    print(f"❌ Failed to update payment status for token: {token_id}")
                    
            except Exception as e:
                print(f"❌ Error processing payment: {e}")
                return jsonify({"status": "error", "message": str(e)}), 500
        
        # Handle payment.failed event
        elif event == 'payment.failed':
            payment_entity = webhook_data.get('payload', {}).get('payment', {}).get('entity', {})
            order_id = payment_entity.get('order_id')
            payment_id = payment_entity.get('id')
            
            print(f"❌ Payment failed:")
            print(f"   Order ID: {order_id}")
            print(f"   Payment ID: {payment_id}")
        
        return jsonify({"status": "success"}), 200
        
    except Exception as e:
        print(f"❌ Webhook error: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


def verify_razorpay_signature(body, signature):
    """Verify Razorpay webhook signature"""
    try:
        expected_signature = hmac.new(
            RAZORPAY_WEBHOOK_SECRET.encode('utf-8'),
            body.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()
        
        return hmac.compare_digest(expected_signature, signature)
    except Exception as e:
        print(f"❌ Signature verification error: {e}")
        return False


@app.route('/api/verify_razorpay_payment', methods=['POST'])
def verify_razorpay_payment():
    """
    Verify Razorpay payment from frontend.
    This is called after successful payment on frontend.
    """
    try:
        data = request.get_json()
        
        razorpay_order_id = data.get('razorpay_order_id')
        razorpay_payment_id = data.get('razorpay_payment_id')
        razorpay_signature = data.get('razorpay_signature')
        token_id = data.get('token_id')
        
        if not all([razorpay_order_id, razorpay_payment_id, razorpay_signature, token_id]):
            return jsonify({"success": False, "message": "Missing payment details"}), 400
        
        # Verify payment signature
        generated_signature = hmac.new(
            os.getenv("RAZORPAY_KEY_SECRET").encode('utf-8'),
            f"{razorpay_order_id}|{razorpay_payment_id}".encode('utf-8'),
            hashlib.sha256
        ).hexdigest()
        
        if not hmac.compare_digest(generated_signature, razorpay_signature):
            print("❌ Invalid payment signature")
            return jsonify({"success": False, "message": "Invalid payment signature"}), 400
        
        # Update payment status in database
        success = update_payment_with_razorpay(
            token_id=token_id,
            razorpay_order_id=razorpay_order_id,
            razorpay_payment_id=razorpay_payment_id,
            razorpay_signature=razorpay_signature
        )
        
        if success:
            PAYMENT_STATUS[token_id] = True
            print(f"✅ Payment verified for token: {token_id}")
            return jsonify({"success": True, "message": "Payment verified successfully"})
        else:
            return jsonify({"success": False, "message": "Failed to update payment status"}), 500
            
    except Exception as e:
        print(f"❌ Payment verification error: {e}")
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/verify_payment/<token_id>', methods=['POST'])
def verify_payment(token_id):
    """
    Verify payment manually (for admin use or after actual payment gateway callback).
    In production, this would be called by your payment gateway webhook.
    """
    try:
        # Get verification code from request (simple security measure)
        data = request.get_json() or {}
        verification_code = data.get('verification_code', '')
        
        # Simple verification - in production, use proper authentication
        # For now, we'll use a simple code or allow admin to verify
        if verification_code != 'ADMIN_VERIFY_2024':
            return jsonify({"success": False, "message": "Invalid verification code"}), 403
        
        # Mark payment as paid
        PAYMENT_STATUS[token_id] = True
        db.mark_payment_as_paid(token_id)
        
        return jsonify({"success": True, "message": "Payment verified successfully"})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500

@app.route('/simulate_payment/<token_id>', methods=['POST'])
def simulate_payment(token_id):
    """
    Simulate payment for testing purposes only.
    This endpoint should be removed or secured in production.
    """
    try:
        print(f"🔄 Simulating payment for token: {token_id}")
        
        # Mark payment as paid in database
        success = db.mark_payment_as_paid(token_id)
        
        if success:
            # Also update in-memory cache
            PAYMENT_STATUS[token_id] = True
            print(f"✅ Payment marked as PAID for token: {token_id}")
            
            # Verify it was saved
            record = db.get_event_by_id(token_id)
            print(f"📋 Payment status in DB: {record.get('payment_status', 'NOT SET')}")
            
            return jsonify({"success": True, "message": "Payment Simulated Successfully"})
        else:
            print(f"❌ Failed to mark payment as paid for token: {token_id}")
            return jsonify({"success": False, "message": "Failed to update payment status"}), 500
            
    except Exception as e:
        print(f"❌ Error simulating payment: {e}")
        return jsonify({"success": False, "message": str(e)}), 500

if __name__ == '__main__':
    port = int(os.environ.get("PORT", 5000))
    app.run(host='0.0.0.0', port=port, debug=True)
