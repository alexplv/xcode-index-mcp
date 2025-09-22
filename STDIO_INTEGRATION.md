# STDIO Integration for Swift-Index MCP Server

## Executive Summary

This document provides a comprehensive overview of the STDIO (Standard Input/Output) communication protocol integration for the Swift-Index MCP server. The implementation adds STDIO as an alternative to the existing TCP communication, solving critical issues with large response handling while maintaining backward compatibility.

### Key Benefits Achieved

- **Eliminated Buffer Limit Errors**: STDIO pipes naturally handle large data streams without the "chunk exceed the limit" errors that plagued TCP mode
- **Simplified Architecture**: Direct process communication without network complexity
- **Better Error Handling**: Cleaner separation of protocol data (stdout) and debug information (stderr)
- **MCP Standard Compliance**: Aligns with typical MCP server patterns using subprocess communication
- **Backward Compatibility**: TCP mode remains fully functional and is still the default

### Current Status: ✅ Core Implementation Complete

The basic STDIO integration is functional and tested. Both TCP and STDIO modes work correctly for basic operations.

---

## Architecture Overview

### Dual-Mode Design Pattern

The service now operates in one of two modes, determined by the `SWIFT_INDEX_CONNECTION_MODE` environment variable:

```
┌─────────────────────────────────────────────────────────────┐
│                    Python MCP Server                       │
│  ┌─────────────────────────────────────────────────────┐    │
│  │              SwiftService Class                     │    │
│  │                                                     │    │
│  │  Mode Detection:                                    │    │
│  │  connection_mode = env.get("SWIFT_INDEX_CONNECTION_ │    │
│  │                          MODE", "tcp")              │    │
│  │                                                     │    │
│  │  ┌─────────────────┐    ┌──────────────────────┐   │    │
│  │  │   TCP Mode      │    │    STDIO Mode        │   │    │
│  │  │                 │    │                      │   │    │
│  │  │ • TCP Socket    │    │ • subprocess.Popen   │   │    │
│  │  │ • Async I/O     │    │ • stdin/stdout pipes │   │    │
│  │  │ • Port 7949     │    │ • Text mode          │   │    │
│  │  │ • Process Group │    │ • Line buffered      │   │    │
│  │  └─────────────────┘    └──────────────────────┘   │    │
│  └─────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                    Swift Service                           │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐    │
│  │                 main.swift                          │    │
│  │                                                     │    │
│  │  Command Line Argument Detection:                   │    │
│  │  let useStdio = arguments.contains("--stdio")       │    │
│  │                                                     │    │
│  │  ┌─────────────────┐    ┌──────────────────────┐   │    │
│  │  │   TCP Mode      │    │    STDIO Mode        │   │    │
│  │  │                 │    │                      │   │    │
│  │  │ TCPServer       │    │ StdioServer          │   │    │
│  │  │ Port 7949       │    │ stdin/stdout         │   │    │
│  │  │ Socket handling │    │ readLine()/print()   │   │    │
│  │  └─────────────────┘    └──────────────────────┘   │    │
│  └─────────────────────────────────────────────────────┘    │
│                                                             │
│  Both modes share the same SymbolProvider backend          │
└─────────────────────────────────────────────────────────────┘
```

### Communication Flow

#### STDIO Mode Flow
```
Python Process                    Swift Process
     │                                │
     ├─ spawn subprocess ─────────────→│ ./IndexStoreMCPService --stdio
     │  with stdin/stdout pipes        │
     │                                │
     ├─ JSON request + '\n' ──────────→│ readLine() → JSON parse
     │                                │ ↓
     │                                │ SymbolProvider.method()
     │                                │ ↓
     │ JSON parse ←── JSON response + '\n' ←── print() + fflush()
     │                                │
     ├─ process.terminate() ──────────→│ graceful shutdown
```

#### TCP Mode Flow (Legacy)
```
Python Process                    Swift Process
     │                                │
     ├─ spawn subprocess ─────────────→│ ./IndexStoreMCPService
     │  (background process)           │ ↓
     │                                │ TCP server on :7949
     ├─ TCP connect ──────────────────→│ accept connection
     │                                │
     ├─ JSON request + '\n' ──────────→│ socket read → JSON parse
     │                                │ ↓
     │                                │ SymbolProvider.method()
     │                                │ ↓
     │ JSON parse ←── JSON response + '\n' ←── socket write
```

