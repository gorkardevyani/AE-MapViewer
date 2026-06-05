# Analytics API Specification

## 1. Overview

The Analytics API powers the GO Ops Analytics Dashboard, providing historical and real-time insights into warehouse robotics operations. This API delivers data for visualizing site uptime, identifying problematic zones through mislocalisation analysis, tracking error frequencies, and generating comprehensive operational reports. The API aggregates historical robot mission data, error logs, and location tracking information to enable data-driven decision making for warehouse operations teams.

---

## 2. Authentication & Common Parameters

### Authentication
- **Method**: Bearer Token Authentication
- **Header**: `Authorization: Bearer <JWT_TOKEN>`
- **Token Acquisition**: Obtained via `/api/auth/login` endpoint

### Common Query Parameters

Most analytics endpoints accept the following query parameters:

| Parameter | Type | Required | Description | Example |
|-----------|------|----------|-------------|---------|
| `site_id` | string | Yes | Unique identifier for the warehouse site | `site_warehouse_01` |
| `from` | string | Yes | Start timestamp (ISO 8601 or Unix epoch) | `2024-01-01T00:00:00Z` or `1704067200` |
| `to` | string | Yes | End timestamp (ISO 8601 or Unix epoch) | `2024-01-31T23:59:59Z` or `1706745599` |
| `timezone` | string | No | Timezone for date calculations (default: UTC) | `America/New_York`, `Asia/Kolkata` |
| `group_by` | string | No | Data aggregation interval | `hour`, `day`, `week`, `month` |

---

## 3. Endpoints Summary Table

| Endpoint | Method | Description | Key Query Params |
|----------|--------|-------------|------------------|
| `/api/analytics/overview` | GET | Dashboard summary with KPIs | `site_id`, `from`, `to` |
| `/api/analytics/uptime` | GET | Site uptime time-series data | `site_id`, `from`, `to`, `group_by` |
| `/api/analytics/mislocalisation` | GET | Mislocalisation incidents by zone | `site_id`, `from`, `to` |
| `/api/analytics/errors` | GET | Error code frequency analysis | `site_id`, `from`, `to`, `error_type` |
| `/api/analytics/robot-performance` | GET | Individual robot metrics | `site_id`, `from`, `to`, `robot_id` |
| `/api/analytics/mission-stats` | GET | Mission completion statistics | `site_id`, `from`, `to`, `group_by` |
| `/api/analytics/battery-health` | GET | Battery usage and health trends | `site_id`, `from`, `to` |
| `/api/analytics/zone-activity` | GET | Activity heatmap by warehouse zone | `site_id`, `from`, `to`, `zone_id` |

---

## 4. Detailed Endpoint Specifications

### 4.1 Overview Dashboard

**Path**: `/api/analytics/overview`  
**Method**: `GET`  
**Description**: Returns high-level KPIs and summary statistics for the analytics dashboard. Provides quick insights into overall system health, robot utilization, and critical metrics.

**Query Parameters**:
- **Required**: `site_id`, `from`, `to`
- **Optional**: `timezone`

**Response Structure**:
```typescript
interface OverviewResponse {
  site_id: string;
  period: {
    from: string;
    to: string;
    timezone: string;
  };
  kpis: {
    average_uptime: number;        // Percentage (0-100)
    total_missions: number;
    completed_missions: number;
    failed_missions: number;
    average_mission_duration: number;  // Seconds
    active_robots: number;
    total_robots: number;
    robot_utilization: number;      // Percentage (0-100)
  };
  top_issues: {
    most_problematic_zone: string;
    most_frequent_error: string;
    robots_needing_attention: string[];
  };
  trends: {
    uptime_trend: "up" | "down" | "stable";
    error_trend: "improving" | "worsening" | "stable";
  };
}
```

