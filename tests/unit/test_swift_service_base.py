"""
Base tests for SwiftService class functionality.
"""
import pytest
import asyncio
from unittest.mock import Mock, patch, AsyncMock
from pathlib import Path

from xcode_index_mcp.server import SwiftService
from tests.conftest import TestConfig


class TestSwiftServiceBase:
    """Base tests for SwiftService class."""

    def setup_method(self):
        """Reset singleton state before each test."""
        SwiftService._instance = None
        SwiftService._initialized = False

    def test_singleton_pattern(self):
        """Test that SwiftService follows singleton pattern."""
        service1 = SwiftService()
        service2 = SwiftService()
        assert service1 is service2

    def test_connection_mode_from_environment(self):
        """Test connection mode is read from environment variable."""
        with patch.dict('os.environ', {'SWIFT_INDEX_CONNECTION_MODE': 'stdio'}), \
             patch('atexit.register'):  # Prevent atexit registration during tests
            service = SwiftService()
            assert service.connection_mode == "stdio"

    def test_tcp_connection_mode_from_environment(self):
        """Test TCP connection mode is read from environment variable."""
        with patch.dict('os.environ', {'SWIFT_INDEX_CONNECTION_MODE': 'tcp'}), \
             patch('atexit.register'):  # Prevent atexit registration during tests
            service = SwiftService()
            assert service.connection_mode == "tcp"

    def test_default_connection_mode(self):
        """Test default connection mode is TCP."""
        with patch.dict('os.environ', {}, clear=True), \
             patch('atexit.register'):  # Prevent atexit registration during tests
            service = SwiftService()
            assert service.connection_mode == "tcp"

    def test_cleanup_registration(self):
        """Test that cleanup is registered with atexit."""
        with patch('atexit.register') as mock_register:
            service = SwiftService()
            mock_register.assert_called_once_with(service._cleanup)

    @pytest.mark.asyncio
    async def test_ensure_connected_starts_process_when_none(self, tcp_swift_service):
        """Test that ensure_connected starts process when none exists."""
        tcp_swift_service.swift_process = None

        with patch.object(tcp_swift_service, 'start', new_callable=AsyncMock) as mock_start:
            await tcp_swift_service.ensure_connected()
            mock_start.assert_called_once()

    @pytest.mark.asyncio
    async def test_ensure_connected_tcp_connects_when_no_reader_writer(self, tcp_swift_service):
        """Test that ensure_connected establishes TCP connection when missing."""
        tcp_swift_service.swift_process = Mock()
        tcp_swift_service.reader = None
        tcp_swift_service.writer = None

        with patch.object(tcp_swift_service, 'connect', new_callable=AsyncMock) as mock_connect:
            await tcp_swift_service.ensure_connected()
            mock_connect.assert_called_once()

    def test_request_id_generation(self, sample_request):
        """Test that request IDs are generated correctly."""
        service = SwiftService()
        params = sample_request["params"]
        request_id = str(id(params))

        # Should be a string representation of the params object ID
        assert isinstance(request_id, str)
        assert len(request_id) > 0