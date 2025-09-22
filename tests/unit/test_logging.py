"""
Unit tests for structured logging system.
"""
import pytest
import asyncio
import json
import time
import tempfile
import logging
from pathlib import Path
from unittest.mock import Mock, patch, AsyncMock

from xcode_index_mcp.logging import (
    StructuredLogger,
    RequestContext,
    PerformanceMetrics,
    create_logger,
    request_logging,
    current_request_id
)
from xcode_index_mcp.config import SwiftIndexConfig


class TestStructuredLogger:
    """Tests for StructuredLogger class."""

    @pytest.fixture
    def basic_config(self):
        """Create basic configuration for testing."""
        return SwiftIndexConfig(
            log_level="DEBUG",
            enable_request_logging=True,
            enable_performance_metrics=True,
            enable_debug_logging=True
        )

    @pytest.fixture
    def logger(self, basic_config):
        """Create a StructuredLogger for testing."""
        return StructuredLogger("test_logger", basic_config)

    def test_logger_creation(self, logger):
        """Test basic logger creation."""
        assert logger.logger.name == "test_logger"
        assert logger.config.enable_request_logging is True
        assert logger.performance_metrics == []

    def test_log_methods(self, logger):
        """Test basic logging methods."""
        with patch.object(logger.logger, 'info') as mock_info, \
             patch.object(logger.logger, 'error') as mock_error, \
             patch.object(logger.logger, 'warning') as mock_warning, \
             patch.object(logger.logger, 'debug') as mock_debug:

            logger.info("test info message")
            logger.error("test error message")
            logger.warning("test warning message")
            logger.debug("test debug message")

            mock_info.assert_called_once()
            mock_error.assert_called_once()
            mock_warning.assert_called_once()
            mock_debug.assert_called_once()

    def test_log_request_start(self, logger):
        """Test request start logging."""
        method = "test_method"
        params = {"param1": "value1", "param2": 42}
        connection_mode = "stdio"

        request_id = logger.log_request_start(method, params, connection_mode)

        # Should return a UUID string
        assert isinstance(request_id, str)
        assert len(request_id) > 0

        # Should set the current request ID
        assert current_request_id.get() == request_id

    def test_log_request_end_success(self, logger):
        """Test successful request end logging."""
        request_id = "test-request-id"
        method = "test_method"
        duration_ms = 150.5
        response_size = 1024

        logger.log_request_end(request_id, method, True, duration_ms, response_size=response_size)

        # Should record performance metrics
        assert len(logger.performance_metrics) == 1
        metric = logger.performance_metrics[0]
        assert metric.request_id == request_id
        assert metric.method == method
        assert metric.duration_ms == duration_ms
        assert metric.success is True
        assert metric.response_size_bytes == response_size

    def test_log_request_end_failure(self, logger):
        """Test failed request end logging."""
        request_id = "test-request-id"
        method = "test_method"
        duration_ms = 75.2
        error = "Connection failed"

        logger.log_request_end(request_id, method, False, duration_ms, error=error)

        # Should record performance metrics
        assert len(logger.performance_metrics) == 1
        metric = logger.performance_metrics[0]
        assert metric.request_id == request_id
        assert metric.method == method
        assert metric.duration_ms == duration_ms
        assert metric.success is False
        assert metric.error_type == error

    def test_log_process_event(self, logger):
        """Test process event logging."""
        event = "process_started"
        details = {"mode": "stdio", "pid": 12345}

        with patch.object(logger.logger, 'info') as mock_info:
            logger.log_process_event(event, details)

            mock_info.assert_called_once()
            # Check that the event and details are in the log call
            args, kwargs = mock_info.call_args
            assert "Process event: process_started" in args[0]
            assert "event" in kwargs.get("extra", {})

    def test_log_health_check_healthy(self, logger):
        """Test health check logging for healthy status."""
        status = "healthy"
        details = {"response_time_ms": 50.0, "uptime_seconds": 120.0}

        with patch.object(logger.logger, 'info') as mock_info:
            logger.log_health_check(status, details)

            mock_info.assert_called_once()

    def test_log_health_check_unhealthy(self, logger):
        """Test health check logging for unhealthy status."""
        status = "unhealthy"
        details = {"error": "Process crashed"}

        with patch.object(logger.logger, 'warning') as mock_warning:
            logger.log_health_check(status, details)

            mock_warning.assert_called_once()

    def test_performance_metrics_limit(self, logger):
        """Test that performance metrics are limited to prevent memory growth."""
        # Add 1100 metrics (more than the 1000 limit)
        for i in range(1100):
            logger.log_request_end(f"request-{i}", "test_method", True, 10.0)

        # Should be limited to 1000
        assert len(logger.performance_metrics) == 1000

        # Should contain the most recent 1000
        assert logger.performance_metrics[0].request_id == "request-100"
        assert logger.performance_metrics[-1].request_id == "request-1099"


