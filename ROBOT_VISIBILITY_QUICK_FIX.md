# Robot Visibility - Quick Reference

## Problem: Robot icons not showing on map

### Quick Diagnosis (30 seconds)
```bash
# 1. Get token
curl -X POST http://localhost:8001/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"admin123"}' \
  -s | grep -o '"access_token":"[^"]*' | cut -d'"' -f4

# 2. Check status (replace TOKEN with actual token)
curl -X GET http://localhost:8001/api/debug/initialization-status \
  -H "Authorization: Bearer TOKEN" | python -m json.tool
```

### Quick Fixes (in order of likelihood)

| Issue | Fix | Time |
|-------|-----|------|
| map.json not found | Verify `frontend/public/map.json` exists | 1 min |
| KAFKA_ENABLED=true but Kafka down | Set `KAFKA_ENABLED=false` in `.env` | 2 min |
| Invalid robot positions | Check map.json markers have x,y > 0 | 5 min |
| Frontend cache | Hard refresh browser (Ctrl+Shift+R) | 1 min |
| Backend not restarted | Restart backend server | 1 min |

### Diagnostic Endpoint
```
GET /api/debug/initialization-status
```

Look for:
- ✓ `map_loaded: true`
- ✓ `simulated_robots_count > 0`
- ✓ `robots.with_valid_positions > 0`

### Check Logs
Backend should show during startup:
```
✓ Found map.json at: ...
✓ Initialized 25 robots successfully
```

## Can't Get Token?
```bash
# Check backend is running
curl http://localhost:8001/api/robots

# Should get: {"detail":"Not authenticated"}
# NOT: Connection refused
```

## Check Robot Data
```bash
# After getting token
curl -X GET http://localhost:8001/api/robots \
  -H "Authorization: Bearer TOKEN" \
  | python -m json.tool | head -50
```

## Map.json Location
```
frontend/public/map.json                    ✓ Preferred
../frontend/public/map.json                 ✓ Works
c:\path\to\GO-Analytics-main\frontend\public\map.json  ✓ Full path
```

## Kafka Issue?
### To Disable Temporarily
```bash
# Edit .env
KAFKA_ENABLED=false

# Restart backend
```

### To Check Kafka Status
```bash
# Use debug endpoint - check:
"kafka": {
  "enabled": false,        # Usually false if not set up
  "kafka_robots_count": 0  # Will be 0 if not connected
}
```

## Frontend Not Fetching?
1. Open DevTools (F12)
2. Go to Network tab
3. Refresh page
4. Look for `/api/robots` request
5. Check Status column (should be 200)
6. Go to Console tab
7. Look for red errors

## Robot Data Structure
Each robot should have:
```json
{
  "robot_id": "BOT001",           // string
  "name": "Robot 1",              // string
  "status": "busy",               // 'busy'|'idle'|'error'|'disconnected'
  "battery": 75,                  // number 0-100
  "position": {
    "x": 150.5,                   // number, must be > 0
    "y": 220.3                    // number, must be > 0
  },
  "current_location": "M001",     // string
  "last_updated": "2025-12-18..." // ISO datetime string
}
```

## Debug Output Meaning

```json
{
  "simulated_robots_count": 0,      // ✗ BAD - robot init failed
  "simulated_robots_count": 25      // ✓ GOOD - robots initialized
}
```

```json
{
  "map_loaded": false,              // ✗ BAD - can't find map.json
  "map_loaded": true               // ✓ GOOD - map loaded
}
```

```json
{
  "data_source": "simulation",     // ✓ GOOD - using simulated robots
  "data_source": "kafka"          // ✓ GOOD - using real Kafka data
}
```

```json
{
  "robots": {
    "with_valid_positions": 0       // ✗ BAD - all robots at (0,0)
    "with_valid_positions": 25      // ✓ GOOD - all valid
  }
}
```

## Common Errors & Fixes

| Error Message | Cause | Fix |
|---------------|-------|-----|
| `simulated_robots_count: 0` | Map.json not loaded | Check file exists |
| `marker_positions_count: 0` | No markers in map.json | Check JSON structure |
| `data_source: "kafka"` + `robots: 0` | Kafka running but no data | Set `KAFKA_ENABLED=false` |
| Robots at position (0,0) | Invalid markers in map.json | Verify x, y coordinates |
| "Not authenticated" | Missing/invalid token | Check token in header |

## Restart Checklist
When you restart backend:
1. Check for `✓ Found map.json` in logs
2. Check for `✓ Initialized 25 robots` in logs
3. Wait 2 seconds for simulation to start
4. Refresh browser
5. Check `/api/robots` returns data

## Still Not Working?
1. ✓ Checked `/api/debug/initialization-status`?
2. ✓ Verified `map.json` exists?
3. ✓ Set `KAFKA_ENABLED=false`?
4. ✓ Restarted backend?
5. ✓ Hard refreshed browser?
6. ✓ Checked browser console errors?

If still stuck: Share output from `/api/debug/initialization-status` + backend startup logs

## Files to Check/Verify

| File | What to Check |
|------|---------------|
| `frontend/public/map.json` | Exists? Valid JSON? Markers have x,y? |
| `.env` | `KAFKA_ENABLED=false`? |
| Backend terminal | Startup messages with ✓? |
| Browser DevTools | Network/Console tabs for errors? |
| `ROBOT_VISIBILITY_TROUBLESHOOTING.md` | Detailed guide |

## One-Liner Diagnostics

```bash
# Check map.json exists
ls frontend/public/map.json

# Check map.json is valid JSON
python -m json.tool frontend/public/map.json > /dev/null && echo "✓ Valid JSON"

# Check backend responds
curl http://localhost:8001/api/robots 2>/dev/null | head -c 100

# Check token works
curl -H "Authorization: Bearer TOKEN" http://localhost:8001/api/robots
```

## Next: Deep Dive
See `ROBOT_VISIBILITY_TROUBLESHOOTING.md` for complete guide.
