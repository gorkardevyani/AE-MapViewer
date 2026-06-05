"""
Navigation Events Service for Map Viewer Backend

Handles:
- Consuming robot navigation path events from Kafka
- Parsing navigation data in a schema-tolerant way
- Exposing navigation data via WebSocket and REST endpoints
- Mock mode for development without a real Kafka cluster
"""

import asyncio
import json
import uuid
import logging
import random
import csv
import os
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any, Callable, Set
from dataclasses import dataclass, field

from kafka_config import get_config, NavigationEventsConfig

logger = logging.getLogger(__name__)


@dataclass
class RobotLocation:
    """Robot position coordinates"""
    x: float = 0.0
    y: float = 0.0
    
    @classmethod
    def from_dict(cls, data: Dict) -> 'RobotLocation':
        if data is None:
            return cls()
        return cls(
            x=float(data.get('x', 0.0)),
            y=float(data.get('y', 0.0))
        )
    
    def to_dict(self) -> Dict:
        return {'x': self.x, 'y': self.y}


@dataclass
class RobotPathInfo:
    """Navigation path information for a single robot"""
    bot_id: str
    bot_name: str
    location: RobotLocation
    eta: float  # Estimated time of arrival in seconds
    current_marker: str
    destination_marker: str
    path: List[List[str]]  # Current navigation path segments
    full_planned_paths: List[List[str]]  # Complete planned path
    timestamp: str = ""
    
    @classmethod
    def from_dict(cls, data: Dict) -> 'RobotPathInfo':
        """Parse robot path info defensively, handling missing/unknown fields"""
        if data is None:
            return None
        
        try:
            location_data = data.get('location', {})
            return cls(
                bot_id=str(data.get('bot_id', data.get('robot_id', ''))),
                bot_name=str(data.get('bot_name', data.get('name', data.get('bot_id', '')))),
                location=RobotLocation.from_dict(location_data),
                eta=float(data.get('eta', 0.0)),
                current_marker=str(data.get('current_marker', '')),
                destination_marker=str(data.get('destination_marker', '')),
                path=data.get('path', []),
                full_planned_paths=data.get('full_planned_paths', data.get('planned_path', [])),
                timestamp=data.get('timestamp', datetime.now(timezone.utc).isoformat())
            )
        except Exception as e:
            logger.warning(f"Failed to parse robot path info: {e}, data: {data}")
            return None
    
    def to_dict(self) -> Dict:
        return {
            'bot_id': self.bot_id,
            'bot_name': self.bot_name,
            'location': self.location.to_dict(),
            'eta': self.eta,
            'current_marker': self.current_marker,
            'destination_marker': self.destination_marker,
            'path': self.path,
            'full_planned_paths': self.full_planned_paths,
            'timestamp': self.timestamp
        }


@dataclass
class NavigationEvent:
    """Complete navigation event message"""
    event_id: str
    timestamp: str
    source_service: str
    path_info: List[RobotPathInfo]
    
    @classmethod
    def from_kafka_message(cls, message: Dict) -> 'NavigationEvent':
        """Parse Kafka message into NavigationEvent, handling various schemas"""
        event_id = message.get('id', str(uuid.uuid4()))
        timestamp = message.get('timestamp', datetime.now(timezone.utc).isoformat())
        source_service = message.get('source_service', 'VFI')
        
        # Extract path_info from payload
        payload = message.get('payload', message)
        path_info_raw = payload.get('path_info', [])
        
        # Handle case where path_info might be a single object instead of array
        if isinstance(path_info_raw, dict):
            path_info_raw = [path_info_raw]
        
        path_info = []
        for item in path_info_raw:
            parsed = RobotPathInfo.from_dict(item)
            if parsed:
                parsed.timestamp = timestamp
                path_info.append(parsed)
        
        return cls(
            event_id=event_id,
            timestamp=timestamp,
            source_service=source_service,
            path_info=path_info
        )
    
    def to_dict(self) -> Dict:
        return {
            'event_id': self.event_id,
            'timestamp': self.timestamp,
            'source_service': self.source_service,
            'path_info': [p.to_dict() for p in self.path_info]
        }


