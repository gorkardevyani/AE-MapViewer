"""
WebSocket Manager for Real-time Robot Status Updates

Provides:
- WebSocket endpoint for frontend to receive live robot status
- Automatic broadcasting of Kafka updates to all connected clients
- Connection management and heartbeat
"""

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Set, Dict, Any, Optional
from fastapi import WebSocket, WebSocketDisconnect
from dataclasses import dataclass

from kafka_config import get_config
from kafka_service import get_kafka_service, RobotStatus

logger = logging.getLogger(__name__)


@dataclass
class WebSocketClient:
    """Represents a connected WebSocket client"""
    websocket: WebSocket
    connected_at: datetime
    last_heartbeat: datetime
    subscribed_robots: Set[str]  # Empty = all robots


class WebSocketManager:
    """
    Manages WebSocket connections for real-time robot status updates
    """
    
    def __init__(self):
        self._clients: Dict[str, WebSocketClient] = {}
        self._heartbeat_task: Optional[asyncio.Task] = None
        self._running = False
        
        # Register with Kafka service for updates
        kafka_service = get_kafka_service()
        kafka_service.register_callback(self._on_robot_status_update)
    
    async def start(self):
        """Start the WebSocket manager"""
        if self._running:
            return
        
        self._running = True
        config = get_config()
        
        # Start heartbeat task
        self._heartbeat_task = asyncio.create_task(
            self._heartbeat_loop(config.websocket.heartbeat_interval)
        )
        
        logger.info("WebSocket manager started")
    
    async def stop(self):
        """Stop the WebSocket manager"""
        self._running = False
        
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
            try:
                await self._heartbeat_task
            except asyncio.CancelledError:
                pass
        
        # Close all connections
        for client_id in list(self._clients.keys()):
            await self.disconnect(client_id)
        
        logger.info("WebSocket manager stopped")
    
    async def connect(self, websocket: WebSocket, client_id: str) -> bool:
        """
        Accept a new WebSocket connection
        
        Args:
            websocket: FastAPI WebSocket instance
            client_id: Unique identifier for this client
        
        Returns:
            True if connection successful
        """
        try:
            await websocket.accept()
            
            client = WebSocketClient(
                websocket=websocket,
                connected_at=datetime.now(timezone.utc),
                last_heartbeat=datetime.now(timezone.utc),
                subscribed_robots=set()
            )
            
            self._clients[client_id] = client
            
            logger.info(f"WebSocket client connected: {client_id}")
            
            # Send initial status
            await self._send_initial_status(client_id)
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to accept WebSocket connection: {e}")
            return False
    
    async def disconnect(self, client_id: str):
        """Disconnect a WebSocket client"""
        client = self._clients.pop(client_id, None)
        if client:
            try:
                await client.websocket.close()
            except Exception:
                pass
            logger.info(f"WebSocket client disconnected: {client_id}")
    
    async def _send_initial_status(self, client_id: str):
        """Send current robot statuses to a newly connected client"""
        kafka_service = get_kafka_service()
        statuses = kafka_service.get_robot_statuses()
        
        if statuses:
            await self.send_to_client(client_id, {
                "type": "initial_status",
                "data": {
                    "robots": [s.to_dict() for s in statuses],
                    "timestamp": datetime.now(timezone.utc).isoformat()
                }
            })
    
    async def send_to_client(self, client_id: str, message: Dict[str, Any]):
        """Send a message to a specific client"""
        client = self._clients.get(client_id)
        if not client:
            return
        
        try:
            await client.websocket.send_json(message)
        except Exception as e:
            logger.warning(f"Failed to send to client {client_id}: {e}")
            await self.disconnect(client_id)
    
    async def broadcast(self, message: Dict[str, Any], robot_ids: Optional[Set[str]] = None):
        """
        Broadcast a message to all connected clients
        
        Args:
            message: Message to broadcast
            robot_ids: If provided, only send to clients subscribed to these robots
        """
        disconnected = []
        
        for client_id, client in self._clients.items():
            # Check subscription filter
            if robot_ids and client.subscribed_robots:
                if not robot_ids.intersection(client.subscribed_robots):
                    continue
            
            try:
                await client.websocket.send_json(message)
            except Exception as e:
                logger.warning(f"Failed to broadcast to client {client_id}: {e}")
                disconnected.append(client_id)
        
        # Clean up disconnected clients
        for client_id in disconnected:
            await self.disconnect(client_id)
    
    async def _on_robot_status_update(self, robots: list):
        """Callback for Kafka robot status updates"""
        if not robots:
            return
        
        # Build update message
        message = {
            "type": "robot_status_update",
            "data": {
                "robots": [r.to_dict() if hasattr(r, 'to_dict') else r for r in robots],
                "timestamp": datetime.now(timezone.utc).isoformat()
            }
        }
        
        # Get robot IDs for subscription filtering
        robot_ids = {r.robot_id if hasattr(r, 'robot_id') else r.get('robot_id') for r in robots}
        
        await self.broadcast(message, robot_ids)
    
    async def handle_client_message(self, client_id: str, message: Dict[str, Any]):
        """
        Handle a message from a client
        
        Supported message types:
        - subscribe: Subscribe to specific robot IDs
        - unsubscribe: Unsubscribe from robot IDs
        - request_status: Request current status
        - ping: Heartbeat ping
        """
        client = self._clients.get(client_id)
        if not client:
            return
        
        msg_type = message.get('type', '')
        
        if msg_type == 'subscribe':
            robot_ids = message.get('robot_ids', [])
            client.subscribed_robots.update(robot_ids)
            await self.send_to_client(client_id, {
                "type": "subscribed",
                "data": {"robot_ids": list(client.subscribed_robots)}
            })
        
        elif msg_type == 'unsubscribe':
            robot_ids = message.get('robot_ids', [])
            client.subscribed_robots.difference_update(robot_ids)
            await self.send_to_client(client_id, {
                "type": "unsubscribed",
                "data": {"robot_ids": list(client.subscribed_robots)}
            })
        
        elif msg_type == 'request_status':
            await self._send_initial_status(client_id)
        
        elif msg_type == 'ping':
            client.last_heartbeat = datetime.now(timezone.utc)
            await self.send_to_client(client_id, {"type": "pong"})
    
    async def _heartbeat_loop(self, interval: int):
        """Send periodic heartbeat to all clients"""
        while self._running:
            try:
                await asyncio.sleep(interval)
                
                message = {
                    "type": "heartbeat",
                    "data": {"timestamp": datetime.now(timezone.utc).isoformat()}
                }
                
                await self.broadcast(message)
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in heartbeat loop: {e}")
    
    def get_client_count(self) -> int:
        """Get number of connected clients"""
        return len(self._clients)
    
    def get_client_info(self) -> list:
        """Get info about connected clients"""
        return [
            {
                "client_id": client_id,
                "connected_at": client.connected_at.isoformat(),
                "subscribed_robots": list(client.subscribed_robots)
            }
            for client_id, client in self._clients.items()
        ]


# Global instance
_ws_manager: Optional[WebSocketManager] = None

def get_ws_manager() -> WebSocketManager:
    """Get or create the global WebSocket manager"""
    global _ws_manager
    if _ws_manager is None:
        _ws_manager = WebSocketManager()
    return _ws_manager

async def init_ws_manager() -> WebSocketManager:
    """Initialize and start the WebSocket manager"""
    manager = get_ws_manager()
    await manager.start()
    return manager

async def shutdown_ws_manager():
    """Shutdown the WebSocket manager"""
    global _ws_manager
    if _ws_manager:
        await _ws_manager.stop()
        _ws_manager = None
