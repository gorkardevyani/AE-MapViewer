"""
Kafka Service for Map Viewer Backend

Handles:
- Publishing robot status request messages (Producer)
- Consuming robot status response messages (Consumer)
- Message filtering by configurable name and routing
- Automatic reconnection and error handling
- Mock mode for development without a real Kafka cluster
"""

import asyncio
import json
import uuid
import logging
import random
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any, Callable, Set
from dataclasses import dataclass, asdict

# Try to import aiokafka, but allow mock mode without it
try:
    from aiokafka import AIOKafkaProducer, AIOKafkaConsumer
    from aiokafka.errors import KafkaConnectionError, KafkaError
    KAFKA_AVAILABLE = True
except ImportError:
    KAFKA_AVAILABLE = False
    AIOKafkaProducer = None
    AIOKafkaConsumer = None

from kafka_config import get_config, KafkaConfig

logger = logging.getLogger(__name__)


@dataclass
class RobotStatus:
    """Robot status data from Kafka response"""
    robot_id: str
    state: str  # WORKING, FREE, ERROR, CHARGING, DISCONNECTED
    battery_level: int
    is_connected: bool = True
    position_x: float = 0.0
    position_y: float = 0.0
    current_task: Optional[str] = None
    error: Optional[Dict] = None
    last_updated: Optional[str] = None
    
    @classmethod
    def from_dict(cls, data: Dict) -> 'RobotStatus':
        return cls(
            robot_id=data.get('robot_id', ''),
            state=data.get('state', 'UNKNOWN'),
            battery_level=data.get('battery_level', 0),
            is_connected=data.get('is_connected', True),
            position_x=data.get('position_x', data.get('position', {}).get('x', 0.0)),
            position_y=data.get('position_y', data.get('position', {}).get('y', 0.0)),
            current_task=data.get('current_task'),
            error=data.get('error') or None,
            last_updated=data.get('last_updated')
        )
    
    def to_dict(self) -> Dict:
        return {
            'robot_id': self.robot_id,
            'state': self.state,
            'battery_level': self.battery_level,
            'is_connected': self.is_connected,
            'position': {'x': self.position_x, 'y': self.position_y},
            'current_task': self.current_task,
            'error': self.error,
            'last_updated': self.last_updated or datetime.now(timezone.utc).isoformat()
        }


