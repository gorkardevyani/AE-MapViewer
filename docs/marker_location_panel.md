# Marker Location Panel - Technical Documentation

## Overview
The Marker Location Panel is a feature that displays customer location mappings when a user clicks on a navigation marker on the warehouse map. This allows users to quickly see which customer locations are associated with any given navigation marker.

## Features

### User Experience
1. **Click Marker** - Click on any navigation marker (small light blue dot) on the map
2. **Panel Opens** - A slide-in panel appears showing:
   - Header: `Marker: <MARKER_CODE>`
   - Count of mapped locations
   - Search/filter box
   - List of customer locations with details
3. **Actions**:
   - Search by location code, aisle, or SKU
   - Copy location code to clipboard
   - Zoom to location on map
   - Export filtered results to CSV
4. **Close Panel** - Click X button or click outside the panel

### Visual Feedback
- Selected marker highlighted with blue circle glow
- Panel positioned near click location
- Smooth animations and transitions

## Data Source

### ra_input Excel File Format
The location mappings are uploaded via Excel file (`.xlsx` or `.xls`) with the following structure:

| Column | Description | Example |
|--------|-------------|---------|
| Location (Column 1) | Customer location code | CMS.01, E.02 |
| Marker Code (Column 2) | Navigation marker code | LM0, LM1 |

The system automatically:
- Parses location into `aisle` and `rack` components (e.g., "CMS.01" → aisle: "CMS", rack: "01")
- Handles case-insensitive marker code matching
- Ignores rows with missing data

## API Endpoints

### GET /api/location-mapping
Returns all location mappings.

**Response:**
```json
{
  "mappings": [
    {
      "location": "CMS.01",
      "aisle": "CMS",
      "rack": "01",
      "marker_code": "LM0"
    }
  ],
  "total": 11
}
```

### GET /api/location-mapping/marker/{marker_code}
Returns mappings for a specific marker.

**Response:**
```json
{
  "marker_code": "LM0",
  "mappings": [
    {"location": "CMS.01", "aisle": "CMS", "rack": "01", "marker_code": "LM0"},
    {"location": "CMS.02", "aisle": "CMS", "rack": "02", "marker_code": "LM0"},
    {"location": "CMS.03", "aisle": "CMS", "rack": "03", "marker_code": "LM0"}
  ],
  "total": 3
}
```

### GET /api/location-mapping/stats
Returns statistics about the mappings.

**Response:**
```json
{
  "total_mappings": 11,
  "unique_markers": 7,
  "unique_locations": 11,
  "markers_with_mappings": [
    {"marker_code": "LM0", "count": 3},
    {"marker_code": "LM1", "count": 2}
  ]
}
```

### POST /api/location-mapping/upload
Upload new location mappings from Excel file.

**Request:** Multipart form with `file` field containing Excel file

**Response:**
```json
{
  "success": true,
  "total_mappings": 11,
  "mappings": [...],
  "message": "Successfully uploaded 11 location mappings"
}
```

### DELETE /api/location-mapping
Clear all location mappings.

## Frontend Components

### MarkerLocationPanel.jsx
Main panel component that displays when a marker is clicked.

**Props:**
| Prop | Type | Description |
|------|------|-------------|
| markerCode | string | The code of the clicked marker |
| position | {x, y} | Screen position for panel placement |
| onClose | function | Callback when panel is closed |
| onHighlightLocation | function | Callback to highlight a location |
| onZoomToLocation | function | Callback to zoom to a location |

### MapCanvas.jsx Updates
- Added `findMarkerAtPosition()` function for marker click detection
- Added state for `selectedMarker` and `markerPanelPosition`
- Visual highlighting for selected marker
- Integration with MarkerLocationPanel component

## Permissions
- All authenticated users can view marker mappings
- Only admin and supervisor roles can upload new mappings
- Export to CSV available to all authenticated users

## Performance Considerations
- Mappings are cached on client-side after first load
- Pagination (10 items per page) for large result sets
- Efficient O(1) lookup by marker code (server-side filtering)
- Virtual scroll support for very large mapping lists (future enhancement)

## Error Handling
- Empty state shown when marker has no mappings
- Error state with retry button on API failures
- Toast notifications for user actions (copy, export)

## File Locations
- Backend: `/app/backend/server.py` (API endpoints)
- Frontend Panel: `/app/frontend/src/components/MarkerLocationPanel.jsx`
- Map Integration: `/app/frontend/src/components/MapCanvas.jsx`
