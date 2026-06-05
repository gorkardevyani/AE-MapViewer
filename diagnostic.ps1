# Diagnostic script to check robot visibility issue
# Run this in PowerShell

Write-Host "====== GreyOrange Map Viewer - Diagnostic Check ======"
Write-Host ""
Write-Host "Checking server status..."

$BACKEND_URL = "http://localhost:8001"

# Step 1: Try to get token first
Write-Host "1. Attempting to login..."
try {
    $loginResponse = Invoke-WebRequest -Uri "$BACKEND_URL/api/auth/login" `
        -Method POST `
        -ContentType "application/json" `
        -Body '{"username":"admin","password":"admin123"}' `
        -ErrorAction Stop
    
    $loginData = $loginResponse.Content | ConvertFrom-Json
    $TOKEN = $loginData.access_token
    
    Write-Host "   Login response:"
    Write-Host "   $($loginResponse.Content | ConvertFrom-Json | ConvertTo-Json)"
    Write-Host ""
    
    if (-not $TOKEN) {
        Write-Host "   ✗ Failed to get token"
        exit 1
    }
    
    Write-Host "   ✓ Got token: $($TOKEN.Substring(0, 20))..."
    Write-Host ""
}
catch {
    Write-Host "   ✗ Failed to login: $_"
    Write-Host "   Check if backend is running at $BACKEND_URL"
    exit 1
}

# Step 2: Check initialization status
Write-Host "2. Checking initialization status..."
try {
    $statusResponse = Invoke-WebRequest -Uri "$BACKEND_URL/api/debug/initialization-status" `
        -Method GET `
        -Headers @{ "Authorization" = "Bearer $TOKEN" } `
        -ErrorAction Stop
    
    Write-Host ($statusResponse.Content | ConvertFrom-Json | ConvertTo-Json -Depth 10)
    Write-Host ""
}
catch {
    Write-Host "   ✗ Failed to fetch initialization status: $_"
}

# Step 3: Check robots endpoint
Write-Host "3. Checking /api/robots endpoint..."
try {
    $robotsResponse = Invoke-WebRequest -Uri "$BACKEND_URL/api/robots" `
        -Method GET `
        -Headers @{ "Authorization" = "Bearer $TOKEN" } `
        -ErrorAction Stop
    
    $robotsData = $robotsResponse.Content | ConvertFrom-Json
    Write-Host "Total robots: $($robotsData.total)"
    Write-Host "Data source: $($robotsData.data_source)"
    Write-Host "First robot: $(ConvertTo-Json $robotsData.robots[0] -Depth 5)"
    Write-Host ""
}
catch {
    Write-Host "   ✗ Failed to fetch robots: $_"
}

# Step 4: Check system status
Write-Host "4. Checking /api/system-status endpoint..."
try {
    $statusResponse = Invoke-WebRequest -Uri "$BACKEND_URL/api/system-status" `
        -Method GET `
        -Headers @{ "Authorization" = "Bearer $TOKEN" } `
        -ErrorAction Stop
    
    Write-Host ($statusResponse.Content | ConvertFrom-Json | ConvertTo-Json)
    Write-Host ""
}
catch {
    Write-Host "   ✗ Failed to fetch system status: $_"
}

Write-Host "====== Diagnostic Complete ======"
Write-Host ""
Write-Host "If robots are not showing:"
Write-Host "  - Check 'simulated_robots_count' in initialization status"
Write-Host "  - Check 'map_loaded' and 'marker_positions_count'"
Write-Host "  - Check if 'robots.with_valid_positions' is > 0"
Write-Host "  - Look at backend logs for error messages"
Write-Host ""
Write-Host "Next steps:"
Write-Host "  1. Check backend terminal for errors during startup"
Write-Host "  2. Verify map.json exists at: ../frontend/public/map.json"
Write-Host "  3. Check if KAFKA_ENABLED is affecting robot initialization"