class MockNavigationService:
    """
    Mock Navigation Events service for development without a real Kafka cluster.
    Generates simulated robot navigation paths.
    """
    
    def __init__(self, config: Optional[NavigationEventsConfig] = None):
        self.config = config or get_config().navigation_events
        self._running = False
        self._mock_task: Optional[asyncio.Task] = None
        
        # Store robot navigation data
        self._robot_paths: Dict[str, RobotPathInfo] = {}
        self._last_event: Optional[NavigationEvent] = None
        self._last_update: Optional[datetime] = None
        
        # Callbacks for navigation updates
        self._callbacks: Set[Callable] = set()
        
        # Sample marker codes for mock paths
        self._markers = [str(i) for i in range(1, 100)]
        
        logger.info(f"MockNavigationService initialized")
        logger.info(f"  Topic (config): {self.config.topic}")
        logger.info(f"  Message name: {self.config.message_name}")
    
    async def start(self):
        """Start mock navigation data generation"""
        if self._running:
            return
        
        self._running = True
        self._initialize_mock_robots()
        self._mock_task = asyncio.create_task(self._generate_mock_navigation())
        logger.info("MockNavigationService started - generating simulated navigation data")
    
    async def stop(self):
        """Stop mock data generation"""
        self._running = False
        if self._mock_task:
            self._mock_task.cancel()
            try:
                await self._mock_task
            except asyncio.CancelledError:
                pass
        logger.info("MockNavigationService stopped")
    
    def _initialize_mock_robots(self):
        """Initialize mock robot paths"""
        for i in range(1, 26):
            bot_id = f"BOT{i:03d}"
            current_marker = random.choice(self._markers)
            destination_marker = random.choice(self._markers)
            
            # Generate a mock path
            path = self._generate_mock_path(current_marker, destination_marker)
            full_planned = self._generate_mock_path(current_marker, destination_marker, longer=True)
            
            self._robot_paths[bot_id] = RobotPathInfo(
                bot_id=bot_id,
                bot_name=f"Robot {i}",
                location=RobotLocation(
                    x=random.uniform(-10, 50),
                    y=random.uniform(-10, 30)
                ),
                eta=random.uniform(10, 120),
                current_marker=current_marker,
                destination_marker=destination_marker,
                path=path,
                full_planned_paths=full_planned,
                timestamp=datetime.now(timezone.utc).isoformat()
            )
    
    def _generate_mock_path(self, start: str, end: str, longer: bool = False) -> List[List[str]]:
        """Generate a mock path between two markers"""
        path = []
        num_segments = random.randint(3, 8) if not longer else random.randint(8, 15)
        
        markers = [start]
        for _ in range(num_segments - 1):
            markers.append(random.choice(self._markers))
        markers.append(end)
        
        for i in range(len(markers) - 1):
            path.append([markers[i], markers[i + 1]])
        
        return path
    
    async def _generate_mock_navigation(self):
        """Generate periodic mock navigation updates"""
        update_interval = self.config.update_interval
        
        while self._running:
            try:
                await asyncio.sleep(update_interval)
                
                # Update some robots' navigation
                updated_robots = []
                for bot_id, path_info in self._robot_paths.items():
                    if random.random() < 0.4:  # 40% chance to update each robot
                        # Update position slightly
                        path_info.location.x += random.uniform(-0.5, 0.5)
                        path_info.location.y += random.uniform(-0.5, 0.5)
                        
                        # Decrease ETA
                        path_info.eta = max(0, path_info.eta - update_interval)
                        
                        # If ETA reached 0, assign new destination
                        if path_info.eta <= 0:
                            path_info.current_marker = path_info.destination_marker
                            path_info.destination_marker = random.choice(self._markers)
                            path_info.path = self._generate_mock_path(
                                path_info.current_marker, 
                                path_info.destination_marker
                            )
                            path_info.full_planned_paths = self._generate_mock_path(
                                path_info.current_marker, 
                                path_info.destination_marker,
                                longer=True
                            )
                            path_info.eta = random.uniform(30, 120)
                        
                        # Update path progress (remove completed segments)
                        if path_info.path and random.random() < 0.3:
                            if len(path_info.path) > 1:
                                path_info.path = path_info.path[1:]
                        
                        path_info.timestamp = datetime.now(timezone.utc).isoformat()
                        updated_robots.append(path_info)
                
                if updated_robots:
                    self._last_update = datetime.now(timezone.utc)
                    
                    # Create navigation event
                    event = NavigationEvent(
                        event_id=str(uuid.uuid4()),
                        timestamp=datetime.now(timezone.utc).isoformat(),
                        source_service="mock-vfi",
                        path_info=updated_robots
                    )
                    self._last_event = event
                    
                    # Notify callbacks
                    for callback in self._callbacks:
                        try:
                            if asyncio.iscoroutinefunction(callback):
                                await callback(event)
                            else:
                                callback(event)
                        except Exception as e:
                            logger.error(f"Error in navigation callback: {e}")
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in mock navigation generation: {e}")
    
    def register_callback(self, callback: Callable):
        """Register a callback for navigation updates"""
        self._callbacks.add(callback)
    
    def unregister_callback(self, callback: Callable):
        """Unregister a callback"""
        self._callbacks.discard(callback)
    
    def get_all_paths(self) -> List[RobotPathInfo]:
        """Get all current robot paths"""
        return list(self._robot_paths.values())
    
    def get_robot_path(self, bot_id: str) -> Optional[RobotPathInfo]:
        """Get path for a specific robot"""
        return self._robot_paths.get(bot_id)
    
    def get_latest_event(self) -> Optional[NavigationEvent]:
        """Get the most recent navigation event"""
        return self._last_event
    
    def get_last_update(self) -> Optional[datetime]:
        """Get timestamp of last update"""
        return self._last_update
    
    def is_connected(self) -> bool:
        """Mock is always 'connected'"""
        return self._running


