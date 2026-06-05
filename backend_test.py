#!/usr/bin/env python3
"""
Backend API Testing for GreyOrange Robot Fleet Manager
Testing the Floor Plan Configuration Shared Storage Backend implementation:
1. Save Floor Plan Config (Admin) - POST /api/floor-plan/config
2. Get Floor Plan Config (Admin) - GET /api/floor-plan/config
3. Get Floor Plan Config (Operator - Different User) - GET /api/floor-plan/config
4. Save Floor Plan Config (Operator - Should Fail) - POST /api/floor-plan/config
5. Delete Floor Plan Config (Operator - Should Fail) - DELETE /api/floor-plan/config
6. Delete Floor Plan Config (Admin) - DELETE /api/floor-plan/config
7. Get Floor Plan Config After Delete - GET /api/floor-plan/config
"""

import requests
import json
import os
import asyncio
import websockets
from datetime import datetime, timezone

# Get backend URL from frontend .env
BACKEND_URL = "https://warehouse-map-view.preview.emergentagent.com/api"
WS_URL = "wss://warehouse-map-view.preview.emergentagent.com/ws/robot-status"

class BackendTester:
    def __init__(self):
        self.base_url = BACKEND_URL
        self.admin_token = None
        self.dev_token = None
        self.session = requests.Session()
        
    def log(self, message):
        timestamp = datetime.now().strftime("%H:%M:%S")
        print(f"[{timestamp}] {message}")
        
    def test_authentication(self):
        """Test authentication for admin and dev users"""
        self.log("=== Testing Authentication ===")
        
        # Test admin login
        admin_response = self.session.post(f"{self.base_url}/auth/login", json={
            "username": "admin",
            "password": "admin123"
        })
        
        if admin_response.status_code == 200:
            admin_data = admin_response.json()
            self.admin_token = admin_data["access_token"]
            self.log("✅ Admin login successful")
            self.log(f"   Admin user: {admin_data['user']['username']}, role: {admin_data['user']['role']}")
        else:
            self.log(f"❌ Admin login failed: {admin_response.status_code} - {admin_response.text}")
            return False
            
        # Test dev login  
        dev_response = self.session.post(f"{self.base_url}/auth/login", json={
            "username": "dev", 
            "password": "dev123"
        })
        
        if dev_response.status_code == 200:
            dev_data = dev_response.json()
            self.dev_token = dev_data["access_token"]
            self.log("✅ Dev login successful")
            self.log(f"   Dev user: {dev_data['user']['username']}, role: {dev_data['user']['role']}")
        else:
            self.log(f"❌ Dev login failed: {dev_response.status_code} - {dev_response.text}")
            return False
            
        return True
        
    def test_kafka_status_endpoint(self):
        """Test Kafka status endpoint - GET /api/kafka/status"""
        self.log("\n=== Testing Kafka Status Endpoint ===")
        
        if not self.admin_token:
            self.log("❌ No admin token available")
            return False
            
        headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        # Test Kafka status endpoint
        response = self.session.get(f"{self.base_url}/kafka/status", headers=headers)
        
        if response.status_code == 200:
            data = response.json()
            self.log("✅ Kafka Status API working")
            
            # Verify expected mock mode values
            expected_values = {
                "enabled": False,
                "mode": "mock", 
                "connected": True,
                "robot_count": 25
            }
            
            all_correct = True
            for key, expected in expected_values.items():
                actual = data.get(key)
                if actual == expected:
                    self.log(f"   ✅ {key}: {actual} (expected: {expected})")
                else:
                    self.log(f"   ❌ {key}: {actual} (expected: {expected})")
                    all_correct = False
            
            # Check additional fields
            if "websocket_clients" in data:
                self.log(f"   ✅ websocket_clients: {data['websocket_clients']}")
            if "config" in data:
                config = data["config"]
                self.log(f"   ✅ config.bootstrap_servers: {config.get('bootstrap_servers')}")
                self.log(f"   ✅ config.request_topic: {config.get('request_topic')}")
                self.log(f"   ✅ config.response_topic: {config.get('response_topic')}")
            
            return all_correct
        else:
            self.log(f"❌ Kafka Status API failed: {response.status_code} - {response.text}")
            return False

    def test_kafka_robots_endpoint(self):
        """Test Kafka robots endpoint - GET /api/kafka/robots"""
        self.log("\n=== Testing Kafka Robots Endpoint ===")
        
        if not self.admin_token:
            self.log("❌ No admin token available")
            return False
            
        headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        # Test Kafka robots endpoint
        response = self.session.get(f"{self.base_url}/kafka/robots", headers=headers)
        
        if response.status_code == 200:
            data = response.json()
            robots = data.get("robots", [])
            total = data.get("total", 0)
            source = data.get("source", "")
            
            self.log(f"✅ Kafka Robots API working - {len(robots)} robots returned")
            self.log(f"   Total: {total}, Source: {source}")
            
            # Verify we have 25 robots
            if len(robots) == 25:
                self.log("✅ Correct number of robots (25)")
            else:
                self.log(f"❌ Expected 25 robots, got {len(robots)}")
                return False
            
            # Verify source is "mock"
            if source == "mock":
                self.log("✅ Source is 'mock' as expected")
            else:
                self.log(f"❌ Expected source 'mock', got '{source}'")
                return False
            
            # Check robot data structure
            if robots:
                sample_robot = robots[0]
                required_fields = ["robot_id", "state", "battery_level", "is_connected", "position", "current_task", "last_updated"]
                missing_fields = [field for field in required_fields if field not in sample_robot]
                
                if not missing_fields:
                    self.log("✅ Robot data structure valid")
                    self.log(f"   Sample robot: {sample_robot['robot_id']} - State: {sample_robot['state']}, Battery: {sample_robot['battery_level']}%")
                    
                    # Check position structure
                    position = sample_robot.get("position", {})
                    if isinstance(position, dict) and "x" in position and "y" in position:
                        self.log(f"   Position: x={position['x']}, y={position['y']}")
                    else:
                        self.log("❌ Position structure invalid")
                        return False
                        
                else:
                    self.log(f"❌ Robot data missing fields: {missing_fields}")
                    return False
            
            return True
        else:
            self.log(f"❌ Kafka Robots API failed: {response.status_code} - {response.text}")
            return False

    def test_kafka_single_robot_endpoint(self):
        """Test single robot status - GET /api/kafka/robot/{robot_id}"""
        self.log("\n=== Testing Single Robot Status Endpoint ===")
        
        if not self.admin_token:
            self.log("❌ No admin token available")
            return False
            
        headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        # Test with BOT001
        robot_id = "BOT001"
        response = self.session.get(f"{self.base_url}/kafka/robot/{robot_id}", headers=headers)
        
        if response.status_code == 200:
            data = response.json()
            source = data.get("source", "")
            robot_data = data.get("robot")
            
            self.log(f"✅ Single Robot API working for {robot_id}")
            self.log(f"   Source: {source}")
            
            # Verify source is "mock"
            if source == "mock":
                self.log("✅ Source is 'mock' as expected")
            else:
                self.log(f"❌ Expected source 'mock', got '{source}'")
                return False
            
            # Check robot data
            if robot_data and robot_data.get("robot_id") == robot_id:
                self.log(f"✅ Robot data returned for {robot_id}")
                self.log(f"   State: {robot_data.get('state')}, Battery: {robot_data.get('battery_level')}%")
                return True
            else:
                self.log(f"❌ Invalid robot data for {robot_id}")
                return False
        else:
            self.log(f"❌ Single Robot API failed: {response.status_code} - {response.text}")
            return False

    def test_kafka_config_endpoint(self):
        """Test Kafka config endpoint (admin only) - GET /api/kafka/config"""
        self.log("\n=== Testing Kafka Config Endpoint (Admin Only) ===")
        
        # Test with admin user
        if not self.admin_token:
            self.log("❌ No admin token available")
            return False
            
        admin_headers = {"Authorization": f"Bearer {self.admin_token}"}
        response = self.session.get(f"{self.base_url}/kafka/config", headers=admin_headers)
        
        if response.status_code == 200:
            self.log("✅ Kafka Config API working with admin user")
            data = response.json()
            if "kafka" in data or "features" in data or "websocket" in data:
                self.log("✅ Config data structure looks valid")
            else:
                self.log("⚠️  Unexpected config structure")
        else:
            self.log(f"❌ Kafka Config API failed with admin: {response.status_code} - {response.text}")
            return False
        
        # Test with operator user (should fail with 403)
        operator_response = self.session.post(f"{self.base_url}/auth/login", json={
            "username": "operator",
            "password": "operator123"
        })
        
        if operator_response.status_code == 200:
            operator_token = operator_response.json()["access_token"]
            operator_headers = {"Authorization": f"Bearer {operator_token}"}
            
            config_response = self.session.get(f"{self.base_url}/kafka/config", headers=operator_headers)
            
            if config_response.status_code == 403:
                self.log("✅ Kafka Config API correctly rejects non-admin user (403)")
                return True
            else:
                self.log(f"❌ Expected 403 for operator user, got {config_response.status_code}")
                return False
        else:
            self.log("❌ Failed to login as operator for permission test")
            return False

    async def test_websocket_connection(self):
        """Test WebSocket connection - /ws/robot-status"""
        self.log("\n=== Testing WebSocket Connection ===")
        
        try:
            # Connect to WebSocket
            async with websockets.connect(WS_URL) as websocket:
                self.log("✅ WebSocket connection established")
                
                # Wait for initial status message
                try:
                    initial_message = await asyncio.wait_for(websocket.recv(), timeout=5.0)
                    initial_data = json.loads(initial_message)
                    
                    if initial_data.get("type") == "initial_status":
                        self.log("✅ Received initial_status message")
                        robots = initial_data.get("data", {}).get("robots", [])
                        self.log(f"   Initial robots count: {len(robots)}")
                        
                        if len(robots) == 25:
                            self.log("✅ Correct number of robots in initial status")
                        else:
                            self.log(f"❌ Expected 25 robots in initial status, got {len(robots)}")
                    else:
                        self.log(f"⚠️  Unexpected initial message type: {initial_data.get('type')}")
                
                except asyncio.TimeoutError:
                    self.log("⚠️  No initial status message received within 5 seconds")
                
                # Test ping/pong
                ping_message = {"type": "ping"}
                await websocket.send(json.dumps(ping_message))
                self.log("✅ Sent ping message")
                
                try:
                    pong_response = await asyncio.wait_for(websocket.recv(), timeout=5.0)
                    pong_data = json.loads(pong_response)
                    
                    if pong_data.get("type") == "pong":
                        self.log("✅ Received pong response")
                        return True
                    else:
                        self.log(f"❌ Expected pong, got: {pong_data.get('type')}")
                        return False
                        
                except asyncio.TimeoutError:
                    self.log("❌ No pong response received within 5 seconds")
                    return False
                    
        except Exception as e:
            self.log(f"❌ WebSocket connection failed: {e}")
            self.log("⚠️  WebSocket endpoint may not be properly exposed through ingress")
            self.log("⚠️  This is a known infrastructure issue, not a backend code issue")
            return False

    def test_websocket_sync(self):
        """Synchronous wrapper for WebSocket test"""
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            result = loop.run_until_complete(self.test_websocket_connection())
            loop.close()
            return result
        except Exception as e:
            self.log(f"❌ WebSocket test failed: {e}")
            self.log("⚠️  WebSocket endpoint routing issue - infrastructure limitation")
            return False
        
    def test_documentation_apis(self):
        """Test documentation APIs that support Documentation Icons"""
        self.log("\n=== Testing Documentation APIs (Documentation Icons Support) ===")
        
        if not self.dev_token:
            self.log("❌ No dev token available")
            return False
            
        headers = {"Authorization": f"Bearer {self.dev_token}"}
        
        # Test documentation stats endpoint (for bell dropdown)
        stats_response = self.session.get(f"{self.base_url}/documentation/stats", headers=headers)
        
        if stats_response.status_code == 200:
            stats_data = stats_response.json()
            documented_count = stats_data.get("documented", 0)
            total_count = stats_data.get("total", 0)
            self.log(f"✅ Documentation Stats API working")
            self.log(f"   Documented sections: {documented_count}/{total_count}")
            
            # Check sections structure
            sections = stats_data.get("sections", [])
            if sections:
                sample_section = sections[0]
                required_fields = ["id", "name", "page", "documented"]
                missing_fields = [field for field in required_fields if field not in sample_section]
                
                if not missing_fields:
                    self.log("✅ Documentation sections structure valid")
                    undocumented = [s for s in sections if not s["documented"]]
                    self.log(f"   Undocumented sections: {len(undocumented)}")
                else:
                    self.log(f"❌ Documentation sections missing fields: {missing_fields}")
                    return False
            else:
                self.log("⚠️  No sections found in documentation stats")
                
        else:
            self.log(f"❌ Documentation Stats API failed: {stats_response.status_code} - {stats_response.text}")
            return False
            
        # Test saving documentation (for documentation modal functionality)
        test_doc = {
            "sectionId": "test-section-backend-test",
            "sectionName": "Backend Test Section",
            "description": "Test documentation entry from backend testing",
            "purpose": "Testing documentation save functionality",
            "dataSource": "Backend API Test"
        }
        
        save_response = self.session.post(f"{self.base_url}/documentation", 
                                        json=test_doc, headers=headers)
        
        if save_response.status_code == 200:
            self.log("✅ Documentation Save API working")
        else:
            self.log(f"❌ Documentation Save API failed: {save_response.status_code} - {save_response.text}")
            return False
            
        # Test retrieving the saved documentation
        get_response = self.session.get(f"{self.base_url}/documentation/test-section-backend-test", 
                                      headers=headers)
        
        if get_response.status_code == 200:
            doc_data = get_response.json()
            self.log("✅ Documentation Get API working")
            self.log(f"   Retrieved doc: {doc_data.get('sectionName')}")
        else:
            self.log(f"❌ Documentation Get API failed: {get_response.status_code}")
            return False
            
        return True
        
    def test_telemetry_apis(self):
        """Test telemetry APIs that support Bell Dropdown functionality"""
        self.log("\n=== Testing Telemetry APIs (Bell Dropdown Support) ===")
        
        if not self.dev_token:
            self.log("❌ No dev token available")
            return False
            
        headers = {"Authorization": f"Bearer {self.dev_token}"}
        
        # Test telemetry components endpoint
        components_response = self.session.get(f"{self.base_url}/telemetry/components", headers=headers)
        
        if components_response.status_code == 200:
            components_data = components_response.json()
            components = components_data.get("components", [])
            self.log(f"✅ Telemetry Components API working - {len(components)} components")
            
            # Check component structure
            if components:
                sample_component = components[0]
                required_fields = ["id", "name", "status", "dependencies", "external"]
                missing_fields = [field for field in required_fields if field not in sample_component]
                
                if not missing_fields:
                    self.log("✅ Component data structure valid")
                    healthy_count = len([c for c in components if c["status"] == "healthy"])
                    self.log(f"   Healthy components: {healthy_count}/{len(components)}")
                else:
                    self.log(f"❌ Component data missing fields: {missing_fields}")
                    return False
            else:
                self.log("⚠️  No components found")
                
        else:
            self.log(f"❌ Telemetry Components API failed: {components_response.status_code} - {components_response.text}")
            return False
            
        # Test telemetry health endpoint
        health_response = self.session.get(f"{self.base_url}/telemetry/health", headers=headers)
        
        if health_response.status_code == 200:
            health_data = health_response.json()
            self.log("✅ Telemetry Health API working")
            self.log(f"   Overall status: {health_data.get('overall_status')}")
            self.log(f"   Total: {health_data.get('total_components')}, Healthy: {health_data.get('healthy')}")
        else:
            self.log(f"❌ Telemetry Health API failed: {health_response.status_code}")
            return False
            
        # Test telemetry dependencies endpoint
        deps_response = self.session.get(f"{self.base_url}/telemetry/dependencies", headers=headers)
        
        if deps_response.status_code == 200:
            deps_data = deps_response.json()
            nodes = deps_data.get("nodes", [])
            edges = deps_data.get("edges", [])
            self.log("✅ Telemetry Dependencies API working")
            self.log(f"   Nodes: {len(nodes)}, Edges: {len(edges)}")
        else:
            self.log(f"❌ Telemetry Dependencies API failed: {deps_response.status_code}")
            return False
            
        return True
        
    def test_navigation_status_endpoint(self):
        """Test Navigation Status endpoint - GET /api/navigation/status"""
        self.log("\n=== Testing Navigation Status Endpoint ===")
        
        if not self.admin_token:
            self.log("❌ No admin token available")
            return False
            
        headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        # Test Navigation status endpoint
        response = self.session.get(f"{self.base_url}/navigation/status", headers=headers)
        
        if response.status_code == 200:
            data = response.json()
            self.log("✅ Navigation Status API working")
            
            # Verify expected mock mode values
            expected_values = {
                "enabled": True,
                "mode": "mock", 
                "connected": True,
                "robot_count": 25
            }
            
            all_correct = True
            for key, expected in expected_values.items():
                actual = data.get(key)
                if actual == expected:
                    self.log(f"   ✅ {key}: {actual} (expected: {expected})")
                else:
                    self.log(f"   ❌ {key}: {actual} (expected: {expected})")
                    all_correct = False
            
            # Check additional fields
            if "config" in data:
                config = data["config"]
                self.log(f"   ✅ config.topic: {config.get('topic')}")
                self.log(f"   ✅ config.message_name: {config.get('message_name')}")
            
            return all_correct
        else:
            self.log(f"❌ Navigation Status API failed: {response.status_code} - {response.text}")
            return False

    def test_navigation_paths_endpoint(self):
        """Test Navigation Paths endpoint - GET /api/navigation/paths"""
        self.log("\n=== Testing Navigation Paths Endpoint ===")
        
        if not self.admin_token:
            self.log("❌ No admin token available")
            return False
            
        headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        # Test Navigation paths endpoint
        response = self.session.get(f"{self.base_url}/navigation/paths", headers=headers)
        
        if response.status_code == 200:
            data = response.json()
            paths = data.get("paths", [])
            source = data.get("source", "")
            
            self.log(f"✅ Navigation Paths API working - {len(paths)} robot paths returned")
            self.log(f"   Source: {source}")
            
            # Verify we have 25 robot paths
            if len(paths) == 25:
                self.log("✅ Correct number of robot paths (25)")
            else:
                self.log(f"❌ Expected 25 robot paths, got {len(paths)}")
                return False
            
            # Verify source is "mock"
            if source == "mock":
                self.log("✅ Source is 'mock' as expected")
            else:
                self.log(f"❌ Expected source 'mock', got '{source}'")
                return False
            
            # Check robot path data structure
            if paths:
                sample_path = paths[0]
                required_fields = ["bot_id", "bot_name", "location", "eta", "current_marker", "destination_marker", "path", "full_planned_paths"]
                missing_fields = [field for field in required_fields if field not in sample_path]
                
                if not missing_fields:
                    self.log("✅ Robot path data structure valid")
                    self.log(f"   Sample robot: {sample_path['bot_id']} - Current: {sample_path['current_marker']}, Destination: {sample_path['destination_marker']}")
                    
                    # Check location structure
                    location = sample_path.get("location", {})
                    if isinstance(location, dict) and "x" in location and "y" in location:
                        self.log(f"   Location: x={location['x']}, y={location['y']}")
                    else:
                        self.log("❌ Location structure invalid")
                        return False
                        
                    # Check path structure
                    path = sample_path.get("path", [])
                    if isinstance(path, list):
                        self.log(f"   Path segments: {len(path)}")
                    else:
                        self.log("❌ Path structure invalid")
                        return False
                        
                else:
                    self.log(f"❌ Robot path data missing fields: {missing_fields}")
                    return False
            
            return True
        else:
            self.log(f"❌ Navigation Paths API failed: {response.status_code} - {response.text}")
            return False

    def test_navigation_single_robot_endpoint(self):
        """Test single robot navigation - GET /api/navigation/robot/{bot_id}"""
        self.log("\n=== Testing Single Robot Navigation Endpoint ===")
        
        if not self.admin_token:
            self.log("❌ No admin token available")
            return False
            
        headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        # Test with BOT001
        robot_id = "BOT001"
        response = self.session.get(f"{self.base_url}/navigation/robot/{robot_id}", headers=headers)
        
        if response.status_code == 200:
            data = response.json()
            source = data.get("source", "")
            robot_data = data.get("path_info")
            
            self.log(f"✅ Single Robot Navigation API working for {robot_id}")
            self.log(f"   Source: {source}")
            
            # Verify source is "mock"
            if source == "mock":
                self.log("✅ Source is 'mock' as expected")
            else:
                self.log(f"❌ Expected source 'mock', got '{source}'")
                return False
            
            # Check robot data (it's nested under "path" key)
            robot_data = data.get("path")
            if robot_data and robot_data.get("bot_id") == robot_id:
                self.log(f"✅ Robot navigation data returned for {robot_id}")
                self.log(f"   Current marker: {robot_data.get('current_marker')}, Destination: {robot_data.get('destination_marker')}")
                self.log(f"   ETA: {robot_data.get('eta')} seconds")
                return True
            else:
                self.log(f"❌ Invalid robot navigation data for {robot_id}")
                return False
        else:
            self.log(f"❌ Single Robot Navigation API failed: {response.status_code} - {response.text}")
            return False

    def test_navigation_latest_endpoint(self):
        """Test latest navigation (snapshot) - GET /api/navigation/latest"""
        self.log("\n=== Testing Latest Navigation Endpoint ===")
        
        if not self.admin_token:
            self.log("❌ No admin token available")
            return False
            
        headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        # Test Navigation latest endpoint
        response = self.session.get(f"{self.base_url}/navigation/latest", headers=headers)
        
        if response.status_code == 200:
            data = response.json()
            paths = data.get("paths", [])
            latest_event = data.get("latest_event")
            source = data.get("source", "")
            
            self.log(f"✅ Latest Navigation API working - {len(paths)} robot paths")
            self.log(f"   Source: {source}")
            
            # Check if we have latest_event data
            if latest_event:
                self.log(f"   Latest event ID: {latest_event.get('event_id')}")
                self.log(f"   Event timestamp: {latest_event.get('timestamp')}")
                path_info_count = len(latest_event.get('path_info', []))
                self.log(f"   Path info count: {path_info_count}")
            else:
                self.log("   No latest event data available")
            
            return True
        else:
            self.log(f"❌ Latest Navigation API failed: {response.status_code} - {response.text}")
            return False

    def test_navigation_config_endpoint(self):
        """Test Navigation config endpoint (admin only) - GET /api/navigation/config"""
        self.log("\n=== Testing Navigation Config Endpoint (Admin Only) ===")
        
        # Test with admin user
        if not self.admin_token:
            self.log("❌ No admin token available")
            return False
            
        admin_headers = {"Authorization": f"Bearer {self.admin_token}"}
        response = self.session.get(f"{self.base_url}/navigation/config", headers=admin_headers)
        
        if response.status_code == 200:
            self.log("✅ Navigation Config API working with admin user")
            data = response.json()
            if "navigation_events" in data or "websocket" in data or "features" in data:
                self.log("✅ Config data structure looks valid")
                
                # Check navigation_events config
                nav_config = data.get("navigation_events", {})
                if nav_config:
                    self.log(f"   Topic: {nav_config.get('topic')}")
                    self.log(f"   Message name: {nav_config.get('message_name')}")
                    
            else:
                self.log("⚠️  Unexpected config structure")
        else:
            self.log(f"❌ Navigation Config API failed with admin: {response.status_code} - {response.text}")
            return False
        
        # Test with operator user (should fail with 403)
        operator_response = self.session.post(f"{self.base_url}/auth/login", json={
            "username": "operator",
            "password": "operator123"
        })
        
        if operator_response.status_code == 200:
            operator_token = operator_response.json()["access_token"]
            operator_headers = {"Authorization": f"Bearer {operator_token}"}
            
            config_response = self.session.get(f"{self.base_url}/navigation/config", headers=operator_headers)
            
            if config_response.status_code == 403:
                self.log("✅ Navigation Config API correctly rejects non-admin user (403)")
                return True
            else:
                self.log(f"❌ Expected 403 for operator user, got {config_response.status_code}")
                return False
        else:
            self.log("❌ Failed to login as operator for permission test")
            return False

    def test_existing_kafka_apis(self):
        """Test that existing Kafka APIs still work alongside navigation"""
        self.log("\n=== Testing Existing Kafka APIs (Compatibility) ===")
        
        if not self.admin_token:
            self.log("❌ No admin token available")
            return False
            
        headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        # Test Kafka status endpoint
        kafka_status_response = self.session.get(f"{self.base_url}/kafka/status", headers=headers)
        
        if kafka_status_response.status_code == 200:
            kafka_data = kafka_status_response.json()
            self.log("✅ Kafka Status API still working")
            self.log(f"   Mode: {kafka_data.get('mode')}, Robot count: {kafka_data.get('robot_count')}")
        else:
            self.log(f"❌ Kafka Status API failed: {kafka_status_response.status_code}")
            return False
            
        # Test Kafka robots endpoint
        kafka_robots_response = self.session.get(f"{self.base_url}/kafka/robots", headers=headers)
        
        if kafka_robots_response.status_code == 200:
            kafka_robots_data = kafka_robots_response.json()
            robots = kafka_robots_data.get("robots", [])
            self.log(f"✅ Kafka Robots API still working - {len(robots)} robots")
            
            # Verify we still have 25 robots
            if len(robots) == 25:
                self.log("✅ Kafka robots count correct (25)")
            else:
                self.log(f"❌ Expected 25 kafka robots, got {len(robots)}")
                return False
                
        else:
            self.log(f"❌ Kafka Robots API failed: {kafka_robots_response.status_code}")
            return False
            
        return True
        
    def test_floor_plan_save_admin(self):
        """Test Save Floor Plan Config (Admin) - POST /api/floor-plan/config"""
        self.log("\n=== Testing Save Floor Plan Config (Admin) ===")
        
        if not self.admin_token:
            self.log("❌ No admin token available")
            return False
            
        headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        # Test config data
        test_config = {
            "imageUrl": "/uploads/test.png",
            "scale": 15,
            "originX": -10,
            "originY": -5,
            "opacity": 0.7
        }
        
        response = self.session.post(f"{self.base_url}/floor-plan/config", 
                                   json=test_config, headers=headers)
        
        if response.status_code == 200:
            data = response.json()
            self.log("✅ Floor Plan Config Save API working (Admin)")
            
            # Verify response structure
            if data.get("success") and "config" in data:
                saved_config = data["config"]
                self.log(f"   Success: {data['success']}")
                self.log(f"   Message: {data.get('message', 'N/A')}")
                self.log(f"   Saved imageUrl: {saved_config.get('imageUrl')}")
                self.log(f"   Saved scale: {saved_config.get('scale')}")
                self.log(f"   Updated by: {saved_config.get('updatedBy')}")
                
                # Verify all fields are saved correctly
                for key, expected_value in test_config.items():
                    actual_value = saved_config.get(key)
                    if actual_value == expected_value:
                        self.log(f"   ✅ {key}: {actual_value}")
                    else:
                        self.log(f"   ❌ {key}: {actual_value} (expected: {expected_value})")
                        return False
                        
                return True
            else:
                self.log(f"❌ Invalid response structure: {data}")
                return False
        else:
            self.log(f"❌ Floor Plan Config Save API failed: {response.status_code} - {response.text}")
            return False

    def test_floor_plan_get_admin(self):
        """Test Get Floor Plan Config (Admin) - GET /api/floor-plan/config"""
        self.log("\n=== Testing Get Floor Plan Config (Admin) ===")
        
        if not self.admin_token:
            self.log("❌ No admin token available")
            return False
            
        headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        response = self.session.get(f"{self.base_url}/floor-plan/config", headers=headers)
        
        if response.status_code == 200:
            data = response.json()
            self.log("✅ Floor Plan Config Get API working (Admin)")
            
            # Verify response structure
            if "config" in data:
                config = data["config"]
                if config:  # Config exists
                    self.log(f"   Message: {data.get('message', 'N/A')}")
                    self.log(f"   ImageUrl: {config.get('imageUrl')}")
                    self.log(f"   Scale: {config.get('scale')}")
                    self.log(f"   OriginX: {config.get('originX')}")
                    self.log(f"   OriginY: {config.get('originY')}")
                    self.log(f"   Opacity: {config.get('opacity')}")
                    self.log(f"   Updated by: {config.get('updatedBy')}")
                    
                    # Store config for comparison in operator test
                    self.saved_config = config
                    return True
                else:  # No config exists
                    self.log("   No floor plan configuration found")
                    self.saved_config = None
                    return True
            else:
                self.log(f"❌ Invalid response structure: {data}")
                return False
        else:
            self.log(f"❌ Floor Plan Config Get API failed: {response.status_code} - {response.text}")
            return False

    def test_floor_plan_get_operator(self):
        """Test Get Floor Plan Config (Operator - Different User) - GET /api/floor-plan/config"""
        self.log("\n=== Testing Get Floor Plan Config (Operator - Shared Storage) ===")
        
        # Login as operator
        operator_response = self.session.post(f"{self.base_url}/auth/login", json={
            "username": "operator",
            "password": "operator123"
        })
        
        if operator_response.status_code != 200:
            self.log("❌ Failed to login as operator")
            return False
            
        operator_token = operator_response.json()["access_token"]
        headers = {"Authorization": f"Bearer {operator_token}"}
        
        response = self.session.get(f"{self.base_url}/floor-plan/config", headers=headers)
        
        if response.status_code == 200:
            data = response.json()
            self.log("✅ Floor Plan Config Get API working (Operator)")
            
            # Verify response structure
            if "config" in data:
                config = data["config"]
                if config and hasattr(self, 'saved_config') and self.saved_config:
                    # Compare with admin's saved config to verify shared storage
                    self.log(f"   Message: {data.get('message', 'N/A')}")
                    self.log(f"   ImageUrl: {config.get('imageUrl')}")
                    self.log(f"   Scale: {config.get('scale')}")
                    
                    # Verify shared storage - operator sees same config as admin saved
                    shared_storage_works = True
                    for key in ['imageUrl', 'scale', 'originX', 'originY', 'opacity']:
                        admin_value = self.saved_config.get(key)
                        operator_value = config.get(key)
                        if admin_value == operator_value:
                            self.log(f"   ✅ Shared {key}: {operator_value}")
                        else:
                            self.log(f"   ❌ Shared {key}: {operator_value} (admin saved: {admin_value})")
                            shared_storage_works = False
                    
                    if shared_storage_works:
                        self.log("✅ SHARED STORAGE WORKING: Operator sees admin's config")
                        return True
                    else:
                        self.log("❌ SHARED STORAGE FAILED: Config mismatch")
                        return False
                else:
                    self.log("   No floor plan configuration found (same as admin)")
                    return True
            else:
                self.log(f"❌ Invalid response structure: {data}")
                return False
        else:
            self.log(f"❌ Floor Plan Config Get API failed: {response.status_code} - {response.text}")
            return False

    def test_floor_plan_save_operator_fail(self):
        """Test Save Floor Plan Config (Operator - Should Fail) - POST /api/floor-plan/config"""
        self.log("\n=== Testing Save Floor Plan Config (Operator - Should Fail) ===")
        
        # Login as operator
        operator_response = self.session.post(f"{self.base_url}/auth/login", json={
            "username": "operator",
            "password": "operator123"
        })
        
        if operator_response.status_code != 200:
            self.log("❌ Failed to login as operator")
            return False
            
        operator_token = operator_response.json()["access_token"]
        headers = {"Authorization": f"Bearer {operator_token}"}
        
        # Try to save config as operator (should fail)
        test_config = {
            "imageUrl": "/uploads/operator-test.png",
            "scale": 20,
            "originX": 0,
            "originY": 0,
            "opacity": 0.8
        }
        
        response = self.session.post(f"{self.base_url}/floor-plan/config", 
                                   json=test_config, headers=headers)
        
        if response.status_code == 403:
            data = response.json()
            self.log("✅ Floor Plan Config Save correctly rejected (Operator)")
            self.log(f"   Status: 403 Forbidden")
            self.log(f"   Error: {data.get('detail', 'N/A')}")
            
            # Verify error message
            expected_message = "Only admins and supervisors can save floor plan configuration"
            if expected_message in data.get('detail', ''):
                self.log("✅ Correct error message returned")
                return True
            else:
                self.log(f"❌ Unexpected error message: {data.get('detail')}")
                return False
        else:
            self.log(f"❌ Expected 403 Forbidden, got {response.status_code} - {response.text}")
            return False

    def test_floor_plan_delete_operator_fail(self):
        """Test Delete Floor Plan Config (Operator - Should Fail) - DELETE /api/floor-plan/config"""
        self.log("\n=== Testing Delete Floor Plan Config (Operator - Should Fail) ===")
        
        # Login as operator
        operator_response = self.session.post(f"{self.base_url}/auth/login", json={
            "username": "operator",
            "password": "operator123"
        })
        
        if operator_response.status_code != 200:
            self.log("❌ Failed to login as operator")
            return False
            
        operator_token = operator_response.json()["access_token"]
        headers = {"Authorization": f"Bearer {operator_token}"}
        
        response = self.session.delete(f"{self.base_url}/floor-plan/config", headers=headers)
        
        if response.status_code == 403:
            data = response.json()
            self.log("✅ Floor Plan Config Delete correctly rejected (Operator)")
            self.log(f"   Status: 403 Forbidden")
            self.log(f"   Error: {data.get('detail', 'N/A')}")
            
            # Verify error message
            expected_message = "Only admins and supervisors can delete floor plan configuration"
            if expected_message in data.get('detail', ''):
                self.log("✅ Correct error message returned")
                return True
            else:
                self.log(f"❌ Unexpected error message: {data.get('detail')}")
                return False
        else:
            self.log(f"❌ Expected 403 Forbidden, got {response.status_code} - {response.text}")
            return False

    def test_floor_plan_delete_admin(self):
        """Test Delete Floor Plan Config (Admin) - DELETE /api/floor-plan/config"""
        self.log("\n=== Testing Delete Floor Plan Config (Admin) ===")
        
        if not self.admin_token:
            self.log("❌ No admin token available")
            return False
            
        headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        response = self.session.delete(f"{self.base_url}/floor-plan/config", headers=headers)
        
        if response.status_code == 200:
            data = response.json()
            self.log("✅ Floor Plan Config Delete API working (Admin)")
            
            # Verify response structure
            if data.get("success"):
                self.log(f"   Success: {data['success']}")
                self.log(f"   Message: {data.get('message', 'N/A')}")
                return True
            else:
                # Check if no config was found to delete
                if not data.get("success") and "No floor plan configuration found" in data.get("message", ""):
                    self.log("✅ No config found to delete (expected if already deleted)")
                    return True
                else:
                    self.log(f"❌ Unexpected response: {data}")
                    return False
        else:
            self.log(f"❌ Floor Plan Config Delete API failed: {response.status_code} - {response.text}")
            return False

    def test_floor_plan_get_after_delete(self):
        """Test Get Floor Plan Config After Delete - GET /api/floor-plan/config"""
        self.log("\n=== Testing Get Floor Plan Config After Delete ===")
        
        if not self.admin_token:
            self.log("❌ No admin token available")
            return False
            
        headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        response = self.session.get(f"{self.base_url}/floor-plan/config", headers=headers)
        
        if response.status_code == 200:
            data = response.json()
            self.log("✅ Floor Plan Config Get API working after delete")
            
            # Verify config is null after deletion
            if "config" in data:
                config = data["config"]
                if config is None:
                    self.log("✅ Config is null after deletion (expected)")
                    self.log(f"   Message: {data.get('message', 'N/A')}")
                    return True
                else:
                    self.log(f"❌ Config still exists after deletion: {config}")
                    return False
            else:
                self.log(f"❌ Invalid response structure: {data}")
                return False
        else:
            self.log(f"❌ Floor Plan Config Get API failed: {response.status_code} - {response.text}")
            return False

    def run_all_tests(self):
        """Run all Floor Plan Configuration Shared Storage backend tests"""
        self.log("🚀 Starting Floor Plan Configuration Shared Storage Backend API Tests")
        self.log(f"Backend URL: {self.base_url}")
        
        results = {
            "authentication": False,
            "floor_plan_save_admin": False,
            "floor_plan_get_admin": False,
            "floor_plan_get_operator": False,
            "floor_plan_save_operator_fail": False,
            "floor_plan_delete_operator_fail": False,
            "floor_plan_delete_admin": False,
            "floor_plan_get_after_delete": False
        }
        
        # Run tests in sequence
        results["authentication"] = self.test_authentication()
        
        if results["authentication"]:
            # Test the complete flow
            results["floor_plan_save_admin"] = self.test_floor_plan_save_admin()
            results["floor_plan_get_admin"] = self.test_floor_plan_get_admin()
            results["floor_plan_get_operator"] = self.test_floor_plan_get_operator()
            results["floor_plan_save_operator_fail"] = self.test_floor_plan_save_operator_fail()
            results["floor_plan_delete_operator_fail"] = self.test_floor_plan_delete_operator_fail()
            results["floor_plan_delete_admin"] = self.test_floor_plan_delete_admin()
            results["floor_plan_get_after_delete"] = self.test_floor_plan_get_after_delete()
        
        # Summary
        self.log("\n" + "="*60)
        self.log("🏁 FLOOR PLAN CONFIGURATION SHARED STORAGE TEST RESULTS")
        self.log("="*60)
        
        passed = sum(results.values())
        total = len(results)
        
        for test_name, result in results.items():
            status = "✅ PASS" if result else "❌ FAIL"
            self.log(f"{status} {test_name.replace('_', ' ').title()}")
            
        self.log(f"\nOverall: {passed}/{total} tests passed")
        
        if passed == total:
            self.log("🎉 All Floor Plan Configuration Shared Storage APIs are working correctly!")
            self.log("✅ Shared storage: Config saved by admin is visible to operator")
            self.log("✅ Role-based access: Only admin/supervisor can save/delete")
            self.log("✅ All users can read the configuration")
        else:
            self.log("⚠️  Some Floor Plan Configuration APIs have issues.")
            
        return results

if __name__ == "__main__":
    tester = BackendTester()
    results = tester.run_all_tests()