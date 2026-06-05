# Kafka Integration & Real Robot Data Implementation

## Overview
The backend has been modified to **prefer Kafka robot data over simulation**. When Kafka data is available, the map will display real robots. If Kafka is unavailable or has no data, it seamlessly falls back to simulated robots.

## Changes Made

### 1. **New Helper Function: `get_robot_data_source()`**
**Location:** `backend/server.py` (added before API endpoints section)

This function implements the intelligent fallback logic:
```python
def get_robot_data_source():
    """
    Get robots from Kafka service if available and has data, 
    otherwise fall back to simulated robots.
    
    Returns:
        tuple: (robots_list, data_source)
        - robots_list: List of robot dicts
        - data_source: "kafka" or "simulation"
    """
```

**Logic Flow:**
1. Checks if `KAFKA_ENABLED=true` in `.env`
2. Queries Kafka service for robot statuses
3. If Kafka has data (≥1 robot), returns formatted Kafka data with source="kafka"
4. If Kafka unavailable or empty, returns simulated robots with source="simulation"
5. Logs which data source is being used

**Data Format Conversion:**
- Converts Kafka `RobotStatus` objects → dict format expected by frontend
- Maps Kafka fields:
  - `robot_id` → `robot_id`
  - `state` (WORKING/FREE) → `status` (working/free)
  - `battery_level` → `battery`
  - `position_x, position_y` → `position: {x, y}`
  - Preserves: `current_task`, `is_connected`, `error`, `last_updated`

---

### 2. **Updated API Endpoints**

#### `/api/robots` - Get All Robots
```python
@api_router.get("/robots")
async def get_robots(current_user: str = Depends(get_current_user)):
    """Get all robots - from Kafka if available, otherwise from simulation"""
    robots, data_source = get_robot_data_source()
    return {
        "robots": robots,
        "data_source": data_source,  # "kafka" or "simulation"
        "total": len(robots)
    }
```

**Response Example:**
```json
{
  "robots": [
    {
      "robot_id": "BOT001",
      "status": "working",
      "battery": 85,
      "position": {"x": 100.5, "y": 200.3},
      "is_connected": true,
      "current_task": "picking"
    }
  ],
  "data_source": "kafka",
  "total": 1
}
```

#### `/api/system-status` - System Health Status
```python
@api_router.get("/system-status")
async def get_system_status(current_user: str = Depends(get_current_user)):
    """Get system status - uses robots from Kafka or simulation"""
    robots, data_source = get_robot_data_source()
    active_count = sum(1 for r in robots if r.get('status') in ['busy', 'idle', 'working', 'free'])
    return {
        "status": "Operational",
        "active_robots": active_count,
        "total_robots": len(robots),
        "data_source": data_source
    }
```

#### `/api/robots/aisle-distribution` - Aisle Robot Count
Now uses `get_robot_data_source()` to respect Kafka data priority.

---

### 3. **Updated WebSocket Streaming**

#### WebSocket `/ws/robot-status`
```python
@app.websocket("/ws/robot-status")
async def websocket_robot_status(websocket: WebSocket):
    """
    WebSocket endpoint for real-time robot status updates.
    Streams robot status data from Kafka (if available) or simulation.
    """
    # Initial connection sends data from Kafka or simulation
    robots_data, data_source = get_robot_data_source()
    await websocket.send_json({
        "type": "initial_status",
        "data": {
            "robots": robots_data,
            "data_source": data_source
        }
    })
```

#### Broadcast Function: `broadcast_robot_status()`
```python
async def broadcast_robot_status(robots: list = None):
    """
    Broadcast robot status updates to all connected WebSocket clients.
    If robots is None, fetches from Kafka (if available) or simulation.
    """
    if robots is None:
        robots_data, data_source = get_robot_data_source()
    # ...sends updates with data_source indicator
```

---

## Configuration

### Enable/Disable Kafka Integration

**In `.env`:**
```bash
# Enable real Kafka data
KAFKA_ENABLED=true

# Disable Kafka (fallback to simulation)
KAFKA_ENABLED=false
```

### Kafka Connection Settings
```bash
KAFKA_BOOTSTRAP_SERVERS=172.29.253.31:9092
KAFKA_REQUEST_TOPIC=pickassistsim-flacoval.pick-assist-robot.requests
KAFKA_RESPONSE_TOPIC=pickassistsim-flacoval.pick-assist-robot.responses
KAFKA_RESPONSE_ROUTING=pick-assist-map-viewer
KAFKA_CONSUMER_GROUP=map-viewer-consumer
```

---

## Data Priority Logic

```
┌─────────────────────────────────────────┐
│ Client Request (e.g., /api/robots)      │
└────────────────┬────────────────────────┘
                 │
                 ▼
    ┌────────────────────────────┐
    │ Is KAFKA_ENABLED=true?     │
    └────────┬───────────────────┘
             │
      YES    │    NO
             ▼
    ┌────────────────────────────┐
    │ Does Kafka have data?      │
    │ (≥1 robot status)          │
    └────────┬───────────────────┘
             │
      YES    │    NO
             ▼
    ┌──────────────────────────────┐
    │ Return Kafka Robot Data      │
    │ data_source: "kafka"         │
    └──────────────────────────────┘

             │
             │ (If NO at any point)
             ▼
    ┌──────────────────────────────┐
    │ Return Simulated Robot Data  │
    │ data_source: "simulation"    │
    └──────────────────────────────┘
```