**Example Response**:
```json
{
  "site_id": "site_warehouse_01",
  "period": {
    "from": "2024-01-01T00:00:00Z",
    "to": "2024-01-31T23:59:59Z",
    "timezone": "UTC"
  },
  "kpis": {
    "average_uptime": 98.7,
    "total_missions": 15420,
    "completed_missions": 15105,
    "failed_missions": 315,
    "average_mission_duration": 245.8,
    "active_robots": 23,
    "total_robots": 25,
    "robot_utilization": 87.3
  },
  "top_issues": {
    "most_problematic_zone": "Aisle 7",
    "most_frequent_error": "ERR_NAV_001",
    "robots_needing_attention": ["BOT003", "BOT017", "BOT022"]
  },
  "trends": {
    "uptime_trend": "stable",
    "error_trend": "improving"
  }
}
```

---

### 4.2 Site Uptime

**Path**: `/api/analytics/uptime`  
**Method**: `GET`  
**Description**: Returns time-series data showing site operational uptime over the specified period. Uptime is calculated as the percentage of time that at least 80% of robots were operational and responsive.

**Query Parameters**:
- **Required**: `site_id`, `from`, `to`
- **Optional**: `group_by` (default: `hour`), `timezone`

**Response Structure**:
```typescript
interface UptimeResponse {
  site_id: string;
  period: {
    from: string;
    to: string;
    timezone: string;
  };
  group_by: string;
  data: Array<{
    timestamp: string;        // ISO 8601
    uptime: number;           // Percentage (0-100)
    active_robots: number;
    total_robots: number;
    downtime_reason?: string; // Present if uptime < 95%
  }>;
  statistics: {
    average_uptime: number;
    min_uptime: number;
    max_uptime: number;
    total_downtime_minutes: number;
  };
}
```

**Example Response**:
```json
{
  "site_id": "site_warehouse_01",
  "period": {
    "from": "2024-01-15T00:00:00Z",
    "to": "2024-01-15T23:59:59Z",
    "timezone": "UTC"
  },
  "group_by": "hour",
  "data": [
    {
      "timestamp": "2024-01-15T00:00:00Z",
      "uptime": 99.2,
      "active_robots": 24,
      "total_robots": 25
    },
    {
      "timestamp": "2024-01-15T01:00:00Z",
      "uptime": 98.5,
      "active_robots": 24,
      "total_robots": 25
    },
    {
      "timestamp": "2024-01-15T02:00:00Z",
      "uptime": 92.3,
      "active_robots": 22,
      "total_robots": 25,
      "downtime_reason": "Network connectivity issues"
    }
  ],
  "statistics": {
    "average_uptime": 98.7,
    "min_uptime": 92.3,
    "max_uptime": 99.8,
    "total_downtime_minutes": 47
  }
}
```

---

### 4.3 Mislocalisation Analysis

**Path**: `/api/analytics/mislocalisation`  
**Method**: `GET`  
**Description**: Provides mislocalisation incident data aggregated by warehouse zones (aisles, sections). Helps identify problematic areas where robots frequently lose accurate position tracking.

**Query Parameters**:
- **Required**: `site_id`, `from`, `to`
- **Optional**: `zone_id` (filter by specific aisle/zone), `min_incidents` (filter threshold)

**Response Structure**:
```typescript
interface MislocalisationResponse {
  site_id: string;
  period: {
    from: string;
    to: string;
  };
  data: Array<{
    zone_id: string;
    zone_name: string;         // e.g., "Aisle 7"
    zone_type: "aisle" | "section" | "zone";
    incident_count: number;
    severity: "critical" | "warning" | "normal";
    affected_robots: string[];
    last_incident_time: string;
    coordinates?: {
      x: number;
      y: number;
    };
  }>;
  summary: {
    total_incidents: number;
    zones_affected: number;
    most_problematic_zone: string;
  };
}
```