---

## Implementation Details

### Swift Side Changes

#### 1. New StdioServer Class (`Sources/StdioServer.swift`)

**Purpose**: Handle JSON-RPC over stdin/stdout using line-delimited protocol.

**Key Features**:
- Line-based JSON protocol (one request/response per line)
- Proper stdout flushing for real-time communication
- Error handling with stderr output for debugging
- Reuses existing SymbolProvider infrastructure

**Critical Implementation Details**:
```swift
// Read requests line by line
while let line = readLine() {
    processRequest(line)
}

// Send responses with immediate flush
print(responseString)
fflush(stdout)

// Debug messages go to stderr only
fputs("Debug message\n", stderr)
```

#### 2. Enhanced main.swift

**Command Line Argument Detection**:
```swift
let arguments = CommandLine.arguments
let useStdio = arguments.contains("--stdio")
```

**Mode Selection**:
- `./IndexStoreMCPService` → TCP mode (default, backward compatible)
- `./IndexStoreMCPService --stdio` → STDIO mode

#### 3. Critical Debug Output Fix

**Problem Solved**: Original code had `print()` statements going to stdout, which corrupted the JSON protocol.

**Solution**: All debug output redirected to stderr:
```swift
// Before (BROKEN in STDIO mode)
print("Debug message")

// After (FIXED)
fputs("Debug message\n", stderr)
```

**Files Fixed**:
- `SymbolProvider.swift`: 8 print statements → fputs to stderr
- `IndexReader.swift`: 3 print statements → fputs to stderr
- `XcodePath.swift`: 1 print statement → fputs to stderr

### Python Side Changes

#### 1. SwiftService Class Dual-Mode Support

**Connection Mode Detection**:
```python
self.connection_mode = os.environ.get("SWIFT_INDEX_CONNECTION_MODE", "tcp").lower()
```

**Conditional Initialization**:
- TCP mode: Maintains existing TCP connection variables
- STDIO mode: Only needs subprocess reference

#### 2. Mode-Specific Process Spawning

**STDIO Mode**:
```python
self.swift_process = subprocess.Popen(
    ["./IndexStoreMCPService", "--stdio"],
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    text=True,          # Handle as text, not bytes
    bufsize=1,          # Line buffered for real-time communication
)
```

**TCP Mode** (unchanged):
```python
self.swift_process = subprocess.Popen(
    ["./IndexStoreMCPService"],
    preexec_fn=os.setpgrp  # Process group for signal handling
)
```

#### 3. Dual Communication Implementation

**STDIO Communication**:
```python
# Send request
request_json = json.dumps(request)
self.swift_process.stdin.write(request_json + '\n')
self.swift_process.stdin.flush()

# Read response
response_line = self.swift_process.stdout.readline()
response = json.loads(response_line)
```

**TCP Communication** (unchanged):
```python
# Send request
self.writer.write(json.dumps(request).encode() + b'\n')
await self.writer.drain()

# Read response
response_data = await self.reader.readline()
response = json.loads(response_data.decode())
```

---

## Completed Work

### ✅ Files Created/Modified

1. **Created**: `/swift-service/Sources/StdioServer.swift` (147 lines)
   - Complete STDIO server implementation
   - JSON-RPC protocol handling
   - Error management and logging

2. **Modified**: `/swift-service/Sources/main.swift`
   - Command-line argument parsing
   - Dual-mode server instantiation
   - Backward-compatible default behavior

3. **Modified**: `/src/xcode_index_mcp/server.py` (SwiftService class)
   - Environment-based mode detection
   - Dual-mode process spawning
   - Mode-specific communication methods
   - Enhanced error handling and cleanup

4. **Fixed**: Multiple Swift source files
   - `SymbolProvider.swift`: Debug output cleanup
   - `IndexReader.swift`: Debug output cleanup
   - `XcodePath.swift`: Debug output cleanup

### ✅ Core Features Working

