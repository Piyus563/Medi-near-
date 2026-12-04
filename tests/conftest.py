"""
Pytest Global Configuration (tests/conftest.py)
Forces all tests to use an isolated in-memory SQLite database BEFORE app.py is imported,
ensuring instance/medinear.db is never modified or dropped during test runs.
"""
import os

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["FLASK_ENV"] = "testing"
os.environ["FLASK_DEBUG"] = "0"
