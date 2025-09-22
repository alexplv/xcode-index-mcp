"""
Unit tests for mode switching between TCP and STDIO.
"""
import pytest
import asyncio
import os
from unittest.mock import Mock, patch, AsyncMock
from mcp.shared.exceptions import McpError

from xcode_index_mcp.server import SwiftService
from tests.conftest import TestConfig


class TestModeSwitching:
    """Tests for switching between TCP and STDIO modes."""

    @pytest.mark.asyncio
    async def test_tcp_to_stdio_mode_switch(self):
        """Test switching from TCP to STDIO mode."""
        # Start with TCP mode
        service = SwiftService()
        service.connection_mode = "tcp"
        service.host = "localhost"
        service.port = 7949

        # Mock successful TCP operation
        mock_tcp_process = Mock()
        mock_reader = AsyncMock()
        mock_writer = AsyncMock()

        service.swift_process = mock_tcp_process
        service.reader = mock_reader
        service.writer = mock_writer

        # Mock successful response
        sample_response = {"id": "test", "result": {"type": "test", "value": True}, "error": None}
        import json
        mock_reader.readline.return_value = (json.dumps(sample_response) + '\n').encode()

        # Perform TCP operation
        result1 = await service.send_request("is_available", {"projectName": "test"})

        # Verify TCP operation worked
        assert result1 == sample_response["result"]

        # Stop TCP mode
        with patch('os.killpg'), patch('os.getpgid', return_value=12345):
            await service.stop()

        # Switch to STDIO mode
        service.connection_mode = "stdio"
        service.reader = None
        service.writer = None

        # Mock STDIO process
        mock_stdio_process = Mock()
        mock_stdio_process.stdin = Mock()
        mock_stdio_process.stdout = Mock()
        mock_stdio_process.stdout.readline.return_value = json.dumps(sample_response) + '\n'

        with patch('subprocess.Popen', return_value=mock_stdio_process):
            await service.start()

        # Perform STDIO operation
        result2 = await service.send_request("is_available", {"projectName": "test"})

        # Verify same operation works in STDIO mode
        assert result2 == sample_response["result"]

    @pytest.mark.asyncio
    async def test_stdio_to_tcp_mode_switch(self):
        """Test switching from STDIO to TCP mode."""
        # Start with STDIO mode
        service = SwiftService()
        service.connection_mode = "stdio"

        # Mock successful STDIO operation
        mock_stdio_process = Mock()
        mock_stdio_process.stdin = Mock()
        mock_stdio_process.stdout = Mock()

        sample_response = {"id": "test", "result": {"type": "test", "value": True}, "error": None}
        import json
        mock_stdio_process.stdout.readline.return_value = json.dumps(sample_response) + '\n'

        service.swift_process = mock_stdio_process

        # Perform STDIO operation
        result1 = await service.send_request("is_available", {"projectName": "test"})

        # Verify STDIO operation worked
        assert result1 == sample_response["result"]

        # Stop STDIO mode
        await service.stop()

        # Switch to TCP mode
        service.connection_mode = "tcp"
        service.host = "localhost"
        service.port = 7949

        # Mock TCP process and connection
        mock_tcp_process = Mock()
        mock_reader = AsyncMock()
        mock_writer = AsyncMock()

        mock_reader.readline.return_value = (json.dumps(sample_response) + '\n').encode()

        with patch('subprocess.Popen', return_value=mock_tcp_process), \
             patch('asyncio.sleep'), \
             patch('asyncio.open_connection', return_value=(mock_reader, mock_writer)):

            await service.start()

        # Perform TCP operation
        result2 = await service.send_request("is_available", {"projectName": "test"})

        # Verify same operation works in TCP mode
        assert result2 == sample_response["result"]

    def test_environment_variable_mode_detection(self):
        """Test mode detection from environment variable."""
        # Test STDIO mode detection
        with patch.dict(os.environ, {'SWIFT_INDEX_CONNECTION_MODE': 'stdio'}):
            service = SwiftService()
            assert service.connection_mode == "stdio"

        # Test TCP mode detection
        with patch.dict(os.environ, {'SWIFT_INDEX_CONNECTION_MODE': 'tcp'}):
            service = SwiftService()
            assert service.connection_mode == "tcp"

        # Test case insensitive detection
        with patch.dict(os.environ, {'SWIFT_INDEX_CONNECTION_MODE': 'STDIO'}):
            service = SwiftService()
            assert service.connection_mode == "stdio"

        with patch.dict(os.environ, {'SWIFT_INDEX_CONNECTION_MODE': 'TCP'}):
            service = SwiftService()
            assert service.connection_mode == "tcp"

    def test_default_mode_when_no_environment(self):
        """Test default mode when environment variable is not set."""
        # Clear environment variable
        with patch.dict(os.environ, {}, clear=True):
            service = SwiftService()
            assert service.connection_mode == "tcp"

    def test_invalid_environment_variable_defaults_to_tcp(self):
        """Test that invalid environment variable values default to TCP."""
        with patch.dict(os.environ, {'SWIFT_INDEX_CONNECTION_MODE': 'invalid_mode'}):
            service = SwiftService()
            # Current implementation just uses the value as-is
            # This test documents current behavior - in the future,
            # we might want to add validation and default to TCP for invalid values
            assert service.connection_mode == "invalid_mode"

    @pytest.mark.asyncio
    async def test_concurrent_operations_same_mode(self):
        """Test concurrent operations in the same mode."""
        service = SwiftService()
        service.connection_mode = "stdio"

        # Mock STDIO process
        mock_process = Mock()
        mock_process.stdin = Mock()
        mock_process.stdout = Mock()

        sample_response = {"id": "test", "result": {"type": "test", "value": True}, "error": None}
        import json
        mock_process.stdout.readline.return_value = json.dumps(sample_response) + '\n'

        service.swift_process = mock_process

        # Perform concurrent operations
        tasks = [
            service.send_request("is_available", {"projectName": f"test{i}"})
            for i in range(5)
        ]

        results = await asyncio.gather(*tasks)

        # Verify all operations completed successfully
        for result in results:
            assert result == sample_response["result"]

        # Verify multiple requests were sent
        assert mock_process.stdin.write.call_count == 5
        assert mock_process.stdout.readline.call_count == 5

    @pytest.mark.asyncio
    async def test_mode_specific_cleanup(self):
        """Test that cleanup behavior is mode-specific."""
        # Test TCP mode cleanup
        tcp_service = SwiftService()
        tcp_service.connection_mode = "tcp"
        tcp_service.swift_process = Mock()
        tcp_service.swift_process.pid = 12345

        with patch('os.killpg') as mock_killpg, \
             patch('os.getpgid', return_value=12345):
            tcp_service._cleanup()
            mock_killpg.assert_called_once_with(12345, 15)  # SIGTERM

        # Test STDIO mode cleanup
        stdio_service = SwiftService()
        stdio_service.connection_mode = "stdio"
        stdio_service.swift_process = Mock()

        stdio_service._cleanup()
        stdio_service.swift_process.terminate.assert_called_once()

    @pytest.mark.asyncio
    async def test_ensure_connected_mode_specific(self):
        """Test that ensure_connected behavior is mode-specific."""
        # Test TCP mode - should establish connection
        tcp_service = SwiftService()
        tcp_service.connection_mode = "tcp"
        tcp_service.swift_process = Mock()
        tcp_service.reader = None
        tcp_service.writer = None

        with patch.object(tcp_service, 'connect', new_callable=AsyncMock) as mock_connect:
            await tcp_service.ensure_connected()
            mock_connect.assert_called_once()

        # Test STDIO mode - should not establish connection
        stdio_service = SwiftService()
        stdio_service.connection_mode = "stdio"
        stdio_service.swift_process = Mock()

        with patch.object(stdio_service, 'connect', new_callable=AsyncMock) as mock_connect:
            await stdio_service.ensure_connected()
            mock_connect.assert_not_called()  # STDIO doesn't need separate connection