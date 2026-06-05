# WebSocket Connection Fix - Action Required

## Issue
Frontend was configured to connect to `localhost:8001` but backend runs on `localhost:8000`.

**Frontend Config (frontend/.env):**
```
REACT_APP_BACKEND_URL=http://localhost:8001  ← WRONG PORT!
```

**Backend Running On:**
```
INFO:     Uvicorn running on http://127.0.0.1:8000  ← CORRECT PORT
```

**Result:**
- WebSocket tries to connect to `ws://localhost:8001/ws/navigation-events`
- Connection fails because nothing is listening on port 8001
- System falls back to trying old `/ws/navigation` endpoint
- All WebSocket connections get 403 errors

## Root Cause
Frontend `.env` file had hardcoded port 8001, but backend defaults to port 8000.

## Solution (COMPLETED)

### Updated frontend/.env
```
REACT_APP_BACKEND_URL=http://localhost:8000  ← FIXED
```

This change allows the frontend to correctly target:
```
ws://localhost:8000/ws/navigation-events
```

## Next Steps

### Option 1: Hard Refresh (Quickest)
```
1. Press Ctrl+Shift+R to hard refresh and clear cache
2. Or: Press F5 and check if npm dev server reloaded files
```

### Option 2: Restart Frontend Dev Server
```bash
# Terminal in frontend directory:
cd frontend

# If dev server is running (npm start), stop it: Ctrl+C

# Restart it:
npm start

# npm will use the updated .env file and rebuild
```

### Option 3: Manual Backend Port Verification
```bash
# Check what port backend is actually using:
# Look in backend logs during startup for:
# "INFO:     Uvicorn running on http://127.0.0.1:PORT"

# If it's different from 8000, update frontend/.env accordingly:
REACT_APP_BACKEND_URL=http://localhost:<ACTUAL_PORT>
```

## Verification Steps

After applying the fix:

### Browser DevTools → Console
```javascript
// Should see:
"Connecting to Navigation WebSocket: ws://localhost:8000/ws/navigation-events?token=***"
"Token present: true"
"Navigation WebSocket connected"
```

### Browser DevTools → Network Tab
```
Filter for "WS"
Should see:
/ws/navigation-events?token=...
Status: 101 (Switching Protocols)

Should NOT see any 403 errors on /ws/navigation
```

### Backend Logs
```
Should see:
"WebSocket connection attempt ...: token present = True"
"WebSocket connection attempt ...: username = <username>"
"Navigation WebSocket client connected: ... (user: <username>)"

Should NOT see:
"Navigation WebSocket connection rejected"
403 errors
```

## What Changed

### frontend/.env
```diff
- REACT_APP_BACKEND_URL=http://localhost:8001
+ REACT_APP_BACKEND_URL=http://localhost:8000
```

This single change allows the frontend to:
1. Connect to the correct backend URL
2. Successfully establish WebSocket connection to `/ws/navigation-events`
3. Authenticate with JWT token from query parameter
4. Receive real-time navigation updates from Kafka

## Expected Behavior After Fix

1. ✅ WebSocket connects successfully (101 status)
2. ✅ Browser shows "Navigation WebSocket connected" in console
3. ✅ Purple paths visible on map for robots
4. ✅ Amber destination markers visible on map
5. ✅ Robot positions update in real-time
6. ✅ Robot details panel shows navigation information
7. ✅ No 403 errors in console or backend logs
8. ✅ No retries to old `/ws/navigation` endpoint

## If Still Having Issues

1. **Hard refresh isn't working:**
   - Close the browser tab completely
   - Open new tab and navigate to the app
   - Verify npm dev server recompiled (look for file change logs)

2. **Still seeing 403 errors:**
   - Verify frontend/.env was saved correctly
   - Check `REACT_APP_BACKEND_URL` in browser: 
     ```javascript
     console.log(process.env.REACT_APP_BACKEND_URL)
     ```
   - If still showing `localhost:8001`, npm dev server needs restart
   - Make sure to restart npm dev server, not just refresh browser

3. **WebSocket connects but no data:**
   - Check backend logs for navigation service startup messages
   - Verify token is valid (login if needed)
   - Check navigation_events_enabled in backend config

4. **Port 8000 is in use:**
   - Check what's using port 8000: `netstat -ano | findstr :8000`
   - Change REACT_APP_BACKEND_URL to correct port
   - Or kill the process using 8000 and restart backend on 8000