**Example Response**:
```json
{
  "site_id": "site_warehouse_01",
  "period": {
    "from": "2024-01-01T00:00:00Z",
    "to": "2024-01-31T23:59:59Z"
  },
  "data": [
    {
      "zone_id": "aisle_07",
      "zone_name": "Aisle 7",
      "zone_type": "aisle",
      "incident_count": 127,
      "severity": "critical",
      "affected_robots": ["BOT003", "BOT011", "BOT019"],
      "last_incident_time": "2024-01-30T14:32:15Z",
      "coordinates": {
        "x": 250.5,
        "y": 180.3
      }
    },
    {
      "zone_id": "aisle_03",
      "zone_name": "Aisle 3",
      "zone_type": "aisle",
      "incident_count": 45,
      "severity": "warning",
      "affected_robots": ["BOT007", "BOT022"],
      "last_incident_time": "2024-01-29T09:15:42Z",
      "coordinates": {
        "x": 120.2,
        "y": 195.7
      }
    }
  ],
  "summary": {
    "total_incidents": 523,
    "zones_affected": 12,
    "most_problematic_zone": "Aisle 7"
  }
}
```

---

### 4.4 Error Code Frequency

**Path**: `/api/analytics/errors`  
**Method**: `GET`  
**Description**: Returns frequency analysis of robot error codes over the specified time period. Helps identify systemic issues and prioritize maintenance efforts.

**Query Parameters**:
- **Required**: `site_id`, `from`, `to`
- **Optional**: `error_type` (filter by error category: `navigation`, `localization`, `battery`, `communication`, `sensor`, `motor`, `obstacle`), `min_count` (minimum occurrence threshold)

**Response Structure**:
```typescript
interface ErrorAnalyticsResponse {
  site_id: string;
  period: {
    from: string;
    to: string;
  };
  data: Array<{
    error_code: string;
    error_type: string;
    description: string;
    count: number;
    severity: "high" | "medium" | "low";
    affected_robots: number;
    first_occurrence: string;
    last_occurrence: string;
    average_resolution_time?: number;  // Minutes
    trend: "increasing" | "decreasing" | "stable";
  }>;
  summary: {
    total_errors: number;
    unique_error_codes: number;
    most_frequent_error: string;
    error_rate: number;  // Errors per 1000 missions
  };
}
```

**Example Response**:
```json
{
  "site_id": "site_warehouse_01",
  "period": {
    "from": "2024-01-01T00:00:00Z",
    "to": "2024-01-31T23:59:59Z"
  },
  "data": [
    {
      "error_code": "ERR_NAV_001",
      "error_type": "navigation",
      "description": "Navigation path blocked",
      "count": 187,
      "severity": "high",
      "affected_robots": 15,
      "first_occurrence": "2024-01-02T08:15:30Z",
      "last_occurrence": "2024-01-30T16:45:12Z",
      "average_resolution_time": 12.5,
      "trend": "stable"
    },
    {
      "error_code": "ERR_LOC_002",
      "error_type": "localization",
      "description": "Localisation failure",
      "count": 134,
      "severity": "high",
      "affected_robots": 12,
      "first_occurrence": "2024-01-03T11:22:45Z",
      "last_occurrence": "2024-01-31T10:30:20Z",
      "average_resolution_time": 18.3,
      "trend": "increasing"
    },
    {
      "error_code": "ERR_BAT_003",
      "error_type": "battery",
      "description": "Battery critically low",
      "count": 98,
      "severity": "medium",
      "affected_robots": 8,
      "first_occurrence": "2024-01-01T14:05:15Z",
      "last_occurrence": "2024-01-29T22:10:55Z",
      "average_resolution_time": 5.2,
      "trend": "decreasing"
    }
  ],
  "summary": {
    "total_errors": 1247,
    "unique_error_codes": 14,
    "most_frequent_error": "ERR_NAV_001",
    "error_rate": 80.8
  }
}
```

---

### 4.5 Robot Performance

