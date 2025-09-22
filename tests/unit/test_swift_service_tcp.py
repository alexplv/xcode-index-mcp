"""
Unit tests for SwiftService TCP mode functionality.
"""
import pytest
import asyncio
import json
from unittest.mock import Mock, patch, AsyncMock, MagicMock
from mcp.shared.exceptions import McpError

from xcode_index_mcp.server import SwiftService
from tests.conftest import TestConfig


class TestSwiftServiceTCP:
    """Tests for SwiftService TCP mode."""

    @pytest.fixture
    def tcp_service(self):
        """Create a TCP mode SwiftService for testing."""
        service = SwiftService()
        service.connection_mode = "tcp"
        service.host = "localhost"
        service.port = 7949
        service.reader = None
        service.writer = None
        service.swift_process = None
        return service

    @pytest.mark.asyncio
    async def test_start_tcp_mode(self, tcp_service):
        """Test starting SwiftService in TCP mode."""
        mock_process = Mock()
        mock_process.pid = 12345

        with patch('subprocess.Popen', return_value=mock_process) as mock_popen, \
             patch('asyncio.sleep'), \
             patch.object(tcp_service, 'connect', new_callable=AsyncMock) as mock_connect:

            await tcp_service.start()

            # Verify process was started correctly
            mock_popen.assert_called_once()
            args = mock_popen.call_args
            assert "./IndexStoreMCPService" in args[0][0]
            assert args[1]['preexec_fn'] is not None  # Process group creation

            # Verify connection was attempted after delay
            mock_connect.assert_called_once()
            assert tcp_service.swift_process == mock_process

    @pytest.mark.asyncio
    async def test_connect_tcp_success(self, tcp_service):
        """Test successful TCP connection."""
        mock_reader = Mock()
        mock_writer = Mock()

        with patch('asyncio.open_connection', return_value=(mock_reader, mock_writer)) as mock_open:
            await tcp_service.connect()

            mock_open.assert_called_once_with(tcp_service.host, tcp_service.port)
            assert tcp_service.reader == mock_reader
            assert tcp_service.writer == mock_writer

    @pytest.mark.asyncio
    async def test_connect_tcp_failure(self, tcp_service):
        """Test TCP connection failure raises McpError."""
        with patch('asyncio.open_connection', side_effect=ConnectionRefusedError("Connection refused")):
            with pytest.raises(McpError) as exc_info:
                await tcp_service.connect()

            assert "Failed to connect to Swift service" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_send_request_tcp_success(self, tcp_service, sample_request, sample_response):
        """Test successful TCP request/response."""
        # Setup mocks
        mock_reader = AsyncMock()
        mock_writer = AsyncMock()
        tcp_service.reader = mock_reader
        tcp_service.writer = mock_writer
        tcp_service.swift_process = Mock()

        # Mock response
        response_json = json.dumps(sample_response)
        mock_reader.readline.return_value = (response_json + '\n').encode()

        # Send request
        result = await tcp_service.send_request(
            sample_request["method"],
            sample_request["params"]
        )

        # Verify request was sent
        mock_writer.write.assert_called_once()
        written_data = mock_writer.write.call_args[0][0]
        assert b'is_available' in written_data
        assert b'TestProject' in written_data

        mock_writer.drain.assert_called_once()

        # Verify response parsing
        assert result == sample_response["result"]

    @pytest.mark.asyncio
    async def test_send_request_tcp_error_response(self, tcp_service, sample_request):
        """Test TCP request with error response."""
        # Setup mocks
        mock_reader = AsyncMock()
        mock_writer = AsyncMock()
        tcp_service.reader = mock_reader
        tcp_service.writer = mock_writer
        tcp_service.swift_process = Mock()

        # Mock error response
        error_response = {
            "id": "test-123",
            "result": None,
            "error": "Test error message"
        }
        response_json = json.dumps(error_response)
        mock_reader.readline.return_value = (response_json + '\n').encode()

        # Send request and expect McpError
        with pytest.raises(McpError) as exc_info:
            await tcp_service.send_request(
                sample_request["method"],
                sample_request["params"]
            )

        assert "Test error message" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_send_request_tcp_json_decode_error(self, tcp_service, sample_request):
        """Test TCP request with malformed JSON response."""
        # Setup mocks
        mock_reader = AsyncMock()
        mock_writer = AsyncMock()
        tcp_service.reader = mock_reader
        tcp_service.writer = mock_writer
        tcp_service.swift_process = Mock()

        # Mock malformed response
        mock_reader.readline.return_value = b'invalid json\n'

        # Send request and expect McpError
        with pytest.raises(McpError) as exc_info:
            await tcp_service.send_request(
                sample_request["method"],
                sample_request["params"]
            )

        assert "Failed to decode Swift service response" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_stop_tcp_mode(self, tcp_service):
        """Test stopping SwiftService in TCP mode."""
        # Setup mocks
        mock_writer = AsyncMock()
        mock_process = Mock()
        mock_process.pid = 12345

        tcp_service.writer = mock_writer
        tcp_service.swift_process = mock_process

        with patch('os.killpg') as mock_killpg, \
             patch('os.getpgid', return_value=12345) as mock_getpgid:

            await tcp_service.stop()

            # Verify writer cleanup
            mock_writer.close.assert_called_once()
            mock_writer.wait_closed.assert_called_once()

            # Verify process group termination
            mock_getpgid.assert_called_once_with(12345)
            mock_killpg.assert_called_once_with(12345, 15)  # SIGTERM
            mock_process.wait.assert_called_once_with(timeout=2)

    @pytest.mark.asyncio
    async def test_stop_tcp_force_kill(self, tcp_service):
        """Test force kill when graceful stop fails."""
        # Setup mocks
        mock_process = Mock()
        mock_process.pid = 12345
        mock_process.wait.side_effect = [TimeoutError(), None]  # First call times out

        tcp_service.swift_process = mock_process

        with patch('os.killpg') as mock_killpg, \
             patch('os.getpgid', return_value=12345):

            await tcp_service.stop()

            # Verify both SIGTERM and SIGKILL were sent
            assert mock_killpg.call_count == 2
            mock_killpg.assert_any_call(12345, 15)  # SIGTERM
            mock_killpg.assert_any_call(12345, 9)   # SIGKILL