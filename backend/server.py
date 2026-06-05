from fastapi import FastAPI, APIRouter, HTTPException, Depends, status, UploadFile, File, WebSocket, WebSocketDisconnect
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import datetime, timedelta, timezone
from pathlib import Path
from jose import JWTError, jwt
from passlib.context import CryptContext
import os
import logging
import asyncio
import random
import json
import math
import shutil
import uuid

# Kafka imports
from kafka_config import get_config, reload_config, AppConfig
from kafka_service import get_kafka_service, init_kafka_service, shutdown_kafka_service, RobotStatus
from websocket_manager import get_ws_manager, init_ws_manager, shutdown_ws_manager
from navigation_service import (
    get_navigation_service, init_navigation_service, shutdown_navigation_service,
    NavigationEvent, RobotPathInfo
)

ROOT_DIR = Path(__file__).parent

# Load environment variables
from dotenv import load_dotenv
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# JWT Configuration
SECRET_KEY = os.getenv('SECRET_KEY', 'your-secret-key-change-in-production')
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 480

# Password hashing
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
security = HTTPBearer()

# Create the main app
app = FastAPI(title="GreyOrange Robot Fleet Manager")

# Create API router
api_router = APIRouter(prefix="/api")
# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
# Mount static files for uploads
uploads_dir = Path("/app/frontend/public/uploads")
# Fallback to local path if /app doesn't exist (local development)
if not uploads_dir.exists():
    uploads_dir = ROOT_DIR.parent / "frontend" / "public" / "uploads"
    
# Create uploads directory if it doesn't exist
uploads_dir.mkdir(parents=True, exist_ok=True)

# Mount the static files directory
try:
    app.mount("/uploads", StaticFiles(directory=str(uploads_dir)), name="uploads")
    logger.info(f"Mounted static files from: {uploads_dir}")
except Exception as e:
    logger.warning(f"Failed to mount static files from {uploads_dir}: {e}")



# ========================================
# Models
# ========================================

class LoginRequest(BaseModel):
    username: str
    password: str

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: Dict[str, Any]

class Robot(BaseModel):
    robot_id: str
    name: str
    status: str  # busy, idle, error, disconnected
    battery: int
    position: Dict[str, float]  # {x, y}
    current_location: str
    last_updated: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class SystemStatus(BaseModel):
    status: str
    shift_time: str
    security: str
    active_robots: int
    total_robots: int

# ========================================
# In-Memory Storage (MVP - will move to MongoDB later)
# ========================================

# Default users configuration (will be synced to MongoDB on startup)
DEFAULT_USERS = [
    {"username": "admin", "password": "admin123", "role": "admin"},
    {"username": "supervisor", "password": "super123", "role": "supervisor"},
    {"username": "operator", "password": "operator123", "role": "operator"},
    {"username": "dev", "password": "dev123", "role": "dev"}
]

# Global storage for robots and map
ROBOTS_STORAGE: Dict[str, Dict] = {}
MAP_DATA: Dict = {}
GRAPH: Dict[str, List[str]] = {}  # Adjacency list for pathfinding
MARKER_POSITIONS: Dict[str, Dict[str, float]] = {}  # marker_code -> {x, y}
LOCATION_MAPPING: List[Dict] = []  # Location to marker mapping

# Timeline feature - background task for storing snapshots
TIMELINE_SNAPSHOT_TASK = None

# ========================================
# Authentication Helpers
# ========================================

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    token = credentials.credentials
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise HTTPException(status_code=401, detail="Invalid authentication credentials")
        return username
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid authentication credentials")

def verify_token(token: str) -> str:
    """Verify JWT token and return username. Used for WebSocket connections."""
    if not token:
        return None
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            logger.debug("Token decoded but no 'sub' claim found")
            return None
        logger.debug(f"Token verified for user: {username}")
        return username
    except JWTError as e:
        logger.debug(f"JWT verification failed: {e}")
        return None

async def initialize_default_users():
    """Ensure all default users exist in MongoDB"""
    try:
        for user_data in DEFAULT_USERS:
            # Check if user already exists
            existing_user = await db.users.find_one({"username": user_data["username"]}, {"_id": 0})
            
            if not existing_user:
                # Create new user
                new_user = {
                    "username": user_data["username"],
                    "hashed_password": hash_password(user_data["password"]),
                    "role": user_data["role"],
                    "created_at": datetime.now(timezone.utc)
                }
                await db.users.insert_one(new_user)
                logger.info(f"Created default user: {user_data['username']}")
            else:
                # Optionally update password and role if they've changed
                # For now, we'll just ensure the user exists
                logger.info(f"Default user already exists: {user_data['username']}")
        
        logger.info("Default users initialization complete")
    except Exception as e:
        logger.error(f"Error initializing default users: {e}")

# ========================================
# Map and Graph Initialization
# ========================================

def load_map_data():
    """Load map.json and build navigation graph"""
    global MAP_DATA, GRAPH, MARKER_POSITIONS
    
    # Try multiple possible locations for map.json
    possible_paths = [
        ROOT_DIR.parent / "frontend" / "public" / "map.json",  # ../frontend/public/map.json
        Path("/app/frontend/public/map.json"),  # Docker path
        Path("./frontend/public/map.json"),  # Relative to current directory
    ]
    
    logger.info(f"Searching for map.json in {len(possible_paths)} locations...")
    
    map_file = None
    for path in possible_paths:
        logger.debug(f"  Checking: {path}")
        if path.exists():
            map_file = path
            logger.info(f"✓ Found map.json at: {map_file}")
            break
    
    if not map_file:
        logger.error(f"✗ map.json not found in any of the expected locations:")
        for p in possible_paths:
            logger.error(f"    - {p}")
        return
    
    try:
        with open(map_file, 'r') as f:
            MAP_DATA = json.load(f)
        logger.info(f"✓ Loaded map.json successfully")
    except Exception as e:
        logger.error(f"✗ Error loading map.json: {e}")
        return
    
    # Build marker positions dictionary
    markers = MAP_DATA.get('markers', [])
    for marker in markers:
        code = marker['code']
        x = marker['markInfos'][0]['x']
        y = marker['markInfos'][0]['y']
        MARKER_POSITIONS[code] = {'x': x, 'y': y}
    
    # Build adjacency graph from paths
    GRAPH.clear()
    paths = MAP_DATA.get('paths', [])
    for path in paths:
        start = path['startMarkerCode']
        end = path['endMarkerCode']
        
        if start not in GRAPH:
            GRAPH[start] = []
        if end not in GRAPH:
            GRAPH[end] = []
        
        # Bidirectional edges
        if end not in GRAPH[start]:
            GRAPH[start].append(end)
        if start not in GRAPH[end]:
            GRAPH[end].append(start)
    
    logger.info(f"✓ Loaded map with {len(markers)} markers and {len(paths)} paths")
    logger.info(f"✓ Graph has {len(GRAPH)} nodes")

# ========================================
# Robot Simulation
# ========================================

def find_path_bfs(start: str, end: str) -> List[str]:
    """BFS pathfinding on graph"""
    if start == end:
        return [start]
    
    if start not in GRAPH or end not in GRAPH:
        return []
    
    visited = {start}
    queue = [(start, [start])]
    
    while queue:
        current, path = queue.pop(0)
        
        for neighbor in GRAPH.get(current, []):
            if neighbor == end:
                return path + [neighbor]
            
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append((neighbor, path + [neighbor]))
    
    return []  # No path found

def initialize_robots():
    """Initialize 25 robots with random positions on markers"""
    global ROBOTS_STORAGE
    
    if not MARKER_POSITIONS:
        logger.warning("No markers available for robot initialization")
        logger.warning(f"MARKER_POSITIONS is empty. Map data loaded: {bool(MAP_DATA)}")
        logger.warning(f"Total markers from MAP_DATA: {len(MAP_DATA.get('markers', [])) if MAP_DATA else 0}")
        return
    
    marker_codes = list(MARKER_POSITIONS.keys())
    statuses = ['busy', 'idle', 'error', 'disconnected']
    
    logger.info(f"Initializing robots with {len(marker_codes)} available marker positions")
    
    for i in range(1, 26):
        robot_id = f"BOT{i:03d}"
        
        # Pick random marker
        marker_code = random.choice(marker_codes)
        pos = MARKER_POSITIONS[marker_code]
        
        # Pick random target for path
        target_marker = random.choice(marker_codes)
        path = find_path_bfs(marker_code, target_marker)
        
        ROBOTS_STORAGE[robot_id] = {
            'robot_id': robot_id,
            'name': f'Robot {i}',
            'status': random.choice(statuses),
            'battery': random.randint(40, 100),
            'position': {'x': pos['x'], 'y': pos['y']},
            'current_location': marker_code,
            'target_marker': target_marker,
            'path': path,
            'path_index': 0,
            'last_updated': datetime.now(timezone.utc).isoformat()
        }
    
    logger.info(f"✓ Initialized {len(ROBOTS_STORAGE)} robots successfully")

async def simulate_robot_movement():
    """Background task to simulate robot movement"""
    while True:
        try:
            await asyncio.sleep(2)  # Update every 2 seconds
            
            for robot_id, robot in ROBOTS_STORAGE.items():
                # Only move busy robots
                if robot['status'] != 'busy':
                    continue
                
                # Move along path
                path = robot.get('path', [])
                if not path:
                    # Assign new target
                    current = robot['current_location']
                    target = random.choice(list(MARKER_POSITIONS.keys()))
                    path = find_path_bfs(current, target)
                    robot['path'] = path
                    robot['path_index'] = 0
                    robot['target_marker'] = target
                
                path_index = robot.get('path_index', 0)
                if path_index < len(path):
                    marker_code = path[path_index]
                    if marker_code in MARKER_POSITIONS:
                        pos = MARKER_POSITIONS[marker_code]
                        robot['position'] = {'x': pos['x'], 'y': pos['y']}
                        robot['current_location'] = marker_code
                        robot['path_index'] = path_index + 1
                        robot['last_updated'] = datetime.now(timezone.utc).isoformat()
                else:
                    # Reached end, pick new target
                    current = robot['current_location']
                    target = random.choice(list(MARKER_POSITIONS.keys()))
                    path = find_path_bfs(current, target)
                    robot['path'] = path
                    robot['path_index'] = 0
                    robot['target_marker'] = target
                
                # Slowly drain battery
                if robot['battery'] > 0 and random.random() < 0.1:
                    robot['battery'] = max(0, robot['battery'] - 1)
        
        except Exception as e:
            logger.error(f"Error in robot simulation: {e}")