**Path**: `/api/analytics/robot-performance`  
**Method**: `GET`  
**Description**: Provides detailed performance metrics for individual robots or fleet-wide statistics.

**Query Parameters**:
- **Required**: `site_id`, `from`, `to`
- **Optional**: `robot_id` (filter by specific robot), `sort_by` (`missions`, `errors`, `uptime`, `efficiency`)

**Response Structure**:
```typescript
interface RobotPerformanceResponse {
  site_id: string;
  period: {
    from: string;
    to: string;
  };
  data: Array<{
    robot_id: string;
    robot_name: string;
    status: "active" | "idle" | "error" | "maintenance";
    metrics: {
      total_missions: number;
      completed_missions: number;
      failed_missions: number;
      success_rate: number;           // Percentage
      average_mission_duration: number; // Seconds
      total_distance_traveled: number;  // Meters
      uptime_percentage: number;
      error_count: number;
      battery_cycles: number;
      efficiency_score: number;       // 0-100
    };
    alerts: Array<{
      type: "warning" | "error";
      message: string;
      timestamp: string;
    }>;
  }>;
  fleet_average: {
    success_rate: number;
    uptime: number;
    missions_per_robot: number;
  };
}
```

**Example Response**:
```json
{
  "site_id": "site_warehouse_01",
  "period": {
    "from": "2024-01-01T00:00:00Z",
    "to": "2024-01-31T23:59:59Z"
  },
  "data": [
    {
      "robot_id": "BOT001",
      "robot_name": "Robot 1",
      "status": "active",
      "metrics": {
        "total_missions": 624,
        "completed_missions": 612,
        "failed_missions": 12,
        "success_rate": 98.1,
        "average_mission_duration": 238.5,
        "total_distance_traveled": 45320.8,
        "uptime_percentage": 96.7,
        "error_count": 15,
        "battery_cycles": 187,
        "efficiency_score": 94.2
      },
      "alerts": [
        {
          "type": "warning",
          "message": "Battery health declining",
          "timestamp": "2024-01-28T14:20:30Z"
        }
      ]
    },
    {
      "robot_id": "BOT003",
      "robot_name": "Robot 3",
      "status": "error",
      "metrics": {
        "total_missions": 487,
        "completed_missions": 445,
        "failed_missions": 42,
        "success_rate": 91.4,
        "average_mission_duration": 265.3,
        "total_distance_traveled": 38250.2,
        "uptime_percentage": 89.2,
        "error_count": 58,
        "battery_cycles": 165,
        "efficiency_score": 78.5
      },
      "alerts": [
        {
          "type": "error",
          "message": "Frequent mislocalisation in Aisle 7",
          "timestamp": "2024-01-30T11:45:22Z"
        },
        {
          "type": "warning",
          "message": "Sensor calibration needed",
          "timestamp": "2024-01-29T09:12:15Z"
        }
      ]
    }
  ],
  "fleet_average": {
    "success_rate": 95.8,
    "uptime": 94.3,
    "missions_per_robot": 540
  }
}
```

---

### 4.6 Mission Statistics

**Path**: `/api/analytics/mission-stats`  
**Method**: `GET`  
**Description**: Time-series data for mission completions, failures, and durations.

**Query Parameters**:
- **Required**: `site_id`, `from`, `to`
- **Optional**: `group_by` (default: `day`), `mission_type` (filter by type)

**Response Structure**:
```typescript
interface MissionStatsResponse {
  site_id: string;
  period: {
    from: string;
    to: string;
  };
  group_by: string;
  data: Array<{
    timestamp: string;
    total_missions: number;
    completed: number;
    failed: number;
    cancelled: number;
    in_progress: number;
    average_duration: number;    // Seconds
    success_rate: number;         // Percentage
    missions_by_type?: {
      pick: number;
      place: number;
      transport: number;
      charging: number;
    };
  }>;
  summary: {
    total_missions: number;
    overall_success_rate: number;
    peak_missions_per_hour: number;
    average_missions_per_day: number;
  };
}
```

