"""
Configuration management for the xcode-index-mcp service.

This module provides a comprehensive configuration system with environment variable
support, validation, and type safety.
"""
import os
from dataclasses import dataclass, field
from typing import Optional, Dict, Any, List, Union
from pathlib import Path

from .exceptions import ConfigurationError


@dataclass
class SwiftIndexConfig:
    """
    Comprehensive configuration for the Swift Index MCP server.

    All configuration options can be set via environment variables with the
    prefix 'SWIFT_INDEX_'. For example, connection_mode can be set via
    SWIFT_INDEX_CONNECTION_MODE.
    """

    # Connection settings
    connection_mode: str = "tcp"  # "tcp" or "stdio"
    tcp_port: int = 7949
    tcp_host: str = "localhost"

    # STDIO settings
    stdio_timeout: float = 30.0
    stdio_buffer_size: int = 1  # Line buffered

    # Process management
    restart_on_crash: bool = True
    max_restart_attempts: int = 3
    restart_delay: float = 1.0

    # Timeouts
    process_startup_timeout: float = 10.0
    process_shutdown_timeout: float = 5.0
    request_timeout: float = 30.0
    health_check_timeout: float = 5.0

    # Performance settings
    enable_request_logging: bool = False
    enable_performance_metrics: bool = False
    enable_debug_logging: bool = False

    # Paths
    swift_executable_dir: Optional[str] = None
    log_directory: Optional[str] = None
    derived_data_path: Optional[str] = None

    # Advanced settings
    process_monitor_interval: float = 10.0  # Health check interval
    enable_process_monitoring: bool = True
    max_concurrent_requests: int = 10
    enable_request_queuing: bool = False

    # Logging configuration
    log_level: str = "INFO"
    log_max_files: int = 30
    log_rotation_interval: str = "midnight"

    # Error handling
    enable_error_recovery: bool = True
    enable_graceful_degradation: bool = True
    error_escalation_threshold: int = 5  # Errors before escalation

    @classmethod
    def from_env(cls, env_prefix: str = "SWIFT_INDEX_") -> 'SwiftIndexConfig':
        """
        Create configuration from environment variables.

        Args:
            env_prefix: Prefix for environment variables (default: "SWIFT_INDEX_")

        Returns:
            SwiftIndexConfig instance with values from environment

        Raises:
            ConfigurationError: If configuration values are invalid
        """
        config_dict = {}

        # Mapping of config field names to their types
        field_types = {
            'connection_mode': str,
            'tcp_port': int,
            'tcp_host': str,
            'stdio_timeout': float,
            'stdio_buffer_size': int,
            'restart_on_crash': bool,
            'max_restart_attempts': int,
            'restart_delay': float,
            'process_startup_timeout': float,
            'process_shutdown_timeout': float,
            'request_timeout': float,
            'health_check_timeout': float,
            'enable_request_logging': bool,
            'enable_performance_metrics': bool,
            'enable_debug_logging': bool,
            'swift_executable_dir': str,
            'log_directory': str,
            'derived_data_path': str,
            'process_monitor_interval': float,
            'enable_process_monitoring': bool,
            'max_concurrent_requests': int,
            'enable_request_queuing': bool,
            'log_level': str,
            'log_max_files': int,
            'log_rotation_interval': str,
            'enable_error_recovery': bool,
            'enable_graceful_degradation': bool,
            'error_escalation_threshold': int,
        }

        # Extract values from environment
        for field_name, field_type in field_types.items():
            env_var = env_prefix + field_name.upper()
            env_value = os.environ.get(env_var)

            if env_value is not None:
                try:
                    if field_type == bool:
                        config_dict[field_name] = env_value.lower() in ('true', '1', 'yes', 'on')
                    elif field_type == int:
                        config_dict[field_name] = int(env_value)
                    elif field_type == float:
                        config_dict[field_name] = float(env_value)
                    else:  # str
                        config_dict[field_name] = env_value
                except (ValueError, TypeError) as e:
                    raise ConfigurationError(
                        field_name,
                        f"Invalid value '{env_value}' for {field_type.__name__}: {e}"
                    )

        # Create instance with environment values
        try:
            config = cls(**config_dict)
        except TypeError as e:
            raise ConfigurationError("configuration", f"Invalid configuration: {e}")

        # Validate the configuration
        config.validate()

        return config

    def validate(self) -> None:
        """
        Validate configuration values.

        Raises:
            ConfigurationError: If any configuration value is invalid
        """
        # Validate connection mode
        valid_connection_modes = ["tcp", "stdio"]
        if self.connection_mode not in valid_connection_modes:
            raise ConfigurationError(
                "connection_mode",
                f"Invalid connection mode '{self.connection_mode}'",
                valid_connection_modes
            )

        # Validate port range
        if not (1 <= self.tcp_port <= 65535):
            raise ConfigurationError(
                "tcp_port",
                f"Port must be between 1 and 65535, got {self.tcp_port}"
            )

        # Validate positive numeric values
        positive_fields = [
            ("stdio_timeout", self.stdio_timeout),
            ("restart_delay", self.restart_delay),
            ("process_startup_timeout", self.process_startup_timeout),
            ("process_shutdown_timeout", self.process_shutdown_timeout),
            ("request_timeout", self.request_timeout),
            ("health_check_timeout", self.health_check_timeout),
            ("process_monitor_interval", self.process_monitor_interval),
        ]

        for field_name, value in positive_fields:
            if value <= 0:
                raise ConfigurationError(
                    field_name,
                    f"Value must be positive, got {value}"
                )

        # Validate integer ranges
        if self.max_restart_attempts < 0:
            raise ConfigurationError(
                "max_restart_attempts",
                f"Must be non-negative, got {self.max_restart_attempts}"
            )

        if self.stdio_buffer_size < 0:
            raise ConfigurationError(
                "stdio_buffer_size",
                f"Must be non-negative, got {self.stdio_buffer_size}"
            )

        if self.max_concurrent_requests <= 0:
            raise ConfigurationError(
                "max_concurrent_requests",
                f"Must be positive, got {self.max_concurrent_requests}"
            )

        if self.log_max_files <= 0:
            raise ConfigurationError(
                "log_max_files",
                f"Must be positive, got {self.log_max_files}"
            )

        if self.error_escalation_threshold <= 0:
            raise ConfigurationError(
                "error_escalation_threshold",
                f"Must be positive, got {self.error_escalation_threshold}"
            )

        # Validate log level
        valid_log_levels = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
        if self.log_level.upper() not in valid_log_levels:
            raise ConfigurationError(
                "log_level",
                f"Invalid log level '{self.log_level}'",
                valid_log_levels
            )

        # Validate paths if provided
        if self.swift_executable_dir and not Path(self.swift_executable_dir).exists():
            raise ConfigurationError(
                "swift_executable_dir",
                f"Directory does not exist: {self.swift_executable_dir}"
            )

        if self.log_directory:
            log_path = Path(self.log_directory)
            if not log_path.exists():
                try:
                    log_path.mkdir(parents=True, exist_ok=True)
                except OSError as e:
                    raise ConfigurationError(
                        "log_directory",
                        f"Cannot create log directory: {e}"
                    )

        # Validate derived data path if provided
        if self.derived_data_path and not Path(self.derived_data_path).exists():
            raise ConfigurationError(
                "derived_data_path",
                f"Derived data path does not exist: {self.derived_data_path}"
            )

    def to_dict(self) -> Dict[str, Any]:
        """Convert configuration to dictionary."""
        return {
            field.name: getattr(self, field.name)
            for field in self.__dataclass_fields__.values()
        }

    def update_from_dict(self, updates: Dict[str, Any]) -> 'SwiftIndexConfig':
        """
        Create a new configuration with updated values.

        Args:
            updates: Dictionary of field names to new values

        Returns:
            New SwiftIndexConfig instance with updated values

        Raises:
            ConfigurationError: If any update value is invalid
        """
        current_dict = self.to_dict()
        current_dict.update(updates)

        try:
            new_config = SwiftIndexConfig(**current_dict)
            new_config.validate()
            return new_config
        except (TypeError, ValueError) as e:
            raise ConfigurationError("update", f"Invalid configuration update: {e}")

    def get_connection_config(self) -> Dict[str, Any]:
        """Get connection-specific configuration."""
        if self.connection_mode == "tcp":
            return {
                "mode": "tcp",
                "host": self.tcp_host,
                "port": self.tcp_port,
                "timeout": self.request_timeout
            }
        else:
            return {
                "mode": "stdio",
                "timeout": self.stdio_timeout,
                "buffer_size": self.stdio_buffer_size
            }

    def get_restart_config(self) -> Dict[str, Any]:
        """Get restart-specific configuration."""
        return {
            "enabled": self.restart_on_crash,
            "max_attempts": self.max_restart_attempts,
            "delay": self.restart_delay,
            "startup_timeout": self.process_startup_timeout,
            "shutdown_timeout": self.process_shutdown_timeout
        }

    def get_logging_config(self) -> Dict[str, Any]:
        """Get logging-specific configuration."""
        return {
            "level": self.log_level,
            "directory": self.log_directory,
            "max_files": self.log_max_files,
            "rotation_interval": self.log_rotation_interval,
            "enable_request_logging": self.enable_request_logging,
            "enable_debug": self.enable_debug_logging
        }

    def get_monitoring_config(self) -> Dict[str, Any]:
        """Get monitoring-specific configuration."""
        return {
            "enabled": self.enable_process_monitoring,
            "interval": self.process_monitor_interval,
            "health_check_timeout": self.health_check_timeout,
            "enable_metrics": self.enable_performance_metrics
        }

    def __str__(self) -> str:
        """String representation of configuration (without sensitive data)."""
        safe_config = self.to_dict()

        # Mask any potentially sensitive values
        if safe_config.get("derived_data_path"):
            safe_config["derived_data_path"] = "***MASKED***"

        return f"SwiftIndexConfig({safe_config})"


