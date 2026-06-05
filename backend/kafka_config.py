"""
Kafka Configuration Manager for Map Viewer Backend

Loads configuration from YAML file with environment variable substitution.
All Kafka topics, message names, and routing fields are fully configurable.
"""

import os
import re
import yaml
import logging
from dataclasses import dataclass, field
from typing import Optional, List
from pathlib import Path

logger = logging.getLogger(__name__)

@dataclass
class KafkaConfig:
    """Kafka connection and message configuration"""
    # Connection
    bootstrap_servers: str = "localhost:9092"
    security_protocol: str = "PLAINTEXT"
    sasl_mechanism: Optional[str] = None
    sasl_username: Optional[str] = None
    sasl_password: Optional[str] = None
    
    # Topics
    request_topic: str = "robot.command"
    response_topic: str = "robot.events"
    
    # Message names
    request_message_name: str = "get-robot-status"
    response_message_name: str = "robot-status"
    
    # Service identification
    source_service: str = "map-viewer"
    response_routing: str = "pick-assist-map-viewer"
    
    # Consumer settings
    consumer_group: str = "map-viewer-consumer"
    auto_offset_reset: str = "latest"
    
    # Timeouts
    request_timeout_ms: int = 30000
    retry_backoff_ms: int = 1000
    max_retries: int = 3
    poll_interval: int = 5


@dataclass
class NavigationEventsConfig:
    """Configuration for navigation path events"""
    # Topic for navigation events
    topic: str = "pickassistdev-flacoval.pick-assist-robot.nav.events"
    # Message name to filter
    message_name: str = "robot-path-event"
    # Consumer group (separate from status consumer)
    consumer_group: str = "map-viewer-nav-events"
    # Source service filter (empty = accept all)
    source_service_filter: str = ""
    # Update interval for mock mode
    update_interval: int = 2


@dataclass
class WebSocketConfig:
    """WebSocket configuration"""
    enabled: bool = True
    robot_status_path: str = "/ws/robot-status"
    navigation_events_path: str = "/ws/navigation-events"
    heartbeat_interval: int = 30


@dataclass
class FeatureFlags:
    """Feature toggles"""
    kafka_enabled: bool = False
    navigation_events_enabled: bool = True
    allow_specific_robot_requests: bool = True
    debug_logging: bool = False


@dataclass
class AppConfig:
    """Complete application configuration"""
    kafka: KafkaConfig = field(default_factory=KafkaConfig)
    navigation_events: NavigationEventsConfig = field(default_factory=NavigationEventsConfig)
    websocket: WebSocketConfig = field(default_factory=WebSocketConfig)
    features: FeatureFlags = field(default_factory=FeatureFlags)


def substitute_env_vars(value: str) -> str:
    """
    Substitute environment variables in format ${VAR:-default}
    """
    if not isinstance(value, str):
        return value
    
    pattern = r'\$\{([^}:]+)(?::-([^}]*))?\}'
    
    def replace(match):
        var_name = match.group(1)
        default = match.group(2) if match.group(2) is not None else ""
        return os.environ.get(var_name, default)
    
    return re.sub(pattern, replace, value)


def process_config_dict(config_dict: dict) -> dict:
    """
    Recursively process config dictionary and substitute env vars
    """
    result = {}
    for key, value in config_dict.items():
        if isinstance(value, dict):
            result[key] = process_config_dict(value)
        elif isinstance(value, str):
            result[key] = substitute_env_vars(value)
        else:
            result[key] = value
    return result