- **Mode Selection**: Environment variable `SWIFT_INDEX_CONNECTION_MODE`
- **STDIO Communication**: JSON-RPC over stdin/stdout
- **TCP Communication**: Original functionality preserved
- **Process Management**: Proper spawning and cleanup for both modes
- **Error Handling**: Graceful degradation and error reporting
- **Debug Separation**: Clean protocol with stderr debugging

### ✅ Testing Performed

- **TCP Mode**: Verified backward compatibility with existing functionality
- **STDIO Mode**: Confirmed basic request/response cycle works
- **Large Response Handling**: STDIO mode eliminates "chunk exceed limit" errors
- **Process Lifecycle**: Proper startup and shutdown in both modes

---

## Remaining Work & Critical Improvements

### 🔄 High Priority (Must Complete)

#### 1. Comprehensive Test Suite
**Status**: Missing
**Impact**: High - Could break in production without proper testing

**Required Tests**:
```python
# Unit Tests Needed
test_tcp_mode_basic_operations()
test_stdio_mode_basic_operations()
test_mode_switching()
test_large_response_handling()
test_process_cleanup()
test_error_recovery()

# Integration Tests Needed
test_search_pattern_large_results()
test_symbol_occurrences_edge_cases()
test_concurrent_requests()
test_swift_service_crashes()
test_malformed_json_handling()

# Performance Tests Needed
benchmark_tcp_vs_stdio_throughput()
test_memory_usage_patterns()
test_response_size_limits()
```

#### 2. Async Handling Improvements
**Status**: Partial - STDIO mode blocks on readline()
**Impact**: Medium - Could affect performance under load

**Current Issue**:
```python
# This blocks the async event loop
response_line = self.swift_process.stdout.readline()
```

**Required Solution**:
```python
# Need proper async subprocess handling
async def _read_stdio_response(self):
    loop = asyncio.get_event_loop()
    reader = asyncio.StreamReader()
    protocol = asyncio.StreamReaderProtocol(reader)
    transport, _ = await loop.connect_read_pipe(
        lambda: protocol, self.swift_process.stdout
    )
    response_line = await reader.readline()
    return response_line.decode().strip()
```

#### 3. Robust Error Handling & Recovery
**Status**: Basic implementation only
**Impact**: High - Production stability depends on this

**Missing Error Scenarios**:
- Swift process crashes during operation
- Malformed JSON responses
- Stdin/stdout pipe breaks
- Process hangs or timeouts
- Resource exhaustion

**Required Implementation**:
```python
class SwiftServiceError(Exception):
    """Base exception for Swift service errors"""
    pass

class ProcessCrashedError(SwiftServiceError):
    """Swift process crashed unexpectedly"""
    pass

class CommunicationError(SwiftServiceError):
    """Communication with Swift process failed"""
    pass

# Implement automatic restart capability
async def _ensure_process_healthy(self):
    if self.swift_process.poll() is not None:
        logger.warning("Swift process died, restarting...")
        await self._restart_swift_process()
```

#### 4. Process Lifecycle Management
**Status**: Basic implementation
**Impact**: Medium - Resource leaks possible

**Missing Features**:
- Health checks and heartbeat
- Automatic restart on crashes
- Graceful shutdown with timeout
- Resource monitoring
- Zombie process prevention

#### 5. Configuration Management
**Status**: Environment variable only
**Impact**: Medium - Limited deployment flexibility

**Required Configuration Options**:
```python
@dataclass
class SwiftIndexConfig:
    connection_mode: str = "tcp"  # "tcp" or "stdio"
    tcp_port: int = 7949
    tcp_host: str = "localhost"
    stdio_timeout: float = 30.0
    restart_on_crash: bool = True
    max_restart_attempts: int = 3
    debug_logging: bool = False
```

### 🔄 Medium Priority (Should Complete)

#### 6. Performance Optimization
**Buffering Strategy**:
- Current: Line buffered (`bufsize=1`)
- Investigate: Optimal buffer sizes for different response sizes
- Consider: Adaptive buffering based on response type

**Response Size Optimization**:
- Add result limiting parameters to prevent extremely large responses
- Implement pagination for search results
- Add response compression for large JSON payloads