# Default configuration instance
DEFAULT_CONFIG = SwiftIndexConfig()


def load_config(env_prefix: str = "SWIFT_INDEX_") -> SwiftIndexConfig:
    """
    Load configuration from environment variables with fallback to defaults.

    Args:
        env_prefix: Prefix for environment variables

    Returns:
        SwiftIndexConfig instance
    """
    try:
        return SwiftIndexConfig.from_env(env_prefix)
    except ConfigurationError as e:
        # Log error and fall back to defaults
        import logging
        logger = logging.getLogger(__name__)
        logger.error(f"Configuration error: {e}. Using defaults.")

        # Return default config
        config = SwiftIndexConfig()
        config.validate()
        return config


def get_config_summary(config: SwiftIndexConfig) -> str:
    """
    Get a human-readable summary of the configuration.

    Args:
        config: SwiftIndexConfig instance

    Returns:
        Formatted configuration summary
    """
    lines = [
        "Swift Index MCP Configuration:",
        f"  Connection: {config.connection_mode.upper()}",
    ]

    if config.connection_mode == "tcp":
        lines.append(f"    Host: {config.tcp_host}")
        lines.append(f"    Port: {config.tcp_port}")
    else:
        lines.append(f"    Timeout: {config.stdio_timeout}s")
        lines.append(f"    Buffer: {config.stdio_buffer_size}")

    lines.extend([
        f"  Restart: {'Enabled' if config.restart_on_crash else 'Disabled'}",
        f"    Max Attempts: {config.max_restart_attempts}",
        f"    Delay: {config.restart_delay}s",
        f"  Logging: {config.log_level}",
        f"    Request Logging: {'Enabled' if config.enable_request_logging else 'Disabled'}",
        f"    Debug: {'Enabled' if config.enable_debug_logging else 'Disabled'}",
        f"  Monitoring: {'Enabled' if config.enable_process_monitoring else 'Disabled'}",
        f"    Interval: {config.process_monitor_interval}s",
    ])

    return "\n".join(lines)