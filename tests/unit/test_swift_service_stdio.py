"""
Unit tests for SwiftService STDIO mode functionality.
"""
import pytest
import asyncio
import json
from unittest.mock import Mock, patch, AsyncMock, MagicMock
from mcp.shared.exceptions import McpError

from xcode_index_mcp.server import SwiftService
from tests.conftest import TestConfig


class TestSwiftServiceSTDIO:
    """Tests for SwiftService STDIO mode."""

    @pytest.fixture
    def stdio_service(self):
        """Create a STDIO mode SwiftService for testing."""
        service = SwiftService()
        service.connection_mode = "stdio"
        service.swift_process = None
        return service

    @pytest.mark.asyncio
    async def test_start_stdio_mode(self, stdio_service):
        """Test starting SwiftService in STDIO mode."""
        mock_process = Mock()
        mock_process.pid = 12345
        mock_process.stdin = Mock()
        mock_process.stdout = Mock()
        mock_process.stderr = Mock()

        with patch('subprocess.Popen', return_value=mock_process) as mock_popen:
            await stdio_service.start()

            # Verify process was started correctly
            mock_popen.assert_called_once()
            args, kwargs = mock_popen.call_args

            # Check command line arguments
            assert "./IndexStoreMCPService" in args[0]
            assert "--stdio" in args[0]

            # Check subprocess configuration
            assert kwargs['stdin'] == kwargs['subprocess'].PIPE
            assert kwargs['stdout'] == kwargs['subprocess'].PIPE
            assert kwargs['stderr'] == kwargs['subprocess'].PIPE
            assert kwargs['text'] is True
            assert kwargs['bufsize'] == 1  # Line buffered

            assert stdio_service.swift_process == mock_process

    @pytest.mark.asyncio
    async def test_send_request_stdio_success(self, stdio_service, sample_request, sample_response):
        """Test successful STDIO request/response."""
        # Setup mock process
        mock_process = Mock()
        mock_stdin = Mock()
        mock_stdout = Mock()

        mock_process.stdin = mock_stdin
        mock_process.stdout = mock_stdout

        # Mock successful response
        response_json = json.dumps(sample_response)
        mock_stdout.readline.return_value = response_json + '\n'

        stdio_service.swift_process = mock_process

        # Send request
        result = await stdio_service.send_request(
            sample_request["method"],
            sample_request["params"]
        )

        # Verify request was written to stdin
        mock_stdin.write.assert_called_once()
        written_data = mock_stdin.write.call_args[0][0]
        assert 'is_available' in written_data
        assert 'TestProject' in written_data
        assert written_data.endswith('\n')

        mock_stdin.flush.assert_called_once()

        # Verify response reading
        mock_stdout.readline.assert_called_once()

        # Verify response parsing
        assert result == sample_response["result"]

    @pytest.mark.asyncio
    async def test_send_request_stdio_error_response(self, stdio_service, sample_request):
        """Test STDIO request with error response."""
        # Setup mock process
        mock_process = Mock()
        mock_stdin = Mock()
        mock_stdout = Mock()

        mock_process.stdin = mock_stdin
        mock_process.stdout = mock_stdout

        # Mock error response
        error_response = {
            "id": "test-123",
            "result": None,
            "error": "Test error message"
        }
        response_json = json.dumps(error_response)
        mock_stdout.readline.return_value = response_json + '\n'

        stdio_service.swift_process = mock_process

        # Send request and expect McpError
        with pytest.raises(McpError) as exc_info:
            await stdio_service.send_request(
                sample_request["method"],
                sample_request["params"]
            )

        assert "Test error message" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_send_request_stdio_empty_response(self, stdio_service, sample_request):
        """Test STDIO request with empty response (process died)."""
        # Setup mock process
        mock_process = Mock()
        mock_stdin = Mock()
        mock_stdout = Mock()

        mock_process.stdin = mock_stdin
        mock_process.stdout = mock_stdout

        # Mock empty response (process died)
        mock_stdout.readline.return_value = ''

        stdio_service.swift_process = mock_process

        # Send request and expect McpError
        with pytest.raises(McpError) as exc_info:
            await stdio_service.send_request(
                sample_request["method"],
                sample_request["params"]
            )

        assert "Swift service closed stdout unexpectedly" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_send_request_stdio_json_decode_error(self, stdio_service, sample_request):
        """Test STDIO request with malformed JSON response."""
        # Setup mock process
        mock_process = Mock()
        mock_stdin = Mock()
        mock_stdout = Mock()

        mock_process.stdin = mock_stdin
        mock_process.stdout = mock_stdout

        # Mock malformed response
        mock_stdout.readline.return_value = 'invalid json\n'

        stdio_service.swift_process = mock_process

        # Send request and expect McpError
        with pytest.raises(McpError) as exc_info:
            await stdio_service.send_request(
                sample_request["method"],
                sample_request["params"]
            )

        assert "Failed to decode Swift service response" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_stop_stdio_mode(self, stdio_service):
        """Test stopping SwiftService in STDIO mode."""
        # Setup mock process
        mock_process = Mock()
        mock_process.pid = 12345
        stdio_service.swift_process = mock_process

        await stdio_service.stop()

        # Verify graceful termination
        mock_process.terminate.assert_called_once()
        mock_process.wait.assert_called_once_with(timeout=2)

        assert stdio_service.swift_process is None

    @pytest.mark.asyncio
    async def test_stop_stdio_force_kill(self, stdio_service):
        """Test force kill when graceful stop fails."""
        # Setup mock process
        mock_process = Mock()
        mock_process.pid = 12345
        mock_process.wait.side_effect = TimeoutError()  # Graceful stop times out
        stdio_service.swift_process = mock_process

        await stdio_service.stop()

        # Verify both terminate and kill were called
        mock_process.terminate.assert_called_once()
        mock_process.kill.assert_called_once()

    @pytest.mark.asyncio
    async def test_blocking_readline_issue(self, stdio_service, sample_request):
        """Test that demonstrates the blocking readline issue."""
        # This test documents the current blocking behavior
        # that needs to be fixed in the async implementation

        mock_process = Mock()
        mock_stdin = Mock()
        mock_stdout = Mock()

        mock_process.stdin = mock_stdin
        mock_process.stdout = mock_stdout

        # Simulate a slow response that would block
        def slow_readline():
            import time
            time.sleep(0.1)  # Simulate slow response
            return '{"id":"test","result":{"type":"test","value":true},"error":null}\n'

        mock_stdout.readline.side_effect = slow_readline
        stdio_service.swift_process = mock_process

        # This currently blocks the event loop
        # Future async implementation should not block
        start_time = asyncio.get_event_loop().time()
        await stdio_service.send_request(
            sample_request["method"],
            sample_request["params"]
        )
        end_time = asyncio.get_event_loop().time()

        # This test documents that the current implementation blocks
        # When async is implemented, this should be much faster
        assert end_time - start_time >= 0.1