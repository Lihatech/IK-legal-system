import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from agentic_ai.api import app


class UploadTests(unittest.TestCase):
    def test_pdf_upload_is_stored_locally_with_original_name(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("agentic_ai.api.PROJECT_ROOT", Path(directory)):
                with TestClient(app) as client:
                    response = client.post("/api/agent/documents", files={"file": ("agreement.pdf", b"%PDF-1.4\nTest fixture", "application/pdf")})
                self.assertEqual(response.status_code, 200)
                path = Path(response.json()["file_path"])
                self.assertTrue(path.is_relative_to(Path(directory)))
                self.assertTrue(path.name.endswith("_agreement.pdf"))
                self.assertEqual(path.read_bytes(), b"%PDF-1.4\nTest fixture")

    def test_non_pdf_is_rejected(self):
        with TestClient(app) as client:
            response = client.post("/api/agent/documents", files={"file": ("notes.pdf", b"not a PDF", "application/pdf")})
        self.assertEqual(response.status_code, 400)
