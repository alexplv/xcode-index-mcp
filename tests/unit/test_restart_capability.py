"""
Unit tests for automatic restart capability and process health monitoring.
"""
import pytest
import asyncio
import os
from unittest.mock import Mock, patch, AsyncMock
from mcp.shared.exceptions import McpError

from xcode_index_mcp.server import SwiftService
from xcode_index_mcp.exceptions import (
    ProcessCrashedError,
    ProcessRestartLimitExceededError,
    ProcessStartupError
)
from tests.conftest import TestConfig


class TestProcessHealthChecking:
    """Tests for process health checking."""

    @pytest.fixture
    def restart_service(self):
        """Create a SwiftService with restart capabilities enabled."""
        service = SwiftService()
        service.connection_mode = "stdio"
        service.max_restart_attempts = 3
        service.restart_delay = 0.1  # Faster for testing
        service.restart_on_crash = True
        service.restart_count = 0
        service.last_restart_time = 0.0
        service.process_start_time = 0.0
        return service

    @pytest.mark.asyncio
    async def test_check_process_health_no_process(self, restart_service):
        """Test health check when no process exists."""
        restart_service.swift_process = None
        assert not await restart_service._check_process_health()

    @pytest.mark.asyncio
    async def test_check_process_health_stdio_running(self, restart_service):
        """Test health check for running STDIO process."""
        mock_process = AsyncMock()
        mock_process.returncode = None  # Still running
        restart_service.swift_process = mock_process

        assert await restart_service._check_process_health()

    @pytest.mark.asyncio
    async def test_check_process_health_stdio_crashed(self, restart_service):
        """Test health check for crashed STDIO process."""
        mock_process = AsyncMock()
        mock_process.returncode = 1  # Crashed
        restart_service.swift_process = mock_process

        assert not await restart_service._check_process_health()

    @pytest.mark.asyncio
    async def test_check_process_health_tcp_running(self, restart_service):
        """Test health check for running TCP process."""
        restart_service.connection_mode = "tcp"
        mock_process = Mock()
        mock_process.poll.return_value = None  # Still running
        restart_service.swift_process = mock_process

        assert await restart_service._check_process_health()

    @pytest.mark.asyncio
    async def test_check_process_health_tcp_crashed(self, restart_service):
        """Test health check for crashed TCP process."""
        restart_service.connection_mode = "tcp"
        mock_process = Mock()
        mock_process.poll.return_value = 1  # Crashed
        restart_service.swift_process = mock_process

        assert not await restart_service._check_process_health()


class TestProcessRestart:
    """Tests for process restart functionality."""

    @pytest.fixture
    def restart_service(self):
        """Create a SwiftService with restart capabilities enabled."""
        service = SwiftService()
        service.connection_mode = "stdio"
        service.max_restart_attempts = 3
        service.restart_delay = 0.01  # Very fast for testing
        service.restart_on_crash = True
        service.restart_count = 0
        service.last_restart_time = 0.0
        service.process_start_time = 0.0
        return service

    @pytest.mark.asyncio
    async def test_restart_disabled(self, restart_service):
        """Test restart when disabled."""
        restart_service.restart_on_crash = False

        with pytest.raises(ProcessCrashedError):
            await restart_service._restart_process()

    @pytest.mark.asyncio
    async def test_restart_limit_exceeded(self, restart_service):
        """Test restart when limit is exceeded."""
        restart_service.restart_count = 3  # Already at limit

        with pytest.raises(ProcessRestartLimitExceededError) as exc_info:
            await restart_service._restart_process()

        assert exc_info.value.max_attempts == 3

    @pytest.mark.asyncio
    async def test_successful_restart(self, restart_service):
        """Test successful process restart."""
        # Mock the stop and start methods
        with patch.object(restart_service, 'stop', new_callable=AsyncMock) as mock_stop, \
             patch.object(restart_service, 'start', new_callable=AsyncMock) as mock_start:

            await restart_service._restart_process()

            # Verify restart sequence
            mock_stop.assert_called_once()
            mock_start.assert_called_once()

            # Verify restart tracking
            assert restart_service.restart_count == 1
            assert restart_service.last_restart_time > 0

    @pytest.mark.asyncio
    async def test_restart_with_delay(self, restart_service):
        """Test restart includes delay after first attempt."""
        restart_service.restart_count = 1  # Simulate previous restart

        start_time = asyncio.get_event_loop().time()

        with patch.object(restart_service, 'stop', new_callable=AsyncMock), \
             patch.object(restart_service, 'start', new_callable=AsyncMock):

            await restart_service._restart_process()

        end_time = asyncio.get_event_loop().time()

        # Should have waited at least the restart delay
        assert end_time - start_time >= restart_service.restart_delay

    @pytest.mark.asyncio
    async def test_restart_failure_retry(self, restart_service):
        """Test restart retries on failure."""
        restart_service.max_restart_attempts = 2

        # Mock start to fail once, then succeed
        start_call_count = 0

        async def mock_start():
            nonlocal start_call_count
            start_call_count += 1
            if start_call_count == 1:
                raise Exception("First start failed")
            # Second call succeeds

        with patch.object(restart_service, 'stop', new_callable=AsyncMock), \
             patch.object(restart_service, 'start', side_effect=mock_start):

            await restart_service._restart_process()

            # Should have tried twice
            assert start_call_count == 2
            assert restart_service.restart_count == 2

    @pytest.mark.asyncio
    async def test_restart_failure_limit_exceeded(self, restart_service):
        """Test restart fails when limit exceeded during retries."""
        restart_service.max_restart_attempts = 2
        restart_service.restart_count = 1  # Start close to limit

        with patch.object(restart_service, 'stop', new_callable=AsyncMock), \
             patch.object(restart_service, 'start', side_effect=Exception("Start always fails")):

            with pytest.raises(ProcessRestartLimitExceededError):
                await restart_service._restart_process()


