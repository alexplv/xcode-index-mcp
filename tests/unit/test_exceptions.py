"""
Unit tests for custom exception hierarchy.
"""
import pytest
import json
from unittest.mock import Mock

from xcode_index_mcp.exceptions import (
    SwiftServiceError,
    ProcessCrashedError,
    ProcessStartupError,
    CommunicationError,
    ProcessTimeoutError,
    JSONDecodeError,
    SwiftIndexError,
    ProcessRestartLimitExceededError,
    ConfigurationError,
    ProcessHealthCheckError,
    ConnectionModeError,
    wrap_subprocess_error,
    wrap_json_error,
    is_recoverable_error,
    get_error_severity
)


class TestSwiftServiceError:
    """Tests for base SwiftServiceError class."""

    def test_basic_error_creation(self):
        """Test basic error creation."""
        error = SwiftServiceError("Test message")
        assert str(error) == "Test message"
        assert error.message == "Test message"
        assert error.error_code is None
        assert error.details == {}

    def test_error_with_code_and_details(self):
        """Test error creation with code and details."""
        details = {"key": "value", "number": 42}
        error = SwiftServiceError("Test message", "TEST_CODE", details)

        assert str(error) == "[TEST_CODE] Test message"
        assert error.message == "Test message"
        assert error.error_code == "TEST_CODE"
        assert error.details == details


class TestProcessCrashedError:
    """Tests for ProcessCrashedError."""

    def test_crash_without_exit_code(self):
        """Test crash error without exit code."""
        error = ProcessCrashedError()
        assert "Swift process crashed" in str(error)
        assert error.error_code == "PROCESS_CRASHED"
        assert error.exit_code is None

    def test_crash_with_exit_code(self):
        """Test crash error with exit code."""
        error = ProcessCrashedError(exit_code=1)
        assert "Swift process crashed with exit code 1" in str(error)
        assert error.exit_code == 1
        assert error.details["exit_code"] == 1

    def test_crash_with_stderr(self):
        """Test crash error with stderr output."""
        stderr = "Fatal error: Index corruption detected"
        error = ProcessCrashedError(exit_code=1, stderr_output=stderr)
        assert error.stderr_output == stderr
        assert error.details["stderr"] == stderr


class TestProcessStartupError:
    """Tests for ProcessStartupError."""

    def test_startup_error(self):
        """Test process startup error."""
        command = ["./IndexStoreMCPService", "--stdio"]
        reason = "File not found"
        error = ProcessStartupError(command, reason)

        assert "Failed to start Swift process" in str(error)
        assert reason in str(error)
        assert error.command == command
        assert error.reason == reason
        assert error.error_code == "PROCESS_STARTUP_FAILED"


class TestCommunicationError:
    """Tests for CommunicationError."""

    def test_communication_error(self):
        """Test communication error."""
        error = CommunicationError("read_response", "Connection reset", "stdio")

        assert "Communication failed during read_response" in str(error)
        assert "Connection reset" in str(error)
        assert error.operation == "read_response"
        assert error.reason == "Connection reset"
        assert error.connection_mode == "stdio"


class TestProcessTimeoutError:
    """Tests for ProcessTimeoutError."""

    def test_timeout_error(self):
        """Test timeout error."""
        error = ProcessTimeoutError("index_load", 30.0)

        assert "Operation 'index_load' timed out after 30.0s" in str(error)
        assert error.operation == "index_load"
        assert error.timeout_seconds == 30.0


class TestJSONDecodeError:
    """Tests for JSONDecodeError."""

    def test_json_decode_error(self):
        """Test JSON decode error."""
        raw_response = '{"invalid": json'
        decode_error = "Expecting ',' delimiter"
        error = JSONDecodeError(raw_response, decode_error)

        assert "Failed to decode JSON response" in str(error)
        assert decode_error in str(error)
        assert error.raw_response == raw_response
        assert error.decode_error == decode_error

    def test_json_decode_error_truncated_response(self):
        """Test JSON decode error with long response."""
        raw_response = "x" * 1000  # 1000 character response
        error = JSONDecodeError(raw_response, "Invalid JSON")

        # Response should be truncated in details
        assert len(error.details["raw_response"]) <= 503  # 500 + "..."
        assert error.details["raw_response"].endswith("...")


class TestSwiftIndexError:
    """Tests for SwiftIndexError."""

    def test_swift_index_error(self):
        """Test Swift Index error."""
        error = SwiftIndexError("search_pattern", "Pattern too complex", "PATTERN_ERROR")

        assert "Swift Index error in search_pattern" in str(error)
        assert "Pattern too complex" in str(error)
        assert error.method == "search_pattern"
        assert error.swift_error_message == "Pattern too complex"
        assert error.swift_error_code == "PATTERN_ERROR"


class TestProcessRestartLimitExceededError:
    """Tests for ProcessRestartLimitExceededError."""

    def test_restart_limit_exceeded(self):
        """Test restart limit exceeded error."""
        last_error = ProcessCrashedError(exit_code=1)
        error = ProcessRestartLimitExceededError(max_attempts=3, last_error=last_error)

        assert "Process restart limit exceeded" in str(error)
        assert "max: 3" in str(error)
        assert error.max_attempts == 3
        assert error.last_error == last_error


