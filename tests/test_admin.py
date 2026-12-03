import os
import unittest
from unittest.mock import patch
from fastapi import HTTPException
from backend.app import require_admin, app

class AdminTest(unittest.TestCase):
    def test_unconfigured(self):
        with patch.dict(os.environ, {"SAFETY_ADMIN_TOKEN":""}):
            with self.assertRaises(HTTPException) as e:
                require_admin(None)
            self.assertEqual(e.exception.status_code,503)
    def test_wrong_and_correct(self):
        token="a"*64
        with patch.dict(os.environ, {"SAFETY_ADMIN_TOKEN":token}):
            for auth in (None,"Bearer wrong"):
                with self.assertRaises(HTTPException) as e:
                    require_admin(auth)
                self.assertEqual(e.exception.status_code,401)
            require_admin("Bearer "+token)
    def test_private_routes_have_guard(self):
        routes={r.path:r for r in app.routes if hasattr(r,"dependant")}
        for path in ("/api/admin/session","/api/history","/api/history/sync","/api/overview","/api/runs","/api/compare"):
            self.assertIn(require_admin,[d.call for d in routes[path].dependant.dependencies])
        self.assertNotIn(require_admin,[d.call for d in routes["/api/health"].dependant.dependencies])