#### 7. Enhanced Logging & Debugging
**Structured Logging**:
```python
logger.info("swift_service_request",
           method=method,
           params=params,
           mode=self.connection_mode,
           request_id=request_id)

logger.info("swift_service_response",
           method=method,
           response_size=len(response_data),
           duration_ms=duration,
           request_id=request_id)
```

**Debug Mode**:
- Capture and expose Swift stderr output
- Request/response logging
- Performance metrics collection

#### 8. Cross-Platform Compatibility
**Current Status**: macOS only tested
**Required Testing**: Linux compatibility
- Subprocess behavior differences
- Signal handling variations
- Path separator handling
- Process group management

### 🔄 Low Priority (Nice to Have)

#### 9. Protocol Enhancements
**Binary Protocol Option**:
- MessagePack instead of JSON for better performance
- Protocol versioning and negotiation

**Streaming Responses**:
- Large search results sent in chunks
- Progress reporting for long operations

#### 10. Monitoring & Metrics
**Operational Metrics**:
- Request count and latency
- Error rates by mode
- Process restart frequency
- Memory and CPU usage

**Health Endpoints**:
- Service status reporting
- Configuration validation
- Performance diagnostics

---

## Technical Deep Dive

### Protocol Specification

#### Line-Delimited JSON Protocol
Both TCP and STDIO modes use the same JSON-RPC format with line delimiters:

**Request Format**:
```json
{"id": "unique_id", "method": "method_name", "params": {"key": "value"}}
```

**Response Format**:
```json
{"id": "unique_id", "result": {"type": "response_type", "value": {...}}, "error": null}
```

**Error Response Format**:
```json
{"id": "unique_id", "result": null, "error": "error_message"}
```

#### Critical Protocol Rules
1. **Line Termination**: Every message MUST end with `\n`
2. **No Multi-line JSON**: Each message must be on a single line
3. **UTF-8 Encoding**: All text must be valid UTF-8
4. **Stdout Isolation**: Only protocol messages on stdout (STDIO mode)
5. **Stderr Separation**: All debug/error messages to stderr

### Buffer Management Strategy

#### Current Implementation
- **STDIO Mode**: Line buffered (`bufsize=1`)
- **TCP Mode**: Default socket buffering

#### Considerations for Large Responses
Large search results can generate JSON responses > 1MB. Current strategy:

1. **Line Buffering**: Ensures each JSON response is atomic
2. **No Size Limits**: Relies on OS pipe buffer expansion
3. **Memory Mapping**: Large responses stay in memory until processed

#### Potential Optimizations
```python
# Adaptive buffering based on expected response size
if method == "search_pattern" and "large_results" in params:
    # Use larger buffer for search operations
    buffer_size = 64 * 1024
else:
    buffer_size = 1  # Line buffered for responsiveness
```

### Signal Handling & Process Management

#### Current Implementation
**STDIO Mode**:
- Uses `process.terminate()` for graceful shutdown
- Falls back to `process.kill()` for force termination
- No process group management

**TCP Mode**:
- Uses process groups (`os.setpgrp()`)
- Signal handling with `os.killpg()`
- More robust cleanup for background processes

#### Required Improvements
```python
def _setup_signal_handlers(self):
    """Setup proper signal handling for clean shutdown"""
    import signal

    def signal_handler(signum, frame):
        logger.info(f"Received signal {signum}, shutting down...")
        asyncio.create_task(self.stop())

    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)
```

### Error Recovery Patterns

#### Process Crash Detection
```python
async def _monitor_process_health(self):
    """Monitor Swift process and restart if needed"""
    while self.swift_process:
        if self.swift_process.poll() is not None:
            # Process has died
            exit_code = self.swift_process.returncode
            logger.error(f"Swift process died with exit code {exit_code}")

            if self.restart_on_crash and self.restart_attempts < self.max_restart_attempts:
                await self._restart_process()
            else:
                raise ProcessCrashedError(f"Swift process crashed (exit code: {exit_code})")

        await asyncio.sleep(1)  # Check every second
```