class MockKafkaService:
    """
    Mock Kafka service for development without a real Kafka cluster.
    Simulates robot status updates with realistic data.
    """
    
    def __init__(self, config: Optional[KafkaConfig] = None):
        self.config = config or get_config().kafka
        self._running = False
        self._mock_task: Optional[asyncio.Task] = None
        
        # Store simulated robot statuses
        self._robot_statuses: Dict[str, RobotStatus] = {}
        self._last_update: Optional[datetime] = None
        
        # Callbacks for status updates
        self._status_callbacks: Set[Callable] = set()
        
        # Robot states for simulation
        self._robot_states = ['WORKING', 'FREE', 'ERROR', 'CHARGING', 'DISCONNECTED']
        self._robot_tasks = ['picking', 'putaway', 'transport', 'charging', None]
        
        logger.info("MockKafkaService initialized (Kafka mock mode enabled)")
    
    async def start(self):
        """Start mock data generation"""
        if self._running:
            return
        
        self._running = True
        self._initialize_mock_robots()
        self._mock_task = asyncio.create_task(self._generate_mock_updates())
        logger.info("MockKafkaService started - generating simulated robot data")
    
    async def stop(self):
        """Stop mock data generation"""
        self._running = False
        if self._mock_task:
            self._mock_task.cancel()
            try:
                await self._mock_task
            except asyncio.CancelledError:
                pass
        logger.info("MockKafkaService stopped")
    
    def _initialize_mock_robots(self):
        """Initialize mock robot statuses"""
        for i in range(1, 26):
            robot_id = f"BOT{i:03d}"
            state = random.choice(self._robot_states[:3])  # Mostly working/free
            self._robot_statuses[robot_id] = RobotStatus(
                robot_id=robot_id,
                state=state,
                battery_level=random.randint(40, 100),
                is_connected=state != 'DISCONNECTED',
                position_x=random.uniform(-10, 50),
                position_y=random.uniform(-10, 30),
                current_task=random.choice(self._robot_tasks) if state == 'WORKING' else None,
                last_updated=datetime.now(timezone.utc).isoformat()
            )
    
    async def _generate_mock_updates(self):
        """Generate periodic mock robot status updates"""
        poll_interval = self.config.poll_interval
        
        while self._running:
            try:
                await asyncio.sleep(poll_interval)
                
                # Randomly update some robots
                updated_robots = []
                for robot_id, status in self._robot_statuses.items():
                    if random.random() < 0.3:  # 30% chance to update each robot
                        # Update battery (slowly drain or charge)
                        if status.state == 'CHARGING':
                            new_battery = min(100, status.battery_level + random.randint(1, 3))
                        else:
                            new_battery = max(0, status.battery_level - random.randint(0, 2))
                        
                        # Possibly change state
                        if random.random() < 0.1:  # 10% chance to change state
                            new_state = random.choice(self._robot_states)
                        else:
                            new_state = status.state
                        
                        # Update position slightly
                        new_x = status.position_x + random.uniform(-0.5, 0.5)
                        new_y = status.position_y + random.uniform(-0.5, 0.5)
                        
                        # Create updated status
                        updated_status = RobotStatus(
                            robot_id=robot_id,
                            state=new_state,
                            battery_level=new_battery,
                            is_connected=new_state != 'DISCONNECTED',
                            position_x=new_x,
                            position_y=new_y,
                            current_task=random.choice(self._robot_tasks) if new_state == 'WORKING' else None,
                            last_updated=datetime.now(timezone.utc).isoformat()
                        )
                        self._robot_statuses[robot_id] = updated_status
                        updated_robots.append(updated_status)
                
                if updated_robots:
                    self._last_update = datetime.now(timezone.utc)
                    
                    # Notify callbacks
                    for callback in self._status_callbacks:
                        try:
                            if asyncio.iscoroutinefunction(callback):
                                await callback(updated_robots)
                            else:
                                callback(updated_robots)
                        except Exception as e:
                            logger.error(f"Error in mock status callback: {e}")
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in mock data generation: {e}")
    
    async def request_robot_status(self, robot_ids: Optional[List[str]] = None) -> str:
        """Simulate a robot status request"""
        request_id = str(uuid.uuid4())
        logger.info(f"Mock request for robot status (id: {request_id})")
        return request_id
    
    async def request_and_wait(
        self, 
        robot_ids: Optional[List[str]] = None,
        timeout: float = 30.0
    ) -> List[RobotStatus]:
        """Return current mock robot statuses"""
        if robot_ids:
            return [self._robot_statuses[rid] for rid in robot_ids if rid in self._robot_statuses]
        return list(self._robot_statuses.values())
    
    def register_callback(self, callback: Callable):
        """Register a callback for robot status updates"""
        self._status_callbacks.add(callback)
    
    def unregister_callback(self, callback: Callable):
        """Unregister a status update callback"""
        self._status_callbacks.discard(callback)
    
    def get_robot_statuses(self) -> List[RobotStatus]:
        """Get all current robot statuses"""
        return list(self._robot_statuses.values())
    
    def get_robot_status(self, robot_id: str) -> Optional[RobotStatus]:
        """Get status for a specific robot"""
        return self._robot_statuses.get(robot_id)
    
    def get_last_update(self) -> Optional[datetime]:
        """Get timestamp of last status update"""
        return self._last_update
    
    def is_connected(self) -> bool:
        """Mock is always 'connected'"""
        return self._running