def load_config(config_path: Optional[str] = None) -> AppConfig:
    """
    Load configuration from YAML file with environment variable substitution
    
    Args:
        config_path: Path to config file. If None, uses default location.
    
    Returns:
        AppConfig object with all settings
    """
    # Default config path
    if config_path is None:
        config_path = os.environ.get(
            "KAFKA_CONFIG_PATH",
            str(Path(__file__).parent / "config" / "kafka_config.yaml")
        )
    
    config = AppConfig()
    
    # Try to load from file
    if os.path.exists(config_path):
        try:
            with open(config_path, 'r') as f:
                raw_config = yaml.safe_load(f)
            
            if raw_config:
                # Process environment variable substitution
                processed = process_config_dict(raw_config)
                
                # Load Kafka config
                if 'kafka' in processed:
                    kafka_cfg = processed['kafka']
                    config.kafka = KafkaConfig(
                        bootstrap_servers=kafka_cfg.get('bootstrap_servers', config.kafka.bootstrap_servers),
                        security_protocol=kafka_cfg.get('security_protocol', config.kafka.security_protocol),
                        sasl_mechanism=kafka_cfg.get('sasl_mechanism') or None,
                        sasl_username=kafka_cfg.get('sasl_username') or None,
                        sasl_password=kafka_cfg.get('sasl_password') or None,
                        request_topic=kafka_cfg.get('request_topic', config.kafka.request_topic),
                        response_topic=kafka_cfg.get('response_topic', config.kafka.response_topic),
                        request_message_name=kafka_cfg.get('request_message_name', config.kafka.request_message_name),
                        response_message_name=kafka_cfg.get('response_message_name', config.kafka.response_message_name),
                        source_service=kafka_cfg.get('source_service', config.kafka.source_service),
                        response_routing=kafka_cfg.get('response_routing', config.kafka.response_routing),
                        consumer_group=kafka_cfg.get('consumer_group', config.kafka.consumer_group),
                        auto_offset_reset=kafka_cfg.get('auto_offset_reset', config.kafka.auto_offset_reset),
                        request_timeout_ms=int(kafka_cfg.get('request_timeout_ms', config.kafka.request_timeout_ms)),
                        retry_backoff_ms=int(kafka_cfg.get('retry_backoff_ms', config.kafka.retry_backoff_ms)),
                        max_retries=int(kafka_cfg.get('max_retries', config.kafka.max_retries)),
                        poll_interval=int(kafka_cfg.get('poll_interval', config.kafka.poll_interval)),
                    )
                
                # Load WebSocket config
                if 'websocket' in processed:
                    ws_cfg = processed['websocket']
                    config.websocket = WebSocketConfig(
                        enabled=ws_cfg.get('enabled', config.websocket.enabled),
                        robot_status_path=ws_cfg.get('robot_status_path', ws_cfg.get('path', config.websocket.robot_status_path)),
                        navigation_events_path=ws_cfg.get('navigation_events_path', config.websocket.navigation_events_path),
                        heartbeat_interval=int(ws_cfg.get('heartbeat_interval', config.websocket.heartbeat_interval)),
                    )
                
                # Load navigation events config
                if 'navigation_events' in processed:
                    nav_cfg = processed['navigation_events']
                    config.navigation_events = NavigationEventsConfig(
                        topic=nav_cfg.get('topic', config.navigation_events.topic),
                        message_name=nav_cfg.get('message_name', config.navigation_events.message_name),
                        consumer_group=nav_cfg.get('consumer_group', config.navigation_events.consumer_group),
                        source_service_filter=nav_cfg.get('source_service_filter', config.navigation_events.source_service_filter) or "",
                        update_interval=int(nav_cfg.get('update_interval', config.navigation_events.update_interval)),
                    )
                
                # Load feature flags
                if 'features' in processed:
                    feat_cfg = processed['features']
                    config.features = FeatureFlags(
                        kafka_enabled=str(feat_cfg.get('kafka_enabled', config.features.kafka_enabled)).lower() == 'true',
                        navigation_events_enabled=str(feat_cfg.get('navigation_events_enabled', config.features.navigation_events_enabled)).lower() == 'true',
                        allow_specific_robot_requests=feat_cfg.get('allow_specific_robot_requests', config.features.allow_specific_robot_requests),
                        debug_logging=str(feat_cfg.get('debug_logging', config.features.debug_logging)).lower() == 'true',
                    )
                
                logger.info(f"Loaded Kafka configuration from {config_path}")
                
        except Exception as e:
            logger.warning(f"Failed to load config from {config_path}: {e}. Using defaults.")
    else:
        logger.warning(f"Config file not found at {config_path}. Using defaults.")
    
    # Override with direct environment variables (highest priority)
    if os.environ.get('KAFKA_BOOTSTRAP_SERVERS'):
        config.kafka.bootstrap_servers = os.environ['KAFKA_BOOTSTRAP_SERVERS']
    if os.environ.get('KAFKA_REQUEST_TOPIC'):
        config.kafka.request_topic = os.environ['KAFKA_REQUEST_TOPIC']
    if os.environ.get('KAFKA_RESPONSE_TOPIC'):
        config.kafka.response_topic = os.environ['KAFKA_RESPONSE_TOPIC']
    if os.environ.get('KAFKA_ENABLED'):
        config.features.kafka_enabled = os.environ['KAFKA_ENABLED'].lower() == 'true'
    
    return config


# Global config instance
_config: Optional[AppConfig] = None

def get_config() -> AppConfig:
    """Get the global configuration instance"""
    global _config
    if _config is None:
        _config = load_config()
    return _config

def reload_config(config_path: Optional[str] = None) -> AppConfig:
    """Reload configuration from file"""
    global _config
    _config = load_config(config_path)
    return _config