# ========================================
# Robot Data Helper Functions
# ========================================

def get_robot_data_source():
    """
    Get robots from Kafka service merged with navigation data if available, 
    otherwise fall back to simulated robots.
    
    Returns:
        tuple: (robots_list, data_source)
        - robots_list: List of robot dicts
        - data_source: "kafka" or "simulation"
    """
    config = get_config()
    
    # Try to get data from Kafka service
    if config.features.kafka_enabled:
        try:
            kafka_service = get_kafka_service()
            kafka_robots = kafka_service.get_robot_statuses()
            
            # If Kafka has robot data, use it
            if kafka_robots and len(kafka_robots) > 0:
                logger.info(f"Using {len(kafka_robots)} robots from Kafka (will merge with navigation data)")
                
                # Get navigation data to fill in actual positions
                nav_service = get_navigation_service()
                all_paths = nav_service.get_all_paths()
                
                # Create a map of bot_id -> navigation info for quick lookups
                nav_map = {}
                for path_info in all_paths:
                    if path_info:
                        nav_map[path_info.bot_id] = path_info
                
                logger.info(f"Got navigation data for {len(nav_map)} robots")
                
                # Convert Kafka RobotStatus objects to dict format, merging with navigation data
                robots_list = []
                for kafka_robot in kafka_robots:
                    # Get navigation data for this robot if available
                    nav_data = nav_map.get(kafka_robot.robot_id)
                    
                    # Use navigation location if available, otherwise use Kafka position
                    if nav_data and nav_data.location:
                        pos_x = nav_data.location.x
                        pos_y = nav_data.location.y
                        position_source = "navigation"
                        logger.debug(f"Using navigation location for {kafka_robot.robot_id}: ({pos_x}, {pos_y})")
                    else:
                        pos_x = kafka_robot.position_x
                        pos_y = kafka_robot.position_y
                        position_source = "kafka"
                    
                    # Skip robots with invalid positions (0,0) from both sources
                    if pos_x == 0 and pos_y == 0:
                        logger.debug(f"Skipping robot {kafka_robot.robot_id} with position (0,0) from {position_source}")
                        continue
                    
                    robot_dict = {
                        'robot_id': kafka_robot.robot_id,
                        'name': kafka_robot.robot_id,  # Use robot_id as name
                        'status': kafka_robot.state.lower(),  # Convert state to status (e.g., WORKING -> working)
                        'battery': kafka_robot.battery_level,
                        'position': {
                            'x': pos_x,
                            'y': pos_y
                        },
                        'current_location': nav_data.current_marker if nav_data else '',
                        'last_updated': kafka_robot.last_updated or datetime.now(timezone.utc).isoformat(),
                        'current_task': kafka_robot.current_task,
                        'is_connected': kafka_robot.is_connected,
                        'error': kafka_robot.error,
                        'position_source': position_source
                    }
                    robots_list.append(robot_dict)
                
                # If we have valid Kafka robots (with positions from navigation or Kafka), use them
                if robots_list:
                    logger.info(f"Using {len(robots_list)} valid Kafka robots (merged with navigation data)")
                    return robots_list, "kafka"
                else:
                    logger.info("All Kafka robots had invalid positions even with navigation data, falling back to simulation")
        except Exception as e:
            logger.warning(f"Error fetching from Kafka service: {e}. Falling back to simulation.")
    
    # Fallback to simulated robots
    num_robots = len(ROBOTS_STORAGE)
    if num_robots == 0:
        logger.warning("No robots available - neither Kafka nor simulation")
    else:
        logger.info(f"Using {num_robots} simulated robots (Kafka unavailable or no valid data)")
    
    robots_list = list(ROBOTS_STORAGE.values())
    return robots_list, "simulation"


# ========================================
# API Endpoints
# ========================================

@api_router.post("/auth/login", response_model=TokenResponse)
async def login(credentials: LoginRequest):
    """Authenticate user and return JWT token - MongoDB-based authentication"""
    # Query MongoDB for user
    user = await db.users.find_one({"username": credentials.username}, {"_id": 0})
    
    if not user or not verify_password(credentials.password, user['hashed_password']):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password"
        )
    
    access_token = create_access_token(data={"sub": user['username'], "role": user['role']})
    
    return TokenResponse(
        access_token=access_token,
        user={
            "username": user['username'],
            "role": user['role']
        }
    )

@api_router.get("/robots")
async def get_robots(current_user: str = Depends(get_current_user)):
    """Get all robots - from Kafka if available, otherwise from simulation"""
    robots, data_source = get_robot_data_source()
    print(data_source)
    return {
        "robots": robots,
        "data_source": data_source,
        "total": len(robots)
    }

@api_router.get("/system-status")
async def get_system_status(current_user: str = Depends(get_current_user)):
    """Get system status - uses robots from Kafka or simulation"""
    robots, data_source = get_robot_data_source()
    
    # Count active robots based on status
    active_count = sum(1 for r in robots if r.get('status') in ['busy', 'idle', 'working', 'free'])
    
    return {
        "status": "Operational",
        "shift_time": "01:02 - 00:59",
        "security": "Disabled",
        "active_robots": active_count,
        "total_robots": len(robots),
        "data_source": data_source
    }

@api_router.get("/robots/aisle-distribution")
async def get_robots_by_aisle(current_user: str = Depends(get_current_user)):
    """Get count of robots per aisle based on their current marker position - uses Kafka or simulation"""
    global LOCATION_MAPPING
    
    robots, data_source = get_robot_data_source()
    
    if not LOCATION_MAPPING or not robots:
        return {
            "aisle_counts": {},
            "total_robots": 0,
            "unmapped_robots": 0,
            "data_source": data_source
        }
    
    # Create a mapping from marker_code to aisles
    marker_to_aisles = {}
    for mapping in LOCATION_MAPPING:
        marker_code = mapping['marker_code']
        aisle = mapping['aisle']
        if marker_code not in marker_to_aisles:
            marker_to_aisles[marker_code] = set()
        marker_to_aisles[marker_code].add(aisle)
    
    # Count robots per aisle
    aisle_counts = {}
    unmapped_count = 0
    
    for robot in robots:
        current_location = robot.get('current_location', '')
        
        # Current location is stored as marker code
        # Format: "modify_dbs1_P_1078" or just "1078"
        marker_code = None
        
        # Extract the numeric part from the location string
        # Try different formats
        if '_' in current_location:
            # Format: "modify_dbs1_P_1078" -> extract "1078"
            parts = current_location.split('_')
            for part in reversed(parts):
                if part.isdigit() or (part and part[0].isdigit()):
                    potential_marker = part.lstrip('P')  # Remove 'P' prefix if exists
                    if potential_marker in marker_to_aisles:
                        marker_code = potential_marker
                        break
        elif current_location.isdigit():
            # Format: "1078"
            if current_location in marker_to_aisles:
                marker_code = current_location
        
        # If still no match, try direct lookup
        if not marker_code and current_location in marker_to_aisles:
            marker_code = current_location
        
        if marker_code and marker_code in marker_to_aisles:
            # Get all aisles for this marker
            aisles = marker_to_aisles[marker_code]
            # For counting, we'll count the robot in the first aisle found
            # (to avoid double counting when multiple locations map to same marker)
            first_aisle = list(aisles)[0]
            aisle_counts[first_aisle] = aisle_counts.get(first_aisle, 0) + 1
        else:
            unmapped_count += 1
    
    # Sort aisles alphabetically
    sorted_aisle_counts = dict(sorted(aisle_counts.items()))
    
    return {
        "aisle_counts": sorted_aisle_counts,
        "total_robots": len(robots),
        "unmapped_robots": unmapped_count,
        "mapped_robots": len(robots) - unmapped_count,
        "data_source": data_source
    }

@api_router.get("/map-data")
async def get_map_data(current_user: str = Depends(get_current_user)):
    """Get warehouse map data"""
    return MAP_DATA

@api_router.get("/debug/initialization-status")
async def get_initialization_status(current_user: str = Depends(get_current_user)):
    """Debug endpoint to check initialization status"""
    config = get_config()
    kafka_service = get_kafka_service()
    
    return {
        "status": "ok",
        "initialization": {
            "map_loaded": bool(MAP_DATA),
            "map_markers_count": len(MAP_DATA.get('markers', [])) if MAP_DATA else 0,
            "marker_positions_count": len(MARKER_POSITIONS),
            "simulated_robots_count": len(ROBOTS_STORAGE),
            "graph_nodes_count": len(GRAPH)
        },
        "kafka": {
            "enabled": config.features.kafka_enabled,
            "connected": kafka_service.is_connected() if kafka_service else False,
            "kafka_robots_count": len(kafka_service.get_robot_statuses()) if kafka_service else 0
        },
        "data_source": get_robot_data_source()[1],
        "robots": {
            "total": len(get_robot_data_source()[0]),
            "with_valid_positions": len([r for r in get_robot_data_source()[0] if r.get('position', {}).get('x', 0) != 0 or r.get('position', {}).get('y', 0) != 0])
        }
    }

