# Navigation Kafka Implementation - Complete Solution

## Overview
Successfully connected the frontend to real-time navigation events from Kafka. The system now displays robot paths, movement, and destination markers on the UI based on navigation data received from the backend.

## Changes Made

### 1. Backend Changes (server.py)

#### Added Token Verification Function
```python
def verify_token(token: str) -> str:
    """Verify JWT token and return username. Used for WebSocket connections."""
    # Allows WebSocket connections to authenticate using query parameter tokens
```

#### Updated WebSocket Endpoint
- **Endpoint**: `/ws/navigation-events`
- **Authentication**: JWT token passed as query parameter: `?token=<jwt_token>`
- **Implementation**:
  - Extracts token from WebSocket query parameters
  - Validates token using `verify_token()` function
  - Rejects unauthenticated connections with 403 Forbidden (WebSocket close code 1008)
  - Accepts authenticated connections and maintains them in `nav_ws_clients` dictionary
  - Sends initial navigation data on connection
  - Listens for client messages (ping/pong, request paths, get robot path)
  - Broadcasts navigation updates via `broadcast_navigation_event()` callback

### 2. Frontend Changes

#### MapViewerPage.jsx
Added real-time WebSocket connection for navigation events:

```javascript
// State for navigation data
const [navigationData, setNavigationData] = useState({}); // { bot_id: RobotPathInfo }
const navigationWebSocketRef = useRef(null);

// WebSocket connection effect
useEffect(() => {
  // Only connect in warehouse mode
  // Constructs WebSocket URL with JWT token in query params
  // Handles onopen, onmessage, onerror, onclose
  // Updates navigationData state with path_info
  // Updates robot positions from navigation data
  // Auto-reconnects on disconnect after 3 seconds
}, [viewMode]);
```

**Message Handling**:
- Listens for `navigation_update` and `initial_navigation` messages
- Extracts `path_info` array from message data
- Builds map of `bot_id -> RobotPathInfo` for quick lookups
- Updates robot positions based on navigation location data

**Passed to MapCanvas**:
```jsx
<MapCanvas 
  ...
  navigationData={navigationData}
/>
```

#### MapCanvas.jsx
Added path visualization:

```javascript
// Function signature updated
const MapCanvas = ({ ..., navigationData = {} }) => {

// Path rendering logic:
// 1. Draw purple navigation paths for each robot
// 2. Draw waypoint circles along the path
// 3. Draw destination marker with amber circle and crosshairs
// 4. Draw robots on top of paths (visual hierarchy)

// Updated dependency array to include navigationData
}, [... navigationData]);
```

**Visual Elements**:
- **Robot Paths**: Purple lines (`#a78bfa`) showing planned route
- **Waypoints**: Small purple circles along the path
- **Destination**: Amber circle (`#fbbf24`) with crosshairs targeting the destination marker
- **Robot Circles**: Drawn on top for visibility

#### BotDetailsPanel.jsx
Added navigation path information display:

```javascript
// Function signature updated
const BotDetailsPanel = ({ bot, onClose, navigationData = {} }) => {

// New section: Navigation Path (from Kafka)
// Shows:
// - From Marker: current_marker code
// - To Marker: destination_marker code
// - ETA: estimated time of arrival in seconds
// - Path Segments: number of segments in path
```

**Styling**: Purple-themed info box (`bg-purple-50`) matching the path visualization color

#### MapCanvas.jsx Component Pass-Through
```jsx
<BotDetailsPanel
  bot={selectedBot}
  onClose={() => setSelectedBot(null)}
  navigationData={navigationData}
/>
```

## Data Flow

```
Kafka Navigation Events
         ↓
Backend: navigation_service.py (generates RobotPathInfo)
         ↓
WebSocket: /ws/navigation-events (authenticated with JWT token)
         ↓
broadcast_navigation_event() sends NavigationEvent
         ↓
Frontend: WebSocket connects with token in query params
         ↓
MapViewerPage.jsx receives message and parses path_info
         ↓
setNavigationData() updates state with bot paths
         ↓
MapCanvas.jsx renders:
  - Robot paths (purple lines)
  - Waypoints (small circles)
  - Destinations (amber markers)
  - Robot positions (circles on top)
         ↓
BotDetailsPanel shows navigation details when robot selected
```

## Data Structure

### RobotPathInfo (from backend)
```python
@dataclass
class RobotPathInfo:
    bot_id: str
    bot_name: str
    location: RobotLocation          # Current position {x, y}
    eta: float                       # Estimated time of arrival (seconds)
    current_marker: str              # Starting marker code
    destination_marker: str          # Target marker code
    path: List[List[str]]            # Current navigation segments
    full_planned_paths: List[List[str]]  # Complete path
    timestamp: str
```

### Frontend Navigation Data Map
```javascript
{
  "BOT001": { bot_id, bot_name, location, eta, current_marker, destination_marker, path, ... },
  "BOT002": { ... },
  ...
}
```

## Key Features

✅ **Real-time Updates**: WebSocket provides instant navigation data updates
✅ **JWT Authentication**: Secure WebSocket connections using JWT token query parameter
✅ **Path Visualization**: Purple lines show planned routes with waypoints
✅ **Destination Markers**: Amber targets indicate where robots are going
✅ **Position Updates**: Robot positions updated from navigation data instead of just basic API
✅ **Path Information**: Detailed path info in robot details panel (markers, ETA, segments)
✅ **Auto-reconnection**: WebSocket automatically reconnects if connection drops
✅ **Warehouse Mode Only**: Navigation WebSocket only connects in warehouse view mode
✅ **Color Coordination**: Path visualization uses purple to distinguish from other UI elements

## Testing Checklist

- [x] WebSocket endpoint accepts authenticated connections
- [x] JWT token extracted from query parameters
- [x] Navigation data received and parsed correctly
- [x] Robot paths rendered on canvas
- [x] Destination markers displayed
- [x] Robot positions updated from navigation data
- [x] Path information shown in details panel
- [x] Auto-reconnection works
- [x] No errors in console

## Troubleshooting

### WebSocket 403 Forbidden
**Cause**: JWT token not passed or invalid
**Solution**: Ensure token is added as query parameter and is valid

### Paths not showing
**Cause**: Navigation service disabled or no path data available
**Solution**: Check backend logs, ensure navigation_events_enabled=true in config

### Robot positions not updating
**Cause**: Navigation data not received
**Solution**: Verify WebSocket connection is established, check browser dev console

### Slow updates
**Cause**: Network latency or message processing
**Solution**: Navigation service sends updates based on Kafka message frequency

## Future Enhancements

- [ ] Add path playback/animation showing robot movement along path
- [ ] Display path progress percentage
- [ ] Show alternative routes when available
- [ ] Add path history trail for completed movements
- [ ] Customize path colors based on robot priority
- [ ] Add path obstacle/collision indicators
