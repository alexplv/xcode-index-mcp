"""
Custom exception hierarchy for the xcode-index-mcp service.

This module provides a structured exception hierarchy for better error handling
and recovery in the Swift Index MCP server.
"""
from typing import Optional


class SwiftServiceError(Exception):
    """Base exception for all Swift service related errors."""

    def __init__(self, message: str, error_code: Optional[str] = None, details: Optional[dict] = None):
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        self.details = details or {}

    def __str__(self) -> str:
        if self.error_code:
            return f"[{self.error_code}] {self.message}"
        return self.message


class ProcessCrashedError(SwiftServiceError):
    """Swift process crashed unexpectedly."""

    def __init__(self, exit_code: Optional[int] = None, stderr_output: Optional[str] = None):
        message = f"Swift process crashed"
        if exit_code is not None:
            message += f" with exit code {exit_code}"

        details = {}
        if exit_code is not None:
            details["exit_code"] = exit_code
        if stderr_output:
            details["stderr"] = stderr_output

        super().__init__(message, "PROCESS_CRASHED", details)
        self.exit_code = exit_code
        self.stderr_output = stderr_output


class ProcessStartupError(SwiftServiceError):
    """Failed to start Swift process."""

    def __init__(self, command: list, reason: str):
        message = f"Failed to start Swift process: {reason}"
        details = {"command": command, "reason": reason}
        super().__init__(message, "PROCESS_STARTUP_FAILED", details)
        self.command = command
        self.reason = reason


class CommunicationError(SwiftServiceError):
    """Communication with Swift process failed."""

    def __init__(self, operation: str, reason: str, connection_mode: str = "unknown"):
        message = f"Communication failed during {operation}: {reason}"
        details = {
            "operation": operation,
            "reason": reason,
            "connection_mode": connection_mode
        }
        super().__init__(message, "COMMUNICATION_FAILED", details)
        self.operation = operation
        self.reason = reason
        self.connection_mode = connection_mode


class ProcessTimeoutError(SwiftServiceError):
    """Operation timed out."""

    def __init__(self, operation: str, timeout_seconds: float):
        message = f"Operation '{operation}' timed out after {timeout_seconds}s"
        details = {
            "operation": operation,
            "timeout_seconds": timeout_seconds
        }
        super().__init__(message, "OPERATION_TIMEOUT", details)
        self.operation = operation
        self.timeout_seconds = timeout_seconds


class JSONDecodeError(SwiftServiceError):
    """Failed to decode JSON response from Swift service."""

    def __init__(self, raw_response: str, decode_error: str):
        message = f"Failed to decode JSON response: {decode_error}"
        details = {
            "raw_response": raw_response[:500] + "..." if len(raw_response) > 500 else raw_response,
            "decode_error": decode_error
        }
        super().__init__(message, "JSON_DECODE_FAILED", details)
        self.raw_response = raw_response
        self.decode_error = decode_error


class ProcessRestartLimitExceededError(SwiftServiceError):
    """Maximum number of process restart attempts exceeded."""

    def __init__(self, max_attempts: int, last_error: Optional[Exception] = None):
        message = f"Process restart limit exceeded (max: {max_attempts})"
        details = {
            "max_attempts": max_attempts,
            "last_error": str(last_error) if last_error else None
        }
        super().__init__(message, "RESTART_LIMIT_EXCEEDED", details)
        self.max_attempts = max_attempts
        self.last_error = last_error


class ConfigurationError(SwiftServiceError):
    """Configuration related error."""

    def __init__(self, config_key: str, reason: str, valid_values: Optional[list] = None):
        message = f"Configuration error for '{config_key}': {reason}"
        details = {
            "config_key": config_key,
            "reason": reason
        }
        if valid_values:
            details["valid_values"] = valid_values

        super().__init__(message, "CONFIGURATION_ERROR", details)
        self.config_key = config_key
        self.reason = reason
        self.valid_values = valid_values


class SwiftIndexError(SwiftServiceError):
    """Error from Swift Index service (business logic errors)."""

    def __init__(self, method: str, error_message: str, swift_error_code: Optional[str] = None):
        message = f"Swift Index error in {method}: {error_message}"
        details = {
            "method": method,
            "swift_error_message": error_message
        }
        if swift_error_code:
            details["swift_error_code"] = swift_error_code

        super().__init__(message, "SWIFT_INDEX_ERROR", details)
        self.method = method
        self.swift_error_message = error_message
        self.swift_error_code = swift_error_code


class ProcessHealthCheckError(SwiftServiceError):
    """Health check failed."""

    def __init__(self, check_type: str, reason: str):
        message = f"Health check '{check_type}' failed: {reason}"
        details = {
            "check_type": check_type,
            "reason": reason
        }
        super().__init__(message, "HEALTH_CHECK_FAILED", details)
        self.check_type = check_type
        self.reason = reason


class ConnectionModeError(SwiftServiceError):
    """Error related to connection mode (TCP/STDIO)."""

    def __init__(self, current_mode: str, operation: str, reason: str):
        message = f"Operation '{operation}' failed in {current_mode} mode: {reason}"
        details = {
            "current_mode": current_mode,
            "operation": operation,
            "reason": reason
        }
        super().__init__(message, "CONNECTION_MODE_ERROR", details)
        self.current_mode = current_mode
        self.operation = operation
        self.reason = reason


# Utility functions for error handling
def wrap_subprocess_error(e: Exception, operation: str, connection_mode: str = "unknown") -> SwiftServiceError:
    """Wrap subprocess-related exceptions into our custom hierarchy."""
    if isinstance(e, TimeoutError):
        return ProcessTimeoutError(operation, 0.0)  # timeout value unknown
    elif isinstance(e, FileNotFoundError):
        return ProcessStartupError([], f"Executable not found: {e}")
    elif isinstance(e, PermissionError):
        return ProcessStartupError([], f"Permission denied: {e}")
    elif isinstance(e, OSError):
        return ProcessStartupError([], f"OS error: {e}")
    else:
        return CommunicationError(operation, str(e), connection_mode)


def wrap_json_error(e: Exception, raw_response: str) -> JSONDecodeError:
    """Wrap JSON decode errors into our custom hierarchy."""
    return JSONDecodeError(raw_response, str(e))


def is_recoverable_error(error: SwiftServiceError) -> bool:
    """
    Determine if an error is recoverable (process can be restarted).

    Returns True for errors that might be resolved by restarting the Swift process.
    """
    recoverable_types = (
        ProcessCrashedError,
        CommunicationError,
        ProcessTimeoutError,
        ProcessHealthCheckError
    )

    # Don't recover if restart limit is exceeded
    if isinstance(error, ProcessRestartLimitExceededError):
        return False

    # Configuration errors are not recoverable by restart
    if isinstance(error, ConfigurationError):
        return False

    # Swift Index business logic errors are usually not recoverable by restart
    if isinstance(error, SwiftIndexError):
        return False

    return isinstance(error, recoverable_types)


def get_error_severity(error: SwiftServiceError) -> str:
    """
    Get the severity level of an error.

    Returns: "critical", "error", "warning", or "info"
    """
    if isinstance(error, ProcessRestartLimitExceededError):
        return "critical"
    elif isinstance(error, (ProcessCrashedError, ProcessStartupError)):
        return "error"
    elif isinstance(error, (CommunicationError, ProcessTimeoutError)):
        return "warning"
    elif isinstance(error, (ConfigurationError, SwiftIndexError)):
        return "error"
    else:
        return "info"