class TestPerformanceSummary:
    """Tests for performance summary functionality."""

    @pytest.fixture
    def logger_with_metrics(self):
        """Create logger with sample performance metrics."""
        config = SwiftIndexConfig(enable_performance_metrics=True)
        logger = StructuredLogger("test_logger", config)

        # Add sample metrics
        metrics = [
            PerformanceMetrics("req1", "search_pattern", 100.0, True, response_size_bytes=500),
            PerformanceMetrics("req2", "search_pattern", 150.0, True, response_size_bytes=600),
            PerformanceMetrics("req3", "get_occurrences", 75.0, True, response_size_bytes=300),
            PerformanceMetrics("req4", "search_pattern", 200.0, False, "timeout"),
            PerformanceMetrics("req5", "get_occurrences", 50.0, True, response_size_bytes=200),
        ]
        logger.performance_metrics = metrics

        return logger

    def test_log_performance_summary(self, logger_with_metrics):
        """Test performance summary generation."""
        summary = logger_with_metrics.log_performance_summary()

        assert summary["total_requests"] == 5
        assert summary["successful_requests"] == 4
        assert summary["failed_requests"] == 1
        assert summary["success_rate"] == 0.8

        # Check averages
        assert summary["avg_duration_ms"] == 115.0  # (100+150+75+200+50)/5
        assert summary["max_duration_ms"] == 200.0
        assert summary["min_duration_ms"] == 50.0

        # Check method statistics
        method_stats = summary["method_statistics"]
        assert "search_pattern" in method_stats
        assert "get_occurrences" in method_stats

        search_stats = method_stats["search_pattern"]
        assert search_stats["count"] == 3
        assert search_stats["success_count"] == 2
        assert search_stats["success_rate"] == 2/3
        assert search_stats["avg_duration"] == (100+150+200)/3

        occurrence_stats = method_stats["get_occurrences"]
        assert occurrence_stats["count"] == 2
        assert occurrence_stats["success_count"] == 2
        assert occurrence_stats["success_rate"] == 1.0
        assert occurrence_stats["avg_duration"] == (75+50)/2

    def test_get_recent_errors(self, logger_with_metrics):
        """Test getting recent errors."""
        errors = logger_with_metrics.get_recent_errors(limit=5)

        assert len(errors) == 1  # Only one failed request
        error = errors[0]
        assert error["request_id"] == "req4"
        assert error["method"] == "search_pattern"
        assert error["error_type"] == "timeout"
        assert error["duration_ms"] == 200.0

    def test_get_recent_errors_with_limit(self, logger_with_metrics):
        """Test getting recent errors with limit."""
        # Add more failed requests
        for i in range(5):
            logger_with_metrics.performance_metrics.append(
                PerformanceMetrics(f"fail{i}", "test_method", 100.0, False, f"error{i}")
            )

        errors = logger_with_metrics.get_recent_errors(limit=3)

        assert len(errors) == 3
        # Should get the most recent errors
        assert errors[-1]["error_type"] == "error4"

    def test_no_metrics_summary(self):
        """Test performance summary with no metrics."""
        config = SwiftIndexConfig()
        logger = StructuredLogger("test_logger", config)

        summary = logger.log_performance_summary()

        assert summary["message"] == "No performance metrics available"