class TestConfigurationError:
    """Tests for ConfigurationError."""

    def test_configuration_error(self):
        """Test configuration error."""
        error = ConfigurationError("connection_mode", "Invalid value 'invalid'", ["tcp", "stdio"])

        assert "Configuration error for 'connection_mode'" in str(error)
        assert "Invalid value 'invalid'" in str(error)
        assert error.config_key == "connection_mode"
        assert error.valid_values == ["tcp", "stdio"]


class TestErrorUtilities:
    """Tests for error utility functions."""

    def test_wrap_subprocess_error_file_not_found(self):
        """Test wrapping FileNotFoundError."""
        original_error = FileNotFoundError("No such file or directory")
        wrapped = wrap_subprocess_error(original_error, "start_process", "stdio")

        assert isinstance(wrapped, ProcessStartupError)
        assert "Executable not found" in str(wrapped)

    def test_wrap_subprocess_error_permission_error(self):
        """Test wrapping PermissionError."""
        original_error = PermissionError("Permission denied")
        wrapped = wrap_subprocess_error(original_error, "start_process", "stdio")

        assert isinstance(wrapped, ProcessStartupError)
        assert "Permission denied" in str(wrapped)

    def test_wrap_subprocess_error_timeout_error(self):
        """Test wrapping TimeoutError."""
        original_error = TimeoutError("Operation timed out")
        wrapped = wrap_subprocess_error(original_error, "wait_for_response", "stdio")

        assert isinstance(wrapped, ProcessTimeoutError)
        assert wrapped.operation == "wait_for_response"

    def test_wrap_subprocess_error_generic(self):
        """Test wrapping generic exception."""
        original_error = Exception("Generic error")
        wrapped = wrap_subprocess_error(original_error, "send_request", "tcp")

        assert isinstance(wrapped, CommunicationError)
        assert wrapped.operation == "send_request"
        assert wrapped.connection_mode == "tcp"

    def test_wrap_json_error(self):
        """Test wrapping JSON decode error."""
        original_error = json.JSONDecodeError("Expecting value", "invalid json", 0)
        raw_response = "invalid json"
        wrapped = wrap_json_error(original_error, raw_response)

        assert isinstance(wrapped, JSONDecodeError)
        assert wrapped.raw_response == raw_response
        assert "Expecting value" in wrapped.decode_error

    def test_is_recoverable_error(self):
        """Test recoverable error detection."""
        # Recoverable errors
        assert is_recoverable_error(ProcessCrashedError(exit_code=1))
        assert is_recoverable_error(CommunicationError("read", "timeout", "stdio"))
        assert is_recoverable_error(ProcessTimeoutError("load", 30.0))
        assert is_recoverable_error(ProcessHealthCheckError("ping", "no response"))

        # Non-recoverable errors
        assert not is_recoverable_error(ProcessRestartLimitExceededError(3))
        assert not is_recoverable_error(ConfigurationError("mode", "invalid"))
        assert not is_recoverable_error(SwiftIndexError("search", "syntax error"))

    def test_get_error_severity(self):
        """Test error severity classification."""
        # Critical
        assert get_error_severity(ProcessRestartLimitExceededError(3)) == "critical"

        # Error
        assert get_error_severity(ProcessCrashedError(exit_code=1)) == "error"
        assert get_error_severity(ProcessStartupError([], "not found")) == "error"
        assert get_error_severity(ConfigurationError("mode", "invalid")) == "error"
        assert get_error_severity(SwiftIndexError("search", "syntax error")) == "error"

        # Warning
        assert get_error_severity(CommunicationError("read", "timeout", "stdio")) == "warning"
        assert get_error_severity(ProcessTimeoutError("load", 30.0)) == "warning"

        # Info (fallback)
        generic_error = SwiftServiceError("Generic error")
        assert get_error_severity(generic_error) == "info"


class TestErrorChaining:
    """Tests for error chaining and context preservation."""

    def test_error_details_preservation(self):
        """Test that error details are preserved through wrapping."""
        # Create a chain of errors
        original_json_error = json.JSONDecodeError("Invalid character", "bad json", 5)
        wrapped_json_error = wrap_json_error(original_json_error, "bad json")

        # Verify details are preserved
        assert wrapped_json_error.raw_response == "bad json"
        assert "Invalid character" in wrapped_json_error.decode_error
        assert wrapped_json_error.error_code == "JSON_DECODE_FAILED"

    def test_error_context_in_details(self):
        """Test that error context is captured in details."""
        error = CommunicationError("read_response", "pipe broken", "stdio")

        assert error.details["operation"] == "read_response"
        assert error.details["reason"] == "pipe broken"
        assert error.details["connection_mode"] == "stdio"

    def test_nested_error_information(self):
        """Test nested error information preservation."""
        inner_error = ProcessCrashedError(exit_code=139, stderr_output="Segmentation fault")
        outer_error = ProcessRestartLimitExceededError(max_attempts=3, last_error=inner_error)

        assert outer_error.last_error == inner_error
        assert outer_error.details["last_error"] == str(inner_error)
        assert str(outer_error.last_error.exit_code) in str(outer_error.details["last_error"])