@api_router.get("/analytics/uptime")
async def get_uptime_analytics(current_user: str = Depends(get_current_user)):
    """Get site uptime analytics"""
    import datetime
    now = datetime.datetime.now()
    
    # Generate mock uptime data for last 24 time periods
    data = []
    for i in range(24):
        time = (now - datetime.timedelta(hours=23-i)).strftime("%H:%M")
        uptime = 98.5 + random.uniform(-1.5, 1.5)
        data.append({
            "time": time,
            "uptime": round(min(100, max(95, uptime)), 2)
        })
    
    return {"data": data}

@api_router.get("/analytics/mislocalisation")
async def get_mislocalisation_analytics(current_user: str = Depends(get_current_user)):
    """Get mislocalisation analytics by aisle"""
    aisles = [f"Aisle {i}" for i in range(1, 13)]
    
    data = []
    for aisle in aisles:
        count = random.randint(20, 100)
        data.append({
            "aisle": aisle,
            "count": count
        })
    
    return {"data": data}

@api_router.get("/analytics/errors")
async def get_error_analytics(current_user: str = Depends(get_current_user)):
    """Get error code frequency analytics"""
    errors = [
        {"error_code": "ERR_NAV_001", "description": "Navigation path blocked", "count": random.randint(120, 200)},
        {"error_code": "ERR_LOC_002", "description": "Localisation failure", "count": random.randint(80, 150)},
        {"error_code": "ERR_BAT_003", "description": "Battery critically low", "count": random.randint(50, 120)},
        {"error_code": "ERR_COM_004", "description": "Communication timeout", "count": random.randint(40, 100)},
        {"error_code": "ERR_SEN_005", "description": "Sensor malfunction", "count": random.randint(30, 80)},
        {"error_code": "ERR_MOT_006", "description": "Motor overheating", "count": random.randint(20, 60)},
        {"error_code": "ERR_OBS_007", "description": "Obstacle detected", "count": random.randint(15, 50)},
    ]
    
    # Sort by count descending
    errors.sort(key=lambda x: x['count'], reverse=True)
    
    return {"data": errors}

@api_router.get("/heatmap/pick-activity")
async def get_pick_heatmap(
    date_range: str = "last_week",
    current_user: str = Depends(get_current_user)
):
    """Get pick activity heatmap data"""
    # Generate mock pick activity data for markers
    # In production, this would query historical pick events from database
    
    if not MARKER_POSITIONS:
        return {"data": [], "date_range": date_range}
    
    heatmap_data = []
    marker_codes = list(MARKER_POSITIONS.keys())
    
    # Generate pick activity for ~30% of markers (simulate cabinets/bins)
    num_pick_locations = int(len(marker_codes) * 0.3)
    pick_locations = random.sample(marker_codes, num_pick_locations)
    
    for marker_code in pick_locations:
        pos = MARKER_POSITIONS[marker_code]
        # Generate pick count based on random distribution
        pick_count = random.randint(5, 250)
        
        heatmap_data.append({
            "marker_code": marker_code,
            "x": pos['x'],
            "y": pos['y'],
            "pick_count": pick_count,
            "intensity": min(1.0, pick_count / 200.0)  # Normalize to 0-1
        })
    
    return {
        "data": heatmap_data,
        "date_range": date_range,
        "total_picks": sum(item['pick_count'] for item in heatmap_data),
        "locations_count": len(heatmap_data)
    }

@api_router.get("/heatmap/travel")
async def get_travel_heatmap(
    date_range: str = "last_week",
    current_user: str = Depends(get_current_user)
):
    """Get historical bot travel heatmap data from timeline snapshots"""
    
    # Define time range based on date_range parameter
    now = datetime.now(timezone.utc)
    if date_range == "last_day":
        start_time = now - timedelta(days=1)
        max_samples = 5000
    elif date_range == "last_week":
        start_time = now - timedelta(days=7)
        max_samples = 15000
    elif date_range == "last_month":
        start_time = now - timedelta(days=30)
        max_samples = 30000
    elif date_range == "last_quarter":
        start_time = now - timedelta(days=90)
        max_samples = 50000
    else:
        start_time = now - timedelta(days=7)
        max_samples = 15000
    
    historical_samples = []
    
    try:
        # Query robot_snapshots collection for real timeline data
        # We only have 24 hours of data due to TTL, so adjust timeframe
        actual_start_time = max(start_time, now - timedelta(hours=24))
        
        snapshots = await db.robot_snapshots.find(
            {
                "timestamp": {
                    "$gte": actual_start_time,
                    "$lte": now
                }
            },
            {"_id": 0}
        ).sort("timestamp", 1).to_list(None)
        
        # Extract positions from snapshots
        for snapshot in snapshots:
            timestamp = int(snapshot["timestamp"].timestamp())
            for robot in snapshot.get("robots", []):
                historical_samples.append({
                    "t": timestamp,
                    "x": robot["x"],
                    "y": robot["y"],
                    "robot_id": robot["robot_id"]
                })
                
                # Limit total samples for performance
                if len(historical_samples) >= max_samples:
                    break
            
            if len(historical_samples) >= max_samples:
                break
        
        # If we have insufficient real data (less than 24h), supplement with simulation
        if len(historical_samples) < 1000 and MAP_DATA and MARKER_POSITIONS:
            logger.info(f"Supplementing travel heatmap with simulated data (only {len(historical_samples)} real samples)")
            
            paths = MAP_DATA.get('paths', [])
            markers = MAP_DATA.get('markers', [])
            marker_lookup = {m['code']: m['markInfos'][0] for m in markers}
            robot_ids = [f"BOT{str(i).zfill(3)}" for i in range(1, 26)]
            
            remaining_samples = min(max_samples - len(historical_samples), 10000)
            
            for i in range(remaining_samples):
                path = random.choice(paths)
                start_marker = path.get('startMarkerCode')
                end_marker = path.get('endMarkerCode')
                
                if start_marker not in marker_lookup or end_marker not in marker_lookup:
                    continue
                
                start_pos = marker_lookup[start_marker]
                end_pos = marker_lookup[end_marker]
                
                t = random.random()
                x = start_pos['x'] + t * (end_pos['x'] - start_pos['x'])
                y = start_pos['y'] + t * (end_pos['y'] - start_pos['y'])
                
                noise_x = random.gauss(0, 0.1)
                noise_y = random.gauss(0, 0.1)
                
                time_offset = random.random() * (now - start_time).total_seconds()
                timestamp = int((start_time + timedelta(seconds=time_offset)).timestamp())
                
                historical_samples.append({
                    "t": timestamp,
                    "x": x + noise_x,
                    "y": y + noise_y,
                    "robot_id": random.choice(robot_ids)
                })
        
        # Sort by timestamp
        historical_samples.sort(key=lambda s: s['t'])
        
    except Exception as e:
        logger.error(f"Error fetching travel heatmap data: {e}")
        # Fallback to empty if query fails
        historical_samples = []
    
    return {
        "samples": historical_samples,
        "date_range": date_range,
        "start_time": int(start_time.timestamp()),
        "end_time": int(now.timestamp()),
        "total_samples": len(historical_samples),
        "data_source": "real_timeline" if len(historical_samples) > 1000 else "mixed"
    }

@api_router.get("/heatmap/cabinet-details/{marker_code}")
async def get_cabinet_details(
    marker_code: str,
    current_user: str = Depends(get_current_user)
):
    """Get detailed SKU information for a specific cabinet/bin"""
    # In production, this would query actual SKU data from database
    
    # Generate mock top 5 SKUs
    sku_prefixes = ["SKU", "PROD", "ITEM", "WH"]
    top_skus = []
    
    for i in range(5):
        sku_id = f"{random.choice(sku_prefixes)}-{random.randint(1000, 9999)}"
        pick_count = random.randint(20, 80)
        top_skus.append({
            "sku_id": sku_id,
            "description": f"Product {sku_id}",
            "pick_count": pick_count,
            "category": random.choice(["Electronics", "Apparel", "Food", "Hardware", "Books"])
        })
    
    # Sort by pick count
    top_skus.sort(key=lambda x: x['pick_count'], reverse=True)
    
    return {
        "marker_code": marker_code,
        "location": MARKER_POSITIONS.get(marker_code, {"x": 0, "y": 0}),
        "top_skus": top_skus,
        "total_picks": sum(sku['pick_count'] for sku in top_skus)
    }

@api_router.post("/floor-plan/upload")
async def upload_floor_plan(
    file: UploadFile = File(...),
    current_user: str = Depends(get_current_user)
):
    """Upload floor plan image (supports PNG, JPG, SVG, PDF, DWG, DXF, JSON up to 50MB)"""
    # Validate file type
    allowed_extensions = {'.png', '.jpg', '.jpeg', '.svg', '.pdf', '.dwg', '.dxf', '.json'}
    file_ext = Path(file.filename).suffix.lower()
    
    if file_ext not in allowed_extensions:
        raise HTTPException(status_code=400, detail="Invalid file type. Only PNG, JPG, SVG, PDF, DWG, DXF, JSON allowed.")
    
    # Read file content in chunks for large files
    file_content = b""
    max_size_bytes = 50 * 1024 * 1024  # 50 MB
    chunk_size = 1024 * 1024  # 1 MB chunks
    
    try:
        while True:
            chunk = await file.read(chunk_size)
            if not chunk:
                break
            file_content += chunk
            
            # Check size limit while reading
            if len(file_content) > max_size_bytes:
                raise HTTPException(status_code=400, detail="File too large. The maximum allowed size is 50 MB.")
        
        file_size_mb = len(file_content) / (1024 * 1024)
        logger.info(f"Uploading floor plan: {file.filename} ({file_size_mb:.2f}MB)")
    except HTTPException:
        # Re-raise HTTP exceptions
        raise
    except Exception as e:
        logger.error(f"Error reading file: {e}")
        raise HTTPException(status_code=500, detail="Failed to read file")
    
    # Create uploads directory if not exists
    # Use same path resolution as static file mount
    uploads_dir = Path("/app/frontend/public/uploads")
    if not uploads_dir.exists():
        uploads_dir = ROOT_DIR.parent / "frontend" / "public" / "uploads"
    
    uploads_dir.mkdir(parents=True, exist_ok=True)
    
    # Save file directly (including PDFs - will be rendered on frontend)
    unique_filename = f"{uuid.uuid4()}{file_ext}"
    file_path = uploads_dir / unique_filename
    
    try:
        with open(file_path, "wb") as buffer:
            buffer.write(file_content)
        logger.info(f"File saved: {unique_filename} ({file_size_mb:.2f}MB)")
    except Exception as e:
        logger.error(f"Error saving file: {e}")
        raise HTTPException(status_code=500, detail="Failed to save file")
    
    # Return URL path
    image_url = f"/uploads/{unique_filename}"
    
    return {
        "image_url": image_url,
        "filename": unique_filename,
        "original_filename": file.filename,
        "file_size_mb": round(file_size_mb, 2)
    }

