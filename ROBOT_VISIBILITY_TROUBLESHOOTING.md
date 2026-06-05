# Robot Icons Not Visible on Map - Troubleshooting Guide

## Problem
Robot icons are not appearing on the map viewer, even though the API may return robot data.

## Common Causes

### 1. **Map.json Not Found** (Most Common)
If `map.json` cannot be loaded, robot initialization fails.

**Symptoms:**
- Backend logs show: `✗ map.json not found in any of the expected locations`
- `simulated_robots_count: 0` in debug endpoint
- No robots returned from `/api/robots` endpoint

**Solution:**
Ensure `map.json` exists in one of these locations:
```
frontend/public/map.json           # Preferred location
/app/frontend/public/map.json      # Docker path
./frontend/public/map.json         # Relative to backend
```

Check the file path from your project:
```bash
# Windows
dir frontend\public\map.json

# Linux/Mac
ls frontend/public/map.json
```

### 2. **Robots Initialized at (0, 0)**
If robots have coordinates at (0, 0), they're outside the visible map bounds.

**Symptoms:**
- Backend logs show: `Initialized 25 robots successfully`
- `/api/robots` returns robots with `position: {x: 0, y: 0}`
- `robots.with_valid_positions: 0` in debug endpoint

**Solution:**
Check if markers in `map.json` have valid coordinates:
```json
{
  "markers": [
    {
      "code": "M001",
      "markInfos": [
        {
          "x": 100.5,    // Must be non-zero
          "y": 200.3     // Must be non-zero
        }
      ]
    }
  ]
}
```

### 3. **Kafka Enabled but No Data**
If `KAFKA_ENABLED=true` but Kafka has no robot data, system may not fallback to simulation.

**Symptoms:**
- `data_source: "kafka"` but zero robots
- Backend logs show Kafka service started but no robots consumed

**Solution:**
Option A - Disable Kafka temporarily:
```bash
# In .env
KAFKA_ENABLED=false
```

Option B - Ensure Kafka is running and publishing data:
```bash
# Check Kafka connection
KAFKA_BOOTSTRAP_SERVERS=172.29.253.31:9092
```

### 4. **Frontend Not Fetching Robots**
The frontend might not be calling the API correctly.

**Symptoms:**
- Backend shows robots available
- Frontend map is empty
- Network tab shows no `/api/robots` request

**Solution:**
Check browser console for errors:
1. Open DevTools (F12)
2. Go to Console tab
3. Check for network errors
4. Look for missing auth token

## Diagnostic Steps

### Step 1: Run Diagnostic Endpoint
```bash
# PowerShell
.\diagnostic.ps1

# Or manually:
curl -X GET "http://localhost:8001/api/debug/initialization-status" \
  -H "Authorization: Bearer YOUR_TOKEN"
```

### Step 2: Check Backend Logs
Look for these lines during startup:
```
✓ Found map.json at: ...
✓ Loaded map.json successfully
✓ Loaded map with X markers and Y paths
✓ Initialized 25 robots successfully
```

### Step 3: Verify Robot Data
```bash
curl -X GET "http://localhost:8001/api/robots" \
  -H "Authorization: Bearer YOUR_TOKEN"
```

Expected response:
```json
{
  "robots": [
    {
      "robot_id": "BOT001",
      "position": {
        "x": 100.5,
        "y": 200.3
      },
      "status": "busy",
      "battery": 75
    }
  ],
  "data_source": "simulation",
  "total": 25
}
```

## Debug Endpoint Response Guide

```json
{
  "status": "ok",
  "initialization": {
    "map_loaded": true,                    // Should be true
    "map_markers_count": 25,               // Should be > 0
    "marker_positions_count": 25,          // Should be > 0
    "simulated_robots_count": 25,          // Should be 25
    "graph_nodes_count": 25                // Should be > 0
  },
  "kafka": {
    "enabled": false,                      // Set to false if not using Kafka
    "connected": false,
    "kafka_robots_count": 0
  },
  "data_source": "simulation",             // Should show "simulation" or "kafka"
  "robots": {
    "total": 25,                           // Should be > 0
    "with_valid_positions": 25             // Should equal total
  }
}
```

### Success Indicators
✓ `map_loaded: true`
✓ `marker_positions_count > 0`
✓ `simulated_robots_count: 25`
✓ `data_source: "simulation"` or `"kafka"`
✓ `robots.total > 0`
✓ `robots.with_valid_positions == robots.total`

### Failure Indicators
✗ `map_loaded: false` → map.json not found
✗ `marker_positions_count: 0` → no markers in map.json
✗ `simulated_robots_count: 0` → robot initialization failed
✗ `robots.with_valid_positions < robots.total` → invalid robot positions

## Quick Fix Checklist

- [ ] Verify `map.json` exists in `frontend/public/`
- [ ] Check backend startup logs for `✓` messages
- [ ] Run `/api/debug/initialization-status` endpoint
- [ ] Confirm robots are returned from `/api/robots`
- [ ] Verify frontend is receiving robot data in browser network tab
- [ ] Check browser console for any JavaScript errors
- [ ] Set `KAFKA_ENABLED=false` if Kafka is not ready
- [ ] Restart backend server after making changes

## If Still Not Visible

1. **Check map bounds:** The map might have a different coordinate system
   - In `MapCanvas.jsx`, check how `worldToCanvas()` transforms coordinates
   - Verify robots are within the computed map bounds

2. **Check zoom level:** If zoomed out far, robots might be too small
   - Try zooming in on the map
   - Check `baseRadius` setting in MapCanvas.jsx

3. **Check canvas rendering:** Robots might be drawn but hidden by other elements
   - Open DevTools, go to Elements
   - Inspect the canvas element
   - Check z-index and layer stacking

4. **Check data types:** Frontend expects specific field names
   ```javascript
   robot.position.x      // Number, not string
   robot.position.y      // Number, not string
   robot.status          // String: 'busy', 'idle', 'error', 'disconnected'
   robot.robot_id        // String, unique identifier
   ```

## Contact & Logs

If the issue persists:
1. Provide output from `/api/debug/initialization-status`
2. Share backend startup logs (first 50 lines)
3. Check browser console errors
4. Verify `map.json` has correct structure and coordinates
