# Kafka Backend Integration Documentation

## Overview

The Kafka Backend provides real-time robot status and navigation path streaming capabilities for the warehouse robotics dashboard. It's designed to be highly configurable, allowing topics, message names, and routing keys to be set via a YAML configuration file or environment variables.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        Frontend (React)                         │
│  ┌─────────────────────────────────────────────────────────────┐│
│  │               REST API Calls                                ││
│  │  /api/kafka/*        Robot status endpoints                 ││
│  │  /api/navigation/*   Navigation path endpoints              ││
│  └─────────────────────────────────────────────────────────────┘│
│  ┌─────────────────────────────────────────────────────────────┐│
│  │               WebSocket Connections                         ││
│  │  /ws/robot-status        Real-time robot status             ││
│  │  /ws/navigation-events   Real-time navigation paths         ││
│  └─────────────────────────────────────────────────────────────┘│
└─────────────────────────────────────────────────────────────────┘
                              │
┌─────────────────────────────┼───────────────────────────────────┐
│                   FastAPI Backend                               │
│  ┌──────────────────┐    ┌──────────────────────────────────┐  │
│  │  Kafka Service   │    │   Navigation Events Service       │  │
│  │  (robot status)  │    │   (path/location/ETA)             │  │
│  │  Mock or Real    │    │   Mock or Real                    │  │
│  └────────┬─────────┘    └────────────────┬─────────────────┘  │
│           │                               │                     │
│           ▼                               ▼                     │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │                    Kafka Cluster                          │  │
│  │                 (when kafka_enabled=true)                 │  │
│  │  ┌────────────────┐    ┌────────────────────────────┐    │  │
│  │  │ robot.command  │    │ pick-assist-robot.nav.events│    │  │
│  │  │ robot.events   │    │ (navigation paths)          │    │  │
│  │  └────────────────┘    └────────────────────────────┘    │  │
│  └──────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
```

## Configuration

### Configuration File Location
`/app/backend/config/kafka_config.yaml`

### Configuration Options

```yaml
kafka:
  # Kafka broker connection
  bootstrap_servers: "${KAFKA_BOOTSTRAP_SERVERS:-localhost:9092}"
  
  # Security settings
  security_protocol: "${KAFKA_SECURITY_PROTOCOL:-PLAINTEXT}"
  sasl_mechanism: "${KAFKA_SASL_MECHANISM:-}"
  sasl_username: "${KAFKA_SASL_USERNAME:-}"
  sasl_password: "${KAFKA_SASL_PASSWORD:-}"
  
  # Robot Status Topics (fully configurable)
  request_topic: "${KAFKA_REQUEST_TOPIC:-robot.command}"
  response_topic: "${KAFKA_RESPONSE_TOPIC:-robot.events}"
  
  # Robot Status Message names
  request_message_name: "${KAFKA_REQUEST_MESSAGE_NAME:-get-robot-status}"
  response_message_name: "${KAFKA_RESPONSE_MESSAGE_NAME:-robot-status}"
  
  # Service identification
  source_service: "${KAFKA_SOURCE_SERVICE:-map-viewer}"
  response_routing: "${KAFKA_RESPONSE_ROUTING:-pick-assist-map-viewer}"
  
  # Consumer settings
  consumer_group: "${KAFKA_CONSUMER_GROUP:-map-viewer-consumer}"
  poll_interval: 5

# Navigation Events Configuration (NEW)
navigation_events:
  # Topic for navigation path events (fully configurable)
  topic: "${KAFKA_NAV_EVENTS_TOPIC:-pickassistdev-flacoval.pick-assist-robot.nav.events}"
  # Message name to filter for navigation events
  message_name: "${KAFKA_NAV_MESSAGE_NAME:-robot-path-event}"
  # Consumer group (separate from status consumer)
  consumer_group: "${KAFKA_NAV_CONSUMER_GROUP:-map-viewer-nav-events}"
  # Source service filter (optional - leave empty to accept all)
  source_service_filter: "${KAFKA_NAV_SOURCE_FILTER:-}"
  # Update interval for mock mode (seconds)
  update_interval: 2

websocket:
  enabled: true
  robot_status_path: "/ws/robot-status"
  navigation_events_path: "/ws/navigation-events"
  heartbeat_interval: 30

features:
  kafka_enabled: "${KAFKA_ENABLED:-false}"
  navigation_events_enabled: "${KAFKA_NAV_ENABLED:-true}"
  debug_logging: "${KAFKA_DEBUG:-false}"
```

### Environment Variables

All configuration values support environment variable substitution using `${VAR:-default}` syntax:

#### Robot Status Configuration
| Variable | Description | Default |
|----------|-------------|---------|
| `KAFKA_ENABLED` | Enable real Kafka connection | `false` |
| `KAFKA_BOOTSTRAP_SERVERS` | Kafka broker addresses | `localhost:9092` |
| `KAFKA_REQUEST_TOPIC` | Topic for status requests | `robot.command` |
| `KAFKA_RESPONSE_TOPIC` | Topic for status responses | `robot.events` |
| `KAFKA_CONSUMER_GROUP` | Consumer group ID | `map-viewer-consumer` |

#### Navigation Events Configuration
| Variable | Description | Default |
|----------|-------------|---------|
| `KAFKA_NAV_ENABLED` | Enable navigation events | `true` |
| `KAFKA_NAV_EVENTS_TOPIC` | Topic for navigation events | `pickassistdev-flacoval.pick-assist-robot.nav.events` |
| `KAFKA_NAV_MESSAGE_NAME` | Message name to filter | `robot-path-event` |
| `KAFKA_NAV_CONSUMER_GROUP` | Consumer group for nav events | `map-viewer-nav-events` |
| `KAFKA_NAV_SOURCE_FILTER` | Filter by source service | (empty = all) |
| `KAFKA_NAV_UPDATE_INTERVAL` | Mock update interval (s) | `2` |

#### Debug
| Variable | Description | Default |
|----------|-------------|---------|
| `KAFKA_DEBUG` | Enable debug logging | `false` |

## API Endpoints

### REST APIs

#### GET /api/kafka/status
Get current Kafka service status and configuration.

**Response:**
```json
{
  "enabled": false,
  "mode": "mock",
  "connected": true,
  "last_update": "2025-12-15T10:53:46.494059+00:00",
  "robot_count": 25,
  "websocket_clients": 0,
  "config": {
    "bootstrap_servers": "N/A (mock mode)",
    "request_topic": "robot.command",
    "response_topic": "robot.events",
    "consumer_group": "map-viewer-consumer",
    "poll_interval": 5
  }
}
```

#### GET /api/kafka/robots
Get all robot statuses from Kafka/mock service.

**Response:**
```json
{
  "robots": [
    {
      "robot_id": "BOT001",
      "state": "WORKING",
      "battery_level": 85,
      "is_connected": true,
      "position": {"x": 12.5, "y": 8.3},
      "current_task": "picking",
      "error": null,
      "last_updated": "2025-12-15T10:53:46.494000+00:00"
    }
  ],
  "total": 25,
  "last_update": "2025-12-15T10:53:46.494059+00:00",
  "source": "mock"
}
```

#### GET /api/kafka/robot/{robot_id}
Get status for a specific robot.

#### POST /api/kafka/request
Request a robot status update via Kafka (or mock).

#### GET /api/kafka/config
Get full Kafka configuration (admin only).

### WebSocket Endpoint

#### WS /ws/robot-status
Real-time robot status updates via WebSocket.

**Initial Message (received on connect):**
```json
{
  "type": "initial_status",
  "data": {
    "robots": [...],
    "timestamp": "2025-12-15T10:53:46.494000+00:00",
    "source": "mock"
  }
}
```

**Status Update Message:**
```json
{
  "type": "robot_status_update",
  "data": {
    "robots": [...],
    "timestamp": "2025-12-15T10:53:51.500000+00:00"
  }
}
```

**Supported Client Messages:**
- `{"type": "ping"}` → Receives `{"type": "pong"}`
- `{"type": "request_status"}` → Receives current status
- `{"type": "subscribe", "robot_ids": ["BOT001", "BOT002"]}` → Subscribe to specific robots

---

## Navigation Events API

### REST APIs

#### GET /api/navigation/status
Get navigation events service status and configuration.

**Response:**
```json
{
  "enabled": true,
  "mode": "mock",
  "connected": true,
  "last_update": "2025-12-15T11:15:32.095443+00:00",
  "robot_count": 25,
  "websocket_clients": 0,
  "config": {
    "topic": "pickassistdev-flacoval.pick-assist-robot.nav.events",
    "message_name": "robot-path-event",
    "consumer_group": "map-viewer-nav-events",
    "source_filter": "(none)"
  }
}
```

#### GET /api/navigation/latest
Get latest navigation data for all robots (snapshot/fallback endpoint).

**Response:**
```json
{
  "paths": [...],
  "total": 25,
  "last_update": "2025-12-15T11:15:46.100312+00:00",
  "latest_event": {...},
  "source": "mock"
}
```

#### GET /api/navigation/paths
Get navigation paths for all robots.

#### GET /api/navigation/robot/{bot_id}
Get navigation path for a specific robot.

**Response:**
```json
{
  "bot_id": "BOT001",
  "path": {
    "bot_id": "BOT001",
    "bot_name": "Robot 1",
    "location": {"x": 4.86, "y": 8.12},
    "eta": 44.26,
    "current_marker": "73",
    "destination_marker": "59",
    "path": [["12", "59"]],
    "full_planned_paths": [["73", "80"], ["80", "16"], ...],
    "timestamp": "2025-12-15T11:15:56.102506+00:00"
  },
  "source": "mock"
}
```

#### GET /api/navigation/config
Get navigation configuration (admin only).

### WebSocket Endpoint

#### WS /ws/navigation-events
Real-time navigation path updates via WebSocket.

**Initial Message (received on connect):**
```json
{
  "type": "initial_navigation",
  "data": {
    "paths": [...],
    "timestamp": "2025-12-15T11:15:56.000000+00:00",
    "source": "mock",
    "config": {
      "topic": "pickassistdev-flacoval.pick-assist-robot.nav.events",
      "message_name": "robot-path-event"
    }
  }
}
```

**Navigation Update Message:**
```json
{
  "type": "navigation_update",
  "data": {
    "event_id": "uuid",
    "timestamp": "2025-12-15T11:15:58.000000+00:00",
    "source_service": "mock-vfi",
    "path_info": [
      {
        "bot_id": "BOT001",
        "bot_name": "Robot 1",
        "location": {"x": 12.5, "y": 8.3},
        "eta": 55.4,
        "current_marker": "27",
        "destination_marker": "345",
        "path": [["27", "582"], ...],
        "full_planned_paths": [["21", "23"], ...],
        "timestamp": "2025-12-15T11:15:58.000000+00:00"
      }
    ]
  }
}
```

**Supported Client Messages:**
- `{"type": "ping"}` → Receives `{"type": "pong"}`
- `{"type": "request_paths"}` → Receives current navigation data
- `{"type": "get_robot_path", "bot_id": "BOT001"}` → Get specific robot's path

---

## Mock Mode

When `kafka_enabled=false` (default), the service runs in mock mode:

### Robot Status Mock
- Generates 25 simulated robots with realistic data
- Robots have varying states: WORKING, FREE, ERROR, CHARGING, DISCONNECTED
- Battery levels change over time (charging robots gain, others slowly drain)
- Positions update periodically
- Updates broadcast every 5 seconds (configurable via `poll_interval`)

### Navigation Events Mock
- Generates navigation paths for 25 robots
- Each robot has current marker, destination marker, and ETA
- Path segments update as robots "move"
- Full planned paths generated for each robot
- Updates broadcast every 2 seconds (configurable via `update_interval`)

## Switching to Real Kafka

To connect to a real Kafka cluster:

1. Set environment variables:
```bash
export KAFKA_ENABLED=true
export KAFKA_BOOTSTRAP_SERVERS=your-kafka-broker:9092
```

2. Or update `/app/backend/config/kafka_config.yaml`:
```yaml
features:
  kafka_enabled: true
```

3. Restart the backend service:
```bash
sudo supervisorctl restart backend
```

## Robot Status Data Model

```typescript
interface RobotStatus {
  robot_id: string;           // e.g., "BOT001"
  state: string;              // WORKING, FREE, ERROR, CHARGING, DISCONNECTED
  battery_level: number;      // 0-100
  is_connected: boolean;
  position: {
    x: number;
    y: number;
  };
  current_task?: string;      // "picking", "putaway", "transport", etc.
  error?: object;             // Error details if state is ERROR
  last_updated: string;       // ISO timestamp
}
```

## Navigation Path Data Model

```typescript
interface RobotPathInfo {
  bot_id: string;             // e.g., "70073"
  bot_name: string;           // e.g., "Robot 1"
  location: {
    x: number;                // Current X position
    y: number;                // Current Y position
  };
  eta: number;                // Estimated time of arrival (seconds)
  current_marker: string;     // Current marker code (e.g., "27")
  destination_marker: string; // Destination marker code (e.g., "345")
  path: string[][];           // Current path segments [["27","582"], ...]
  full_planned_paths: string[][]; // Full planned path segments
  timestamp: string;          // ISO timestamp
}

interface NavigationEvent {
  event_id: string;           // UUID
  timestamp: string;          // ISO timestamp
  source_service: string;     // e.g., "VFI", "mock-vfi"
  path_info: RobotPathInfo[]; // Array of robot path updates
}
```

## Reference: Kafka Message Schema

The navigation events consumer expects messages in this format (schema-tolerant parsing):

```json
{
  "id": "<uuid>",
  "name": "robot-path-event",
  "timestamp": "<ISO-8601>",
  "payload": {
    "path_info": [
      {
        "bot_id": "70073",
        "bot_name": "70073",
        "location": { "x": 31.29, "y": 38.19 },
        "eta": 55.445,
        "current_marker": "27",
        "destination_marker": "345",
        "path": [["27","582"], ...],
        "full_planned_paths": [["21","23"], ...]
      }
    ]
  },
  "source_service": "VFI"
}
```

**Note:** The backend parses messages defensively - missing or unknown fields are handled gracefully.

## Files Reference

| File | Description |
|------|-------------|
| `/app/backend/kafka_config.py` | Configuration loader with env var substitution |
| `/app/backend/kafka_service.py` | Robot status Kafka/mock service |
| `/app/backend/navigation_service.py` | Navigation events Kafka/mock service |
| `/app/backend/websocket_manager.py` | WebSocket connection manager |
| `/app/backend/config/kafka_config.yaml` | YAML configuration file |
| `/app/backend/server.py` | API endpoints and WebSocket integration |
