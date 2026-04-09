# Razorpay Integration Setup Guide

## Overview
This guide will help you integrate Razorpay payment gateway into your Smart Parking System for automated payment verification.

## Prerequisites
- Active Razorpay account (Sign up at https://razorpay.com)
- Python 3.10+
- MongoDB running
- Flask application running

---

## Step 1: Get Razorpay Credentials

### 1.1 Create Razorpay Account
1. Go to https://razorpay.com and sign up
2. Complete KYC verification (required for live mode)
3. For testing, you can use Test Mode immediately

### 1.2 Get API Keys
1. Login to Razorpay Dashboard: https://dashboard.razorpay.com
2. Go to **Settings** → **API Keys**
3. Click **Generate Test Keys** (for testing) or **Generate Live Keys** (for production)
4. Copy:
   - **Key ID** (starts with `rzp_test_` for test mode)
   - **Key Secret** (keep this secret!)

### 1.3 Get Webhook Secret
1. Go to **Settings** → **Webhooks**
2. Click **+ Add New Webhook**
3. Enter your webhook URL: `https://yourdomain.com/razorpay_webhook`
   - For local testing: `https://your-ngrok-url.ngrok.io/razorpay_webhook`
4. Select events to listen:
   - ✅ `payment.captured`
   - ✅ `payment.failed`
5. Click **Create Webhook**
6. Copy the **Webhook Secret** (starts with `whsec_`)

---

## Step 2: Install Dependencies

```bash
cd vehicle_access_control
pip install razorpay==1.4.2
```

Or install all requirements:
```bash
pip install -r requirements.txt
```

---

## Step 3: Configure Environment Variables

### 3.1 Update `.env` file

Add these lines to your `.env` file:

```env
# Razorpay Configuration
RAZORPAY_KEY_ID=rzp_test_YOUR_KEY_ID_HERE
RAZORPAY_KEY_SECRET=YOUR_KEY_SECRET_HERE
RAZORPAY_WEBHOOK_SECRET=whsec_YOUR_WEBHOOK_SECRET_HERE
```

### 3.2 Example for Test Mode

```env
RAZORPAY_KEY_ID=rzp_test_1234567890abcd
RAZORPAY_KEY_SECRET=abcdefghijklmnopqrstuvwxyz123456
RAZORPAY_WEBHOOK_SECRET=whsec_abcdefghijklmnopqrstuvwxyz
```

---

## Step 4: Setup Webhook for Local Testing

Since Razorpay webhooks need a public URL, use **ngrok** for local testing:

### 4.1 Install ngrok
```bash
# Download from https://ngrok.com/download
# Or install via package manager
```

### 4.2 Start ngrok
```bash
ngrok http 5000
```

You'll get a URL like: `https://abc123.ngrok.io`

### 4.3 Update Razorpay Webhook URL
1. Go to Razorpay Dashboard → Settings → Webhooks
2. Edit your webhook
3. Update URL to: `https://abc123.ngrok.io/razorpay_webhook`
4. Save

---

## Step 5: Test the Integration

### 5.1 Start Your Flask App
```bash
cd vehicle_access_control/backend
python app.py
```

### 5.2 Test Payment Flow

1. **Exit a vehicle** to generate a bill
2. You'll be redirected to the payment page
3. Click **"Pay with Razorpay"**
4. Razorpay Checkout will open

### 5.3 Use Test Credentials

Razorpay provides test cards and UPI for testing:

#### Test Cards:
- **Card Number**: `4111 1111 1111 1111`
- **CVV**: Any 3 digits (e.g., `123`)
- **Expiry**: Any future date (e.g., `12/25`)
- **Name**: Any name

#### Test UPI:
- **UPI ID**: `success@razorpay`
- This will simulate a successful payment

#### Test Failure:
- **UPI ID**: `failure@razorpay`
- This will simulate a failed payment

### 5.4 Verify Payment
1. After successful payment, you should see "Payment Successful"
2. Check Flask console for webhook logs:
   ```
   📥 Received Razorpay webhook
   💳 Payment captured:
      Order ID: order_xxxxx
      Payment ID: pay_xxxxx
      Amount: ₹30.00
   ✅ Payment verified and updated for token: TKN_xxxxx
   ```
3. You'll be redirected to the receipt page

---

## Step 6: Database Schema

The system automatically adds these fields to parking records:

```javascript
{
  "token_id": "TKN_1234567890",
  "plate_number": "KA01AB1234",
  "bill_amount": 30.00,
  
  // Razorpay fields
  "payment_status": "PAID",  // or "PENDING"
  "payment_method": "RAZORPAY",
  "razorpay_order_id": "order_xxxxx",
  "razorpay_payment_id": "pay_xxxxx",
  "razorpay_signature": "signature_hash",
  "razorpay_order_amount": 30.00,
  "razorpay_order_created_at": ISODate("2024-01-01T10:00:00Z"),
  "payment_time": ISODate("2024-01-01T10:05:00Z")
}
```

---

## Step 7: Production Deployment

### 7.1 Switch to Live Mode

1. Get Live API Keys from Razorpay Dashboard
2. Update `.env`:
   ```env
   RAZORPAY_KEY_ID=rzp_live_YOUR_LIVE_KEY_ID
   RAZORPAY_KEY_SECRET=YOUR_LIVE_KEY_SECRET
   RAZORPAY_WEBHOOK_SECRET=whsec_YOUR_LIVE_WEBHOOK_SECRET
   ```

### 7.2 Update Webhook URL

1. Deploy your app to production server
2. Update webhook URL in Razorpay Dashboard to your production URL:
   ```
   https://yourdomain.com/razorpay_webhook
   ```

### 7.3 SSL Certificate

⚠️ **Important**: Razorpay webhooks require HTTPS. Ensure your production server has a valid SSL certificate.

---

## Step 8: Security Best Practices

### 8.1 Keep Secrets Safe
- ❌ Never commit `.env` file to Git
- ❌ Never expose Key Secret in frontend code
- ✅ Use environment variables
- ✅ Add `.env` to `.gitignore`

### 8.2 Verify Webhook Signatures
The system automatically verifies webhook signatures. Never trust payment status from frontend alone.

### 8.3 Use HTTPS
Always use HTTPS in production for secure communication.

---

## Troubleshooting

### Issue 1: Webhook not receiving events

**Solution**:
- Check ngrok is running (for local testing)
- Verify webhook URL in Razorpay Dashboard
- Check Flask console for errors
- Ensure webhook secret is correct in `.env`

### Issue 2: Payment verification fails

**Solution**:
- Check Razorpay credentials in `.env`
- Verify signature verification is working
- Check Flask console logs for detailed errors

### Issue 3: "Invalid signature" error

**Solution**:
- Ensure `RAZORPAY_WEBHOOK_SECRET` matches the one in Razorpay Dashboard
- Check webhook URL is correct
- Verify Flask is receiving the webhook

### Issue 4: Payment successful but not updating database

**Solution**:
- Check MongoDB connection
- Verify `token_id` is being passed correctly
- Check Flask console for database update errors

---

## Testing Checklist

- [ ] Razorpay credentials added to `.env`
- [ ] Dependencies installed (`pip install razorpay`)
- [ ] Flask app running
- [ ] ngrok running (for local testing)
- [ ] Webhook URL updated in Razorpay Dashboard
- [ ] Test payment with test card/UPI
- [ ] Webhook received and logged in Flask console
- [ ] Payment status updated in database
- [ ] Receipt page accessible after payment
- [ ] Manual verification still works as fallback

---

## API Endpoints

### 1. Create Razorpay Order
```
POST /api/create_razorpay_order
Content-Type: application/json

{
  "token_id": "TKN_1234567890"
}

Response:
{
  "success": true,
  "order_id": "order_xxxxx",
  "amount": 3000,  // in paise
  "currency": "INR",
  "token_id": "TKN_1234567890"
}
```

### 2. Verify Payment (Frontend)
```
POST /api/verify_razorpay_payment
Content-Type: application/json

{
  "razorpay_order_id": "order_xxxxx",
  "razorpay_payment_id": "pay_xxxxx",
  "razorpay_signature": "signature_hash",
  "token_id": "TKN_1234567890"
}

Response:
{
  "success": true,
  "message": "Payment verified successfully"
}
```

### 3. Webhook Endpoint
```
POST /razorpay_webhook
X-Razorpay-Signature: signature_hash
Content-Type: application/json

{
  "event": "payment.captured",
  "payload": {
    "payment": {
      "entity": {
        "id": "pay_xxxxx",
        "order_id": "order_xxxxx",
        "amount": 3000,
        "status": "captured"
      }
    }
  }
}
```

---

## Support

For Razorpay-specific issues:
- Documentation: https://razorpay.com/docs/
- Support: https://razorpay.com/support/

For integration issues:
- Check Flask console logs
- Enable debug mode: `FLASK_DEBUG=True` in `.env`
- Review webhook logs in Razorpay Dashboard

---

## Next Steps

1. ✅ Complete Razorpay account setup
2. ✅ Test payment flow with test credentials
3. ✅ Verify webhook integration
4. ✅ Test fallback manual verification
5. ✅ Deploy to production with live credentials

---

## Payment Flow Diagram

```
User exits vehicle
       ↓
Bill generated
       ↓
Redirected to payment page
       ↓
User clicks "Pay with Razorpay"
       ↓
Frontend calls /api/create_razorpay_order
       ↓
Backend creates Razorpay order
       ↓
Razorpay Checkout opens
       ↓
User completes payment
       ↓
Razorpay sends webhook to /razorpay_webhook
       ↓
Backend verifies signature
       ↓
Database updated: payment_status = "PAID"
       ↓
Frontend verifies payment
       ↓
User redirected to receipt page
```

---

## Fallback Options

The system maintains two payment methods:

1. **Primary**: Razorpay automated payment
2. **Fallback**: Manual admin verification (existing system)

If Razorpay fails, users can:
- Scan QR code and pay via UPI
- Click "Manual Verification"
- Admin verifies payment manually

This ensures the system always works even if Razorpay has issues.
