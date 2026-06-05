#!/usr/bin/env python3
"""
Test Floor Plan Upload Size Limits
Tests that:
- Files up to 50 MB upload successfully
- Files over 50 MB are rejected with proper error message
"""

import requests
import io
import os
import sys

# Backend URL
BACKEND_URL = os.environ.get('REACT_APP_BACKEND_URL', 'https://warehouse-map-view.preview.emergentagent.com')
API_URL = f"{BACKEND_URL}/api"

def create_test_file(size_mb: float, filename: str = "test.png") -> io.BytesIO:
    """Create a test file of specified size in MB"""
    size_bytes = int(size_mb * 1024 * 1024)
    # PNG header (minimal valid PNG)
    png_header = b'\x89PNG\r\n\x1a\n'
    # Fill rest with zeros
    content = png_header + b'\x00' * (size_bytes - len(png_header))
    file_obj = io.BytesIO(content)
    file_obj.name = filename
    return file_obj

def login(username: str, password: str) -> str:
    """Login and return access token"""
    response = requests.post(f"{API_URL}/auth/login", json={
        "username": username,
        "password": password
    })
    if response.status_code == 200:
        return response.json()["access_token"]
    raise Exception(f"Login failed: {response.status_code} - {response.text}")

def test_upload(token: str, file_size_mb: float, expected_success: bool):
    """Test file upload with given size"""
    print(f"\n📁 Testing {file_size_mb:.1f} MB file upload...")
    
    test_file = create_test_file(file_size_mb, f"test_{file_size_mb}mb.png")
    
    headers = {"Authorization": f"Bearer {token}"}
    files = {"file": (test_file.name, test_file, "image/png")}
    
    try:
        response = requests.post(
            f"{API_URL}/floor-plan/upload",
            headers=headers,
            files=files,
            timeout=300  # 5 minute timeout for large files
        )
        
        if expected_success:
            if response.status_code == 200:
                print(f"   ✅ SUCCESS: {file_size_mb:.1f} MB file uploaded successfully")
                print(f"   Response: {response.json()}")
                return True
            else:
                print(f"   ❌ FAILED: Expected success but got {response.status_code}")
                print(f"   Response: {response.text}")
                return False
        else:
            if response.status_code == 400:
                error_detail = response.json().get("detail", "")
                if "50 MB" in error_detail or "maximum allowed size" in error_detail.lower():
                    print(f"   ✅ SUCCESS: File correctly rejected with proper error message")
                    print(f"   Error message: {error_detail}")
                    return True
                else:
                    print(f"   ⚠️  WARNING: File rejected but with unexpected message")
                    print(f"   Error message: {error_detail}")
                    return False
            else:
                print(f"   ❌ FAILED: Expected 400 rejection but got {response.status_code}")
                print(f"   Response: {response.text}")
                return False
    except Exception as e:
        print(f"   ❌ ERROR: {str(e)}")
        return False

def main():
    print("=" * 60)
    print("Floor Plan Upload Size Limit Test")
    print("=" * 60)
    print(f"Backend URL: {API_URL}")
    
    # Login
    print("\n🔐 Logging in as admin...")
    try:
        token = login("admin", "admin123")
        print("   ✅ Login successful")
    except Exception as e:
        print(f"   ❌ Login failed: {e}")
        sys.exit(1)
    
    # Test cases
    test_results = []
    
    # Test 1: Small file (should succeed)
    test_results.append(("1 MB file", test_upload(token, 1.0, expected_success=True)))
    
    # Test 2: Medium file (should succeed)  
    test_results.append(("25 MB file", test_upload(token, 25.0, expected_success=True)))
    
    # Test 3: Near-limit file (should succeed)
    test_results.append(("45 MB file", test_upload(token, 45.0, expected_success=True)))
    
    # Test 4: Over-limit file (should fail with proper error)
    test_results.append(("51 MB file (over limit)", test_upload(token, 51.0, expected_success=False)))
    
    # Summary
    print("\n" + "=" * 60)
    print("Test Summary")
    print("=" * 60)
    
    passed = sum(1 for _, result in test_results if result)
    total = len(test_results)
    
    for name, result in test_results:
        status = "✅ PASSED" if result else "❌ FAILED"
        print(f"   {name}: {status}")
    
    print(f"\n   Total: {passed}/{total} tests passed")
    
    if passed == total:
        print("\n🎉 All tests passed!")
        return 0
    else:
        print("\n⚠️  Some tests failed!")
        return 1

if __name__ == "__main__":
    sys.exit(main())