# ========================================
# Floor Plan Configuration (Shared Storage)
# ========================================

class FloorPlanConfigModel(BaseModel):
    """Floor plan configuration model"""
    imageUrl: str
    scale: float = 10.0
    originX: float = 0.0
    originY: float = 0.0
    opacity: float = 0.5


@api_router.post("/floor-plan/config")
async def save_floor_plan_config(
    config: FloorPlanConfigModel,
    current_user: str = Depends(get_current_user)
):
    """
    Save floor plan configuration to MongoDB (shared across all users).
    Only admins and supervisors can save configurations.
    """
    # Check user role
    user = await db.users.find_one({"username": current_user}, {"_id": 0})
    if not user or user.get("role") not in ["admin", "supervisor"]:
        raise HTTPException(status_code=403, detail="Only admins and supervisors can save floor plan configuration")
    
    # Save/update the configuration (use upsert to ensure only one config exists)
    config_data = {
        "imageUrl": config.imageUrl,
        "scale": config.scale,
        "originX": config.originX,
        "originY": config.originY,
        "opacity": config.opacity,
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "updatedBy": current_user
    }
    
    await db.floor_plan_config.update_one(
        {"_id": "global_floor_plan"},
        {"$set": config_data},
        upsert=True
    )
    
    logger.info(f"Floor plan config saved by {current_user}")
    
    return {
        "success": True,
        "message": "Floor plan configuration saved successfully",
        "config": config_data
    }


@api_router.get("/floor-plan/config")
async def get_floor_plan_config(current_user: str = Depends(get_current_user)):
    """
    Get the current floor plan configuration (shared across all users).
    """
    config = await db.floor_plan_config.find_one(
        {"_id": "global_floor_plan"},
        {"_id": 0}
    )
    
    if not config:
        return {
            "config": None,
            "message": "No floor plan configured"
        }
    
    return {
        "config": config,
        "message": "Floor plan configuration retrieved"
    }


@api_router.delete("/floor-plan/config")
async def delete_floor_plan_config(current_user: str = Depends(get_current_user)):
    """
    Delete the floor plan configuration.
    Only admins and supervisors can delete configurations.
    """
    # Check user role
    user = await db.users.find_one({"username": current_user}, {"_id": 0})
    if not user or user.get("role") not in ["admin", "supervisor"]:
        raise HTTPException(status_code=403, detail="Only admins and supervisors can delete floor plan configuration")
    
    result = await db.floor_plan_config.delete_one({"_id": "global_floor_plan"})
    
    if result.deleted_count == 0:
        return {
            "success": False,
            "message": "No floor plan configuration found"
        }
    
    logger.info(f"Floor plan config deleted by {current_user}")
    
    return {
        "success": True,
        "message": "Floor plan configuration deleted"
    }
@api_router.post("/location-mapping/upload")
async def upload_location_mapping(
    file: UploadFile = File(...),
    current_user: str = Depends(get_current_user)
):
    """Upload location to marker mapping Excel file"""
    import pandas as pd
    
    # Validate file type
    allowed_extensions = {'.xlsx', '.xls'}
    file_ext = Path(file.filename).suffix.lower()
    
    if file_ext not in allowed_extensions:
        raise HTTPException(status_code=400, detail="Invalid file type. Only Excel files (.xlsx, .xls) allowed.")
    
    try:
        # Read Excel file
        contents = await file.read()
        df = pd.read_excel(contents, engine='openpyxl' if file_ext == '.xlsx' else 'xlrd')
        
        # Validate columns
        if len(df.columns) < 2:
            raise HTTPException(status_code=400, detail="Excel file must have at least 2 columns (Location, Marker Code)")
        
        # Use first two columns regardless of header names
        df = df.iloc[:, :2]
        df.columns = ['location', 'marker_code']
        
        # Remove rows with missing values
        df = df.dropna()
        
        # Convert to dict format
        mappings = []
        for _, row in df.iterrows():
            location = str(row['location']).strip()
            marker_code = str(row['marker_code']).strip()
            
            # Parse location into aisle and rack
            if '.' in location:
                parts = location.split('.', 1)
                aisle = parts[0]
                rack = parts[1] if len(parts) > 1 else ''
            else:
                aisle = location
                rack = ''
            
            mappings.append({
                'location': location,
                'aisle': aisle,
                'rack': rack,
                'marker_code': marker_code
            })
        
        # Store in database or in-memory (for now, we'll use in-memory storage)
        # In production, you would save this to MongoDB
        global LOCATION_MAPPING
        LOCATION_MAPPING = mappings
        
        return {
            "success": True,
            "total_mappings": len(mappings),
            "mappings": mappings,
            "message": f"Successfully uploaded {len(mappings)} location mappings"
        }
        
    except Exception as e:
        logger.error(f"Error processing Excel file: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to process Excel file: {str(e)}")

@api_router.get("/location-mapping")
async def get_location_mapping(
    current_user: str = Depends(get_current_user)
):
    """Get current location to marker mappings"""
    global LOCATION_MAPPING
    if not LOCATION_MAPPING:
        return {
            "mappings": [],
            "total": 0
        }
    
    return {
        "mappings": LOCATION_MAPPING,
        "total": len(LOCATION_MAPPING)
    }

@api_router.get("/location-mapping/marker/{marker_code}")
async def get_mappings_by_marker(
    marker_code: str,
    current_user: str = Depends(get_current_user)
):
    """Get all customer locations mapped to a specific navigation marker"""
    global LOCATION_MAPPING
    
    # Case-insensitive matching
    marker_code_lower = marker_code.lower().strip()
    
    # Filter mappings for this marker
    marker_mappings = [
        m for m in LOCATION_MAPPING 
        if m.get('marker_code', '').lower().strip() == marker_code_lower
    ]
    
    return {
        "marker_code": marker_code,
        "mappings": marker_mappings,
        "total": len(marker_mappings)
    }

@api_router.get("/location-mapping/stats")
async def get_mapping_stats(
    current_user: str = Depends(get_current_user)
):
    """Get statistics about location mappings"""
    global LOCATION_MAPPING
    
    if not LOCATION_MAPPING:
        return {
            "total_mappings": 0,
            "unique_markers": 0,
            "unique_locations": 0,
            "markers_with_mappings": []
        }
    
    # Calculate stats
    unique_markers = set(m.get('marker_code', '') for m in LOCATION_MAPPING)
    unique_locations = set(m.get('location', '') for m in LOCATION_MAPPING)
    
    # Count mappings per marker
    marker_counts = {}
    for m in LOCATION_MAPPING:
        mc = m.get('marker_code', '')
        marker_counts[mc] = marker_counts.get(mc, 0) + 1
    
    return {
        "total_mappings": len(LOCATION_MAPPING),
        "unique_markers": len(unique_markers),
        "unique_locations": len(unique_locations),
        "markers_with_mappings": [
            {"marker_code": k, "count": v} 
            for k, v in sorted(marker_counts.items(), key=lambda x: -x[1])[:100]
        ]
    }

@api_router.delete("/location-mapping")
async def delete_location_mapping(
    current_user: str = Depends(get_current_user)
):
    """Clear all location mappings"""
    global LOCATION_MAPPING
    LOCATION_MAPPING = []
    
    return {
        "success": True,
        "message": "Location mappings cleared"
    }

# ========================================
# System Telemetry Endpoints (Dev User)
# ========================================