---

## Frontend Integration

### Reading the Data Source

Frontend can now detect where robot data is coming from:

```javascript
// When calling /api/robots
const response = await fetch('/api/robots', {
  headers: { 'Authorization': `Bearer ${token}` }
});
const data = await response.json();

if (data.data_source === 'kafka') {
  console.log('Displaying REAL robots from Kafka:', data.robots);
  // Use real robot positions for map
} else {
  console.log('Displaying SIMULATED robots:', data.robots);
  // Visual indicator: show "demo mode" badge?
}
```

### WebSocket Updates

```javascript
// WebSocket message now includes data_source
ws.onmessage = (event) => {
  const msg = JSON.parse(event.data);
  
  if (msg.type === 'initial_status' || msg.type === 'status_update') {
    console.log(`Data from: ${msg.data.data_source}`);
    updateMapRobots(msg.data.robots);
  }
};
```

---

## Fallback Scenarios

| Scenario | Behavior |
|----------|----------|
| Kafka enabled, connected, has data | ✅ Use Kafka robots |
| Kafka enabled, connected, no data yet | ⏳ Use simulation until data arrives |
| Kafka enabled, connection failed | 🔄 Use simulation + log warning |
| Kafka disabled | ⚙️ Use simulation only |
| Kafka topic misconfigured | 🔄 Use simulation + log error |

---

## Monitoring

### Check Data Source at Startup
```bash
# Look for these log messages:
# "Using 25 robots from Kafka" → Kafka data is active
# "Using 25 simulated robots (Kafka unavailable or no data)" → Fallback active
```

### WebSocket Message Example

**From Kafka:**
```json
{
  "type": "initial_status",
  "data": {
    "robots": [
      {
        "robot_id": "BOT001",
        "state": "WORKING",
        "battery_level": 85,
        "position_x": 100.5,
        "position_y": 200.3
      }
    ],
    "timestamp": "2025-12-18T10:30:00Z",
    "data_source": "kafka"
  }
}
```

**From Simulation:**
```json
{
  "type": "initial_status",
  "data": {
    "robots": [
      {
        "robot_id": "BOT001",
        "name": "Robot 1",
        "status": "busy",
        "battery": 85,
        "position": {"x": 100.5, "y": 200.3},
        "current_location": "M001"
      }
    ],
    "timestamp": "2025-12-18T10:30:00Z",
    "data_source": "simulation"
  }
}
```

---

## Testing

### Test Kafka Integration
```bash
# 1. Ensure Kafka is running
# 2. Set KAFKA_ENABLED=true in .env
# 3. Restart backend server
# 4. Check logs for "Using X robots from Kafka"
# 5. Call /api/robots and verify data_source is "kafka"
```

### Test Fallback
```bash
# 1. Stop Kafka broker or set KAFKA_ENABLED=false
# 2. Restart backend
# 3. Call /api/robots and verify data_source is "simulation"
# 4. Map should still display robots (simulated ones)
```

---

## Files Modified

- `backend/server.py`
  - Added `get_robot_data_source()` helper function
  - Updated `/api/robots` endpoint
  - Updated `/api/system-status` endpoint
  - Updated `/api/robots/aisle-distribution` endpoint
  - Updated `/ws/robot-status` WebSocket endpoint
  - Updated `broadcast_robot_status()` function

---

## Backward Compatibility

✅ **All changes are backward compatible:**
- Existing API responses still work
- Added optional `data_source` field in responses
- Frontend can ignore `data_source` if not needed
- Simulation always available as fallback

---

## Next Steps

1. **Test with real Kafka** - Verify `KAFKA_ENABLED=true` and robot data appears
2. **Monitor logs** - Look for data source transitions
3. **Frontend updates** (optional) - Display data source indicator in UI
4. **Error handling** - Add user feedback if Kafka connection is lost

---

## Troubleshooting

**Q: Why is `data_source` showing "simulation" when Kafka is enabled?**
- Kafka not running
- KAFKA_BOOTSTRAP_SERVERS incorrect
- Topic/consumer group misconfigured
- No robot status messages in Kafka yet

**Q: Can I see both Kafka and simulated robots?**
- No, the system switches based on data availability
- If Kafka has data, simulation is not used

**Q: How do I force simulation mode?**
- Set `KAFKA_ENABLED=false` in `.env`
- Restart backend server

---

## Summary

The backend now intelligently switches between real Kafka robot data and simulated data:
- **When Kafka works** → Map shows real robots
- **When Kafka fails** → Map shows simulated robots (seamless fallback)
- **Frontend visibility** → `data_source` field indicates which data is being used

The map viewer is now production-ready to work with both real and test robot fleets.
