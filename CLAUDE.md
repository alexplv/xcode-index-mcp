# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is an Xcode Index MCP (Model Control Protocol) server that provides AI agents (Goose, Cursor) access to Xcode project indices via IndexStoreDB. The system enables precise code navigation, symbol lookup, and refactoring by exposing Xcode's compiled index data through MCP tools.

## Architecture

The project consists of two main components:

1. **Python MCP Server** (`src/xcode_index_mcp/`): FastMCP-based server that handles MCP protocol communication with AI agents
2. **Swift Service** (`swift-service/`): TCP server that interfaces with Apple's IndexStoreDB to query Xcode project indices

The Python server communicates with the Swift service over TCP (port 7949) to query symbol information, occurrences, and perform pattern searches.

## Development Commands

### Make Commands
```bash
make service       # Build Swift service and show MCP service path
make test          # Build service and run all tests  
make clean         # Clean Swift build artifacts
```

### Setup
```bash
# Install Python dependencies
uv sync

# Build Swift service (requires Xcode)
cd swift-service
swift build

# Or use the convenient Makefile command
make service
```

### Testing
```bash
# Run Swift tests
cd swift-service
swift test

# Test the complete MCP integration
python test_mcp.py

# Or use make commands
make test          # Build service and run all tests
make clean         # Clean Swift build artifacts
```

### Running the Service
```bash
# Start Swift service manually (for debugging)
cd swift-service
.build/debug/IndexStoreMCPService

# Run MCP server (normally called by AI agents)
uv run xcode-index-mcp

# Use custom Derived Data path
XCODE_DERIVED_DATA_PATH="/path/to/custom/deriveddata" uv run xcode-index-mcp
```

## Core MCP Tools

The system provides these MCP tools for AI agents:

1. **load_index(projectName)**: Loads the IndexStore for a specific project from Derived Data
2. **symbol_occurrences(filePath, lineNumber)**: Gets symbols at a specific file location  
3. **get_occurrences(usr, roles)**: Finds all occurrences of a symbol by USR (Unified Symbol Resolution)
4. **search_pattern(pattern, options)**: Searches for symbols matching a pattern with various options

## Key Files

- `swift-service/Sources/Index/SymbolProvider.swift`: Core protocol and implementation for symbol querying
- `swift-service/Sources/TCPServer.swift`: TCP server handling MCP requests from Python layer
- `src/xcode_index_mcp/server.py`: Python MCP server with tool definitions and Swift service communication
- `swift-service/Sources/Index/IndexReader.swift`: Interface to IndexStoreDB for index operations

## Common Development Patterns

### Symbol Resolution Workflow
1. Use `search_pattern` to find USR for a symbol by name
2. Use `get_occurrences` with the USR to find all references and definitions
3. Use `symbol_occurrences` when you have a specific file location to query

### Project Index Location
The system searches for project indices in:
- Default: `~/Xcode-DerivedData/<ProjectName>/Index/DataStore`  
- Custom: Set via `XCODE_DERIVED_DATA_PATH` environment variable

### MCP Configuration with Custom Path
Set the environment variable in your MCP server configuration:
```json
"swift-index": {
  "command": "uv",
  "args": ["run", "/path/to/xcode-index-mcp"],
  "env": {
    "XCODE_DERIVED_DATA_PATH": "/Users/username/Library/Developer/Xcode/DerivedData"
  }
}
```

### Error Handling
- Swift service errors are propagated through MCP error responses
- Connection failures trigger automatic Swift service restart
- Index loading can take 30+ seconds for large projects

## Testing Notes

- Use absolute file paths when calling MCP tools
- IndexStoreDB requires compiled Xcode projects (run build first)
- Swift service maintains TCP connection and index in memory for performance
- Port 7949 must be available for Swift service communication