@api_router.get("/telemetry/components")
async def get_telemetry_components(current_user: str = Depends(get_current_user)):
    """Get health status of all system components"""
    import time
    from datetime import datetime, timezone
    
    components = []
    
    # Frontend - Check if serving correctly (static files accessible)
    frontend_status = "healthy"
    frontend_response_time = None
    try:
        import aiohttp
        start = time.time()
        async with aiohttp.ClientSession() as session:
            async with session.get('http://localhost:3000/', timeout=aiohttp.ClientTimeout(total=3)) as resp:
                if resp.status == 200:
                    frontend_response_time = int((time.time() - start) * 1000)
                    frontend_status = "healthy"
                else:
                    frontend_status = "degraded"
    except:
        frontend_status = "unknown"
    
    components.append({
        "id": "frontend",
        "name": "React Frontend",
        "status": frontend_status,
        "dependencies": ["backend_api", "websocket"],
        "external": False,
        "last_check": datetime.now(timezone.utc).isoformat(),
        "response_time": frontend_response_time,
        "error_count": 0 if frontend_status == "healthy" else 1,
        "type": "service"
    })
    
    # Backend API - Real health check via database ping
    try:
        start = time.time()
        await db.command('ping')
        response_time = int((time.time() - start) * 1000)
        components.append({
            "id": "backend_api",
            "name": "FastAPI Backend",
            "status": "healthy",
            "dependencies": ["mongodb", "auth_service"],
            "external": False,
            "last_check": datetime.now(timezone.utc).isoformat(),
            "response_time": response_time,
            "error_count": 0,
            "type": "service"
        })
    except Exception as e:
        components.append({
            "id": "backend_api",
            "name": "FastAPI Backend",
            "status": "down",
            "dependencies": ["mongodb", "auth_service"],
            "external": False,
            "last_check": datetime.now(timezone.utc).isoformat(),
            "response_time": None,
            "error_count": 1,
            "type": "service"
        })
    
    # MongoDB
    try:
        start = time.time()
        await db.command('ping')
        response_time = int((time.time() - start) * 1000)
        components.append({
            "id": "mongodb",
            "name": "MongoDB Database",
            "status": "healthy",
            "dependencies": [],
            "external": False,
            "last_check": datetime.now(timezone.utc).isoformat(),
            "response_time": response_time,
            "error_count": 0,
            "type": "database"
        })
    except Exception as e:
        components.append({
            "id": "mongodb",
            "name": "MongoDB Database",
            "status": "down",
            "dependencies": [],
            "external": False,
            "last_check": datetime.now(timezone.utc).isoformat(),
            "response_time": None,
            "error_count": 1,
            "type": "database"
        })
    
    # WebSocket (Polling Simulation) - Check if backend is responsive
    # Since we're using polling instead of true WebSocket, we check the API responsiveness
    websocket_status = "healthy" if len(ROBOTS_STORAGE) > 0 else "degraded"
    websocket_response_time = 12 if websocket_status == "healthy" else None
    
    components.append({
        "id": "websocket",
        "name": "WebSocket Connection",
        "status": websocket_status,
        "dependencies": ["backend_api"],
        "external": False,
        "last_check": datetime.now(timezone.utc).isoformat(),
        "response_time": websocket_response_time,
        "error_count": 0 if websocket_status == "healthy" else 1,
        "type": "service",
        "metadata": {"type": "polling_simulation"}
    })
    
    # Robot Simulation
    components.append({
        "id": "robot_simulation",
        "name": "Robot Simulation",
        "status": "healthy" if len(ROBOTS_STORAGE) > 0 else "degraded",
        "dependencies": ["mongodb", "websocket"],
        "external": False,
        "last_check": datetime.now(timezone.utc).isoformat(),
        "response_time": 8,
        "error_count": 0,
        "type": "service",
        "metadata": {"active_robots": len(ROBOTS_STORAGE)}
    })
    
    # Timeline Storage
    try:
        snapshot_count = await db.robot_snapshots.count_documents({})
        components.append({
            "id": "timeline_storage",
            "name": "Timeline Snapshot Storage",
            "status": "healthy",
            "dependencies": ["mongodb"],
            "external": False,
            "last_check": datetime.now(timezone.utc).isoformat(),
            "response_time": 12,
            "error_count": 0,
            "type": "service",
            "metadata": {"snapshots_stored": snapshot_count}
        })
    except:
        components.append({
            "id": "timeline_storage",
            "name": "Timeline Snapshot Storage",
            "status": "degraded",
            "dependencies": ["mongodb"],
            "external": False,
            "last_check": datetime.now(timezone.utc).isoformat(),
            "response_time": None,
            "error_count": 1,
            "type": "service"
        })
    
    # Auth Service - Verify user database connectivity and user availability
    auth_status = "healthy"
    auth_response_time = None
    try:
        start = time.time()
        # Check if we can access user collection and have users
        user_count = await db.users.count_documents({})
        auth_response_time = int((time.time() - start) * 1000)
        
        if user_count >= len(DEFAULT_USERS):
            auth_status = "healthy"
        elif user_count > 0:
            auth_status = "degraded"
        else:
            auth_status = "down"
    except:
        auth_status = "down"
        auth_response_time = None
    
    components.append({
        "id": "auth_service",
        "name": "Authentication Service",
        "status": auth_status,
        "dependencies": ["mongodb"],
        "external": False,
        "last_check": datetime.now(timezone.utc).isoformat(),
        "response_time": auth_response_time,
        "error_count": 0 if auth_status == "healthy" else 1,
        "type": "service",
        "metadata": {"storage": "mongodb_unified", "users_count": user_count if 'user_count' in locals() else 0}
    })
    
    # External Dependencies (Placeholders)
    components.append({
        "id": "kafka_consumer",
        "name": "Kafka Consumer (Placeholder)",
        "status": "unknown",
        "dependencies": ["kafka_broker"],
        "external": True,
        "last_check": datetime.now(timezone.utc).isoformat(),
        "response_time": None,
        "error_count": 0,
        "type": "integration",
        "metadata": {"placeholder": True}
    })
    
    components.append({
        "id": "kafka_broker",
        "name": "Kafka Broker (Placeholder)",
        "status": "unknown",
        "dependencies": [],
        "external": True,
        "last_check": datetime.now(timezone.utc).isoformat(),
        "response_time": None,
        "error_count": 0,
        "type": "external",
        "metadata": {"placeholder": True}
    })
    
    components.append({
        "id": "external_api",
        "name": "External REST API (Placeholder)",
        "status": "unknown",
        "dependencies": [],
        "external": True,
        "last_check": datetime.now(timezone.utc).isoformat(),
        "response_time": None,
        "error_count": 0,
        "type": "external",
        "metadata": {"placeholder": True}
    })
    
    return {"components": components}

@api_router.get("/telemetry/health")
async def get_telemetry_health(current_user: str = Depends(get_current_user)):
    """Get overall system health summary"""
    components_data = await get_telemetry_components(current_user)
    components = components_data["components"]
    
    total = len(components)
    healthy = len([c for c in components if c["status"] == "healthy"])
    degraded = len([c for c in components if c["status"] == "degraded"])
    down = len([c for c in components if c["status"] == "down"])
    unknown = len([c for c in components if c["status"] == "unknown"])
    
    return {
        "overall_status": "healthy" if down == 0 and degraded == 0 else ("degraded" if down == 0 else "down"),
        "total_components": total,
        "healthy": healthy,
        "degraded": degraded,
        "down": down,
        "unknown": unknown,
        "timestamp": datetime.now(timezone.utc).isoformat()
    }

@api_router.get("/telemetry/dependencies")
async def get_telemetry_dependencies(current_user: str = Depends(get_current_user)):
    """Get dependency graph data"""
    components_data = await get_telemetry_components(current_user)
    components = components_data["components"]
    
    # Build nodes and edges for dependency graph
    nodes = [{"id": c["id"], "name": c["name"], "status": c["status"], "external": c["external"]} for c in components]
    
    edges = []
    for component in components:
        for dep in component["dependencies"]:
            edges.append({
                "source": component["id"],
                "target": dep,
                "type": "depends_on"
            })
    
    return {
        "nodes": nodes,
        "edges": edges
    }

# ========================================
# Timeline Feature Endpoints
# ========================================

