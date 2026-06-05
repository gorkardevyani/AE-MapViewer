#!/usr/bin/env python3
"""
Targeted Backend Testing for Specific Frontend Fixes
Testing backend APIs that directly support:
1. Robot Fleet Sidebar Mouse Wheel Scrolling
2. Bell Dropdown Z-Index Fix (React Portal)  
3. Documentation Icons on All Pages
"""

import requests
import json
import time
from datetime import datetime

# Get backend URL from frontend .env
BACKEND_URL = "https://warehouse-map-view.preview.emergentagent.com/api"

class FrontendFixesBackendTester:
    def __init__(self):
        self.base_url = BACKEND_URL
        self.admin_token = None
        self.dev_token = None
        self.session = requests.Session()
        
    def log(self, message):
        timestamp = datetime.now().strftime("%H:%M:%S")
        print(f"[{timestamp}] {message}")
        
    def authenticate_users(self):
        """Authenticate both admin and dev users"""
        self.log("🔐 Authenticating test users...")
        
        # Admin login
        admin_response = self.session.post(f"{self.base_url}/auth/login", json={
            "username": "admin",
            "password": "admin123"
        })
        
        if admin_response.status_code == 200:
            self.admin_token = admin_response.json()["access_token"]
            self.log("✅ Admin authenticated successfully")
        else:
            self.log(f"❌ Admin authentication failed: {admin_response.status_code}")
            return False
            
        # Dev login
        dev_response = self.session.post(f"{self.base_url}/auth/login", json={
            "username": "dev",
            "password": "dev123"
        })
        
        if dev_response.status_code == 200:
            self.dev_token = dev_response.json()["access_token"]
            self.log("✅ Dev user authenticated successfully")
        else:
            self.log(f"❌ Dev authentication failed: {dev_response.status_code}")
            return False
            
        return True
        
    def test_robot_fleet_sidebar_backend(self):
        """Test backend APIs that support Robot Fleet Sidebar Mouse Wheel Scrolling"""
        self.log("\n🤖 Testing Robot Fleet Sidebar Backend Support")
        self.log("=" * 60)
        
        headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        # Test robots endpoint - this provides data for the sidebar
        robots_response = self.session.get(f"{self.base_url}/robots", headers=headers)
        
        if robots_response.status_code != 200:
            self.log(f"❌ CRITICAL: Robots API failed - {robots_response.status_code}")
            return False
            
        robots_data = robots_response.json()
        robots = robots_data.get("robots", [])
        
        self.log(f"✅ Robots API working - {len(robots)} robots available for sidebar")
        
        # Verify robot data has all fields needed for sidebar display
        if robots:
            sample_robot = robots[0]
            required_fields = ["robot_id", "name", "status", "battery", "position", "current_location"]
            missing_fields = [field for field in required_fields if field not in sample_robot]
            
            if missing_fields:
                self.log(f"❌ Robot data missing required fields: {missing_fields}")
                return False
            else:
                self.log("✅ Robot data structure complete for sidebar display")
                
            # Check status distribution for filtering
            status_counts = {}
            for robot in robots:
                status = robot["status"]
                status_counts[status] = status_counts.get(status, 0) + 1
                
            self.log(f"✅ Robot status distribution: {status_counts}")
            
            # Verify we have enough robots to test scrolling
            if len(robots) >= 10:
                self.log(f"✅ Sufficient robots ({len(robots)}) for scrolling test")
            else:
                self.log(f"⚠️  Limited robots ({len(robots)}) - scrolling may not be needed")
        else:
            self.log("❌ No robots found - sidebar will be empty")
            return False
            
        # Test system status for sidebar header
        status_response = self.session.get(f"{self.base_url}/system-status", headers=headers)
        
        if status_response.status_code == 200:
            status_data = status_response.json()
            self.log(f"✅ System status available: {status_data.get('active_robots')}/{status_data.get('total_robots')} active")
        else:
            self.log(f"❌ System status API failed: {status_response.status_code}")
            return False
            
        return True
        
    def test_bell_dropdown_backend(self):
        """Test backend APIs that support Bell Dropdown Z-Index Fix"""
        self.log("\n🔔 Testing Bell Dropdown Backend Support")
        self.log("=" * 60)
        
        headers = {"Authorization": f"Bearer {self.dev_token}"}
        
        # Test documentation stats - this provides data for bell dropdown
        stats_response = self.session.get(f"{self.base_url}/documentation/stats", headers=headers)
        
        if stats_response.status_code != 200:
            self.log(f"❌ CRITICAL: Documentation Stats API failed - {stats_response.status_code}")
            return False
            
        stats_data = stats_response.json()
        documented = stats_data.get("documented", 0)
        total = stats_data.get("total", 0)
        sections = stats_data.get("sections", [])
        
        self.log(f"✅ Documentation Stats API working")
        self.log(f"   Progress: {documented}/{total} sections documented")
        
        # Find undocumented sections for bell dropdown content
        undocumented_sections = [s for s in sections if not s.get("documented", False)]
        
        if undocumented_sections:
            self.log(f"✅ Bell dropdown will show {len(undocumented_sections)} undocumented sections")
            
            # Show sample undocumented sections
            for i, section in enumerate(undocumented_sections[:3]):
                self.log(f"   • {section.get('name', 'Unknown')} ({section.get('page', 'Unknown page')})")
                
            if len(undocumented_sections) > 3:
                self.log(f"   ... and {len(undocumented_sections) - 3} more")
        else:
            self.log("⚠️  All sections documented - bell dropdown will be empty")
            
        # Verify section structure for dropdown display
        if sections:
            sample_section = sections[0]
            required_fields = ["id", "name", "page", "documented"]
            missing_fields = [field for field in required_fields if field not in sample_section]
            
            if missing_fields:
                self.log(f"❌ Section data missing fields: {missing_fields}")
                return False
            else:
                self.log("✅ Section data structure complete for dropdown display")
        else:
            self.log("❌ No sections found in documentation stats")
            return False
            
        return True
        
    def test_documentation_icons_backend(self):
        """Test backend APIs that support Documentation Icons on All Pages"""
        self.log("\n📚 Testing Documentation Icons Backend Support")
        self.log("=" * 60)
        
        headers = {"Authorization": f"Bearer {self.dev_token}"}
        
        # Test documentation stats to get all sections with icons
        stats_response = self.session.get(f"{self.base_url}/documentation/stats", headers=headers)
        
        if stats_response.status_code != 200:
            self.log(f"❌ CRITICAL: Documentation Stats API failed - {stats_response.status_code}")
            return False
            
        stats_data = stats_response.json()
        sections = stats_data.get("sections", [])
        
        # Group sections by page to verify icon coverage
        pages = {}
        for section in sections:
            page = section.get("page", "Unknown")
            if page not in pages:
                pages[page] = []
            pages[page].append(section)
            
        self.log(f"✅ Documentation sections available across {len(pages)} pages")
        
        # Verify expected pages have documentation sections
        expected_pages = ["Telemetry", "Analytics", "Operations", "Settings"]
        
        for page in expected_pages:
            if page in pages:
                page_sections = pages[page]
                self.log(f"✅ {page} page: {len(page_sections)} documentation sections")
                
                # Show section names for verification
                for section in page_sections:
                    status = "📝" if section.get("documented") else "❓"
                    self.log(f"   {status} {section.get('name', 'Unknown')}")
            else:
                self.log(f"⚠️  {page} page: No documentation sections found")
                
        # Test documentation save/retrieve for modal functionality
        test_section_id = "test-icon-functionality"
        test_doc = {
            "sectionId": test_section_id,
            "sectionName": "Test Documentation Icon",
            "description": "Testing documentation modal functionality",
            "purpose": "Verify documentation icons can save and retrieve data",
            "dataSource": "Backend API Test"
        }
        
        # Test save
        save_response = self.session.post(f"{self.base_url}/documentation", 
                                        json=test_doc, headers=headers)
        
        if save_response.status_code == 200:
            self.log("✅ Documentation save functionality working (for modal)")
        else:
            self.log(f"❌ Documentation save failed: {save_response.status_code}")
            return False
            
        # Test retrieve
        get_response = self.session.get(f"{self.base_url}/documentation/{test_section_id}", 
                                      headers=headers)
        
        if get_response.status_code == 200:
            doc_data = get_response.json()
            self.log("✅ Documentation retrieve functionality working (for modal)")
            self.log(f"   Retrieved: {doc_data.get('sectionName')}")
        else:
            self.log(f"❌ Documentation retrieve failed: {get_response.status_code}")
            return False
            
        return True
        
    def test_cross_page_functionality(self):
        """Test APIs that work across multiple pages"""
        self.log("\n🌐 Testing Cross-Page Backend Support")
        self.log("=" * 60)
        
        # Test with both admin and dev tokens to verify role-based access
        test_results = {}
        
        # Test admin access to various endpoints
        admin_headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        endpoints_admin = [
            ("/robots", "Robot data for Map Viewer"),
            ("/system-status", "System status for Operations"),
            ("/map-data", "Map data for Map Viewer"),
            ("/analytics/uptime", "Analytics data")
        ]
        
        for endpoint, description in endpoints_admin:
            response = self.session.get(f"{self.base_url}{endpoint}", headers=admin_headers)
            if response.status_code == 200:
                self.log(f"✅ Admin access to {endpoint} - {description}")
                test_results[f"admin_{endpoint}"] = True
            else:
                self.log(f"❌ Admin access failed to {endpoint}: {response.status_code}")
                test_results[f"admin_{endpoint}"] = False
                
        # Test dev access to telemetry endpoints
        dev_headers = {"Authorization": f"Bearer {self.dev_token}"}
        
        endpoints_dev = [
            ("/telemetry/components", "Component health for Telemetry page"),
            ("/telemetry/health", "Health summary for Telemetry page"),
            ("/documentation/stats", "Documentation progress for bell dropdown")
        ]
        
        for endpoint, description in endpoints_dev:
            response = self.session.get(f"{self.base_url}{endpoint}", headers=dev_headers)
            if response.status_code == 200:
                self.log(f"✅ Dev access to {endpoint} - {description}")
                test_results[f"dev_{endpoint}"] = True
            else:
                self.log(f"❌ Dev access failed to {endpoint}: {response.status_code}")
                test_results[f"dev_{endpoint}"] = False
                
        return all(test_results.values())
        
    def run_targeted_tests(self):
        """Run all targeted tests for frontend fixes"""
        self.log("🎯 Starting Targeted Backend Tests for Frontend Fixes")
        self.log("=" * 80)
        self.log("Testing backend support for:")
        self.log("1. Robot Fleet Sidebar Mouse Wheel Scrolling")
        self.log("2. Bell Dropdown Z-Index Fix (React Portal)")
        self.log("3. Documentation Icons on All Pages")
        self.log("=" * 80)
        
        # Authenticate users
        if not self.authenticate_users():
            self.log("❌ Authentication failed - cannot proceed with tests")
            return False
            
        # Run targeted tests
        results = {
            "robot_fleet_sidebar": self.test_robot_fleet_sidebar_backend(),
            "bell_dropdown": self.test_bell_dropdown_backend(),
            "documentation_icons": self.test_documentation_icons_backend(),
            "cross_page": self.test_cross_page_functionality()
        }
        
        # Summary
        self.log("\n" + "=" * 80)
        self.log("🏁 TARGETED BACKEND TEST RESULTS")
        self.log("=" * 80)
        
        passed = sum(results.values())
        total = len(results)
        
        test_descriptions = {
            "robot_fleet_sidebar": "Robot Fleet Sidebar Backend Support",
            "bell_dropdown": "Bell Dropdown Backend Support", 
            "documentation_icons": "Documentation Icons Backend Support",
            "cross_page": "Cross-Page Functionality"
        }
        
        for test_name, result in results.items():
            status = "✅ PASS" if result else "❌ FAIL"
            description = test_descriptions.get(test_name, test_name)
            self.log(f"{status} {description}")
            
        self.log(f"\nOverall Result: {passed}/{total} backend systems working")
        
        if passed == total:
            self.log("🎉 ALL BACKEND SYSTEMS SUPPORTING FRONTEND FIXES ARE WORKING!")
            self.log("\nBackend is ready to support:")
            self.log("✅ Robot Fleet Sidebar with mouse wheel scrolling")
            self.log("✅ Bell dropdown with documentation progress")
            self.log("✅ Documentation icons across all pages")
        else:
            self.log("⚠️  Some backend systems have issues that may affect frontend fixes")
            
        return results

if __name__ == "__main__":
    tester = FrontendFixesBackendTester()
    results = tester.run_targeted_tests()