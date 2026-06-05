# Testing the Navigation Kafka Integration

## Prerequisites
- Backend running with uvicorn
- Frontend running on npm
- Navigation events enabled in backend config
- Valid JWT authentication token

## Step-by-Step Testing

### 1. Verify WebSocket Connection

Open browser Developer Tools (F12) → Console tab:

```javascript
// You should see logs like:
// "Navigation WebSocket connected"

// If you see 403 errors:
// INFO: ('127.0.0.1', PORT) - "WebSocket /ws/navigation-events" 403
// This means token authentication failed
```

### 2. Check Backend Navigation Service

In backend console, look for:
```
INFO:     Navigation Events service started in <mode>
INFO:       Topic: <topic_name>
INFO:       Message name: <message_name>
```

### 3. Verify Navigation Data Flow

In browser Console:
```javascript
// Send ping to test WebSocket
const ws = /* get WebSocket from MapViewerPage */
ws.send(JSON.stringify({type: 'ping'}))
// Should receive {type: 'pong'} response
```

### 4. Check Robot Paths on Map

1. Open the Map Viewer page
2. Look for purple lines on the map representing robot paths
3. Hover over a robot to see its path visualization
4. Click on a robot to see details including:
   - From Marker (current location)
   - To Marker (destination)
   - ETA (time remaining)
   - Path Segments (number of waypoints)

### 5. Monitor WebSocket Messages

In browser DevTools → Network tab:
1. Filter for "WS" (WebSocket)
2. Click on the `/ws/navigation-events` connection
3. Open the "Messages" tab to see real-time messages:

**Initial Connection Message:**
```json
{
  "type": "initial_navigation",
  "data": {
    "paths": [...],
    "timestamp": "2025-12-18T...",
    "source": "mock",
    "config": {...}
  }
}
```

**Navigation Update Messages:**
```json
{
  "type": "navigation_update",
  "data": {
    "event_id": "...",
    "timestamp": "2025-12-18T...",
    "source_service": "VFI",
    "path_info": [
      {
        "bot_id": "BOT001",
        "bot_name": "Robot 1",
        "location": {"x": 10.5, "y": 20.3},
        "eta": 45.2,
        "current_marker": "M001",
        "destination_marker": "M005",
        "path": [...],
        "full_planned_paths": [...],
        "timestamp": "..."
      },
      ...
    ]
  }
}
```

### 6. Verify Robot Position Updates

1. Watch a robot on the map
2. The position should update in real-time from navigation data
3. Path should show the next waypoints

### 7. Test Path Details Panel

1. Click on any robot on the map
2. Check the right panel shows navigation information:
   - ✅ From Marker: Should show current marker code
   - ✅ To Marker: Should show destination marker code
   - ✅ ETA: Should show time in seconds
   - ✅ Path Segments: Should show path count

## Common Issues and Solutions

### Issue: WebSocket 403 Forbidden

**Symptoms**: WebSocket connection rejected with 403 error

**Causes**:
1. Token not being passed in query parameter
2. Token is invalid/expired
3. Token verification failing

**Solution**:
```javascript
// Check if token is in query params
const wsUrl = 'ws://localhost:8000/ws/navigation-events?token=<token>'
// Ensure token is valid (check localStorage)
localStorage.getItem('token') // Should return valid JWT
```

### Issue: No Path Visualization

**Symptoms**: Robots show as circles but no purple paths visible

**Causes**:
1. Navigation service not running
2. No path_info data in navigation messages
3. Map markers don't match path marker codes

**Solution**:
```python
# Backend: Check navigation service status
# In server logs, look for:
# "Navigation Events service started"

# Check if feature is enabled in kafka_config.yaml:
# features:
#   navigation_events_enabled: true

# Check mock data generation in navigation_service.py
```

### Issue: Path Updates Not Real-time

**Symptoms**: Paths only update when page is refreshed

**Causes**:
1. WebSocket connection is stale
2. Messages are being sent but not parsed
3. State updates not triggering re-render

**Solution**:
```javascript
// Check WebSocket state
console.log(navigationWebSocketRef.current.readyState)
// 0 = CONNECTING, 1 = OPEN, 2 = CLOSING, 3 = CLOSED

// Check received messages
ws.onmessage = (event) => {
  console.log('Received:', event.data)
}
```

### Issue: Robot Details Panel Doesn't Show Navigation Info

**Symptoms**: Navigation section missing in robot details panel

**Causes**:
1. navigationData not passed to BotDetailsPanel
2. navigationData doesn't contain the selected robot
3. Path info is empty or null

**Solution**:
```javascript
// Check if navigationData is populated
console.log('Navigation Data:', navigationData)
// Should show: { "BOT001": {...}, "BOT002": {...} }

// Verify BotDetailsPanel receives prop
// Check component receives navigationData prop
```

## Performance Monitoring

### Monitor Message Frequency
```javascript
let messageCount = 0
ws.onmessage = (event) => {
  messageCount++
  console.log(`Messages received: ${messageCount}`)
}
```

### Monitor Memory Usage
```javascript
// Chrome DevTools → Memory tab
// Take snapshots to check for memory leaks
// WebSocket should use minimal memory once connected
```

### Monitor Render Performance
```javascript
// React DevTools → Profiler tab
// Check which components re-render on navigation updates
// Should be minimal (mainly MapCanvas)
```

## Debugging Tips

### Enable Verbose Logging

**Frontend:**
```javascript
// In MapViewerPage.jsx, add detailed logging
ws.onmessage = (event) => {
  const message = JSON.parse(event.data)
  console.log('[NAV] Message type:', message.type)
  console.log('[NAV] Data:', message.data)
  if (message.data.path_info) {
    console.log('[NAV] Robots:', message.data.path_info.map(p => p.bot_id))
  }
}
```

**Backend:**
```python
# In server.py, add logging
logger.info(f"Navigation WebSocket client connected: {client_id}")
logger.info(f"Sending navigation event with {len(paths)} robots")
```

### Test with Manual WebSocket Connection

```bash
# Terminal: Install websocat
# brew install websocat  (macOS)
# apt-get install websocat  (Linux)

# Connect to WebSocket
websocat 'ws://localhost:8000/ws/navigation-events?token=<JWT_TOKEN>'

# You should see messages being streamed in real-time
```

## Success Criteria

✅ WebSocket connects without 403 errors
✅ Browser console shows "Navigation WebSocket connected"
✅ Purple paths visible on map for robots in motion
✅ Destination markers (amber circles) visible on map
✅ Robot positions update in real-time
✅ Robot details panel shows navigation information
✅ Auto-reconnection works when connection drops
✅ No console errors or warnings

## Performance Expectations

- **Connection Time**: < 500ms
- **Message Frequency**: 1-2 messages per second (configurable)
- **Latency**: < 100ms for message delivery
- **Memory Usage**: < 5MB for 25 robots
- **CPU Usage**: < 2% idle

## Next Steps

After verifying the implementation:

1. **Monitor Production**: Set up monitoring for WebSocket health
2. **Test Scale**: Verify with larger number of robots
3. **Test Failures**: Simulate network issues, Kafka outages
4. **Performance**: Optimize message frequency if needed
5. **UI/UX**: Gather feedback on path visualization clarity
