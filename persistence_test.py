#!/usr/bin/env python3
"""
Quick persistence test to verify location mappings remain available
"""

import requests
import json
from datetime import datetime

BACKEND_URL = "https://warehouse-map-view.preview.emergentagent.com/api"

def test_persistence():
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Testing Location Mapping Persistence...")
    
    # Login as admin
    session = requests.Session()
    login_response = session.post(f"{BACKEND_URL}/auth/login", json={
        "username": "admin",
        "password": "admin123"
    })
    
    if login_response.status_code != 200:
        print("❌ Authentication failed")
        return False
    
    token = login_response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    
    # Check if mappings still exist
    response = session.get(f"{BACKEND_URL}/location-mapping", headers=headers)
    
    if response.status_code == 200:
        data = response.json()
        total = data.get("total", 0)
        print(f"✅ Mappings persisted: {total} total mappings found")
        
        # Quick verification of key markers
        lm0_response = session.get(f"{BACKEND_URL}/location-mapping/marker/LM0", headers=headers)
        lm1_response = session.get(f"{BACKEND_URL}/location-mapping/marker/LM1", headers=headers)
        
        if lm0_response.status_code == 200 and lm1_response.status_code == 200:
            lm0_count = lm0_response.json().get("total", 0)
            lm1_count = lm1_response.json().get("total", 0)
            print(f"✅ LM0: {lm0_count} mappings, LM1: {lm1_count} mappings")
            return total == 11 and lm0_count == 3 and lm1_count == 2
        else:
            print("❌ Failed to verify specific markers")
            return False
    else:
        print(f"❌ Failed to get mappings: {response.status_code}")
        return False

if __name__ == "__main__":
    success = test_persistence()
    if success:
        print("🎉 Persistence test passed - mappings are properly stored!")
    else:
        print("⚠️ Persistence test failed")