#!/usr/bin/env python3
"""
Location Mapping API Testing for GreyOrange Robot Fleet Manager
Testing the new Location Mapping API endpoints for the Marker Location Panel feature.

Test Coverage:
1. GET /api/location-mapping - Get all location mappings
2. GET /api/location-mapping/marker/{marker_code} - Get mappings for specific marker
3. GET /api/location-mapping/stats - Get mapping statistics
4. POST /api/location-mapping/upload - Upload location mappings (verify persistence)

Expected Test Data:
- Total mappings: 11
- Unique markers: 7 (LM0-LM6)
- LM0 should have 3 locations: CMS.01, CMS.02, CMS.03
- LM1 should have 2 locations: E.01, E.02
"""

import requests
import json
import os
import io
import pandas as pd
from datetime import datetime, timezone

# Get backend URL from frontend .env
BACKEND_URL = "https://warehouse-map-view.preview.emergentagent.com/api"

class LocationMappingTester:
    def __init__(self):
        self.base_url = BACKEND_URL
        self.admin_token = None
        self.session = requests.Session()
        
    def log(self, message):
        timestamp = datetime.now().strftime("%H:%M:%S")
        print(f"[{timestamp}] {message}")
        
    def authenticate(self):
        """Authenticate as admin user"""
        self.log("=== Authenticating as Admin ===")
        
        response = self.session.post(f"{self.base_url}/auth/login", json={
            "username": "admin",
            "password": "admin123"
        })
        
        if response.status_code == 200:
            data = response.json()
            self.admin_token = data["access_token"]
            self.log("✅ Admin authentication successful")
            return True
        else:
            self.log(f"❌ Admin authentication failed: {response.status_code} - {response.text}")
            return False
    
    def create_test_data(self):
        """Create test Excel data for location mapping upload"""
        self.log("=== Creating Test Location Mapping Data ===")
        
        # Create test data matching the expected results
        test_data = [
            # LM0 - 3 locations
            {"Location": "CMS.01", "Marker Code": "LM0"},
            {"Location": "CMS.02", "Marker Code": "LM0"},
            {"Location": "CMS.03", "Marker Code": "LM0"},
            
            # LM1 - 2 locations
            {"Location": "E.01", "Marker Code": "LM1"},
            {"Location": "E.02", "Marker Code": "LM1"},
            
            # LM2 - 2 locations
            {"Location": "A.01", "Marker Code": "LM2"},
            {"Location": "A.02", "Marker Code": "LM2"},
            
            # LM3 - 1 location
            {"Location": "B.01", "Marker Code": "LM3"},
            
            # LM4 - 1 location
            {"Location": "C.01", "Marker Code": "LM4"},
            
            # LM5 - 1 location
            {"Location": "D.01", "Marker Code": "LM5"},
            
            # LM6 - 1 location
            {"Location": "F.01", "Marker Code": "LM6"},
        ]
        
        # Create DataFrame and Excel file in memory
        df = pd.DataFrame(test_data)
        excel_buffer = io.BytesIO()
        df.to_excel(excel_buffer, index=False, engine='openpyxl')
        excel_buffer.seek(0)
        
        self.log(f"✅ Created test data with {len(test_data)} mappings")
        self.log(f"   Unique markers: {len(df['Marker Code'].unique())}")
        self.log(f"   LM0 locations: {len(df[df['Marker Code'] == 'LM0'])}")
        self.log(f"   LM1 locations: {len(df[df['Marker Code'] == 'LM1'])}")
        
        return excel_buffer
    
    def test_upload_location_mapping(self):
        """Test POST /api/location-mapping/upload"""
        self.log("\n=== Testing Location Mapping Upload ===")
        
        if not self.admin_token:
            self.log("❌ No admin token available")
            return False
            
        headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        # Create test Excel file
        excel_data = self.create_test_data()
        
        # Upload the file
        files = {
            'file': ('test_location_mapping.xlsx', excel_data, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        }
        
        response = self.session.post(f"{self.base_url}/location-mapping/upload", 
                                   files=files, headers=headers)
        
        if response.status_code == 200:
            data = response.json()
            total_mappings = data.get("total_mappings", 0)
            self.log("✅ Location mapping upload successful")
            self.log(f"   Total mappings uploaded: {total_mappings}")
            self.log(f"   Success message: {data.get('message', 'N/A')}")
            
            # Verify expected count
            if total_mappings == 11:
                self.log("✅ Expected mapping count (11) confirmed")
                return True
            else:
                self.log(f"❌ Expected 11 mappings, got {total_mappings}")
                return False
        else:
            self.log(f"❌ Location mapping upload failed: {response.status_code} - {response.text}")
            return False
    
    def test_get_all_mappings(self):
        """Test GET /api/location-mapping"""
        self.log("\n=== Testing Get All Location Mappings ===")
        
        if not self.admin_token:
            self.log("❌ No admin token available")
            return False
            
        headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        response = self.session.get(f"{self.base_url}/location-mapping", headers=headers)
        
        if response.status_code == 200:
            data = response.json()
            mappings = data.get("mappings", [])
            total = data.get("total", 0)
            
            self.log("✅ Get all mappings successful")
            self.log(f"   Total mappings: {total}")
            self.log(f"   Mappings array length: {len(mappings)}")
            
            # Verify structure
            if mappings:
                sample_mapping = mappings[0]
                required_fields = ["location", "aisle", "rack", "marker_code"]
                missing_fields = [field for field in required_fields if field not in sample_mapping]
                
                if not missing_fields:
                    self.log("✅ Mapping data structure valid")
                    self.log(f"   Sample mapping: {sample_mapping['location']} -> {sample_mapping['marker_code']}")
                else:
                    self.log(f"❌ Mapping data missing fields: {missing_fields}")
                    return False
            
            # Verify expected total
            if total == 11:
                self.log("✅ Expected total count (11) confirmed")
                return True
            else:
                self.log(f"❌ Expected 11 total mappings, got {total}")
                return False
        else:
            self.log(f"❌ Get all mappings failed: {response.status_code} - {response.text}")
            return False
    
    def test_get_mappings_by_marker(self):
        """Test GET /api/location-mapping/marker/{marker_code}"""
        self.log("\n=== Testing Get Mappings by Marker ===")
        
        if not self.admin_token:
            self.log("❌ No admin token available")
            return False
            
        headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        # Test cases
        test_cases = [
            {"marker": "LM0", "expected_count": 3, "expected_locations": ["CMS.01", "CMS.02", "CMS.03"]},
            {"marker": "LM1", "expected_count": 2, "expected_locations": ["E.01", "E.02"]},
            {"marker": "NONEXISTENT", "expected_count": 0, "expected_locations": []}
        ]
        
        all_passed = True
        
        for test_case in test_cases:
            marker = test_case["marker"]
            expected_count = test_case["expected_count"]
            expected_locations = test_case["expected_locations"]
            
            self.log(f"\n--- Testing marker: {marker} ---")
            
            response = self.session.get(f"{self.base_url}/location-mapping/marker/{marker}", 
                                      headers=headers)
            
            if response.status_code == 200:
                data = response.json()
                marker_code = data.get("marker_code")
                mappings = data.get("mappings", [])
                total = data.get("total", 0)
                
                self.log(f"✅ Get mappings for {marker} successful")
                self.log(f"   Marker code: {marker_code}")
                self.log(f"   Total mappings: {total}")
                
                # Verify count
                if total == expected_count:
                    self.log(f"✅ Expected count ({expected_count}) confirmed")
                else:
                    self.log(f"❌ Expected {expected_count} mappings, got {total}")
                    all_passed = False
                    continue
                
                # Verify locations for non-empty results
                if expected_count > 0:
                    actual_locations = [m.get("location") for m in mappings]
                    missing_locations = [loc for loc in expected_locations if loc not in actual_locations]
                    extra_locations = [loc for loc in actual_locations if loc not in expected_locations]
                    
                    if not missing_locations and not extra_locations:
                        self.log(f"✅ Expected locations confirmed: {expected_locations}")
                    else:
                        if missing_locations:
                            self.log(f"❌ Missing expected locations: {missing_locations}")
                        if extra_locations:
                            self.log(f"❌ Unexpected extra locations: {extra_locations}")
                        all_passed = False
                else:
                    self.log("✅ Empty result confirmed for non-existent marker")
                    
            else:
                self.log(f"❌ Get mappings for {marker} failed: {response.status_code} - {response.text}")
                all_passed = False
        
        return all_passed
    
    def test_get_mapping_stats(self):
        """Test GET /api/location-mapping/stats"""
        self.log("\n=== Testing Location Mapping Statistics ===")
        
        if not self.admin_token:
            self.log("❌ No admin token available")
            return False
            
        headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        response = self.session.get(f"{self.base_url}/location-mapping/stats", headers=headers)
        
        if response.status_code == 200:
            data = response.json()
            total_mappings = data.get("total_mappings", 0)
            unique_markers = data.get("unique_markers", 0)
            unique_locations = data.get("unique_locations", 0)
            markers_with_mappings = data.get("markers_with_mappings", [])
            
            self.log("✅ Location mapping stats successful")
            self.log(f"   Total mappings: {total_mappings}")
            self.log(f"   Unique markers: {unique_markers}")
            self.log(f"   Unique locations: {unique_locations}")
            self.log(f"   Markers with mappings: {len(markers_with_mappings)}")
            
            # Verify expected values
            expected_total = 11
            expected_markers = 7
            
            success = True
            
            if total_mappings == expected_total:
                self.log(f"✅ Expected total mappings ({expected_total}) confirmed")
            else:
                self.log(f"❌ Expected {expected_total} total mappings, got {total_mappings}")
                success = False
            
            if unique_markers == expected_markers:
                self.log(f"✅ Expected unique markers ({expected_markers}) confirmed")
            else:
                self.log(f"❌ Expected {expected_markers} unique markers, got {unique_markers}")
                success = False
            
            # Verify markers_with_mappings structure
            if markers_with_mappings:
                sample_marker = markers_with_mappings[0]
                required_fields = ["marker_code", "count"]
                missing_fields = [field for field in required_fields if field not in sample_marker]
                
                if not missing_fields:
                    self.log("✅ Markers with mappings structure valid")
                    # Show top markers
                    top_markers = markers_with_mappings[:3]
                    for marker in top_markers:
                        self.log(f"   {marker['marker_code']}: {marker['count']} mappings")
                else:
                    self.log(f"❌ Markers with mappings missing fields: {missing_fields}")
                    success = False
            
            return success
        else:
            self.log(f"❌ Location mapping stats failed: {response.status_code} - {response.text}")
            return False
    
    def test_edge_cases(self):
        """Test edge cases and error handling"""
        self.log("\n=== Testing Edge Cases ===")
        
        if not self.admin_token:
            self.log("❌ No admin token available")
            return False
            
        headers = {"Authorization": f"Bearer {self.admin_token}"}
        
        # Test case-insensitive marker lookup
        self.log("\n--- Testing case-insensitive marker lookup ---")
        
        test_markers = ["lm0", "LM0", "Lm0"]
        all_passed = True
        
        for marker in test_markers:
            response = self.session.get(f"{self.base_url}/location-mapping/marker/{marker}", 
                                      headers=headers)
            
            if response.status_code == 200:
                data = response.json()
                total = data.get("total", 0)
                self.log(f"✅ Marker '{marker}' returned {total} mappings")
                
                # All variations should return same count (3 for LM0)
                if total == 3:
                    self.log(f"✅ Case-insensitive lookup working for '{marker}'")
                else:
                    self.log(f"❌ Expected 3 mappings for '{marker}', got {total}")
                    all_passed = False
            else:
                self.log(f"❌ Marker lookup failed for '{marker}': {response.status_code}")
                all_passed = False
        
        # Test special characters in marker code
        self.log("\n--- Testing special characters ---")
        
        special_markers = ["LM-1", "LM_1", "LM.1"]
        for marker in special_markers:
            response = self.session.get(f"{self.base_url}/location-mapping/marker/{marker}", 
                                      headers=headers)
            
            if response.status_code == 200:
                data = response.json()
                self.log(f"✅ Special marker '{marker}' handled gracefully")
            else:
                self.log(f"❌ Special marker '{marker}' failed: {response.status_code}")
                all_passed = False
        
        return all_passed
    
    def run_all_tests(self):
        """Run all location mapping API tests"""
        self.log("🚀 Starting Location Mapping API Tests")
        self.log(f"Backend URL: {self.base_url}")
        
        results = {
            "authentication": False,
            "upload_mapping": False,
            "get_all_mappings": False,
            "get_mappings_by_marker": False,
            "get_mapping_stats": False,
            "edge_cases": False
        }
        
        # Run tests in sequence
        results["authentication"] = self.authenticate()
        
        if results["authentication"]:
            results["upload_mapping"] = self.test_upload_location_mapping()
            results["get_all_mappings"] = self.test_get_all_mappings()
            results["get_mappings_by_marker"] = self.test_get_mappings_by_marker()
            results["get_mapping_stats"] = self.test_get_mapping_stats()
            results["edge_cases"] = self.test_edge_cases()
        
        # Summary
        self.log("\n" + "="*70)
        self.log("🏁 LOCATION MAPPING API TEST RESULTS")
        self.log("="*70)
        
        passed = sum(results.values())
        total = len(results)
        
        for test_name, result in results.items():
            status = "✅ PASS" if result else "❌ FAIL"
            self.log(f"{status} {test_name.replace('_', ' ').title()}")
            
        self.log(f"\nOverall: {passed}/{total} tests passed")
        
        if passed == total:
            self.log("🎉 All Location Mapping API tests passed!")
            self.log("✅ Location Mapping APIs are working correctly")
            self.log("✅ Test data matches expected results:")
            self.log("   - Total mappings: 11")
            self.log("   - Unique markers: 7 (LM0-LM6)")
            self.log("   - LM0 has 3 locations: CMS.01, CMS.02, CMS.03")
            self.log("   - LM1 has 2 locations: E.01, E.02")
            self.log("✅ Edge cases handled properly")
        else:
            self.log("⚠️  Some Location Mapping API tests failed")
            self.log("❌ Issues found that may affect Marker Location Panel functionality")
            
        return results

if __name__ == "__main__":
    tester = LocationMappingTester()
    results = tester.run_all_tests()