#### Communication Timeout Handling
```python
async def send_request_with_timeout(self, method: str, params: Dict[str, Any], timeout: float = 30.0):
    """Send request with timeout to prevent hanging"""
    try:
        return await asyncio.wait_for(
            self.send_request(method, params),
            timeout=timeout
        )
    except asyncio.TimeoutError:
        logger.error(f"Request {method} timed out after {timeout}s")
        # Consider restarting the process if it's hung
        await self._restart_process()
        raise CommunicationError(f"Request timed out: {method}")
```

---

## Testing Strategy

### Unit Test Framework
**Required Test Structure**:
```
tests/
├── unit/
│   ├── test_swift_service_tcp.py
│   ├── test_swift_service_stdio.py
│   ├── test_mode_switching.py
│   └── test_error_handling.py
├── integration/
│   ├── test_large_responses.py
│   ├── test_concurrent_operations.py
│   └── test_process_lifecycle.py
├── performance/
│   ├── benchmark_tcp_vs_stdio.py
│   ├── test_memory_usage.py
│   └── test_response_limits.py
└── fixtures/
    ├── sample_responses.json
    └── test_projects/
```

### Critical Test Cases

#### 1. Mode Switching Tests
```python
def test_tcp_to_stdio_mode_switch():
    """Test switching from TCP to STDIO mode"""
    # Start with TCP mode
    service = SwiftService()
    service.connection_mode = "tcp"

    # Perform operation
    result1 = await service.send_request("is_available", {"projectName": "test"})

    # Switch to STDIO mode
    await service.stop()
    service.connection_mode = "stdio"
    await service.start()

    # Verify same operation works
    result2 = await service.send_request("is_available", {"projectName": "test"})

    assert result1 == result2
```

#### 2. Large Response Handling
```python
def test_large_search_results():
    """Test handling of large search responses that previously failed"""
    service = SwiftService()
    service.connection_mode = "stdio"
    await service.start()

    # This should work in STDIO mode but fail in TCP mode
    result = await service.send_request("search_pattern", {"pattern": "ViewController"})

    # Verify we get results without chunk errors
    assert "occurrences" in result["value"]
    assert len(result["value"]["occurrences"]) > 0
```

#### 3. Process Crash Recovery
```python
def test_swift_process_crash_recovery():
    """Test automatic recovery from Swift process crashes"""
    service = SwiftService()
    service.restart_on_crash = True
    await service.start()

    # Simulate process crash
    service.swift_process.kill()

    # Next request should trigger restart
    result = await service.send_request("is_available", {"projectName": "test"})

    # Should succeed after restart
    assert result["value"]["available"] == True
```

### Performance Benchmarking

#### Throughput Comparison
```python
async def benchmark_modes():
    """Compare TCP vs STDIO performance"""
    tcp_service = SwiftService()
    tcp_service.connection_mode = "tcp"

    stdio_service = SwiftService()
    stdio_service.connection_mode = "stdio"

    requests = [
        ("is_available", {"projectName": "test"}),
        ("search_pattern", {"pattern": "Test"}),
        # ... more test requests
    ]

    # Benchmark TCP mode
    tcp_times = []
    for method, params in requests:
        start = time.time()
        await tcp_service.send_request(method, params)
        tcp_times.append(time.time() - start)

    # Benchmark STDIO mode
    stdio_times = []
    for method, params in requests:
        start = time.time()
        await stdio_service.send_request(method, params)
        stdio_times.append(time.time() - start)

    # Compare results
    print(f"TCP avg: {sum(tcp_times)/len(tcp_times):.3f}s")
    print(f"STDIO avg: {sum(stdio_times)/len(stdio_times):.3f}s")
```

---

## Migration Guide

### Switching Between Modes

#### Environment Variable Method (Recommended)
```bash
# Use TCP mode (default)
export SWIFT_INDEX_CONNECTION_MODE=tcp

# Use STDIO mode
export SWIFT_INDEX_CONNECTION_MODE=stdio

# Run MCP server
python -m xcode_index_mcp.server
```

#### Programmatic Method
```python
from xcode_index_mcp.server import SwiftService

# Create service with specific mode
service = SwiftService()
service.connection_mode = "stdio"  # or "tcp"
```

