"""
Pytest configuration and shared fixtures for xcode-index-mcp tests.
"""
import asyncio
import os
import pytest
import tempfile
from pathlib import Path
from typing import Dict, Any, AsyncGenerator, Generator
from unittest.mock import Mock, patch
import subprocess

# Add the src directory to the path
import sys
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from xcode_index_mcp.server import SwiftService


@pytest.fixture(scope="session")
def event_loop():
    """Create an instance of the default event loop for the test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def temp_dir() -> Generator[Path, None, None]:
    """Create a temporary directory for test files."""
    with tempfile.TemporaryDirectory() as td:
        yield Path(td)


@pytest.fixture
def mock_swift_executable(temp_dir: Path) -> Path:
    """Create a mock Swift executable for testing."""
    executable_dir = temp_dir / "swift-service" / ".build" / "debug"
    executable_dir.mkdir(parents=True)

    # Create a mock executable that responds to basic commands
    mock_executable = executable_dir / "IndexStoreMCPService"
    mock_executable.write_text("""#!/bin/bash
if [ "$1" = "--stdio" ]; then
    echo "Starting IndexStore MCP Server in STDIO mode..." >&2
    echo "StdioServer started, listening on stdin..." >&2
    # Simple echo server for testing
    while IFS= read -r line; do
        echo '{"id":"test","result":{"type":"test","value":true},"error":null}'
    done
else
    echo "Starting IndexStore MCP Server in TCP mode..." >&2
    # Start a simple TCP server
    python3 -c "
import socket
import json
import threading
import sys

def handle_client(conn):
    while True:
        try:
            data = conn.recv(1024)
            if not data:
                break
            response = json.dumps({'id': 'test', 'result': {'type': 'test', 'value': True}, 'error': None})
            conn.send((response + '\\n').encode())
        except:
            break
    conn.close()

s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(('localhost', 7949))
s.listen(1)
print('TCP server listening on port 7949', file=sys.stderr)

while True:
    try:
        conn, addr = s.accept()
        threading.Thread(target=handle_client, args=(conn,)).start()
    except KeyboardInterrupt:
        break
s.close()
"
fi
""")
    mock_executable.chmod(0o755)
    return mock_executable


@pytest.fixture
def tcp_swift_service(mock_swift_executable: Path) -> SwiftService:
    """Create a SwiftService instance configured for TCP mode."""
    service = SwiftService()
    service.connection_mode = "tcp"
    service.host = "localhost"
    service.port = 7949
    service.reader = None
    service.writer = None
    service.swift_process = None
    return service


@pytest.fixture
def stdio_swift_service(mock_swift_executable: Path) -> SwiftService:
    """Create a SwiftService instance configured for STDIO mode."""
    service = SwiftService()
    service.connection_mode = "stdio"
    service.swift_process = None
    return service


@pytest.fixture
def sample_request() -> Dict[str, Any]:
    """Sample request data for testing."""
    return {
        "id": "test-123",
        "method": "is_available",
        "params": {"projectName": "TestProject"}
    }


@pytest.fixture
def sample_response() -> Dict[str, Any]:
    """Sample response data for testing."""
    return {
        "id": "test-123",
        "result": {"type": "availability", "value": {"available": True}},
        "error": None
    }


@pytest.fixture
def large_search_response() -> Dict[str, Any]:
    """Large search response to test buffer handling."""
    occurrences = []
    for i in range(1000):  # Create a large response
        occurrences.append({
            "symbol": f"TestSymbol{i}",
            "usr": f"s:10TestModule0A6Symbol{i}V",
            "file": f"/path/to/file{i}.swift",
            "line": i + 1,
            "column": 10,
            "role": "reference"
        })

    return {
        "id": "large-search",
        "result": {
            "type": "search_results",
            "value": {"occurrences": occurrences}
        },
        "error": None
    }


@pytest.fixture
def mock_subprocess_popen():
    """Mock subprocess.Popen for testing without actual process spawning."""
    with patch('subprocess.Popen') as mock_popen:
        # Create a mock process
        mock_process = Mock()
        mock_process.pid = 12345
        mock_process.returncode = None
        mock_process.poll.return_value = None

        # Mock stdin/stdout/stderr
        mock_process.stdin = Mock()
        mock_process.stdout = Mock()
        mock_process.stderr = Mock()

        # Configure stdout.readline to return test responses
        mock_process.stdout.readline.return_value = '{"id":"test","result":{"type":"test","value":true},"error":null}\n'

        mock_popen.return_value = mock_process
        yield mock_process


class TestConfig:
    """Test configuration constants."""
    DEFAULT_TIMEOUT = 5.0
    LARGE_RESPONSE_SIZE = 1000
    TEST_PROJECT_NAME = "TestProject"
    TEST_FILE_PATH = "/absolute/path/to/test.swift"
    TEST_LINE_NUMBER = 42
    TEST_USR = "s:10TestModule0A8FunctionyyF"