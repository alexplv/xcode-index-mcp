"""
Structured logging system for the xcode-index-mcp service.

This module provides enhanced logging capabilities with request tracking,
performance metrics, and structured output for better monitoring and debugging.
"""
import asyncio
import json
import logging
import time
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, asdict
from typing import Optional, Dict, Any, List
from functools import wraps
from pathlib import Path

from .config import SwiftIndexConfig


# Context variable for request tracking
current_request_id: ContextVar[Optional[str]] = ContextVar('current_request_id', default=None)


@dataclass
class RequestContext:
    """Context information for a request."""
    request_id: str
    method: str
    params: Dict[str, Any]
    start_time: float
    connection_mode: str
    user_agent: Optional[str] = None


@dataclass
class PerformanceMetrics:
    """Performance metrics for a request."""
    request_id: str
    method: str
    duration_ms: float
    success: bool
    error_type: Optional[str] = None
    process_restart_count: int = 0
    response_size_bytes: Optional[int] = None


class StructuredLogger:
    """Enhanced logger with structured output and request tracking."""

    def __init__(self, name: str, config: SwiftIndexConfig):
        self.logger = logging.getLogger(name)
        self.config = config
        self.performance_metrics: List[PerformanceMetrics] = []

        # Configure logger based on config
        self._configure_logger()

    def _configure_logger(self):
        """Configure the logger based on configuration."""
        # Set log level
        level = getattr(logging, self.config.log_level.upper(), logging.INFO)
        self.logger.setLevel(level)

        # Clear existing handlers
        self.logger.handlers.clear()

        # Create formatter for structured logging
        if self.config.enable_debug_logging:
            # More detailed format for debugging
            formatter = logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - '
                'RequestID:%(request_id)s - %(message)s - '
                'Extra:%(extra_data)s'
            )
        else:
            # Standard format
            formatter = logging.Formatter(
                '%(asctime)s - %(levelname)s - %(message)s'
            )

        # Add file handler if log directory is specified
        if self.config.log_directory:
            log_dir = Path(self.config.log_directory)
            log_dir.mkdir(parents=True, exist_ok=True)

            from logging.handlers import TimedRotatingFileHandler
            file_handler = TimedRotatingFileHandler(
                filename=log_dir / "xcode_index_mcp.log",
                when=self.config.log_rotation_interval,
                interval=1,
                backupCount=self.config.log_max_files
            )
            file_handler.setFormatter(formatter)
            self.logger.addHandler(file_handler)

        # Add console handler for development
        if self.config.enable_debug_logging:
            console_handler = logging.StreamHandler()
            console_handler.setFormatter(formatter)
            self.logger.addHandler(console_handler)

    def _get_request_context(self) -> Dict[str, Any]:
        """Get current request context information."""
        request_id = current_request_id.get()

        extra_data = {}
        if self.config.enable_debug_logging:
            extra_data['timestamp'] = time.time()
            try:
                task = asyncio.current_task()
                extra_data['process_id'] = task.get_name() if task else 'main'
            except RuntimeError:
                # No event loop running (e.g., during tests)
                extra_data['process_id'] = 'test'

        return {
            'request_id': request_id or 'no-request',
            'extra_data': json.dumps(extra_data)
        }

    def info(self, message: str, **kwargs):
        """Log info message with request context."""
        context = self._get_request_context()
        # Merge context with any extra parameters passed in kwargs
        if 'extra' in kwargs:
            kwargs['extra'].update(context)
        else:
            kwargs['extra'] = context
        self.logger.info(message, **kwargs)

    def error(self, message: str, **kwargs):
        """Log error message with request context."""
        context = self._get_request_context()
        # Merge context with any extra parameters passed in kwargs
        if 'extra' in kwargs:
            kwargs['extra'].update(context)
        else:
            kwargs['extra'] = context
        self.logger.error(message, **kwargs)

    def warning(self, message: str, **kwargs):
        """Log warning message with request context."""
        context = self._get_request_context()
        # Merge context with any extra parameters passed in kwargs
        if 'extra' in kwargs:
            kwargs['extra'].update(context)
        else:
            kwargs['extra'] = context
        self.logger.warning(message, **kwargs)

    def debug(self, message: str, **kwargs):
        """Log debug message with request context."""
        context = self._get_request_context()
        # Merge context with any extra parameters passed in kwargs
        if 'extra' in kwargs:
            kwargs['extra'].update(context)
        else:
            kwargs['extra'] = context
        self.logger.debug(message, **kwargs)

    def log_request_start(self, method: str, params: Dict[str, Any], connection_mode: str) -> str:
        """Log the start of a request and return request ID."""
        request_id = str(uuid.uuid4())
        current_request_id.set(request_id)

        if self.config.enable_request_logging:
            self.info(
                f"Request started: {method}",
                extra={
                    'event': 'request_start',
                    'method': method,
                    'params': json.dumps(params) if self.config.enable_debug_logging else '<params>',
                    'connection_mode': connection_mode,
                    'request_id': request_id
                }
            )

        return request_id

    def log_request_end(self, request_id: str, method: str, success: bool,
                       duration_ms: float, error: Optional[str] = None,
                       response_size: Optional[int] = None):
        """Log the end of a request."""
        current_request_id.set(request_id)

        if self.config.enable_request_logging:
            self.info(
                f"Request completed: {method} ({'success' if success else 'failed'})",
                extra={
                    'event': 'request_end',
                    'method': method,
                    'success': success,
                    'duration_ms': duration_ms,
                    'error': error,
                    'response_size_bytes': response_size,
                    'request_id': request_id
                }
            )

        # Record performance metrics if enabled
        if self.config.enable_performance_metrics:
            metrics = PerformanceMetrics(
                request_id=request_id,
                method=method,
                duration_ms=duration_ms,
                success=success,
                error_type=error,
                response_size_bytes=response_size
            )
            self.performance_metrics.append(metrics)

            # Keep only recent metrics (last 1000)
            if len(self.performance_metrics) > 1000:
                self.performance_metrics = self.performance_metrics[-1000:]

    def log_process_event(self, event: str, details: Dict[str, Any]):
        """Log process-related events (start, stop, restart, crash)."""
        # Use the logger directly to avoid extra parameter conflicts
        context = self._get_request_context()
        extra_data = {
            'event': 'process_event',
            'event_type': event,
            **details,
            **context
        }
        self.logger.info(f"Process event: {event}", extra=extra_data)

    def log_health_check(self, status: str, details: Dict[str, Any]):
        """Log health check results."""
        log_method = self.info if status == "healthy" else self.warning

        log_method(
            f"Health check: {status}",
            extra={
                'event': 'health_check',
                'status': status,
                **details
            }
        )

    def log_performance_summary(self) -> Dict[str, Any]:
        """Log and return performance summary."""
        if not self.performance_metrics:
            return {"message": "No performance metrics available"}

        # Calculate summary statistics
        total_requests = len(self.performance_metrics)
        successful_requests = sum(1 for m in self.performance_metrics if m.success)
        failed_requests = total_requests - successful_requests

        durations = [m.duration_ms for m in self.performance_metrics]
        avg_duration = sum(durations) / len(durations) if durations else 0
        max_duration = max(durations) if durations else 0
        min_duration = min(durations) if durations else 0

        # Group by method
        method_stats = {}
        for metric in self.performance_metrics:
            if metric.method not in method_stats:
                method_stats[metric.method] = {
                    'count': 0,
                    'success_count': 0,
                    'total_duration': 0
                }
            stats = method_stats[metric.method]
            stats['count'] += 1
            if metric.success:
                stats['success_count'] += 1
            stats['total_duration'] += metric.duration_ms

        # Calculate averages for each method
        for method, stats in method_stats.items():
            stats['avg_duration'] = stats['total_duration'] / stats['count']
            stats['success_rate'] = stats['success_count'] / stats['count']

        summary = {
            'total_requests': total_requests,
            'successful_requests': successful_requests,
            'failed_requests': failed_requests,
            'success_rate': successful_requests / total_requests if total_requests > 0 else 0,
            'avg_duration_ms': avg_duration,
            'max_duration_ms': max_duration,
            'min_duration_ms': min_duration,
            'method_statistics': method_stats
        }

        self.info(
            "Performance summary",
            extra={
                'event': 'performance_summary',
                **summary
            }
        )

        return summary

    def get_recent_errors(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Get recent errors from performance metrics."""
        errors = [
            {
                'request_id': m.request_id,
                'method': m.method,
                'error_type': m.error_type,
                'duration_ms': m.duration_ms
            }
            for m in self.performance_metrics
            if not m.success
        ]
        return errors[-limit:] if errors else []


def request_logging(logger: StructuredLogger):
    """
    Decorator for automatic request logging.

    Args:
        logger: StructuredLogger instance to use for logging
    """
    def decorator(func):
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            # Extract method name and params
            method = kwargs.get('method', func.__name__)
            params = kwargs.get('params', {})
            connection_mode = getattr(args[0], 'connection_mode', 'unknown') if args else 'unknown'

            # Start request logging
            request_id = logger.log_request_start(method, params, connection_mode)
            start_time = time.time()

            try:
                # Execute the function
                result = await func(*args, **kwargs)

                # Calculate duration and response size
                duration_ms = (time.time() - start_time) * 1000
                response_size = None
                if isinstance(result, (dict, list)):
                    response_size = len(json.dumps(result).encode())

                # Log successful completion
                logger.log_request_end(
                    request_id, method, True, duration_ms,
                    response_size=response_size
                )

                return result

            except Exception as e:
                # Calculate duration
                duration_ms = (time.time() - start_time) * 1000

                # Log failed completion
                logger.log_request_end(
                    request_id, method, False, duration_ms,
                    error=str(e)
                )

                # Re-raise the exception
                raise

        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            # Similar to async_wrapper but for sync functions
            method = kwargs.get('method', func.__name__)
            params = kwargs.get('params', {})
            connection_mode = getattr(args[0], 'connection_mode', 'unknown') if args else 'unknown'

            request_id = logger.log_request_start(method, params, connection_mode)
            start_time = time.time()

            try:
                result = func(*args, **kwargs)
                duration_ms = (time.time() - start_time) * 1000

                response_size = None
                if isinstance(result, (dict, list)):
                    response_size = len(json.dumps(result).encode())

                logger.log_request_end(
                    request_id, method, True, duration_ms,
                    response_size=response_size
                )

                return result

            except Exception as e:
                duration_ms = (time.time() - start_time) * 1000
                logger.log_request_end(
                    request_id, method, False, duration_ms,
                    error=str(e)
                )
                raise

        # Return appropriate wrapper based on function type
        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        else:
            return sync_wrapper

    return decorator


def create_logger(name: str, config: SwiftIndexConfig) -> StructuredLogger:
    """
    Create a structured logger instance.

    Args:
        name: Logger name
        config: Configuration object

    Returns:
        StructuredLogger instance
    """
    return StructuredLogger(name, config)