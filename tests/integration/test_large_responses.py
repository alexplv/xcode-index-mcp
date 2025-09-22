"""
Integration tests for handling large responses that previously failed in TCP mode.
"""
import pytest
import asyncio
import json
import tempfile
import socket
import threading
import time
from unittest.mock import Mock, patch
from pathlib import Path

from xcode_index_mcp.server import SwiftService
from tests.conftest import TestConfig


class TestLargeResponses:
    """Integration tests for large response handling."""

    def create_large_response(self, size_kb: int = 100) -> dict:
        """Create a large JSON response for testing."""
        # Create a response with many occurrences to reach the desired size
        occurrences = []
        target_size = size_kb * 1024

        # Estimate bytes per occurrence (roughly)
        bytes_per_occurrence = 200  # Rough estimate
        num_occurrences = target_size // bytes_per_occurrence

        for i in range(num_occurrences):
            occurrences.append({
                "symbol": f"TestSymbol{i:06d}",
                "usr": f"s:10TestModule0A6Symbol{i:06d}V",
                "file": f"/very/long/path/to/project/sources/module{i % 10}/SubModule{i % 5}/TestFile{i:06d}.swift",
                "line": (i % 1000) + 1,
                "column": (i % 80) + 1,
                "role": "reference" if i % 2 == 0 else "definition",
                "context": f"This is additional context information for symbol {i} to increase the response size and test buffer handling"
            })

        response = {
            "id": "large-search",
            "result": {
                "type": "search_results",
                "value": {
                    "occurrences": occurrences,
                    "total_count": len(occurrences),
                    "truncated": False
                }
            },
            "error": None
        }

        return response

    def start_mock_tcp_server(self, response_data: str, port: int = 7949) -> tuple:
        """Start a mock TCP server that returns the given response."""
        server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_socket.bind(('localhost', port))
        server_socket.listen(1)

        def handle_client():
            try:
                while True:
                    conn, addr = server_socket.accept()
                    try:
                        # Read request
                        request_data = conn.recv(4096)
                        if not request_data:
                            break

                        # Send large response
                        response_bytes = (response_data + '\n').encode('utf-8')
                        conn.send(response_bytes)
                    except Exception as e:
                        print(f"Server error: {e}")
                    finally:
                        conn.close()
            except Exception as e:
                print(f"Server error: {e}")

        server_thread = threading.Thread(target=handle_client, daemon=True)
        server_thread.start()

        return server_socket, server_thread

    @pytest.mark.asyncio
    async def test_stdio_handles_large_response(self):
        """Test that STDIO mode can handle large responses without buffer errors."""
        large_response = self.create_large_response(size_kb=500)  # 500KB response
        response_json = json.dumps(large_response)

        # Create STDIO service
        service = SwiftService()
        service.connection_mode = "stdio"

        # Mock process with large response
        mock_process = Mock()
        mock_process.stdin = Mock()
        mock_process.stdout = Mock()
        mock_process.stdout.readline.return_value = response_json + '\n'

        service.swift_process = mock_process

        # Send request and verify large response is handled
        result = await service.send_request("search_pattern", {"pattern": "TestSymbol"})

        # Verify the large response was parsed correctly
        assert result == large_response["result"]
        assert len(result["value"]["occurrences"]) > 1000
        assert result["value"]["total_count"] > 1000

    @pytest.mark.asyncio
    async def test_tcp_mode_large_response_limitation(self):
        """Test TCP mode behavior with large responses (documents current limitation)."""
        large_response = self.create_large_response(size_kb=100)  # Smaller for TCP test
        response_json = json.dumps(large_response)

        # Start mock TCP server
        server_socket, server_thread = self.start_mock_tcp_server(response_json)

        try:
            # Create TCP service
            service = SwiftService()
            service.connection_mode = "tcp"
            service.host = "localhost"
            service.port = 7949

            # Connect to mock server
            reader, writer = await asyncio.open_connection('localhost', 7949)
            service.reader = reader
            service.writer = writer
            service.swift_process = Mock()  # Mock to avoid starting real process

            # Send request
            result = await service.send_request("search_pattern", {"pattern": "TestSymbol"})

            # Verify response was handled (even if slower than STDIO)
            assert result == large_response["result"]
            assert len(result["value"]["occurrences"]) > 500

        finally:
            server_socket.close()

    @pytest.mark.asyncio
    async def test_memory_usage_large_response(self):
        """Test memory usage patterns with large responses."""
        import psutil
        import gc

        # Get baseline memory usage
        process = psutil.Process()
        baseline_memory = process.memory_info().rss

        # Create very large response
        large_response = self.create_large_response(size_kb=1000)  # 1MB response
        response_json = json.dumps(large_response)

        # Create STDIO service
        service = SwiftService()
        service.connection_mode = "stdio"

        # Mock process
        mock_process = Mock()
        mock_process.stdin = Mock()
        mock_process.stdout = Mock()
        mock_process.stdout.readline.return_value = response_json + '\n'

        service.swift_process = mock_process

        # Process large response
        result = await service.send_request("search_pattern", {"pattern": "TestSymbol"})

        # Check memory usage after processing
        current_memory = process.memory_info().rss
        memory_increase = current_memory - baseline_memory

        # Memory increase should be reasonable (less than 10MB for 1MB response)
        assert memory_increase < 10 * 1024 * 1024, f"Memory increase too large: {memory_increase / 1024 / 1024:.2f}MB"

        # Cleanup
        del result
        del large_response
        gc.collect()

    @pytest.mark.asyncio
    async def test_concurrent_large_responses(self):
        """Test handling multiple concurrent large responses."""
        large_response = self.create_large_response(size_kb=100)
        response_json = json.dumps(large_response)

        # Create STDIO service
        service = SwiftService()
        service.connection_mode = "stdio"

        # Mock process that returns different responses for each call
        mock_process = Mock()
        mock_process.stdin = Mock()
        mock_process.stdout = Mock()

        # Create different responses for each concurrent request
        responses = []
        for i in range(5):
            modified_response = large_response.copy()
            modified_response["id"] = f"concurrent-{i}"
            responses.append(json.dumps(modified_response) + '\n')

        mock_process.stdout.readline.side_effect = responses
        service.swift_process = mock_process

        # Send concurrent requests
        tasks = [
            service.send_request("search_pattern", {"pattern": f"TestSymbol{i}"})
            for i in range(5)
        ]

        # Wait for all to complete
        results = await asyncio.gather(*tasks)

        # Verify all requests completed successfully
        assert len(results) == 5
        for result in results:
            assert result["type"] == "search_results"
            assert len(result["value"]["occurrences"]) > 500

    @pytest.mark.asyncio
    async def test_response_size_limits_documentation(self):
        """Document current response size handling behavior."""
        # This test documents the current behavior and can be updated
        # when response size limits are implemented

        # Test with increasingly large responses
        sizes_kb = [10, 50, 100, 500, 1000]

        service = SwiftService()
        service.connection_mode = "stdio"

        for size_kb in sizes_kb:
            large_response = self.create_large_response(size_kb=size_kb)
            response_json = json.dumps(large_response)

            # Mock process
            mock_process = Mock()
            mock_process.stdin = Mock()
            mock_process.stdout = Mock()
            mock_process.stdout.readline.return_value = response_json + '\n'

            service.swift_process = mock_process

            # Measure processing time
            start_time = time.time()
            result = await service.send_request("search_pattern", {"pattern": "TestSymbol"})
            processing_time = time.time() - start_time

            # Verify response was processed
            assert result["type"] == "search_results"

            # Document processing time (for future optimization reference)
            print(f"Size: {size_kb}KB, Processing time: {processing_time:.3f}s")

            # Current implementation should handle all sizes without error
            # Future implementation might add size limits

    @pytest.mark.asyncio
    async def test_malformed_large_response(self):
        """Test handling of malformed large responses."""
        # Create a response that's JSON but with corruption in the middle
        large_response = self.create_large_response(size_kb=100)
        response_json = json.dumps(large_response)

        # Corrupt the JSON in the middle
        corruption_point = len(response_json) // 2
        corrupted_json = (
            response_json[:corruption_point] +
            "CORRUPTED_DATA" +
            response_json[corruption_point + 10:]
        )

        service = SwiftService()
        service.connection_mode = "stdio"

        # Mock process with corrupted response
        mock_process = Mock()
        mock_process.stdin = Mock()
        mock_process.stdout = Mock()
        mock_process.stdout.readline.return_value = corrupted_json + '\n'

        service.swift_process = mock_process

        # Should raise McpError due to JSON parsing failure
        from mcp.shared.exceptions import McpError
        with pytest.raises(McpError) as exc_info:
            await service.send_request("search_pattern", {"pattern": "TestSymbol"})

        assert "Failed to decode Swift service response" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_empty_large_response_structure(self):
        """Test handling of large but empty response structures."""
        # Create a response with the right structure but no actual data
        empty_large_response = {
            "id": "empty-large",
            "result": {
                "type": "search_results",
                "value": {
                    "occurrences": [],
                    "total_count": 0,
                    "truncated": False,
                    # Add some large metadata to make the response large
                    "metadata": {
                        "processing_stats": {
                            f"stat_{i}": f"value_{i}" * 100
                            for i in range(1000)
                        }
                    }
                }
            },
            "error": None
        }

        response_json = json.dumps(empty_large_response)

        service = SwiftService()
        service.connection_mode = "stdio"

        # Mock process
        mock_process = Mock()
        mock_process.stdin = Mock()
        mock_process.stdout = Mock()
        mock_process.stdout.readline.return_value = response_json + '\n'

        service.swift_process = mock_process

        # Send request and verify empty response is handled correctly
        result = await service.send_request("search_pattern", {"pattern": "NonExistentSymbol"})

        assert result == empty_large_response["result"]
        assert len(result["value"]["occurrences"]) == 0
        assert result["value"]["total_count"] == 0