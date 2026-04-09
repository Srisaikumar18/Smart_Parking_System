#!/usr/bin/env python3
"""
Quick test script to verify Razorpay integration setup
"""

import os
import sys
from dotenv import load_dotenv

def test_imports():
    """Test if all required packages are installed"""
    print("🔍 Testing imports...")
    try:
        import razorpay
        print("  ✅ razorpay")
    except ImportError:
        print("  ❌ razorpay - Run: pip install razorpay")
        return False
    
    try:
        import hmac
        print("  ✅ hmac")
    except ImportError:
        print("  ❌ hmac")
        return False
    
    try:
        import hashlib
        print("  ✅ hashlib")
    except ImportError:
        print("  ❌ hashlib")
        return False
    
    return True

def test_env_variables():
    """Test if Razorpay credentials are configured"""
    print("\n🔍 Testing environment variables...")
    
    load_dotenv()
    
    key_id = os.getenv("RAZORPAY_KEY_ID")
    key_secret = os.getenv("RAZORPAY_KEY_SECRET")
    webhook_secret = os.getenv("RAZORPAY_WEBHOOK_SECRET")
    
    if not key_id:
        print("  ❌ RAZORPAY_KEY_ID not found in .env")
        return False
    elif key_id == "rzp_test_your_key_id_here":
        print("  ⚠️  RAZORPAY_KEY_ID is still the default value")
        print("     Update it with your actual Razorpay Key ID")
        return False
    else:
        print(f"  ✅ RAZORPAY_KEY_ID: {key_id[:15]}...")
    
    if not key_secret:
        print("  ❌ RAZORPAY_KEY_SECRET not found in .env")
        return False
    elif key_secret == "your_key_secret_here":
        print("  ⚠️  RAZORPAY_KEY_SECRET is still the default value")
        print("     Update it with your actual Razorpay Key Secret")
        return False
    else:
        print(f"  ✅ RAZORPAY_KEY_SECRET: {key_secret[:10]}...")
    
    if not webhook_secret:
        print("  ❌ RAZORPAY_WEBHOOK_SECRET not found in .env")
        return False
    elif webhook_secret == "your_webhook_secret_here":
        print("  ⚠️  RAZORPAY_WEBHOOK_SECRET is still the default value")
        print("     Update it with your actual Webhook Secret")
        return False
    else:
        print(f"  ✅ RAZORPAY_WEBHOOK_SECRET: {webhook_secret[:10]}...")
    
    return True

def test_razorpay_client():
    """Test if Razorpay client can be initialized"""
    print("\n🔍 Testing Razorpay client initialization...")
    
    load_dotenv()
    
    try:
        import razorpay
        
        key_id = os.getenv("RAZORPAY_KEY_ID")
        key_secret = os.getenv("RAZORPAY_KEY_SECRET")
        
        if not key_id or not key_secret:
            print("  ❌ Missing credentials")
            return False
        
        client = razorpay.Client(auth=(key_id, key_secret))
        print("  ✅ Razorpay client initialized successfully")
        
        # Test if we're in test mode
        if key_id.startswith("rzp_test_"):
            print("  ℹ️  Using TEST mode credentials")
        elif key_id.startswith("rzp_live_"):
            print("  ⚠️  Using LIVE mode credentials")
        else:
            print("  ⚠️  Unknown key format")
        
        return True
        
    except Exception as e:
        print(f"  ❌ Error: {e}")
        return False

def main():
    print("="*60)
    print("  Razorpay Integration Test")
    print("="*60)
    
    # Test 1: Imports
    if not test_imports():
        print("\n❌ Import test failed!")
        print("Run: pip install razorpay")
        sys.exit(1)
    
    # Test 2: Environment variables
    if not test_env_variables():
        print("\n❌ Environment variables test failed!")
        print("\nTo fix:")
        print("1. Copy .env.example to .env")
        print("2. Get credentials from: https://dashboard.razorpay.com/app/keys")
        print("3. Update RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET, RAZORPAY_WEBHOOK_SECRET")
        print("\nOr run: python setup_razorpay.py")
        sys.exit(1)
    
    # Test 3: Razorpay client
    if not test_razorpay_client():
        print("\n❌ Razorpay client test failed!")
        print("Check your credentials are correct")
        sys.exit(1)
    
    print("\n" + "="*60)
    print("  ✅ All tests passed!")
    print("="*60)
    print("\n📋 Next steps:")
    print("1. Start ngrok: ngrok http 5000")
    print("2. Update webhook URL in Razorpay Dashboard")
    print("3. Start Flask app: cd backend && python app.py")
    print("4. Test payment flow")
    print("\n📖 See RAZORPAY_SETUP_GUIDE.md for detailed instructions")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n❌ Test cancelled by user.")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
        sys.exit(1)
