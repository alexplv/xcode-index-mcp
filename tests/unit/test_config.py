"""
Unit tests for configuration management.
"""
import pytest
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from xcode_index_mcp.config import SwiftIndexConfig, load_config, get_config_summary
from xcode_index_mcp.exceptions import ConfigurationError


class TestSwiftIndexConfig:
    """Tests for SwiftIndexConfig dataclass."""

    def test_default_config(self):
        """Test default configuration values."""
        config = SwiftIndexConfig()

        # Connection settings
        assert config.connection_mode == "tcp"
        assert config.tcp_port == 7949
        assert config.tcp_host == "localhost"

        # STDIO settings
        assert config.stdio_timeout == 30.0
        assert config.stdio_buffer_size == 1

        # Process management
        assert config.restart_on_crash is True
        assert config.max_restart_attempts == 3
        assert config.restart_delay == 1.0

        # Timeouts
        assert config.process_startup_timeout == 10.0
        assert config.request_timeout == 30.0

    def test_custom_config(self):
        """Test custom configuration values."""
        config = SwiftIndexConfig(
            connection_mode="stdio",
            tcp_port=8080,
            restart_on_crash=False,
            max_restart_attempts=5
        )

        assert config.connection_mode == "stdio"
        assert config.tcp_port == 8080
        assert config.restart_on_crash is False
        assert config.max_restart_attempts == 5

    def test_validation_success(self):
        """Test successful configuration validation."""
        config = SwiftIndexConfig()
        # Should not raise any exception
        config.validate()

    def test_validation_invalid_connection_mode(self):
        """Test validation with invalid connection mode."""
        config = SwiftIndexConfig(connection_mode="invalid")

        with pytest.raises(ConfigurationError) as exc_info:
            config.validate()

        assert "Invalid connection mode" in str(exc_info.value)
        assert exc_info.value.valid_values == ["tcp", "stdio"]

    def test_validation_invalid_port(self):
        """Test validation with invalid port."""
        config = SwiftIndexConfig(tcp_port=70000)

        with pytest.raises(ConfigurationError) as exc_info:
            config.validate()

        assert "Port must be between 1 and 65535" in str(exc_info.value)

    def test_validation_negative_timeout(self):
        """Test validation with negative timeout."""
        config = SwiftIndexConfig(stdio_timeout=-1.0)

        with pytest.raises(ConfigurationError) as exc_info:
            config.validate()

        assert "Value must be positive" in str(exc_info.value)

    def test_validation_negative_restart_attempts(self):
        """Test validation with negative restart attempts."""
        config = SwiftIndexConfig(max_restart_attempts=-1)

        with pytest.raises(ConfigurationError) as exc_info:
            config.validate()

        assert "Must be non-negative" in str(exc_info.value)

    def test_validation_invalid_log_level(self):
        """Test validation with invalid log level."""
        config = SwiftIndexConfig(log_level="INVALID")

        with pytest.raises(ConfigurationError) as exc_info:
            config.validate()

        assert "Invalid log level" in str(exc_info.value)

    def test_validation_nonexistent_path(self):
        """Test validation with nonexistent path."""
        config = SwiftIndexConfig(swift_executable_dir="/nonexistent/path")

        with pytest.raises(ConfigurationError) as exc_info:
            config.validate()

        assert "Directory does not exist" in str(exc_info.value)