class TestEnsureProcessHealthy:
    """Tests for the ensure process healthy functionality."""

    @pytest.fixture
    def restart_service(self):
        """Create a SwiftService with restart capabilities enabled."""
        service = SwiftService()
        service.connection_mode = "stdio"
        service.max_restart_attempts = 3
        service.restart_delay = 0.01
        service.restart_on_crash = True
        service.restart_count = 0
        return service

    @pytest.mark.asyncio
    async def test_ensure_healthy_process_ok(self, restart_service):
        """Test ensure healthy when process is OK."""
        with patch.object(restart_service, '_check_process_health', return_value=True):
            # Should not raise any exception
            await restart_service._ensure_process_healthy()

    @pytest.mark.asyncio
    async def test_ensure_healthy_process_crashed(self, restart_service):
        """Test ensure healthy when process crashed."""
        # Mock crashed process
        mock_process = AsyncMock()
        mock_process.returncode = 1
        mock_process.stderr = AsyncMock()
        mock_process.stderr.read.return_value = b"Segmentation fault"
        restart_service.swift_process = mock_process

        with patch.object(restart_service, '_check_process_health', return_value=False), \
             patch.object(restart_service, '_restart_process', new_callable=AsyncMock) as mock_restart:

            await restart_service._ensure_process_healthy()

            mock_restart.assert_called_once()

    @pytest.mark.asyncio
    async def test_ensure_healthy_restart_fails(self, restart_service):
        """Test ensure healthy when restart fails."""
        mock_process = AsyncMock()
        mock_process.returncode = 1
        restart_service.swift_process = mock_process

        restart_error = ProcessRestartLimitExceededError(3)

        with patch.object(restart_service, '_check_process_health', return_value=False), \
             patch.object(restart_service, '_restart_process', side_effect=restart_error):

            with pytest.raises(ProcessRestartLimitExceededError):
                await restart_service._ensure_process_healthy()


class TestSendRequestWithRestart:
    """Tests for send_request with automatic restart capability."""

    @pytest.fixture
    def restart_service(self):
        """Create a SwiftService with restart capabilities enabled."""
        service = SwiftService()
        service.connection_mode = "stdio"
        service.max_restart_attempts = 3
        service.restart_delay = 0.01
        service.restart_on_crash = True
        service.restart_count = 0
        return service

    @pytest.mark.asyncio
    async def test_send_request_with_healthy_process(self, restart_service):
        """Test send_request when process is healthy."""
        mock_process = AsyncMock()
        mock_process.returncode = None
        mock_process.stdin = AsyncMock()
        mock_process.stdout = AsyncMock()
        mock_process.stdout.readline.return_value = b'{"id":"test","result":{"type":"test","value":true},"error":null}\n'

        restart_service.swift_process = mock_process

        with patch.object(restart_service, 'ensure_connected', new_callable=AsyncMock):
            result = await restart_service.send_request("test_method", {"param": "value"})

            assert result["type"] == "test"
            assert result["value"] is True

    @pytest.mark.asyncio
    async def test_send_request_with_crashed_process_restart_succeeds(self, restart_service):
        """Test send_request when process crashed but restart succeeds."""
        # First call: process is crashed
        # Second call: process is healthy after restart
        health_calls = [False, True]

        mock_process = AsyncMock()
        mock_process.stdin = AsyncMock()
        mock_process.stdout = AsyncMock()
        mock_process.stdout.readline.return_value = b'{"id":"test","result":{"type":"test","value":true},"error":null}\n'

        restart_service.swift_process = mock_process

        with patch.object(restart_service, 'ensure_connected', new_callable=AsyncMock), \
             patch.object(restart_service, '_check_process_health', side_effect=health_calls), \
             patch.object(restart_service, '_restart_process', new_callable=AsyncMock) as mock_restart:

            result = await restart_service.send_request("test_method", {"param": "value"})

            # Restart should have been called
            mock_restart.assert_called_once()

            # Request should still succeed
            assert result["type"] == "test"
            assert result["value"] is True

    @pytest.mark.asyncio
    async def test_send_request_restart_limit_exceeded(self, restart_service):
        """Test send_request when restart limit is exceeded."""
        restart_error = ProcessRestartLimitExceededError(3)

        with patch.object(restart_service, 'ensure_connected', new_callable=AsyncMock), \
             patch.object(restart_service, '_ensure_process_healthy', side_effect=restart_error):

            with pytest.raises(McpError) as exc_info:
                await restart_service.send_request("test_method", {"param": "value"})

            assert "restart limit exceeded" in str(exc_info.value).lower()


