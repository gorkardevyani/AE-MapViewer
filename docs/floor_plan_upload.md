# Floor Plan Upload Feature Documentation

## Overview
The Map Viewer supports uploading floor plan layout files to display as a background overlay on the warehouse map. This document describes the upload limits and supported file types.

## Upload Limits

| Setting | Value |
|---------|-------|
| Maximum File Size | **50 MB** |
| Timeout | 5 minutes |

## Supported File Types

| Format | Extension | Description |
|--------|-----------|-------------|
| PNG | `.png` | Raster image format |
| JPEG | `.jpg`, `.jpeg` | Raster image format |
| SVG | `.svg` | Scalable vector graphics |
| PDF | `.pdf` | Portable Document Format (rendered at vector quality) |
| DWG | `.dwg` | AutoCAD drawing format |
| DXF | `.dxf` | Drawing Exchange Format |
| JSON | `.json` | JSON-based floor plan data |

## Error Messages

- **File too large**: "File too large. The maximum allowed size is 50 MB."
- **Invalid file type**: "Invalid file type. Only PNG, JPG, SVG, PDF, DWG, DXF, JSON allowed."

## Frontend Implementation

The upload limit is enforced in two places:

1. **Client-side validation** (`FloorPlanSettings.jsx`):
   - Validates file size before upload
   - Shows immediate error message if file exceeds 50 MB
   - Accepts files with extensions: `.png`, `.jpg`, `.jpeg`, `.svg`, `.pdf`, `.dwg`, `.dxf`, `.json`

2. **Server-side validation** (`server.py`):
   - Validates file size after receiving
   - Returns HTTP 400 with error message if file exceeds limit

## Upload Progress

For large files (>10 MB), the system:
- Shows an informational toast message about upload progress
- Displays upload percentage in the save button
- Uses extended timeout (5 minutes) to accommodate large files

## Browser Compatibility

Tested and verified on:
- Google Chrome (latest)
- Safari (latest)
- Microsoft Edge (latest)

## API Endpoint

```
POST /api/floor-plan/upload
Content-Type: multipart/form-data
Authorization: Bearer <token>

Request Body:
- file: The floor plan file (binary)

Response (200 OK):
{
  "image_url": "/uploads/<filename>",
  "filename": "<uuid>.<ext>",
  "original_filename": "<original_name>",
  "file_size_mb": <size_in_mb>
}

Response (400 Bad Request):
{
  "detail": "File too large. The maximum allowed size is 50 MB."
}
```

## Testing

Run the upload limit tests:

```bash
python /app/backend/tests/test_floor_plan_upload_limit.py
```

Test cases:
1. 1 MB file - Should succeed
2. 25 MB file - Should succeed
3. 45 MB file - Should succeed
4. 51 MB file - Should be rejected with error message

## Changelog

- **v2.1.0**: Increased upload limit from 30 MB to 50 MB
- **v2.1.0**: Added support for DWG, DXF, and JSON file types
- **v2.1.0**: Added upload progress indicator for large files
- **v2.1.0**: Extended upload timeout to 5 minutes
