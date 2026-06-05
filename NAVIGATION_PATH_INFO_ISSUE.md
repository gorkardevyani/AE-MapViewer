# Robot UI Not Using Navigation Path Info - Root Cause Analysis

## Problem
The robot shown on the UI is **NOT using the path info** obtained from navigation events. Robots are displayed on the map but without their planned paths or navigation data.

## Root Cause

### 1. **Missing WebSocket Connection for Navigation Events**
The frontend (`MapViewerPage.jsx`) is **not establishing a WebSocket connection** to receive real-time navigation events from the backend.

**Current Flow:**
```
MapViewerPage.jsx
  ↓
  fetchData() → /api/robots (every 2 seconds)
  ↓
  Returns: robot_id, name, position {x, y}, status, battery
  ↓
  MapCanvas renders robots with ONLY position data
```

**Missing Flow:**
```
Backend: navigation_service.py
  ↓
  Generates/receives NavigationEvent with path_info
  ↓
  WebSocket endpoint: /ws/navigation
  ↓
  broadcast_navigation_event() sends path_info to clients
  ↓
  Frontend (NOT CONNECTED) ← Events are broadcast but nobody is listening!
```

### 2. **Backend is Ready but Frontend Isn't Listening**

The backend has:
- ✅ `navigation_service.py` - Receives/generates navigation events with `path_info`
- ✅ `websocket_navigation_events()` endpoint at `/ws/navigation` (line 2081 in server.py)
- ✅ `broadcast_navigation_event()` function (line 2160 in server.py)
- ✅ Navigation data structure includes:
  - `path`: Current navigation path segments
  - `full_planned_paths`: Complete planned path
  - `current_marker`: Current position marker
  - `destination_marker`: Target marker
  - `eta`: Estimated time of arrival

But the frontend:
- ❌ Never connects to `/ws/navigation`
- ❌ Never receives navigation events
- ❌ Never extracts path information
- ❌ MapCanvas doesn't render robot paths

### 3. **What's Missing in Frontend**

The `MapViewerPage.jsx` needs:
1. WebSocket connection setup in useEffect
2. Connection to `wss://backend/ws/navigation`
3. Event handler to parse `navigation_update` messages
4. Store path_info in component state
5. Pass navigation data to `MapCanvas` component

The `MapCanvas.jsx` needs:
1. Accept `navigationData` or `paths` as a prop
2. Render path lines on the canvas for selected/all robots
3. Show current position and destination markers
4. Display ETA information

## Data Structure Available

From `navigation_service.py`:
```python
@dataclass
class RobotPathInfo:
    bot_id: str
    bot_name: str
    location: RobotLocation          # Current position {x, y}
    eta: float                       # Estimated time of arrival
    current_marker: str              # Starting marker code
    destination_marker: str          # Target marker code
    path: List[List[str]]            # Current navigation segments
    full_planned_paths: List[List[str]]  # Complete path
    timestamp: str
```

## Impact
- Routes are calculated by the navigation service but never visualized
- Users can't see robot paths, only current positions
- No ETA information is displayed
- Path planning effectiveness is invisible to the UI

## Solution Required
1. Add WebSocket connection in `MapViewerPage.jsx` to `/ws/navigation`
2. Store navigation path_info state in component
3. Render paths on canvas in `MapCanvas.jsx`
4. Display path information in robot details panel or tooltip
