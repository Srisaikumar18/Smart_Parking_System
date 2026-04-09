#!/usr/bin/env python3
"""
Razorpay Setup Helper Script
This script helps you configure Razorpay integration for the Smart Parking System.
"""

import os
import sys

def print_header(text):
    print("\n" + "="*60)
    print(f"  {text}")
    print("="*60 + "\n")

def print_step(number, text):
    print(f"\n{'='*60}")
    print(f"STEP {number}: {text}")
    print('='*60)

def check_env_file():
    """Check if .env file exists"""
    env_path = os.path.join(os.path.dirname(__file__), '.env')
    if not os.path.exists(env_path):
        print("❌ .env file not found!")
        print("📝 Creating .env from .env.example...")
        
        example_path = os.path.join(os.path.dirname(__file__), '.env.example')
        if os.path.exists(example_path):
            with open(example_path, 'r') as src:
                with open(env_path, 'w') as dst:
                    dst.write(src.read())
            print("✅ .env file created!")
        else:
            print("❌ .env.example not found!")
            return False
    else:
        print("✅ .env file found!")
    return True

def update_env_file(key_id, key_secret, webhook_secret):
    """Update .env file with Razorpay credentials"""
    env_path = os.path.join(os.path.dirname(__file__), '.env')
    
    # Read existing content
    with open(env_path, 'r') as f:
        lines = f.readlines()
    
    # Update or add Razorpay credentials
    updated = False
    razorpay_lines = [
        f"RAZORPAY_KEY_ID={key_id}\n",
        f"RAZORPAY_KEY_SECRET={key_secret}\n",
        f"RAZORPAY_WEBHOOK_SECRET={webhook_secret}\n"
    ]
    
    new_lines = []
    for line in lines:
        if line.startswith('RAZORPAY_KEY_ID='):
            new_lines.append(razorpay_lines[0])
            updated = True
        elif line.startswith('RAZORPAY_KEY_SECRET='):
            new_lines.append(razorpay_lines[1])
        elif line.startswith('RAZORPAY_WEBHOOK_SECRET='):
            new_lines.append(razorpay_lines[2])
        else:
            new_lines.append(line)
    
    # If not found, add at the end
    if not updated:
        new_lines.append("\n# Razorpay Configuration\n")
        new_lines.extend(razorpay_lines)
    
    # Write back
    with open(env_path, 'w') as f:
        f.writelines(new_lines)
    
    print("✅ .env file updated with Razorpay credentials!")

def main():
    print_header("🚀 Razorpay Integration Setup")
    
    print("This script will help you set up Razorpay payment gateway integration.")
    print("Make sure you have:")
    print("  1. A Razorpay account (https://razorpay.com)")
    print("  2. API Keys from Razorpay Dashboard")
    print("  3. Webhook configured in Razorpay Dashboard")
    
    input("\nPress Enter to continue...")
    
    # Step 1: Check .env file
    print_step(1, "Checking .env file")
    if not check_env_file():
        print("❌ Setup failed. Please create .env file manually.")
        sys.exit(1)
    
    # Step 2: Get Razorpay credentials
    print_step(2, "Enter Razorpay Credentials")
    print("\n📝 Get these from: https://dashboard.razorpay.com/app/keys")
    print("For testing, use Test Mode keys (starts with rzp_test_)\n")
    
    key_id = input("Enter Razorpay Key ID: ").strip()
    if not key_id:
        print("❌ Key ID is required!")
        sys.exit(1)
    
    key_secret = input("Enter Razorpay Key Secret: ").strip()
    if not key_secret:
        print("❌ Key Secret is required!")
        sys.exit(1)
    
    print("\n📝 Get Webhook Secret from: https://dashboard.razorpay.com/app/webhooks")
    print("Create a webhook with URL: https://yourdomain.com/razorpay_webhook")
    print("For local testing, use ngrok: https://your-ngrok-url.ngrok.io/razorpay_webhook\n")
    
    webhook_secret = input("Enter Webhook Secret: ").strip()
    if not webhook_secret:
        print("❌ Webhook Secret is required!")
        sys.exit(1)
    
    # Step 3: Update .env file
    print_step(3, "Updating .env file")
    update_env_file(key_id, key_secret, webhook_secret)
    
    # Step 4: Install dependencies
    print_step(4, "Installing Dependencies")
    print("Installing razorpay package...")
    os.system("pip install razorpay==1.4.2")
    
    # Step 5: Setup instructions
    print_step(5, "Next Steps")
    print("\n✅ Razorpay integration configured successfully!")
    print("\n📋 Next steps:")
    print("  1. For local testing, start ngrok:")
    print("     ngrok http 5000")
    print("\n  2. Update webhook URL in Razorpay Dashboard with ngrok URL:")
    print("     https://your-ngrok-url.ngrok.io/razorpay_webhook")
    print("\n  3. Start your Flask app:")
    print("     cd backend")
    print("     python app.py")
    print("\n  4. Test payment flow:")
    print("     - Exit a vehicle to generate bill")
    print("     - Click 'Pay with Razorpay'")
    print("     - Use test card: 4111 1111 1111 1111")
    print("     - Or test UPI: success@razorpay")
    print("\n  5. Check Flask console for webhook logs")
    print("\n📖 For detailed instructions, see: RAZORPAY_SETUP_GUIDE.md")
    print("\n🎉 Happy testing!")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n❌ Setup cancelled by user.")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Error: {e}")
        sys.exit(1)