class TestConfigFromEnvironment:
    """Tests for loading configuration from environment variables."""

    def test_from_env_defaults(self):
        """Test loading with no environment variables (should use defaults)."""
        with patch.dict(os.environ, {}, clear=True):
            config = SwiftIndexConfig.from_env()

            assert config.connection_mode == "tcp"
            assert config.tcp_port == 7949
            assert config.restart_on_crash is True

    def test_from_env_custom_values(self):
        """Test loading with custom environment variables."""
        env_vars = {
            'SWIFT_INDEX_CONNECTION_MODE': 'stdio',
            'SWIFT_INDEX_TCP_PORT': '8080',
            'SWIFT_INDEX_RESTART_ON_CRASH': 'false',
            'SWIFT_INDEX_MAX_RESTART_ATTEMPTS': '5',
            'SWIFT_INDEX_RESTART_DELAY': '2.5',
            'SWIFT_INDEX_LOG_LEVEL': 'DEBUG',
        }

        with patch.dict(os.environ, env_vars):
            config = SwiftIndexConfig.from_env()

            assert config.connection_mode == "stdio"
            assert config.tcp_port == 8080
            assert config.restart_on_crash is False
            assert config.max_restart_attempts == 5
            assert config.restart_delay == 2.5
            assert config.log_level == "DEBUG"

    def test_from_env_boolean_values(self):
        """Test boolean environment variable parsing."""
        test_cases = [
            ('true', True),
            ('false', False),
            ('1', True),
            ('0', False),
            ('yes', True),
            ('no', False),
            ('on', True),
            ('off', False),
            ('TRUE', True),
            ('FALSE', False),
        ]

        for env_value, expected in test_cases:
            with patch.dict(os.environ, {'SWIFT_INDEX_RESTART_ON_CRASH': env_value}):
                config = SwiftIndexConfig.from_env()
                assert config.restart_on_crash == expected

    def test_from_env_invalid_int(self):
        """Test invalid integer environment variable."""
        with patch.dict(os.environ, {'SWIFT_INDEX_TCP_PORT': 'not_a_number'}):
            with pytest.raises(ConfigurationError) as exc_info:
                SwiftIndexConfig.from_env()

            assert "Invalid value 'not_a_number' for int" in str(exc_info.value)

    def test_from_env_invalid_float(self):
        """Test invalid float environment variable."""
        with patch.dict(os.environ, {'SWIFT_INDEX_RESTART_DELAY': 'not_a_float'}):
            with pytest.raises(ConfigurationError) as exc_info:
                SwiftIndexConfig.from_env()

            assert "Invalid value 'not_a_float' for float" in str(exc_info.value)

    def test_from_env_custom_prefix(self):
        """Test loading with custom environment prefix."""
        env_vars = {
            'CUSTOM_CONNECTION_MODE': 'stdio',
            'CUSTOM_TCP_PORT': '8080',
        }

        with patch.dict(os.environ, env_vars):
            config = SwiftIndexConfig.from_env(env_prefix="CUSTOM_")

            assert config.connection_mode == "stdio"
            assert config.tcp_port == 8080

    def test_from_env_validation_fails(self):
        """Test that validation is called and can fail."""
        with patch.dict(os.environ, {'SWIFT_INDEX_CONNECTION_MODE': 'invalid'}):
            with pytest.raises(ConfigurationError) as exc_info:
                SwiftIndexConfig.from_env()

            assert "Invalid connection mode" in str(exc_info.value)


class TestConfigUtilityMethods:
    """Tests for configuration utility methods."""

    def test_to_dict(self):
        """Test converting configuration to dictionary."""
        config = SwiftIndexConfig(
            connection_mode="stdio",
            tcp_port=8080,
            restart_on_crash=False
        )

        config_dict = config.to_dict()

        assert config_dict["connection_mode"] == "stdio"
        assert config_dict["tcp_port"] == 8080
        assert config_dict["restart_on_crash"] is False
        assert "tcp_host" in config_dict  # Should include all fields

    def test_update_from_dict(self):
        """Test updating configuration from dictionary."""
        config = SwiftIndexConfig()
        updates = {
            "connection_mode": "stdio",
            "tcp_port": 8080,
            "restart_on_crash": False
        }

        new_config = config.update_from_dict(updates)

        # Original config unchanged
        assert config.connection_mode == "tcp"
        assert config.tcp_port == 7949

        # New config has updates
        assert new_config.connection_mode == "stdio"
        assert new_config.tcp_port == 8080
        assert new_config.restart_on_crash is False

    def test_update_from_dict_invalid(self):
        """Test updating with invalid values."""
        config = SwiftIndexConfig()
        updates = {"connection_mode": "invalid"}

        with pytest.raises(ConfigurationError) as exc_info:
            config.update_from_dict(updates)

        assert "Invalid connection mode" in str(exc_info.value)

    def test_get_connection_config_tcp(self):
        """Test getting TCP connection configuration."""
        config = SwiftIndexConfig(
            connection_mode="tcp",
            tcp_host="example.com",
            tcp_port=8080,
            request_timeout=60.0
        )

        conn_config = config.get_connection_config()

        assert conn_config["mode"] == "tcp"
        assert conn_config["host"] == "example.com"
        assert conn_config["port"] == 8080
        assert conn_config["timeout"] == 60.0

    def test_get_connection_config_stdio(self):
        """Test getting STDIO connection configuration."""
        config = SwiftIndexConfig(
            connection_mode="stdio",
            stdio_timeout=45.0,
            stdio_buffer_size=2
        )

        conn_config = config.get_connection_config()

        assert conn_config["mode"] == "stdio"
        assert conn_config["timeout"] == 45.0
        assert conn_config["buffer_size"] == 2

    def test_get_restart_config(self):
        """Test getting restart configuration."""
        config = SwiftIndexConfig(
            restart_on_crash=True,
            max_restart_attempts=5,
            restart_delay=2.0,
            process_startup_timeout=15.0,
            process_shutdown_timeout=3.0
        )

        restart_config = config.get_restart_config()

        assert restart_config["enabled"] is True
        assert restart_config["max_attempts"] == 5
        assert restart_config["delay"] == 2.0
        assert restart_config["startup_timeout"] == 15.0
        assert restart_config["shutdown_timeout"] == 3.0

    def test_get_logging_config(self):
        """Test getting logging configuration."""
        config = SwiftIndexConfig(
            log_level="DEBUG",
            log_directory="/var/log",
            log_max_files=60,
            log_rotation_interval="daily",
            enable_request_logging=True,
            enable_debug_logging=True
        )

        log_config = config.get_logging_config()

        assert log_config["level"] == "DEBUG"
        assert log_config["directory"] == "/var/log"
        assert log_config["max_files"] == 60
        assert log_config["rotation_interval"] == "daily"
        assert log_config["enable_request_logging"] is True
        assert log_config["enable_debug"] is True

    def test_get_monitoring_config(self):
        """Test getting monitoring configuration."""
        config = SwiftIndexConfig(
            enable_process_monitoring=True,
            process_monitor_interval=5.0,
            health_check_timeout=3.0,
            enable_performance_metrics=True
        )

        monitor_config = config.get_monitoring_config()

        assert monitor_config["enabled"] is True
        assert monitor_config["interval"] == 5.0
        assert monitor_config["health_check_timeout"] == 3.0
        assert monitor_config["enable_metrics"] is True


