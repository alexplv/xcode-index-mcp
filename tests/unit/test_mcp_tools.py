"""
Unit tests for MCP tool functions.
"""
import pytest
import asyncio
from unittest.mock import Mock, patch, AsyncMock
from mcp.shared.exceptions import McpError

# Import the MCP tools
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from xcode_index_mcp.server import load_index, symbol_occurrences, get_occurrences, search_pattern
from tests.conftest import TestConfig


class TestMCPTools:
    """Tests for MCP tool functions."""

    @pytest.mark.asyncio
    async def test_load_index_success(self):
        """Test successful index loading."""
        expected_result = {"type": "availability", "value": {"available": True}}

        with patch('xcode_index_mcp.server.swift_service') as mock_service:
            mock_service.send_request = AsyncMock(return_value=expected_result)

            result = await load_index(TestConfig.TEST_PROJECT_NAME)

            mock_service.send_request.assert_called_once_with(
                "is_available",
                {"projectName": TestConfig.TEST_PROJECT_NAME}
            )
            assert result == expected_result

    @pytest.mark.asyncio
    async def test_load_index_failure(self):
        """Test index loading failure."""
        with patch('xcode_index_mcp.server.swift_service') as mock_service:
            mock_service.send_request = AsyncMock(side_effect=Exception("Connection failed"))

            with pytest.raises(McpError) as exc_info:
                await load_index(TestConfig.TEST_PROJECT_NAME)

            assert "Failed to load index for project" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_symbol_occurrences_success(self):
        """Test successful symbol occurrences retrieval."""
        expected_result = {
            "type": "symbol_occurrences",
            "value": {
                "symbols": [{
                    "usr": TestConfig.TEST_USR,
                    "name": "testFunction",
                    "role": "definition"
                }]
            }
        }

        with patch('xcode_index_mcp.server.swift_service') as mock_service:
            mock_service.send_request = AsyncMock(return_value=expected_result)

            result = await symbol_occurrences(
                TestConfig.TEST_FILE_PATH,
                TestConfig.TEST_LINE_NUMBER
            )

            mock_service.send_request.assert_called_once_with(
                "symbol_occurrences",
                {
                    "filePath": TestConfig.TEST_FILE_PATH,
                    "lineNumber": str(TestConfig.TEST_LINE_NUMBER)
                }
            )
            assert result == expected_result

    @pytest.mark.asyncio
    async def test_symbol_occurrences_invalid_line_number(self):
        """Test symbol occurrences with invalid line number."""
        with pytest.raises(McpError) as exc_info:
            await symbol_occurrences(TestConfig.TEST_FILE_PATH, 0)

        assert "lineNumber must be a positive integer" in str(exc_info.value)

        with pytest.raises(McpError) as exc_info:
            await symbol_occurrences(TestConfig.TEST_FILE_PATH, -5)

        assert "lineNumber must be a positive integer" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_get_occurrences_success(self):
        """Test successful get occurrences."""
        expected_result = {
            "type": "occurrences",
            "value": {
                "occurrences": [{
                    "file": TestConfig.TEST_FILE_PATH,
                    "line": TestConfig.TEST_LINE_NUMBER,
                    "column": 10,
                    "role": "reference"
                }]
            }
        }

        with patch('xcode_index_mcp.server.swift_service') as mock_service:
            mock_service.send_request = AsyncMock(return_value=expected_result)

            result = await get_occurrences(
                TestConfig.TEST_USR,
                ["reference", "definition"]
            )

            mock_service.send_request.assert_called_once_with(
                "get_occurrences",
                {
                    "usr": TestConfig.TEST_USR,
                    "roles": "reference,definition"
                }
            )
            assert result == expected_result

    @pytest.mark.asyncio
    async def test_get_occurrences_invalid_roles(self):
        """Test get occurrences with invalid roles."""
        with pytest.raises(McpError) as exc_info:
            await get_occurrences(TestConfig.TEST_USR, ["invalid_role"])

        assert "Invalid roles: ['invalid_role']" in str(exc_info.value)
        assert "Must be one of: ['reference', 'definition']" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_search_pattern_success(self):
        """Test successful pattern search."""
        expected_result = {
            "type": "search_results",
            "value": {
                "occurrences": [{
                    "symbol": "testFunction",
                    "usr": TestConfig.TEST_USR,
                    "file": TestConfig.TEST_FILE_PATH,
                    "line": TestConfig.TEST_LINE_NUMBER
                }]
            }
        }

        with patch('xcode_index_mcp.server.swift_service') as mock_service:
            mock_service.send_request = AsyncMock(return_value=expected_result)

            result = await search_pattern("testFunction")

            mock_service.send_request.assert_called_once_with(
                "search_pattern",
                {"pattern": "testFunction"}
            )
            assert result == expected_result

    @pytest.mark.asyncio
    async def test_search_pattern_with_options(self):
        """Test pattern search with options."""
        expected_result = {
            "type": "search_results",
            "value": {"occurrences": []}
        }

        with patch('xcode_index_mcp.server.swift_service') as mock_service:
            mock_service.send_request = AsyncMock(return_value=expected_result)

            result = await search_pattern(
                "testFunction",
                ["anchorStart", "ignoreCase"]
            )

            mock_service.send_request.assert_called_once_with(
                "search_pattern",
                {
                    "pattern": "testFunction",
                    "options": "anchorStart,ignoreCase"
                }
            )
            assert result == expected_result

    @pytest.mark.asyncio
    async def test_search_pattern_invalid_options(self):
        """Test pattern search with invalid options."""
        with pytest.raises(McpError) as exc_info:
            await search_pattern("testFunction", ["invalidOption"])

        assert "Invalid options: ['invalidOption']" in str(exc_info.value)
        assert "Must be one of:" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_search_pattern_no_options(self):
        """Test pattern search with None options."""
        expected_result = {
            "type": "search_results",
            "value": {"occurrences": []}
        }

        with patch('xcode_index_mcp.server.swift_service') as mock_service:
            mock_service.send_request = AsyncMock(return_value=expected_result)

            result = await search_pattern("testFunction", None)

            mock_service.send_request.assert_called_once_with(
                "search_pattern",
                {"pattern": "testFunction"}
            )
            assert result == expected_result