@api_router.get("/timeline/snapshot")
async def get_timeline_snapshot(
    timestamp: str,
    timezone_offset: int = 0,
    current_user: str = Depends(get_current_user)
):
    """Get robot positions at a specific timestamp"""
    try:
        # Parse timestamp
        target_time = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
        
        # Find closest snapshot (within 2 seconds)
        snapshot = await db.robot_snapshots.find_one(
            {
                "timestamp": {
                    "$gte": target_time - timedelta(seconds=2),
                    "$lte": target_time + timedelta(seconds=2)
                }
            },
            {"_id": 0},
            sort=[("timestamp", 1)]
        )
        
        if not snapshot:
            return {"robots": [], "timestamp": None}
        
        return {
            "robots": snapshot["robots"],
            "timestamp": snapshot["timestamp"].isoformat()
        }
    
    except Exception as e:
        logger.error(f"Error getting timeline snapshot: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.get("/timeline/range")
async def get_timeline_range(
    from_time: str,
    to_time: str,
    sample_rate: int = 10,
    current_user: str = Depends(get_current_user)
):
    """Get robot positions for a time range (for scrubbing animation)"""
    try:
        start_time = datetime.fromisoformat(from_time.replace('Z', '+00:00'))
        end_time = datetime.fromisoformat(to_time.replace('Z', '+00:00'))
        
        # Get snapshots in range, sampled at specified rate
        cursor = db.robot_snapshots.find(
            {
                "timestamp": {
                    "$gte": start_time,
                    "$lte": end_time
                }
            },
            {"_id": 0}
        ).sort("timestamp", 1)
        
        snapshots = await cursor.to_list(length=None)
        
        # Sample snapshots to reduce data transfer
        if len(snapshots) > sample_rate:
            step = len(snapshots) // sample_rate
            snapshots = snapshots[::step]
        
        return {
            "snapshots": [
                {
                    "timestamp": snap["timestamp"].isoformat(),
                    "robots": snap["robots"]
                }
                for snap in snapshots
            ]
        }
    
    except Exception as e:
        logger.error(f"Error getting timeline range: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.get("/timeline/events")
async def get_timeline_events(
    from_time: str,
    to_time: str,
    current_user: str = Depends(get_current_user)
):
    """Get events (missions, errors, status changes) for timeline markers"""
    try:
        start_time = datetime.fromisoformat(from_time.replace('Z', '+00:00'))
        end_time = datetime.fromisoformat(to_time.replace('Z', '+00:00'))
        
        # Get events from database
        cursor = db.robot_events.find(
            {
                "timestamp": {
                    "$gte": start_time,
                    "$lte": end_time
                }
            },
            {"_id": 0}
        ).sort("timestamp", 1)
        
        events = await cursor.to_list(length=1000)  # Limit to 1000 events
        
        return {"events": events}
    
    except Exception as e:
        logger.error(f"Error getting timeline events: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.get("/timeline/bounds")
async def get_timeline_bounds(current_user: str = Depends(get_current_user)):
    """Get the earliest and latest available timestamps"""
    try:
        # Get earliest snapshot
        earliest = await db.robot_snapshots.find_one(
            {},
            {"_id": 0, "timestamp": 1},
            sort=[("timestamp", 1)]
        )
        
        # Get latest snapshot
        latest = await db.robot_snapshots.find_one(
            {},
            {"_id": 0, "timestamp": 1},
            sort=[("timestamp", -1)]
        )
        
        return {
            "earliest": earliest["timestamp"].isoformat() if earliest else None,
            "latest": latest["timestamp"].isoformat() if latest else None
        }
    
    except Exception as e:
        logger.error(f"Error getting timeline bounds: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ========================================
# Documentation System Endpoints (Dev User)
# ========================================

class DocumentationEntry(BaseModel):
    sectionId: str
    sectionName: str
    description: str
    purpose: str
    dataSource: str
    apiMethod: Optional[str] = None
    apiPath: Optional[str] = None
    apiRequest: Optional[str] = None
    apiResponse: Optional[str] = None
    kafkaTopic: Optional[str] = None
    kafkaMessageStructure: Optional[str] = None
    dbCollection: Optional[str] = None
    dbSchema: Optional[str] = None
    additionalNotes: Optional[str] = None

@api_router.post("/documentation")
async def save_documentation(
    doc: DocumentationEntry,
    current_user: str = Depends(get_current_user)
):
    """Save or update documentation for a section"""
    try:
        # Create documentation entry with version control
        doc_entry = {
            **doc.dict(),
            "createdBy": current_user,
            "createdAt": datetime.now(timezone.utc),
            "updatedAt": datetime.now(timezone.utc),
            "version": 1
        }
        
        # Check if documentation already exists
        existing = await db.documentation.find_one(
            {"sectionId": doc.sectionId},
            {"_id": 0}
        )
        
        if existing:
            # Increment version and update
            doc_entry["version"] = existing.get("version", 1) + 1
            doc_entry["createdAt"] = existing.get("createdAt", datetime.now(timezone.utc))
            
            # Save to version history
            history_entry = {**existing, "archivedAt": datetime.now(timezone.utc)}
            await db.documentation_history.insert_one(history_entry)
            
            # Update current documentation
            await db.documentation.replace_one(
                {"sectionId": doc.sectionId},
                doc_entry
            )
        else:
            # Create new documentation
            await db.documentation.insert_one(doc_entry)
        
        return {"success": True, "message": "Documentation saved successfully"}
    
    except Exception as e:
        logger.error(f"Error saving documentation: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.get("/documentation/stats")
async def get_documentation_stats(
    current_user: str = Depends(get_current_user)
):
    """Get documentation statistics - which sections are documented"""
    try:
        # Define all documentable sections across the application
        all_sections = [
            # Map Viewer Page
            {"id": "map-live-view", "name": "Live Robot View", "page": "Map Viewer"},
            {"id": "map-floor-plan", "name": "Floor Plan Configuration", "page": "Map Viewer"},
            {"id": "map-timeline", "name": "Timeline Seeker", "page": "Map Viewer"},
            {"id": "map-heatmap-pick", "name": "Pick Activity Heatmap", "page": "Map Viewer"},
            {"id": "map-heatmap-travel", "name": "Travel Heatmap", "page": "Map Viewer"},
            
            # Operations Page
            {"id": "ops-system-status", "name": "System Status Bar", "page": "Operations"},
            {"id": "ops-robot-list", "name": "Robot List", "page": "Operations"},
            
            # Analytics Page
            {"id": "analytics-uptime", "name": "Uptime Analytics", "page": "Analytics"},
            {"id": "analytics-misloc", "name": "Mislocalisation Analytics", "page": "Analytics"},
            {"id": "analytics-errors", "name": "Error Analytics", "page": "Analytics"},
            
            # Settings Page
            {"id": "settings-users", "name": "User Management", "page": "Settings"},
            {"id": "settings-location", "name": "Location Mapping", "page": "Settings"},
            
            # Telemetry Page
            {"id": "telemetry-health", "name": "Component Health Status", "page": "Telemetry"},
            {"id": "telemetry-dependencies", "name": "Component Dependencies", "page": "Telemetry"},
        ]
        
        # Get all documented sections
        documented_docs = await db.documentation.find({}, {"_id": 0, "sectionId": 1, "updatedAt": 1}).to_list(None)
        documented_ids = {doc["sectionId"]: doc.get("updatedAt") for doc in documented_docs}
        
        # Build response with documented status
        sections_with_status = []
        for section in all_sections:
            sections_with_status.append({
                **section,
                "documented": section["id"] in documented_ids,
                "lastUpdated": documented_ids.get(section["id"])
            })
        
        return {
            "documented": len(documented_ids),
            "total": len(all_sections),
            "sections": sections_with_status
        }
    
    except Exception as e:
        logger.error(f"Error fetching documentation stats: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@api_router.get("/documentation/{section_id}")
async def get_documentation(
    section_id: str,
    current_user: str = Depends(get_current_user)
):
    """Get documentation for a specific section"""
    try:
        doc = await db.documentation.find_one(
            {"sectionId": section_id},
            {"_id": 0}
        )
        
        if not doc:
            raise HTTPException(status_code=404, detail="Documentation not found")
        
        return doc
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching documentation: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.get("/documentation/generate", response_class=PlainTextResponse)
async def generate_technical_document(
    current_user: str = Depends(get_current_user)
):
    """Generate comprehensive technical design document"""
    try:
        from starlette.responses import PlainTextResponse
        
        # Fetch all documentation
        docs = await db.documentation.find({}, {"_id": 0}).to_list(None)
        
        # Build technical document
        doc_content = []
        doc_content.append("=" * 80)
        doc_content.append("TECHNICAL DESIGN DOCUMENT")
        doc_content.append("GreyOrange Robot Fleet Manager")
        doc_content.append("=" * 80)
        doc_content.append(f"\nGenerated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
        doc_content.append(f"Generated by: {current_user}")
        doc_content.append(f"Total Documented Sections: {len(docs)}")
        doc_content.append("\n")
        
        # System Overview
        doc_content.append("\n" + "=" * 80)
        doc_content.append("1. SYSTEM OVERVIEW")
        doc_content.append("=" * 80)
        doc_content.append("\nApplication: Warehouse Robot Fleet Management System")
        doc_content.append("Tech Stack: FastAPI (Backend) + React (Frontend) + MongoDB (Database)")
        doc_content.append("Architecture: Microservices-based with REST API communication")
        doc_content.append("\n")
        
        # Group documentation by page
        pages = {}
        for doc in docs:
            page = doc.get("sectionName", "Unknown").split(" - ")[0] if " - " in doc.get("sectionName", "") else "General"
            if page not in pages:
                pages[page] = []
            pages[page].append(doc)
        
        # Section 2: Component Documentation
        doc_content.append("\n" + "=" * 80)
        doc_content.append("2. COMPONENT DOCUMENTATION")
        doc_content.append("=" * 80)
        
        for page_name, page_docs in pages.items():
            doc_content.append(f"\n\n{'─' * 80}")
            doc_content.append(f"2.{list(pages.keys()).index(page_name) + 1}. {page_name}")
            doc_content.append(f"{'─' * 80}")
            
            for doc in page_docs:
                doc_content.append(f"\n\n## {doc['sectionName']}")
                doc_content.append(f"\nSection ID: {doc['sectionId']}")
                doc_content.append(f"\nDescription: {doc['description']}")
                doc_content.append(f"\nPurpose: {doc['purpose']}")
                doc_content.append(f"\nData Source: {doc['dataSource']}")
                
                if doc.get('apiPath'):
                    doc_content.append(f"\n\nAPI Details:")
                    doc_content.append(f"  Method: {doc.get('apiMethod', 'N/A')}")
                    doc_content.append(f"  Path: {doc['apiPath']}")
                    if doc.get('apiRequest'):
                        doc_content.append(f"  Request: {doc['apiRequest']}")
                    if doc.get('apiResponse'):
                        doc_content.append(f"  Response: {doc['apiResponse']}")
                
                if doc.get('kafkaTopic'):
                    doc_content.append(f"\n\nKafka Details:")
                    doc_content.append(f"  Topic: {doc['kafkaTopic']}")
                    if doc.get('kafkaMessageStructure'):
                        doc_content.append(f"  Message Structure: {doc['kafkaMessageStructure']}")
                
                if doc.get('dbCollection'):
                    doc_content.append(f"\n\nDatabase Details:")
                    doc_content.append(f"  Collection: {doc['dbCollection']}")
                    if doc.get('dbSchema'):
                        doc_content.append(f"  Schema: {doc['dbSchema']}")
                
                if doc.get('additionalNotes'):
                    doc_content.append(f"\n\nAdditional Notes: {doc['additionalNotes']}")
                
                doc_content.append(f"\n\nVersion: {doc.get('version', 1)}")
                doc_content.append(f"Last Updated: {doc.get('updatedAt', 'N/A')}")
        
        # Section 3: API Specifications
        doc_content.append("\n\n" + "=" * 80)
        doc_content.append("3. API SPECIFICATIONS")
        doc_content.append("=" * 80)
        
        api_docs = [d for d in docs if d.get('apiPath')]
        if api_docs:
            for doc in api_docs:
                doc_content.append(f"\n\n{'─' * 40}")
                doc_content.append(f"{doc.get('apiMethod', 'GET')} {doc['apiPath']}")
                doc_content.append(f"{'─' * 40}")
                doc_content.append(f"Purpose: {doc['purpose']}")
                if doc.get('apiRequest'):
                    doc_content.append(f"\nRequest:\n{doc['apiRequest']}")
                if doc.get('apiResponse'):
                    doc_content.append(f"\nResponse:\n{doc['apiResponse']}")
        else:
            doc_content.append("\nNo API endpoints documented yet.")
        
        # Section 4: Database Schema
        doc_content.append("\n\n" + "=" * 80)
        doc_content.append("4. DATABASE SCHEMA")
        doc_content.append("=" * 80)
        
        db_docs = [d for d in docs if d.get('dbCollection')]
        if db_docs:
            for doc in db_docs:
                doc_content.append(f"\n\nCollection: {doc['dbCollection']}")
                doc_content.append(f"Used in: {doc['sectionName']}")
                if doc.get('dbSchema'):
                    doc_content.append(f"Schema:\n{doc['dbSchema']}")
        else:
            doc_content.append("\nNo database collections documented yet.")
        
        # Section 5: Data Flow
        doc_content.append("\n\n" + "=" * 80)
        doc_content.append("5. DATA FLOW DIAGRAMS")
        doc_content.append("=" * 80)
        doc_content.append("\n\nData flows documented in component sections above.")
        doc_content.append("See individual component documentation for specific data flows.")
        
        # Footer
        doc_content.append("\n\n" + "=" * 80)
        doc_content.append("END OF DOCUMENT")
        doc_content.append("=" * 80)
        
        return PlainTextResponse("\n".join(doc_content))
    
    except Exception as e:
        logger.error(f"Error generating technical document: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

# ========================================
# Kafka/WebSocket Robot Status Streaming
# ========================================

# Store connected WebSocket clients
ws_clients: Dict[str, WebSocket] = {}

@app.websocket("/ws/robot-status")
async def websocket_robot_status(websocket: WebSocket):
    """
    WebSocket endpoint for real-time robot status updates.
    Streams robot status data from Kafka (if available) or simulation.
    """
    client_id = str(uuid.uuid4())
    
    try:
        await websocket.accept()
        ws_clients[client_id] = websocket
        logger.info(f"WebSocket client connected: {client_id}")
        
        # Send initial status (from Kafka if available, otherwise simulation)
        robots_data, data_source = get_robot_data_source()
        await websocket.send_json({
            "type": "initial_status",
            "data": {
                "robots": robots_data,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data_source": data_source
            }
        })
        
        # Listen for messages from client
        while True:
            try:
                data = await websocket.receive_json()
                msg_type = data.get('type', '')
                
                if msg_type == 'ping':
                    await websocket.send_json({"type": "pong"})
                
                elif msg_type == 'request_status':
                    robots_data, data_source = get_robot_data_source()
                    await websocket.send_json({
                        "type": "status_update",
                        "data": {
                            "robots": robots_data,
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                            "data_source": data_source
                        }
                    })
                
                elif msg_type == 'subscribe':
                    robot_ids = data.get('robot_ids', [])
                    await websocket.send_json({
                        "type": "subscribed",
                        "data": {"robot_ids": robot_ids}
                    })
                    
            except WebSocketDisconnect:
                break
            except Exception as e:
                logger.error(f"WebSocket error for {client_id}: {e}")
                break
    
    finally:
        ws_clients.pop(client_id, None)
        logger.info(f"WebSocket client disconnected: {client_id}")


async def broadcast_robot_status(robots: list = None):
    """
    Broadcast robot status updates to all connected WebSocket clients.
    If robots is None, fetches from Kafka (if available) or simulation.
    """
    if not ws_clients:
        return
    
    # If no robots provided, get from Kafka or simulation
    if robots is None:
        robots_data, data_source = get_robot_data_source()
        robots = robots_data
    else:
        # If robots provided (from Kafka callback), convert to dict if needed
        robots = [r.to_dict() if hasattr(r, 'to_dict') else r for r in robots]
        data_source = "kafka" if any(hasattr(r, 'to_dict') for r in robots) else "simulation"
    
    message = {
        "type": "robot_status_update",
        "data": {
            "robots": robots,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data_source": data_source
        }
    }
    
    disconnected = []
    for client_id, websocket in ws_clients.items():
        try:
            await websocket.send_json(message)
        except Exception as e:
            logger.warning(f"Failed to send to WebSocket client {client_id}: {e}")
            disconnected.append(client_id)
    
    # Clean up disconnected clients
    for client_id in disconnected:
        ws_clients.pop(client_id, None)


# ========================================
# Kafka Configuration REST API
# ========================================

@api_router.get("/kafka/status")
async def get_kafka_status(current_user: str = Depends(get_current_user)):
    """Get current Kafka service status and configuration"""
    config = get_config()
    kafka_service = get_kafka_service()
    
    return {
        "enabled": config.features.kafka_enabled,
        "mode": "kafka" if config.features.kafka_enabled else "mock",
        "connected": kafka_service.is_connected(),
        "last_update": kafka_service.get_last_update().isoformat() if kafka_service.get_last_update() else None,
        "robot_count": len(kafka_service.get_robot_statuses()),
        "websocket_clients": len(ws_clients),
        "config": {
            "bootstrap_servers": config.kafka.bootstrap_servers if config.features.kafka_enabled else "N/A (mock mode)",
            "request_topic": config.kafka.request_topic,
            "response_topic": config.kafka.response_topic,
            "consumer_group": config.kafka.consumer_group,
            "poll_interval": config.kafka.poll_interval
        }
    }


@api_router.get("/kafka/robots")
async def get_kafka_robots(current_user: str = Depends(get_current_user)):
    """Get all robot statuses from Kafka service"""
    kafka_service = get_kafka_service()
    statuses = kafka_service.get_robot_statuses()
    
    return {
        "robots": [s.to_dict() for s in statuses],
        "total": len(statuses),
        "last_update": kafka_service.get_last_update().isoformat() if kafka_service.get_last_update() else None,
        "source": "mock" if not get_config().features.kafka_enabled else "kafka"
    }


@api_router.get("/kafka/robot/{robot_id}")
async def get_kafka_robot(robot_id: str, current_user: str = Depends(get_current_user)):
    """Get status for a specific robot from Kafka service"""
    kafka_service = get_kafka_service()
    status = kafka_service.get_robot_status(robot_id)
    
    if not status:
        raise HTTPException(status_code=404, detail=f"Robot {robot_id} not found")
    
    return {
        "robot": status.to_dict(),
        "source": "mock" if not get_config().features.kafka_enabled else "kafka"
    }


@api_router.post("/kafka/request")
async def request_robot_status(
    robot_ids: Optional[List[str]] = None,
    current_user: str = Depends(get_current_user)
):
    """
    Request robot status update via Kafka.
    In mock mode, returns current simulated data.
    """
    kafka_service = get_kafka_service()
    
    try:
        request_id = await kafka_service.request_robot_status(robot_ids)
        return {
            "success": True,
            "request_id": request_id,
            "message": "Status request sent",
            "mode": "mock" if not get_config().features.kafka_enabled else "kafka"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@api_router.get("/kafka/config")
async def get_kafka_config(current_user: str = Depends(get_current_user)):
    """Get full Kafka configuration (admin only)"""
    # Check if user is admin
    user = await db.users.find_one({"username": current_user}, {"_id": 0})
    if not user or user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    
    config = get_config()
    
    return {
        "kafka": {
            "bootstrap_servers": config.kafka.bootstrap_servers,
            "security_protocol": config.kafka.security_protocol,
            "request_topic": config.kafka.request_topic,
            "response_topic": config.kafka.response_topic,
            "request_message_name": config.kafka.request_message_name,
            "response_message_name": config.kafka.response_message_name,
            "source_service": config.kafka.source_service,
            "response_routing": config.kafka.response_routing,
            "consumer_group": config.kafka.consumer_group,
            "poll_interval": config.kafka.poll_interval
        },
        "websocket": {
            "enabled": config.websocket.enabled,
            "path": config.websocket.path,
            "heartbeat_interval": config.websocket.heartbeat_interval
        },
        "features": {
            "kafka_enabled": config.features.kafka_enabled,
            "allow_specific_robot_requests": config.features.allow_specific_robot_requests,
            "debug_logging": config.features.debug_logging
        }
    }

# ========================================
# Navigation Events WebSocket & REST API
# ========================================

# Store connected navigation WebSocket clients
nav_ws_clients: Dict[str, WebSocket] = {}

@app.websocket("/ws/navigation-events")
async def websocket_navigation_events(websocket: WebSocket):
    """
    WebSocket endpoint for real-time navigation path events.
    Streams robot navigation paths, locations, and ETAs to connected clients.
    Accepts JWT token via query parameter for authentication.
    """
    client_id = str(uuid.uuid4())
    
    # Extract token from query parameters
    token = websocket.query_params.get("token")
    logger.debug(f"WebSocket connection attempt {client_id}: token present = {bool(token)}")
    if token:
        logger.debug(f"WebSocket connection attempt {client_id}: token starts with = {token[:50]}...")
    
    username = verify_token(token) if token else None
    logger.debug(f"WebSocket connection attempt {client_id}: username = {username}")
    
    # Check authentication before accepting
    if not username:
        logger.warning(f"Navigation WebSocket connection rejected - invalid/missing token: {token if token else 'NONE'}")
        await websocket.close(code=1008, reason="Unauthorized")
        return
    
    try:
        await websocket.accept()
        nav_ws_clients[client_id] = websocket
        logger.info(f"Navigation WebSocket client connected: {client_id} (user: {username})")
        
        # Check if navigation service is enabled
        config = get_config()
        if not config.features.navigation_events_enabled:
            await websocket.send_json({
                "type": "error",
                "data": {"message": "Navigation events are disabled"}
            })
            return
        
        # Send initial navigation data
        nav_service = get_navigation_service()
        paths = nav_service.get_all_paths()
        await websocket.send_json({
            "type": "initial_navigation",
            "data": {
                "paths": [p.to_dict() for p in paths],
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "source": "mock" if not config.features.kafka_enabled else "kafka",
                "config": {
                    "topic": config.navigation_events.topic,
                    "message_name": config.navigation_events.message_name
                }
            }
        })
        
        # Listen for messages from client
        while True:
            try:
                data = await websocket.receive_json()
                msg_type = data.get('type', '')
                
                if msg_type == 'ping':
                    await websocket.send_json({"type": "pong"})
                
                elif msg_type == 'request_paths':
                    paths = nav_service.get_all_paths()
                    await websocket.send_json({
                        "type": "navigation_update",
                        "data": {
                            "paths": [p.to_dict() for p in paths],
                            "timestamp": datetime.now(timezone.utc).isoformat()
                        }
                    })
                
                elif msg_type == 'get_robot_path':
                    bot_id = data.get('bot_id', '')
                    path = nav_service.get_robot_path(bot_id)
                    await websocket.send_json({
                        "type": "robot_path",
                        "data": {
                            "bot_id": bot_id,
                            "path": path.to_dict() if path else None,
                            "timestamp": datetime.now(timezone.utc).isoformat()
                        }
                    })
                    
            except WebSocketDisconnect:
                break
            except Exception as e:
                logger.error(f"Navigation WebSocket error for {client_id}: {e}")
                break
    
    finally:
        nav_ws_clients.pop(client_id, None)
        logger.info(f"Navigation WebSocket client disconnected: {client_id}")


async def broadcast_navigation_event(event: NavigationEvent):
    """Broadcast navigation events to all connected WebSocket clients"""
    if not nav_ws_clients:
        return
    
    message = {
        "type": "navigation_update",
        "data": event.to_dict()
    }
    
    disconnected = []
    for client_id, websocket in nav_ws_clients.items():
        try:
            await websocket.send_json(message)
        except Exception as e:
            logger.warning(f"Failed to send navigation update to {client_id}: {e}")
            disconnected.append(client_id)
    
    # Clean up disconnected clients
    for client_id in disconnected:
        nav_ws_clients.pop(client_id, None)


# Navigation REST API Endpoints

@api_router.get("/navigation/status")
async def get_navigation_status(current_user: str = Depends(get_current_user)):
    """Get navigation events service status"""
    config = get_config()
    
    if not config.features.navigation_events_enabled:
        return {
            "enabled": False,
            "message": "Navigation events are disabled"
        }
    
    nav_service = get_navigation_service()
    
    return {
        "enabled": config.features.navigation_events_enabled,
        "mode": "kafka" if config.features.kafka_enabled else "mock",
        "connected": nav_service.is_connected(),
        "last_update": nav_service.get_last_update().isoformat() if nav_service.get_last_update() else None,
        "robot_count": len(nav_service.get_all_paths()),
        "websocket_clients": len(nav_ws_clients),
        "config": {
            "topic": config.navigation_events.topic,
            "message_name": config.navigation_events.message_name,
            "consumer_group": config.navigation_events.consumer_group,
            "source_filter": config.navigation_events.source_service_filter or "(none)"
        }
    }


@api_router.get("/navigation/latest")
async def get_latest_navigation(current_user: str = Depends(get_current_user)):
    """Get latest navigation data for all robots (snapshot/fallback endpoint)"""
    config = get_config()
    
    if not config.features.navigation_events_enabled:
        raise HTTPException(status_code=503, detail="Navigation events are disabled")
    
    nav_service = get_navigation_service()
    paths = nav_service.get_all_paths()
    latest_event = nav_service.get_latest_event()
    
    return {
        "paths": [p.to_dict() for p in paths],
        "total": len(paths),
        "last_update": nav_service.get_last_update().isoformat() if nav_service.get_last_update() else None,
        "latest_event": latest_event.to_dict() if latest_event else None,
        "source": "mock" if not config.features.kafka_enabled else "kafka"
    }


@api_router.get("/navigation/robot/{bot_id}")
async def get_robot_navigation(bot_id: str, current_user: str = Depends(get_current_user)):
    """Get navigation path for a specific robot"""
    config = get_config()
    
    if not config.features.navigation_events_enabled:
        raise HTTPException(status_code=503, detail="Navigation events are disabled")
    
    nav_service = get_navigation_service()
    path = nav_service.get_robot_path(bot_id)
    
    if not path:
        raise HTTPException(status_code=404, detail=f"Robot {bot_id} not found in navigation data")
    
    return {
        "bot_id": bot_id,
        "path": path.to_dict(),
        "source": "mock" if not config.features.kafka_enabled else "kafka"
    }


@api_router.get("/navigation/paths")
async def get_all_navigation_paths(current_user: str = Depends(get_current_user)):
    """Get navigation paths for all robots"""
    config = get_config()
    
    if not config.features.navigation_events_enabled:
        raise HTTPException(status_code=503, detail="Navigation events are disabled")
    
    nav_service = get_navigation_service()
    paths = nav_service.get_all_paths()
    
    return {
        "paths": [p.to_dict() for p in paths],
        "total": len(paths),
        "last_update": nav_service.get_last_update().isoformat() if nav_service.get_last_update() else None,
        "source": "mock" if not config.features.kafka_enabled else "kafka"
    }


@api_router.get("/navigation/config")
async def get_navigation_config(current_user: str = Depends(get_current_user)):
    """Get navigation events configuration (admin only)"""
    # Check if user is admin
    user = await db.users.find_one({"username": current_user}, {"_id": 0})
    if not user or user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    
    config = get_config()
    
    return {
        "navigation_events": {
            "topic": config.navigation_events.topic,
            "message_name": config.navigation_events.message_name,
            "consumer_group": config.navigation_events.consumer_group,
            "source_service_filter": config.navigation_events.source_service_filter or "(none)",
            "update_interval": config.navigation_events.update_interval
        },
        "websocket": {
            "navigation_events_path": config.websocket.navigation_events_path
        },
        "features": {
            "kafka_enabled": config.features.kafka_enabled,
            "navigation_events_enabled": config.features.navigation_events_enabled
        }
    }

# ========================================
# Timeline Feature - Historical Playback
# ========================================

async def store_robot_snapshot():
    """Background task to store robot positions every 1 second for 24-hour playback"""
    while True:
        try:
            await asyncio.sleep(1)  # Store every 1 second
            
            if not ROBOTS_STORAGE:
                continue
            
            snapshot = {
                "timestamp": datetime.now(timezone.utc),
                "robots": [
                    {
                        "robot_id": robot_id,
                        "name": robot["name"],
                        "x": robot["position"]["x"],
                        "y": robot["position"]["y"],
                        "status": robot["status"],
                        "battery": robot["battery"],
                        "current_location": robot.get("current_location"),
                        "target_marker": robot.get("target_marker")
                    }
                    for robot_id, robot in ROBOTS_STORAGE.items()
                ]
            }
            
            # Insert snapshot into MongoDB
            await db.robot_snapshots.insert_one(snapshot)
            
        except Exception as e:
            logger.error(f"Error storing robot snapshot: {e}")

# ========================================
# Startup/Shutdown Events
# ========================================

@app.on_event("startup")
async def startup_event():
    logger.info("Starting GreyOrange Robot Fleet Manager")
    
    # Initialize default users in MongoDB (unified authentication)
    await initialize_default_users()
    
    load_map_data()
    initialize_robots()
    
    # Create TTL index for 24-hour data retention
    try:
        await db.robot_snapshots.create_index(
            "timestamp",
            expireAfterSeconds=86400  # 24 hours
        )
        logger.info("Created TTL index for robot_snapshots (24h retention)")
    except Exception as e:
        logger.error(f"Error creating TTL index: {e}")
    
    # Create index for users collection
    try:
        await db.users.create_index("username", unique=True)
        logger.info("Created unique index on users.username")
    except Exception as e:
        logger.info(f"Users index already exists or error: {e}")
    
    # Start robot simulation
    asyncio.create_task(simulate_robot_movement())
    logger.info("Robot simulation started")
    
    # Start timeline snapshot storage
    global TIMELINE_SNAPSHOT_TASK
    TIMELINE_SNAPSHOT_TASK = asyncio.create_task(store_robot_snapshot())
    logger.info("Timeline snapshot storage started (1s interval)")
    
    # Initialize Kafka service (mock or real based on config)
    try:
        kafka_service = await init_kafka_service()
        # Register callback to broadcast updates to WebSocket clients
        kafka_service.register_callback(broadcast_robot_status)
        config = get_config()
        mode = "real Kafka" if config.features.kafka_enabled else "mock mode"
        logger.info(f"Kafka service started in {mode}")
    except Exception as e:
        logger.error(f"Failed to start Kafka service: {e}")
    
    # Initialize Navigation Events service
    try:
        nav_service = await init_navigation_service()
        if nav_service:
            # Register callback to broadcast navigation updates to WebSocket clients
            nav_service.register_callback(broadcast_navigation_event)
            config = get_config()
            mode = "real Kafka" if config.features.kafka_enabled else "mock mode"
            logger.info(f"Navigation Events service started in {mode}")
            logger.info(f"  Topic: {config.navigation_events.topic}")
            logger.info(f"  Message name: {config.navigation_events.message_name}")
    except Exception as e:
        logger.error(f"Failed to start Navigation Events service: {e}")

@app.on_event("shutdown")
async def shutdown_event():
    global TIMELINE_SNAPSHOT_TASK
    if TIMELINE_SNAPSHOT_TASK:
        TIMELINE_SNAPSHOT_TASK.cancel()
    
    # Shutdown Kafka service
    try:
        await shutdown_kafka_service()
        logger.info("Kafka service stopped")
    except Exception as e:
        logger.error(f"Error stopping Kafka service: {e}")
    
    # Shutdown Navigation Events service
    try:
        await shutdown_navigation_service()
        logger.info("Navigation Events service stopped")
    except Exception as e:
        logger.error(f"Error stopping Navigation Events service: {e}")
    
    client.close()
    logger.info("Shutting down")

# Include router AFTER all routes are defined
app.include_router(api_router)
