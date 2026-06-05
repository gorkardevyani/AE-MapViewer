#!/bin/bash
# Diagnostic script to check robot visibility issue

echo "====== GreyOrange Map Viewer - Diagnostic Check ======"
echo ""
echo "Checking server status..."

BACKEND_URL="http://localhost:8001"
TOKEN="your-token-here"

# Step 1: Try to get token first
echo "1. Attempting to login..."
LOGIN_RESPONSE=$(curl -s -X POST "$BACKEND_URL/api/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"admin123"}')

echo "   Login response:"
echo "   $LOGIN_RESPONSE"
echo ""

# Extract token
TOKEN=$(echo $LOGIN_RESPONSE | grep -o '"access_token":"[^"]*' | cut -d'"' -f4)

if [ -z "$TOKEN" ]; then
  echo "   ✗ Failed to get token. Check if backend is running."
  exit 1
fi

echo "   ✓ Got token: ${TOKEN:0:20}..."
echo ""

# Step 2: Check initialization status
echo "2. Checking initialization status..."
curl -s -X GET "$BACKEND_URL/api/debug/initialization-status" \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
echo ""

# Step 3: Check robots endpoint
echo "3. Checking /api/robots endpoint..."
curl -s -X GET "$BACKEND_URL/api/robots" \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
echo ""

# Step 4: Check system status
echo "4. Checking /api/system-status endpoint..."
curl -s -X GET "$BACKEND_URL/api/system-status" \
  -H "Authorization: Bearer $TOKEN" | python -m json.tool
echo ""

echo "====== Diagnostic Complete ======"
echo ""
echo "If robots are not showing:"
echo "  - Check 'simulated_robots_count' in initialization status"
echo "  - Check 'map_loaded' and 'marker_positions_count'"
echo "  - Check if 'robots.with_valid_positions' is > 0"
echo "  - Look at backend logs for error messages"