class NavigationEventsService:
    """
    Real Kafka consumer for navigation path events.
    Subscribes to the configured topic and filters by message name.
    """
    
    def __init__(self, config: Optional[NavigationEventsConfig] = None):
        self.config = config or get_config().navigation_events
        self._running = False
        self._consumer = None
        self._consumer_task: Optional[asyncio.Task] = None
        
        # Store robot navigation data
        self._robot_paths: Dict[str, RobotPathInfo] = {}
        self._last_event: Optional[NavigationEvent] = None
        self._last_update: Optional[datetime] = None
        
        # Callbacks
        self._callbacks: Set[Callable] = set()
        
        logger.info(f"NavigationEventsService initialized")
        logger.info(f"  Topic: {self.config.topic}")
        logger.info(f"  Message name: {self.config.message_name}")
        logger.info(f"  Consumer group: {self.config.consumer_group}")
    
    async def start(self):
        """Start Kafka consumer for navigation events"""
        # Import here to avoid issues when aiokafka is not installed
        try:
            from aiokafka import AIOKafkaConsumer
        except ImportError:
            raise RuntimeError("aiokafka not installed. Use mock mode.")
        
        if self._running:
            return
        
        self._running = True
        
        kafka_config = get_config().kafka
        
        consumer_config = {
            'bootstrap_servers': kafka_config.bootstrap_servers,
            'group_id': self.config.consumer_group,
            'auto_offset_reset': 'latest',
            'value_deserializer': lambda v: json.loads(v.decode('utf-8')),
        }
        
        # Add security config if needed
        if kafka_config.security_protocol != 'PLAINTEXT':
            consumer_config['security_protocol'] = kafka_config.security_protocol
            if kafka_config.sasl_mechanism:
                consumer_config['sasl_mechanism'] = kafka_config.sasl_mechanism
                consumer_config['sasl_plain_username'] = kafka_config.sasl_username
                consumer_config['sasl_plain_password'] = kafka_config.sasl_password
        
        self._consumer = AIOKafkaConsumer(
            self.config.topic,
            **consumer_config
        )
        
        await self._consumer.start()
        logger.info(f"Navigation events consumer subscribed to {self.config.topic}")
        
        self._consumer_task = asyncio.create_task(self._consume_messages())
    
    async def stop(self):
        """Stop Kafka consumer"""
        self._running = False
        
        if self._consumer_task:
            self._consumer_task.cancel()
            try:
                await self._consumer_task
            except asyncio.CancelledError:
                pass
        
        if self._consumer:
            await self._consumer.stop()
            self._consumer = None
        
        logger.info("NavigationEventsService stopped")
    
    async def _consume_messages(self):
        """Consume and process navigation messages"""
        while self._running:
            try:
                async for message in self._consumer:
                    if not self._running:
                        break
                    
                    await self._process_message(message.value)
                    
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error consuming navigation messages: {e}")
                await asyncio.sleep(1)
    
    async def _process_message(self, message: Dict):
        """Process a single Kafka message"""
        config = get_config()
        
        # Debug logging
        if config.features.debug_logging:
            logger.debug(f"Received navigation message: {json.dumps(message, indent=2)}")
        
        # Filter by message name
        message_name = message.get('name', '')
        if message_name != self.config.message_name:
            logger.debug(f"Ignoring message with name '{message_name}' (expected '{self.config.message_name}')")
            return
        
        # Optional source service filter
        if self.config.source_service_filter:
            source = message.get('source_service', '')
            if source != self.config.source_service_filter:
                logger.debug(f"Ignoring message from source '{source}'")
                return
        
        # Parse navigation event
        try:
            event = NavigationEvent.from_kafka_message(message)
            
            if not event.path_info:
                logger.debug("No path_info in navigation event")
                return
            # else:
            #     logger.info(f"Processing navigation event with {event} robot paths")
            
            # Update internal state
            for path_info in event.path_info:
                self._robot_paths[path_info.bot_id] = path_info
                self._log_path_info_to_csv(path_info, event.event_id)
                
                # logger.info(f"self._robot_paths: {self._robot_paths}")
                # logger.info(f"Updated path for robot {path_info.bot_id}")
            
            self._last_event = event
            self._last_update = datetime.now(timezone.utc)
            
            # logger.info(f"Processed navigation event for {len(event.path_info)} robots")
            
            # Notify callbacks
            for callback in self._callbacks:
                try:
                    if asyncio.iscoroutinefunction(callback):
                        await callback(event)
                    else:
                        callback(event)
                except Exception as e:
                    logger.error(f"Error in navigation callback: {e}")
                    
        except Exception as e:
            logger.warning(f"Failed to parse navigation event: {e}")
    
    def register_callback(self, callback: Callable):
        """Register a callback for navigation updates"""
        self._callbacks.add(callback)
    
    def unregister_callback(self, callback: Callable):
        """Unregister a callback"""
        self._callbacks.discard(callback)
    
    def get_all_paths(self) -> List[RobotPathInfo]:
        """Get all current robot paths"""
        return list(self._robot_paths.values())
    
    def get_robot_path(self, bot_id: str) -> Optional[RobotPathInfo]:
        """Get path for a specific robot"""
        return self._robot_paths.get(bot_id)
    
    def get_latest_event(self) -> Optional[NavigationEvent]:
        """Get the most recent navigation event"""
        return self._last_event
    
    def get_last_update(self) -> Optional[datetime]:
        """Get timestamp of last update"""
        return self._last_update
    
    def is_connected(self) -> bool:
        """Check if consumer is running"""
        return self._running and self._consumer is not None
    
    def _log_path_info_to_csv(self, path_info: RobotPathInfo, event_id: str):
        """Log robot path info to CSV file"""
        csv_file = "robot_paths.csv"
        file_exists = os.path.isfile(csv_file)
        
        try:
            with open(csv_file, 'a', newline='') as f:
                writer = csv.writer(f)
                
                # Write header if file is new
                if not file_exists:
                    writer.writerow(['event_id', 'bot_id', 'location_x', 'location_y', 'current_marker', 'timestamp'])
                
                # Write data row
                writer.writerow([
                    event_id,
                    path_info.bot_id,
                    path_info.location.x,
                    path_info.location.y,
                    path_info.current_marker,
                    datetime.now(timezone.utc).isoformat()
                ])
        except Exception as e:
            logger.error(f"Error writing to CSV: {e}")


# Global service instance
_navigation_service = None


def get_navigation_service():
    """Get or create the navigation service (mock or real based on config)"""
    global _navigation_service
    if _navigation_service is None:
        config = get_config()
        if config.features.kafka_enabled:
            logger.info("Creating real Navigation Events service")
            _navigation_service = NavigationEventsService()
        else:
            logger.info("Creating mock Navigation Events service")
            _navigation_service = MockNavigationService()
    return _navigation_service


async def init_navigation_service():
    """Initialize and start the navigation service"""
    config = get_config()
    if not config.features.navigation_events_enabled:
        logger.info("Navigation events disabled by config")
        return None
    
    service = get_navigation_service()
    await service.start()
    return service


async def shutdown_navigation_service():
    """Shutdown the navigation service"""
    global _navigation_service
    if _navigation_service:
        await _navigation_service.stop()
        _navigation_service = None