### Deployment Considerations

#### Production Deployment
For production environments, consider:

1. **Default Mode**: Keep TCP as default for stability
2. **Feature Flag**: Use environment variable for gradual rollout
3. **Monitoring**: Implement mode-specific monitoring
4. **Fallback**: Plan TCP fallback if STDIO issues arise

#### Development Environment
For development, STDIO mode may be preferred:
- Easier debugging with direct process communication
- No port conflicts
- Better error visibility through stderr

### Backward Compatibility

#### Guaranteed Compatibility
- All existing TCP mode functionality preserved
- Default behavior unchanged (TCP mode)
- No breaking changes to API
- Existing configuration continues to work

#### Migration Timeline
1. **Phase 1**: STDIO mode available as opt-in feature
2. **Phase 2**: Comprehensive testing and validation
3. **Phase 3**: Consider making STDIO the default
4. **Phase 4**: Possible TCP mode deprecation (future consideration)

---

## Troubleshooting Guide

### Common Issues & Solutions

#### 1. "chunk exceed the limit" Errors
**Symptoms**: Error in TCP mode with large responses
**Solution**: Switch to STDIO mode
```bash
export SWIFT_INDEX_CONNECTION_MODE=stdio
```

#### 2. Swift Process Not Starting
**Symptoms**: Connection errors, timeout during startup

**Debug Steps**:
```bash
# Test Swift service directly
cd swift-service/.build/debug
./IndexStoreMCPService --stdio

# Should show:
# Starting IndexStore MCP Server in STDIO mode...
# StdioServer started, listening on stdin...
```

**Common Causes**:
- Binary not built: Run `swift build` in swift-service directory
- Path issues: Verify working directory is correct
- Permissions: Ensure executable permissions on binary

#### 3. JSON Parsing Errors
**Symptoms**: "Expecting value: line 1 column 1" errors

**Debug Steps**:
```python
# Check what's actually being received
response_line = self.swift_process.stdout.readline()
print(f"Raw response: {repr(response_line)}")
```

**Common Causes**:
- Debug output contaminating stdout (should be fixed)
- Swift process writing non-JSON to stdout
- Line termination issues

#### 4. Process Hanging or Deadlock
**Symptoms**: Requests never complete, process becomes unresponsive

**Debug Steps**:
```bash
# Check process status
ps aux | grep IndexStoreMCPService

# Check open file descriptors
lsof -p <process_id>

# Monitor communication
strace -p <process_id> -e read,write
```

**Common Causes**:
- Buffer deadlock (stdin buffer full, stdout not being read)
- Process waiting for input when pipe is closed
- Signal handling issues

#### 5. Mode Detection Issues
**Symptoms**: Wrong mode being used despite environment variable

**Debug Steps**:
```python
import os
print(f"SWIFT_INDEX_CONNECTION_MODE = {os.environ.get('SWIFT_INDEX_CONNECTION_MODE', 'NOT_SET')}")

from xcode_index_mcp.server import swift_service
print(f"Actual mode: {swift_service.connection_mode}")
```

### Debug Techniques

#### 1. Enable Verbose Logging
```python
import logging
logging.basicConfig(level=logging.DEBUG)

# Or specifically for the Swift service
logger = logging.getLogger('xcode_index_mcp.server')
logger.setLevel(logging.DEBUG)
```

#### 2. Monitor Process Communication
```bash
# Monitor subprocess communication
sudo dtrace -n 'syscall::write:entry /pid == <swift_process_pid>/ { printf("%s", copyinstr(arg1, arg2)); }'

# Monitor file descriptor usage
watch -n 1 'lsof -p <process_id> | grep pipe'
```

#### 3. Capture Swift stderr
```python
# Modify Python code to capture and log stderr
stderr_output = self.swift_process.stderr.read()
if stderr_output:
    logger.debug(f"Swift stderr: {stderr_output}")
```

### Log Analysis

#### Successful STDIO Request Pattern
```
INFO - Starting Swift service in stdio mode
DEBUG - Sending STDIO request: {"id": "...", "method": "...", "params": {...}}
DEBUG - Received STDIO response: {"result": {...}, "id": "..."}
INFO - Request completed successfully
```

