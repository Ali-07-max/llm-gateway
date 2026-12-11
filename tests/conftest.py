"""Shared pytest configuration."""

import os

# Integration tests must never connect to the development database.
os.environ["POSTGRES_DB"] = "llm_gateway_test"