class TestHealthCheck:
    """Tests for comprehensive health check functionality."""

    @pytest.fixture
    def restart_service(self):
        """Create a SwiftService for health check testing."""
        service = SwiftService()
        service.connection_mode = "stdio"
        service.max_restart_attempts = 3
        service.restart_on_crash = True
        service.restart_count = 1
        service.process_start_time = asyncio.get_event_loop().time() - 10.0  # 10 seconds ago
        return service

    @pytest.mark.asyncio
    async def test_health_check_healthy_process(self, restart_service):
        """Test health check with healthy process."""
        mock_process = AsyncMock()
        mock_process.pid = 12345
        restart_service.swift_process = mock_process

        with patch.object(restart_service, '_check_process_health', return_value=True), \
             patch.object(restart_service, 'send_request', return_value={"type": "availability", "value": {"available": True}}):

            health = await restart_service.health_check()

            assert health["status"] == "healthy"
            assert health["process_healthy"] is True
            assert health["communication_healthy"] is True
            assert health["connection_mode"] == "stdio"
            assert health["response_time_ms"] is not None
            assert health["process_pid"] == 12345
            assert health["uptime_seconds"] > 9  # Should be around 10 seconds
            assert health["restart_count"] == 1
            assert health["max_restart_attempts"] == 3
            assert health["restart_on_crash"] is True

    @pytest.mark.asyncio
    async def test_health_check_process_unhealthy(self, restart_service):
        """Test health check with unhealthy process."""
        restart_service.swift_process = None

        with patch.object(restart_service, '_check_process_health', return_value=False):
            health = await restart_service.health_check()

            assert health["status"] == "unhealthy"
            assert health["process_healthy"] is False
            assert health["communication_healthy"] is False
            assert health["response_time_ms"] is None
            assert health["process_pid"] is None

    @pytest.mark.asyncio
    async def test_health_check_communication_fails(self, restart_service):
        """Test health check when communication fails."""
        mock_process = AsyncMock()
        mock_process.pid = 12345
        restart_service.swift_process = mock_process

        with patch.object(restart_service, '_check_process_health', return_value=True), \
             patch.object(restart_service, 'send_request', side_effect=Exception("Communication failed")):

            health = await restart_service.health_check()

            assert health["status"] == "unhealthy"
            assert health["process_healthy"] is True
            assert health["communication_healthy"] is False
            assert health["response_time_ms"] is None

    @pytest.mark.asyncio
    async def test_health_check_exception(self, restart_service):
        """Test health check when exception occurs."""
        with patch.object(restart_service, '_check_process_health', side_effect=Exception("Health check failed")):
            health = await restart_service.health_check()

            assert health["status"] == "unhealthy"
            assert "Health check failed" in health["error"]
            assert health["connection_mode"] == "stdio"


class TestRestartConfiguration:
    """Tests for restart configuration from environment variables."""

    def test_restart_configuration_defaults(self):
        """Test default restart configuration."""
        with patch.dict(os.environ, {}, clear=True):
            service = SwiftService()

            assert service.max_restart_attempts == 3
            assert service.restart_delay == 1.0
            assert service.restart_on_crash is True

    def test_restart_configuration_custom(self):
        """Test custom restart configuration from environment."""
        env_vars = {
            'SWIFT_INDEX_MAX_RESTART_ATTEMPTS': '5',
            'SWIFT_INDEX_RESTART_DELAY': '2.5',
            'SWIFT_INDEX_RESTART_ON_CRASH': 'false'
        }

        with patch.dict(os.environ, env_vars):
            service = SwiftService()

            assert service.max_restart_attempts == 5
            assert service.restart_delay == 2.5
            assert service.restart_on_crash is False

    def test_restart_configuration_invalid_values(self):
        """Test handling of invalid configuration values."""
        env_vars = {
            'SWIFT_INDEX_MAX_RESTART_ATTEMPTS': 'invalid',
            'SWIFT_INDEX_RESTART_DELAY': 'invalid',
            'SWIFT_INDEX_RESTART_ON_CRASH': 'invalid'
        }

        with patch.dict(os.environ, env_vars):
            # Should raise ValueError for invalid int/float conversions
            with pytest.raises(ValueError):
                SwiftService()