#### Failed Request Pattern
```
INFO - Starting Swift service in stdio mode
DEBUG - Sending STDIO request: {"id": "...", "method": "...", "params": {...}}
ERROR - Swift service closed stdout unexpectedly
ERROR - Swift service error: Failed to decode Swift service response
```

---

## Future Enhancements

### Near-Term Improvements (Next 2-4 weeks)

#### 1. Async STDIO Implementation
Replace blocking `readline()` with proper async handling:
```python
async def _create_async_subprocess(self):
    """Create subprocess with async I/O handling"""
    return await asyncio.create_subprocess_exec(
        "./IndexStoreMCPService", "--stdio",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=swift_executable_dir
    )

async def _send_stdio_request(self, request_json: str) -> dict:
    """Send request via async subprocess communication"""
    self.swift_process.stdin.write((request_json + '\n').encode())
    await self.swift_process.stdin.drain()

    response_bytes = await self.swift_process.stdout.readline()
    return json.loads(response_bytes.decode())
```

#### 2. Configuration System
```python
# config.py
@dataclass
class SwiftIndexConfig:
    # Connection settings
    connection_mode: str = "tcp"
    tcp_port: int = 7949
    tcp_host: str = "localhost"

    # STDIO settings
    stdio_timeout: float = 30.0
    stdio_buffer_size: int = 1

    # Process management
    restart_on_crash: bool = True
    max_restart_attempts: int = 3
    restart_delay: float = 1.0

    # Performance
    enable_request_logging: bool = False
    enable_performance_metrics: bool = False

    @classmethod
    def from_env(cls) -> 'SwiftIndexConfig':
        """Load configuration from environment variables"""
        return cls(
            connection_mode=os.environ.get("SWIFT_INDEX_CONNECTION_MODE", "tcp"),
            tcp_port=int(os.environ.get("SWIFT_INDEX_TCP_PORT", "7949")),
            stdio_timeout=float(os.environ.get("SWIFT_INDEX_STDIO_TIMEOUT", "30.0")),
            # ... etc
        )
```

#### 3. Health Check System
```python
async def health_check(self) -> dict:
    """Perform health check on Swift service"""
    try:
        # Send simple ping request
        start_time = time.time()
        result = await self.send_request("is_available", {"projectName": "test"})
        response_time = time.time() - start_time

        return {
            "status": "healthy",
            "mode": self.connection_mode,
            "response_time_ms": response_time * 1000,
            "process_pid": self.swift_process.pid if self.swift_process else None,
            "uptime_seconds": time.time() - self.start_time
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "error": str(e),
            "mode": self.connection_mode
        }
```

### Medium-Term Enhancements (1-3 months)

#### 1. Result Pagination
Add pagination support to handle large search results gracefully:

**Swift Side**:
```swift
struct PaginatedSearchRequest {
    let pattern: String
    let options: [String]
    let limit: Int?        // Max results per page
    let offset: Int?       // Starting offset
}

struct PaginatedSearchResponse {
    let occurrences: [CodableOccurrence]
    let totalCount: Int    // Total matches found
    let hasMore: Bool      // More results available
    let nextOffset: Int?   // Offset for next page
}
```

**Python Side**:
```python
async def search_pattern_paginated(self, pattern: str, limit: int = 100, offset: int = 0):
    """Search with pagination support"""
    params = {
        "pattern": pattern,
        "limit": str(limit),
        "offset": str(offset)
    }
    return await self.send_request("search_pattern_paginated", params)

async def search_pattern_all(self, pattern: str, page_size: int = 100):
    """Get all results using pagination"""
    all_results = []
    offset = 0

    while True:
        page = await self.search_pattern_paginated(pattern, page_size, offset)
        all_results.extend(page["value"]["occurrences"])

        if not page["value"]["hasMore"]:
            break

        offset += page_size

    return all_results
```

#### 2. Response Compression
For very large responses, implement compression:

**Swift Side**:
```swift
import Compression

func compressResponse(_ jsonData: Data) -> Data? {
    return try? (jsonData as NSData).compressed(using: .lzfse)
}
```