class TestConfigValidationPaths:
    """Tests for path validation in configuration."""

    def test_validation_with_valid_log_directory(self):
        """Test validation with valid log directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            config = SwiftIndexConfig(log_directory=tmpdir)
            # Should not raise exception
            config.validate()

    def test_validation_creates_log_directory(self):
        """Test that validation creates missing log directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            log_dir = Path(tmpdir) / "logs"
            assert not log_dir.exists()

            config = SwiftIndexConfig(log_directory=str(log_dir))
            config.validate()

            assert log_dir.exists()

    def test_validation_log_directory_creation_fails(self):
        """Test validation when log directory creation fails."""
        # Use a path that can't be created (e.g., under a file instead of directory)
        with tempfile.NamedTemporaryFile() as tmp_file:
            invalid_log_dir = tmp_file.name + "/logs"

            config = SwiftIndexConfig(log_directory=invalid_log_dir)

            with pytest.raises(ConfigurationError) as exc_info:
                config.validate()

            assert "Cannot create log directory" in str(exc_info.value)


class TestLoadConfig:
    """Tests for the load_config function."""

    def test_load_config_success(self):
        """Test successful config loading."""
        with patch.dict(os.environ, {'SWIFT_INDEX_CONNECTION_MODE': 'stdio'}):
            config = load_config()

            assert config.connection_mode == "stdio"

    def test_load_config_with_error_fallback(self):
        """Test config loading with error fallback to defaults."""
        # Set invalid value to trigger error
        with patch.dict(os.environ, {'SWIFT_INDEX_CONNECTION_MODE': 'invalid'}):
            # Should fall back to defaults and log error
            config = load_config()

            # Should use default values
            assert config.connection_mode == "tcp"  # Default value

    def test_load_config_custom_prefix(self):
        """Test loading config with custom prefix."""
        with patch.dict(os.environ, {'CUSTOM_CONNECTION_MODE': 'stdio'}):
            config = load_config(env_prefix="CUSTOM_")

            assert config.connection_mode == "stdio"


class TestConfigSummary:
    """Tests for configuration summary functionality."""

    def test_get_config_summary_tcp(self):
        """Test configuration summary for TCP mode."""
        config = SwiftIndexConfig(
            connection_mode="tcp",
            tcp_host="example.com",
            tcp_port=8080,
            restart_on_crash=True,
            max_restart_attempts=5
        )

        summary = get_config_summary(config)

        assert "Swift Index MCP Configuration:" in summary
        assert "Connection: TCP" in summary
        assert "Host: example.com" in summary
        assert "Port: 8080" in summary
        assert "Restart: Enabled" in summary
        assert "Max Attempts: 5" in summary

    def test_get_config_summary_stdio(self):
        """Test configuration summary for STDIO mode."""
        config = SwiftIndexConfig(
            connection_mode="stdio",
            stdio_timeout=45.0,
            stdio_buffer_size=2,
            restart_on_crash=False
        )

        summary = get_config_summary(config)

        assert "Connection: STDIO" in summary
        assert "Timeout: 45.0s" in summary
        assert "Buffer: 2" in summary
        assert "Restart: Disabled" in summary

    def test_config_str_representation(self):
        """Test string representation of config."""
        config = SwiftIndexConfig(
            connection_mode="stdio",
            derived_data_path="/secret/path"
        )

        config_str = str(config)

        assert "SwiftIndexConfig" in config_str
        assert "stdio" in config_str
        # Sensitive data should be masked
        assert "***MASKED***" in config_str
        assert "/secret/path" not in config_str