**Example Response**:
```json
{
  "site_id": "site_warehouse_01",
  "period": {
    "from": "2024-01-01T00:00:00Z",
    "to": "2024-01-07T23:59:59Z"
  },
  "group_by": "day",
  "data": [
    {
      "timestamp": "2024-01-01T00:00:00Z",
      "total_missions": 542,
      "completed": 528,
      "failed": 12,
      "cancelled": 2,
      "in_progress": 0,
      "average_duration": 245.8,
      "success_rate": 97.4,
      "missions_by_type": {
        "pick": 245,
        "place": 238,
        "transport": 52,
        "charging": 7
      }
    },
    {
      "timestamp": "2024-01-02T00:00:00Z",
      "total_missions": 589,
      "completed": 575,
      "failed": 10,
      "cancelled": 4,
      "in_progress": 0,
      "average_duration": 238.2,
      "success_rate": 97.6,
      "missions_by_type": {
        "pick": 268,
        "place": 265,
        "transport": 48,
        "charging": 8
      }
    }
  ],
  "summary": {
    "total_missions": 3847,
    "overall_success_rate": 97.2,
    "peak_missions_per_hour": 42,
    "average_missions_per_day": 549.6
  }
}
```

---

### 4.7 Battery Health

**Path**: `/api/analytics/battery-health`  
**Method**: `GET`  
**Description**: Battery usage patterns, charge cycles, and health indicators across the fleet.

**Query Parameters**:
- **Required**: `site_id`, `from`, `to`
- **Optional**: `robot_id`, `health_threshold` (filter robots below threshold)

**Response Structure**:
```typescript
interface BatteryHealthResponse {
  site_id: string;
  period: {
    from: string;
    to: string;
  };
  data: Array<{
    robot_id: string;
    current_battery_level: number;     // Percentage
    battery_health: number;            // Percentage (capacity vs new)
    total_charge_cycles: number;
    average_charge_duration: number;   // Minutes
    low_battery_incidents: number;
    charging_sessions: Array<{
      timestamp: string;
      duration: number;               // Minutes
      start_level: number;
      end_level: number;
    }>;
    health_status: "excellent" | "good" | "fair" | "poor";
    estimated_replacement_date?: string;
  }>;
  fleet_summary: {
    average_health: number;
    robots_needing_replacement: number;
    total_charging_time: number;      // Hours
  };
}
```

**Example Response**:
```json
{
  "site_id": "site_warehouse_01",
  "period": {
    "from": "2024-01-01T00:00:00Z",
    "to": "2024-01-31T23:59:59Z"
  },
  "data": [
    {
      "robot_id": "BOT001",
      "current_battery_level": 87,
      "battery_health": 92.5,
      "total_charge_cycles": 187,
      "average_charge_duration": 45.2,
      "low_battery_incidents": 3,
      "charging_sessions": [
        {
          "timestamp": "2024-01-30T02:15:00Z",
          "duration": 42,
          "start_level": 12,
          "end_level": 98
        },
        {
          "timestamp": "2024-01-30T14:30:00Z",
          "duration": 38,
          "start_level": 18,
          "end_level": 95
        }
      ],
      "health_status": "excellent"
    },
    {
      "robot_id": "BOT015",
      "current_battery_level": 45,
      "battery_health": 68.3,
      "total_charge_cycles": 342,
      "average_charge_duration": 58.7,
      "low_battery_incidents": 28,
      "charging_sessions": [
        {
          "timestamp": "2024-01-30T08:45:00Z",
          "duration": 65,
          "start_level": 8,
          "end_level": 92
        }
      ],
      "health_status": "poor",
      "estimated_replacement_date": "2024-03-15"
    }
  ],
  "fleet_summary": {
    "average_health": 84.7,
    "robots_needing_replacement": 3,
    "total_charging_time": 287.5
  }
}
```