class KafkaService:
    """
    Kafka integration service for Map Viewer
    
    Handles publishing request messages and consuming response messages
    with fully configurable topics and message names.
    """
    
    def __init__(self, config: Optional[KafkaConfig] = None):
        self.config = config or get_config().kafka
        self.producer = None
        self.consumer = None
        self._running = False
        self._consumer_task: Optional[asyncio.Task] = None
        
        # Store latest robot statuses
        self._robot_statuses: Dict[str, RobotStatus] = {}
        self._last_update: Optional[datetime] = None
        
        # Callbacks for status updates
        self._status_callbacks: Set[Callable] = set()
        
        # Pending requests (for request-response correlation)
        self._pending_requests: Dict[str, asyncio.Future] = {}
        
        logger.info(f"KafkaService initialized with config:")
        logger.info(f"  Bootstrap servers: {self.config.bootstrap_servers}")
        logger.info(f"  Request topic: {self.config.request_topic}")
        logger.info(f"  Response topic: {self.config.response_topic}")
        logger.info(f"  Request message name: {self.config.request_message_name}")
        logger.info(f"  Response message name: {self.config.response_message_name}")
    
    async def start(self):
        """Start Kafka producer and consumer"""
        if not KAFKA_AVAILABLE:
            raise RuntimeError("aiokafka is not installed. Use mock mode instead.")
        
        if self._running:
            logger.warning("KafkaService already running")
            return
        
        self._running = True
        
        # Start producer
        await self._start_producer()
        
        # Start consumer
        await self._start_consumer()
        
        logger.info("KafkaService started successfully")
    
    async def stop(self):
        """Stop Kafka connections gracefully"""
        self._running = False
        
        # Cancel consumer task
        if self._consumer_task:
            self._consumer_task.cancel()
            try:
                await self._consumer_task
            except asyncio.CancelledError:
                pass
        
        # Stop consumer
        if self.consumer:
            await self.consumer.stop()
            self.consumer = None
        
        # Stop producer
        if self.producer:
            await self.producer.stop()
            self.producer = None
        
        logger.info("KafkaService stopped")
    
    async def _start_producer(self):
        """Initialize and start Kafka producer"""
        try:
            producer_config = {
                'bootstrap_servers': self.config.bootstrap_servers,
                'value_serializer': lambda v: json.dumps(v).encode('utf-8'),
                'key_serializer': lambda k: k.encode('utf-8') if k else None,
            }
            
            # Add security config if needed
            if self.config.security_protocol != 'PLAINTEXT':
                producer_config['security_protocol'] = self.config.security_protocol
                if self.config.sasl_mechanism:
                    producer_config['sasl_mechanism'] = self.config.sasl_mechanism
                    producer_config['sasl_plain_username'] = self.config.sasl_username
                    producer_config['sasl_plain_password'] = self.config.sasl_password
            
            self.producer = AIOKafkaProducer(**producer_config)
            await self.producer.start()
            logger.info(f"Kafka producer connected to {self.config.bootstrap_servers}")
            
        except Exception as e:
            logger.error(f"Failed to start Kafka producer: {e}")
            self.producer = None
            raise
    
    async def _start_consumer(self):
        """Initialize and start Kafka consumer"""
        try:
            consumer_config = {
                'bootstrap_servers': self.config.bootstrap_servers,
                'group_id': self.config.consumer_group,
                'auto_offset_reset': self.config.auto_offset_reset,
                'value_deserializer': lambda v: json.loads(v.decode('utf-8')),
            }
            
            # Add security config if needed
            if self.config.security_protocol != 'PLAINTEXT':
                consumer_config['security_protocol'] = self.config.security_protocol
                if self.config.sasl_mechanism:
                    consumer_config['sasl_mechanism'] = self.config.sasl_mechanism
                    consumer_config['sasl_plain_username'] = self.config.sasl_username
                    consumer_config['sasl_plain_password'] = self.config.sasl_password
            
            self.consumer = AIOKafkaConsumer(
                self.config.response_topic,
                **consumer_config
            )
            await self.consumer.start()
            logger.info(f"Kafka consumer subscribed to {self.config.response_topic}")
            
            # Start consumer loop
            self._consumer_task = asyncio.create_task(self._consume_messages())
            
        except Exception as e:
            logger.error(f"Failed to start Kafka consumer: {e}")
            self.consumer = None
            raise
    
    async def _consume_messages(self):
        """Consume and process messages from Kafka"""
        retry_count = 0
        
        while self._running:
            try:
                async for message in self.consumer:
                    if not self._running:
                        break
                    
                    retry_count = 0  # Reset on successful message
                    await self._process_message(message.value)
                    
            except asyncio.CancelledError:
                break
            except KafkaConnectionError as e:
                retry_count += 1
                if retry_count <= self.config.max_retries:
                    logger.warning(f"Kafka connection lost, retrying ({retry_count}/{self.config.max_retries})...")
                    await asyncio.sleep(self.config.retry_backoff_ms / 1000)
                else:
                    logger.error(f"Kafka connection failed after {self.config.max_retries} retries")
                    break
            except Exception as e:
                logger.error(f"Error consuming Kafka messages: {e}")
                await asyncio.sleep(1)
    
    async def _process_message(self, message: Dict):
        """Process a single Kafka message"""
        config = get_config()
        
        # Debug logging
        if config.features.debug_logging:
            logger.debug(f"Received Kafka message: {json.dumps(message, indent=2)}")
        
        # Filter by message name
        message_name = message.get('name', '')
        if message_name != self.config.response_message_name:
            logger.debug(f"Ignoring message with name '{message_name}' (expected '{self.config.response_message_name}')")
            return
        
        # Filter by response_routing if applicable
        response_routing = message.get('response_routing', '')
        entity_id = message.get('entity_id', '')
        
        # Check if this message is for us
        # Accept if response_routing matches OR if we have a pending request for this entity_id
        if response_routing and response_routing != self.config.response_routing:
            if entity_id not in self._pending_requests:
                logger.debug(f"Ignoring message with routing '{response_routing}'")
                return
        
        # Extract payload
        payload = message.get('payload', {})
        status = payload.get('status', '')
        
        if status != 'success':
            error_msg = payload.get('message', 'Unknown error')
            logger.warning(f"Received error response: {error_msg}")
            return
        
        # Parse robot statuses
        robot_statuses = payload.get('robot_status', [])
        if not robot_statuses:
            logger.debug("No robot statuses in message")
            return
        
        # Update internal state
        updated_robots = []
        for robot_data in robot_statuses:
            try:
                robot = RobotStatus.from_dict(robot_data)
                self._robot_statuses[robot.robot_id] = robot
                updated_robots.append(robot)
            except Exception as e:
                logger.warning(f"Failed to parse robot status: {e}")
        
        self._last_update = datetime.now(timezone.utc)
        
        logger.info(f"Updated {len(updated_robots)} robot statuses from Kafka")
        
        # Notify callbacks
        for callback in self._status_callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    await callback(updated_robots)
                else:
                    callback(updated_robots)
            except Exception as e:
                logger.error(f"Error in status callback: {e}")
        
        # Resolve pending request if applicable
        if entity_id in self._pending_requests:
            future = self._pending_requests.pop(entity_id)
            if not future.done():
                future.set_result(updated_robots)
    
    async def request_robot_status(self, robot_ids: Optional[List[str]] = None) -> str:
        """
        Send a request for robot status via Kafka
        
        Args:
            robot_ids: List of specific robot IDs to request. Empty = all robots.
        
        Returns:
            Request ID (entity_id) for correlation
        """
        if not self.producer:
            raise RuntimeError("Kafka producer not initialized")
        
        # Build request message using configured values
        request_id = str(uuid.uuid4())
        entity_id = str(uuid.uuid4())
        
        request_message = {
            "id": request_id,
            "name": self.config.request_message_name,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "source_service": self.config.source_service,
            "context": {
                "execution_id": request_id
            },
            "response_routing": self.config.response_routing,
            "entity_id": entity_id,
            "payload": {
                "robot_id": robot_ids or []
            }
        }
        
        config = get_config()
        if config.features.debug_logging:
            logger.debug(f"Sending Kafka request: {json.dumps(request_message, indent=2)}")
        
        # Publish to request topic
        try:
            await self.producer.send_and_wait(
                self.config.request_topic,
                value=request_message,
                key=entity_id
            )
            logger.info(f"Sent robot status request (entity_id: {entity_id})")
            return entity_id
            
        except Exception as e:
            logger.error(f"Failed to send Kafka request: {e}")
            raise
    
    async def request_and_wait(
        self, 
        robot_ids: Optional[List[str]] = None,
        timeout: float = 30.0
    ) -> List[RobotStatus]:
        """
        Send a request and wait for the response
        
        Args:
            robot_ids: List of specific robot IDs to request
            timeout: Timeout in seconds
        
        Returns:
            List of RobotStatus objects
        """
        entity_id = await self.request_robot_status(robot_ids)
        
        # Create future for this request
        future = asyncio.get_event_loop().create_future()
        self._pending_requests[entity_id] = future
        
        try:
            result = await asyncio.wait_for(future, timeout=timeout)
            return result
        except asyncio.TimeoutError:
            self._pending_requests.pop(entity_id, None)
            logger.warning(f"Request {entity_id} timed out after {timeout}s")
            raise
    
    def register_callback(self, callback: Callable):
        """Register a callback for robot status updates"""
        self._status_callbacks.add(callback)
    
    def unregister_callback(self, callback: Callable):
        """Unregister a status update callback"""
        self._status_callbacks.discard(callback)
    
    def get_robot_statuses(self) -> List[RobotStatus]:
        """Get all current robot statuses"""
        return list(self._robot_statuses.values())
    
    def get_robot_status(self, robot_id: str) -> Optional[RobotStatus]:
        """Get status for a specific robot"""
        return self._robot_statuses.get(robot_id)
    
    def get_last_update(self) -> Optional[datetime]:
        """Get timestamp of last status update"""
        return self._last_update
    
    def is_connected(self) -> bool:
        """Check if Kafka connections are active"""
        producer_ok = self.producer is not None
        consumer_ok = self.consumer is not None
        return producer_ok and consumer_ok and self._running


# Global service instance
_kafka_service = None

def get_kafka_service():
    """Get or create the global Kafka service instance (mock or real based on config)"""
    global _kafka_service
    if _kafka_service is None:
        config = get_config()
        if config.features.kafka_enabled and KAFKA_AVAILABLE:
            logger.info("Creating real Kafka service")
            _kafka_service = KafkaService()
        else:
            logger.info("Creating mock Kafka service (kafka_enabled=False or aiokafka not available)")
            _kafka_service = MockKafkaService()
    return _kafka_service

async def init_kafka_service():
    """Initialize and start the Kafka service"""
    service = get_kafka_service()
    await service.start()
    return service

async def shutdown_kafka_service():
    """Shutdown the Kafka service"""
    global _kafka_service
    if _kafka_service:
        await _kafka_service.stop()
        _kafka_service = None