class TestRequestLoggingDecorator:
    """Tests for the request logging decorator."""

    @pytest.fixture
    def mock_logger(self):
        """Create a mock structured logger."""
        logger = Mock(spec=StructuredLogger)
        logger.log_request_start.return_value = "test-request-id"
        return logger

    @pytest.mark.asyncio
    async def test_async_function_success(self, mock_logger):
        """Test decorator with successful async function."""
        @request_logging(mock_logger)
        async def test_function(method="test_method", params=None):
            await asyncio.sleep(0.01)  # Simulate some work
            return {"result": "success"}

        result = await test_function(method="test_method", params={"test": "value"})

        assert result == {"result": "success"}

        # Verify logging calls
        mock_logger.log_request_start.assert_called_once_with(
            "test_method", {"test": "value"}, "unknown"
        )
        mock_logger.log_request_end.assert_called_once()

        # Check the end call parameters
        call_args = mock_logger.log_request_end.call_args
        request_id, method, success, duration_ms = call_args[0]
        assert request_id == "test-request-id"
        assert method == "test_method"
        assert success is True
        assert duration_ms > 0  # Should have some duration

    @pytest.mark.asyncio
    async def test_async_function_failure(self, mock_logger):
        """Test decorator with failing async function."""
        @request_logging(mock_logger)
        async def test_function(method="test_method", params=None):
            raise ValueError("Test error")

        with pytest.raises(ValueError):
            await test_function(method="test_method", params={"test": "value"})

        # Verify failure logging
        mock_logger.log_request_start.assert_called_once()
        mock_logger.log_request_end.assert_called_once()

        # Check the end call parameters for failure
        call_args = mock_logger.log_request_end.call_args
        request_id, method, success, duration_ms = call_args[0]
        kwargs = call_args[1]
        assert success is False
        assert kwargs["error"] == "Test error"

    def test_sync_function_success(self, mock_logger):
        """Test decorator with successful sync function."""
        @request_logging(mock_logger)
        def test_function(method="test_method", params=None):
            time.sleep(0.01)  # Simulate some work
            return {"result": "success"}

        result = test_function(method="test_method", params={"test": "value"})

        assert result == {"result": "success"}

        # Verify logging calls
        mock_logger.log_request_start.assert_called_once()
        mock_logger.log_request_end.assert_called_once()

    def test_sync_function_failure(self, mock_logger):
        """Test decorator with failing sync function."""
        @request_logging(mock_logger)
        def test_function(method="test_method", params=None):
            raise ValueError("Test error")

        with pytest.raises(ValueError):
            test_function(method="test_method", params={"test": "value"})

        # Verify failure logging
        mock_logger.log_request_end.assert_called_once()
        call_args = mock_logger.log_request_end.call_args
        success = call_args[0][2]
        assert success is False


class TestLoggerConfiguration:
    """Tests for logger configuration."""

    def test_file_logging_configuration(self):
        """Test file logging configuration."""
        with tempfile.TemporaryDirectory() as tmpdir:
            config = SwiftIndexConfig(
                log_directory=tmpdir,
                log_level="DEBUG",
                enable_debug_logging=True,
                log_max_files=5,
                log_rotation_interval="D"
            )

            logger = StructuredLogger("test_logger", config)

            # Should have handlers configured
            assert len(logger.logger.handlers) > 0

            # Log directory should be created
            log_dir = Path(tmpdir)
            assert log_dir.exists()

    def test_debug_logging_disabled(self):
        """Test configuration with debug logging disabled."""
        config = SwiftIndexConfig(
            enable_debug_logging=False,
            enable_request_logging=False
        )

        logger = StructuredLogger("test_logger", config)

        # Should not have console handler when debug is disabled
        console_handlers = [h for h in logger.logger.handlers
                          if isinstance(h, logging.StreamHandler)]
        assert len(console_handlers) == 0

    def test_log_level_configuration(self):
        """Test log level configuration."""
        config = SwiftIndexConfig(log_level="WARNING")
        logger = StructuredLogger("test_logger", config)

        assert logger.logger.level == logging.WARNING


class TestCreateLogger:
    """Tests for the create_logger factory function."""

    def test_create_logger(self):
        """Test logger creation via factory function."""
        config = SwiftIndexConfig(log_level="INFO")
        logger = create_logger("test_service", config)

        assert isinstance(logger, StructuredLogger)
        assert logger.logger.name == "test_service"
        assert logger.config == config


class TestRequestContext:
    """Tests for request context functionality."""

    def test_request_context_creation(self):
        """Test request context creation."""
        context = RequestContext(
            request_id="test-123",
            method="test_method",
            params={"key": "value"},
            start_time=time.time(),
            connection_mode="stdio"
        )

        assert context.request_id == "test-123"
        assert context.method == "test_method"
        assert context.params == {"key": "value"}
        assert context.connection_mode == "stdio"

    def test_performance_metrics_creation(self):
        """Test performance metrics creation."""
        metrics = PerformanceMetrics(
            request_id="test-123",
            method="test_method",
            duration_ms=150.5,
            success=True,
            response_size_bytes=1024
        )

        assert metrics.request_id == "test-123"
        assert metrics.method == "test_method"
        assert metrics.duration_ms == 150.5
        assert metrics.success is True
        assert metrics.response_size_bytes == 1024