**Python Side**:
```python
import gzip
import json

def handle_compressed_response(self, response_line: str) -> dict:
    """Handle potentially compressed responses"""
    if response_line.startswith("GZIP:"):
        # Decompress the response
        compressed_data = base64.b64decode(response_line[5:])
        json_data = gzip.decompress(compressed_data)
        return json.loads(json_data.decode())
    else:
        # Standard JSON response
        return json.loads(response_line)
```

#### 3. Connection Pooling (TCP Mode)
For high-throughput scenarios, implement connection pooling:

```python
class TCPConnectionPool:
    def __init__(self, host: str, port: int, pool_size: int = 5):
        self.host = host
        self.port = port
        self.pool_size = pool_size
        self.connections: List[Tuple[StreamReader, StreamWriter]] = []
        self.lock = asyncio.Lock()

    async def get_connection(self) -> Tuple[StreamReader, StreamWriter]:
        async with self.lock:
            if self.connections:
                return self.connections.pop()
            else:
                return await asyncio.open_connection(self.host, self.port)

    async def return_connection(self, reader: StreamReader, writer: StreamWriter):
        async with self.lock:
            if len(self.connections) < self.pool_size:
                self.connections.append((reader, writer))
            else:
                writer.close()
                await writer.wait_closed()
```

### Long-Term Vision (3-6 months)

#### 1. Binary Protocol Support
Move beyond JSON for better performance:

**Protocol Buffer Definition**:
```protobuf
syntax = "proto3";

message IndexRequest {
  string id = 1;
  string method = 2;
  map<string, string> params = 3;
}

message IndexResponse {
  string id = 1;
  oneof result {
    StatusResponse status = 2;
    SymbolResponse symbols = 3;
    SearchResponse search = 4;
  }
  string error = 5;
}
```

#### 2. Streaming Search Results
For very large search operations:

```swift
// Swift side - streaming response
func streamSearchResults(pattern: String) -> AsyncSequence<CodableOccurrence> {
    // Return async sequence that yields results as they're found
}
```

```python
# Python side - async generator
async def search_pattern_stream(self, pattern: str) -> AsyncGenerator[dict, None]:
    """Stream search results as they become available"""
    async for result in self._stream_request("search_pattern_stream", {"pattern": pattern}):
        yield result
```

#### 3. Multi-Project Support
Support multiple Xcode projects simultaneously:

```python
class MultiProjectSwiftService:
    def __init__(self):
        self.project_services: Dict[str, SwiftService] = {}

    async def get_service_for_project(self, project_name: str) -> SwiftService:
        """Get or create service instance for specific project"""
        if project_name not in self.project_services:
            service = SwiftService()
            await service.load_project(project_name)
            self.project_services[project_name] = service
        return self.project_services[project_name]
```

---

## Conclusion

The STDIO integration represents a significant improvement to the Swift-Index MCP server architecture. The core implementation is complete and functional, solving the immediate problem of large response handling while maintaining full backward compatibility.

### Key Achievements
- ✅ Eliminated buffer limit errors that plagued TCP mode
- ✅ Simplified communication architecture
- ✅ Maintained backward compatibility
- ✅ Improved error handling and debugging
- ✅ Aligned with MCP best practices

### Success Metrics
The implementation is successful if:
1. **Functional**: Both TCP and STDIO modes work for all operations
2. **Reliable**: No more "chunk exceed limit" errors
3. **Maintainable**: Clean code with proper separation of concerns
4. **Performant**: STDIO mode performs as well or better than TCP for large responses
5. **Compatible**: Existing integrations continue to work without changes

### Next Steps Priority
1. **Complete the test suite** (blocking for production use)
2. **Implement async STDIO handling** (important for performance)
3. **Add comprehensive error recovery** (critical for reliability)
4. **Create monitoring and health checks** (essential for operations)

The foundation is solid, and the remaining work is primarily about hardening the implementation for production use and adding operational excellence features.

---

**Document Version**: 1.0
**Last Updated**: 2025-09-22
**Status**: Core Implementation Complete, Testing & Hardening Required