---

### 4.8 Zone Activity

**Path**: `/api/analytics/zone-activity`  
**Method**: `GET`  
**Description**: Activity heatmap showing robot traffic density and dwell times across warehouse zones.

**Query Parameters**:
- **Required**: `site_id`, `from`, `to`
- **Optional**: `zone_id`, `activity_type` (`traffic`, `dwell`, `picks`)

**Response Structure**:
```typescript
interface ZoneActivityResponse {
  site_id: string;
  period: {
    from: string;
    to: string;
  };
  data: Array<{
    zone_id: string;
    zone_name: string;
    zone_type: "aisle" | "section" | "charging_station" | "staging";
    coordinates: {
      x: number;
      y: number;
      width?: number;
      height?: number;
    };
    metrics: {
      robot_visits: number;
      total_dwell_time: number;      // Minutes
      average_dwell_time: number;     // Minutes
      peak_traffic_hour: string;
      missions_completed: number;
      congestion_score: number;       // 0-100
    };
    intensity: number;                // 0-1 (for heatmap visualization)
    utilization: number;              // Percentage
  }>;
  hotspots: Array<{
    zone_id: string;
    zone_name: string;
    score: number;
    reason: string;
  }>;
}
```

**Example Response**:
```json
{
  "site_id": "site_warehouse_01",
  "period": {
    "from": "2024-01-15T00:00:00Z",
    "to": "2024-01-15T23:59:59Z"
  },
  "data": [
    {
      "zone_id": "aisle_05",
      "zone_name": "Aisle 5",
      "zone_type": "aisle",
      "coordinates": {
        "x": 180.5,
        "y": 120.3,
        "width": 50.0,
        "height": 200.0
      },
      "metrics": {
        "robot_visits": 324,
        "total_dwell_time": 1245.5,
        "average_dwell_time": 3.8,
        "peak_traffic_hour": "14:00",
        "missions_completed": 287,
        "congestion_score": 68.5
      },
      "intensity": 0.85,
      "utilization": 72.3
    },
    {
      "zone_id": "charging_01",
      "zone_name": "Charging Station 1",
      "zone_type": "charging_station",
      "coordinates": {
        "x": 50.2,
        "y": 30.7
      },
      "metrics": {
        "robot_visits": 45,
        "total_dwell_time": 2340.0,
        "average_dwell_time": 52.0,
        "peak_traffic_hour": "03:00",
        "missions_completed": 0,
        "congestion_score": 15.2
      },
      "intensity": 0.35,
      "utilization": 85.7
    }
  ],
  "hotspots": [
    {
      "zone_id": "aisle_05",
      "zone_name": "Aisle 5",
      "score": 92.5,
      "reason": "High traffic and congestion during peak hours"
    },
    {
      "zone_id": "aisle_07",
      "zone_name": "Aisle 7",
      "score": 87.3,
      "reason": "Frequent mislocalisation incidents"
    }
  ]
}
```

---

## 5. Implementation Notes

### Data Sources
- **Uptime**: Calculated from robot health check logs and connectivity events
- **Mislocalisation**: Derived from robot localization error logs and position correction events
- **Error Codes**: Aggregated from robot error logs and diagnostic messages
- **Mission Data**: Sourced from mission execution logs and state transitions
- **Battery Health**: Collected from battery management system telemetry
- **Zone Activity**: Computed from historical robot position tracking data

### Performance Considerations
- All endpoints should support pagination for large datasets (add `limit` and `offset` parameters)
- Implement caching for frequently accessed date ranges
- Consider pre-aggregating historical data for common time periods
- Use database indexes on timestamp and site_id columns

### Future Enhancements
- Export functionality (CSV, Excel, PDF)
- Custom date range presets
- Real-time streaming endpoints using WebSockets
- Predictive analytics and anomaly detection
- Comparative analytics across multiple sites
