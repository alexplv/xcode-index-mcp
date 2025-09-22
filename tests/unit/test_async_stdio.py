"""
Unit tests for async STDIO implementation.
"""
import pytest
import asyncio
import json
from unittest.mock import Mock, patch, AsyncMock
from mcp.shared.exceptions import McpError

from xcode_index_mcp.server import SwiftService
from tests.conftest import TestConfig


class TestAsyncSTDIO:
    """Tests for async STDIO implementation."""

    @pytest.fixture
    def async_stdio_service(self):
        """Create an async STDIO mode SwiftService for testing."""
        service = SwiftService()
        service.connection_mode = "stdio"
        service.swift_process = None
        return service

    @pytest.mark.asyncio
    async def test_async_subprocess_creation(self, async_stdio_service):
        """Test that async subprocess is created correctly."""
        mock_process = AsyncMock()
        mock_process.pid = 12345
        mock_process.stdin = AsyncMock()
        mock_process.stdout = AsyncMock()
        mock_process.stderr = AsyncMock()

        with patch('asyncio.create_subprocess_exec', return_value=mock_process) as mock_create:
            await async_stdio_service.start()

            # Verify async subprocess was created
            mock_create.assert_called_once()
            args = mock_create.call_args
            assert "./IndexStoreMCPService" in args[0]
            assert "--stdio" in args[0]
            assert args[1]['stdin'] == asyncio.subprocess.PIPE
            assert args[1]['stdout'] == asyncio.subprocess.PIPE
            assert args[1]['stderr'] == asyncio.subprocess.PIPE

            assert async_stdio_service.swift_process == mock_process

    @pytest.mark.asyncio
    async def test_async_communication(self, async_stdio_service, sample_request, sample_response):
        """Test async communication with subprocess."""
        # Setup async mock process
        mock_process = AsyncMock()
        mock_stdin = AsyncMock()
        mock_stdout = AsyncMock()

        mock_process.stdin = mock_stdin
        mock_process.stdout = mock_stdout

        # Mock async response
        response_json = json.dumps(sample_response)
        mock_stdout.readline.return_value = (response_json + '\n').encode()

        async_stdio_service.swift_process = mock_process

        # Send request
        result = await async_stdio_service.send_request(
            sample_request["method"],
            sample_request["params"]
        )

        # Verify async operations were used
        mock_stdin.write.assert_called_once()
        written_data = mock_stdin.write.call_args[0][0]
        assert b'is_available' in written_data
        assert b'TestProject' in written_data

        mock_stdin.drain.assert_called_once()
        mock_stdout.readline.assert_called_once()

        # Verify response parsing
        assert result == sample_response["result"]

    @pytest.mark.asyncio
    async def test_non_blocking_behavior(self, async_stdio_service, sample_request):
        """Test that async implementation doesn't block the event loop."""
        # Setup mock process with slow response
        mock_process = AsyncMock()
        mock_stdin = AsyncMock()
        mock_stdout = AsyncMock()

        mock_process.stdin = mock_stdin
        mock_process.stdout = mock_stdout

        # Create a slow async response
        async def slow_readline():
            await asyncio.sleep(0.1)  # Simulate slow response
            return b'{"id":"test","result":{"type":"test","value":true},"error":null}\n'

        mock_stdout.readline.side_effect = slow_readline
        async_stdio_service.swift_process = mock_process

        # Test concurrent operations
        start_time = asyncio.get_event_loop().time()

        # Start multiple concurrent requests
        tasks = [
            async_stdio_service.send_request(sample_request["method"], sample_request["params"])
            for _ in range(3)
        ]

        # Add a quick task to verify event loop isn't blocked
        quick_task_completed = False

        async def quick_task():
            nonlocal quick_task_completed
            await asyncio.sleep(0.05)  # Shorter than slow_readline
            quick_task_completed = True

        tasks.append(quick_task())

        # Execute all tasks concurrently
        await asyncio.gather(*tasks)

        end_time = asyncio.get_event_loop().time()

        # Verify that the quick task completed (proving event loop wasn't blocked)
        assert quick_task_completed, "Event loop was blocked - quick task didn't complete"

        # Total time should be close to the slow operation time, not 3x it
        total_time = end_time - start_time
        assert total_time < 0.2, f"Operations took too long: {total_time:.3f}s"

    @pytest.mark.asyncio
    async def test_async_process_termination(self, async_stdio_service):
        """Test async process termination."""
        # Setup async mock process
        mock_process = AsyncMock()
        mock_process.terminate = Mock()
        mock_process.kill = Mock()
        mock_process.wait = AsyncMock()

        async_stdio_service.swift_process = mock_process

        # Test graceful termination
        await async_stdio_service.stop()

        # Verify async operations
        mock_process.terminate.assert_called_once()
        mock_process.wait.assert_called_once()

    @pytest.mark.asyncio
    async def test_async_process_force_kill(self, async_stdio_service):
        """Test async process force kill when graceful termination times out."""
        # Setup async mock process
        mock_process = AsyncMock()
        mock_process.terminate = Mock()
        mock_process.kill = Mock()

        # Make wait() timeout
        mock_process.wait.side_effect = asyncio.TimeoutError()

        async_stdio_service.swift_process = mock_process

        # Test force termination
        await async_stdio_service.stop()

        # Verify both terminate and kill were called
        mock_process.terminate.assert_called_once()
        assert mock_process.wait.call_count == 2  # Called twice: once for timeout, once after kill
        mock_process.kill.assert_called_once()

    @pytest.mark.asyncio
    async def test_concurrent_requests_different_responses(self, async_stdio_service):
        """Test concurrent requests with different responses."""
        # Setup mock process
        mock_process = AsyncMock()
        mock_stdin = AsyncMock()
        mock_stdout = AsyncMock()

        mock_process.stdin = mock_stdin
        mock_process.stdout = mock_stdout

        # Create different responses for each request
        responses = [
            b'{"id":"req1","result":{"type":"test","value":1},"error":null}\n',
            b'{"id":"req2","result":{"type":"test","value":2},"error":null}\n',
            b'{"id":"req3","result":{"type":"test","value":3},"error":null}\n',
        ]

        mock_stdout.readline.side_effect = responses
        async_stdio_service.swift_process = mock_process

        # Send concurrent requests
        tasks = [
            async_stdio_service.send_request("test_method", {"param": f"value{i}"})
            for i in range(3)
        ]

        results = await asyncio.gather(*tasks)

        # Verify all requests completed with correct responses
        assert len(results) == 3
        for i, result in enumerate(results):
            assert result["type"] == "test"
            assert result["value"] == i + 1

        # Verify correct number of I/O operations
        assert mock_stdin.write.call_count == 3
        assert mock_stdin.drain.call_count == 3
        assert mock_stdout.readline.call_count == 3

    @pytest.mark.asyncio
    async def test_error_handling_in_async_communication(self, async_stdio_service, sample_request):
        """Test error handling in async communication."""
        # Setup mock process
        mock_process = AsyncMock()
        mock_stdin = AsyncMock()
        mock_stdout = AsyncMock()

        mock_process.stdin = mock_stdin
        mock_process.stdout = mock_stdout

        # Test stdin write error
        mock_stdin.write.side_effect = BrokenPipeError("Pipe broken")
        async_stdio_service.swift_process = mock_process

        with pytest.raises(McpError) as exc_info:
            await async_stdio_service.send_request(
                sample_request["method"],
                sample_request["params"]
            )

        assert "Swift service error" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_performance_comparison_documentation(self, async_stdio_service, sample_request):
        """Document performance characteristics of async implementation."""
        # This test documents the performance improvement from async implementation
        import time

        mock_process = AsyncMock()
        mock_stdin = AsyncMock()
        mock_stdout = AsyncMock()

        mock_process.stdin = mock_stdin
        mock_process.stdout = mock_stdout

        # Simulate realistic response time
        async def realistic_response():
            await asyncio.sleep(0.01)  # 10ms simulated processing
            return b'{"id":"test","result":{"type":"test","value":true},"error":null}\n'

        mock_stdout.readline.side_effect = realistic_response
        async_stdio_service.swift_process = mock_process

        # Test sequential vs concurrent performance
        num_requests = 5

        # Sequential requests
        start_time = time.time()
        for _ in range(num_requests):
            await async_stdio_service.send_request(sample_request["method"], sample_request["params"])
        sequential_time = time.time() - start_time

        # Reset mock
        mock_stdout.readline.side_effect = realistic_response

        # Concurrent requests
        start_time = time.time()
        tasks = [
            async_stdio_service.send_request(sample_request["method"], sample_request["params"])
            for _ in range(num_requests)
        ]
        await asyncio.gather(*tasks)
        concurrent_time = time.time() - start_time

        # Document the performance improvement
        print(f"Sequential time: {sequential_time:.3f}s")
        print(f"Concurrent time: {concurrent_time:.3f}s")
        print(f"Improvement factor: {sequential_time / concurrent_time:.1f}x")

        # Concurrent should be significantly faster for I/O bound operations
        # (Though in this test, since we're mocking, the improvement might not be as dramatic)
        assert concurrent_time <= sequential_time