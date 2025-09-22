# Xcode Index MCP

Gives AI agents (Goose, Cursor, Claude Code) access to your iOS/macOS project index through the Model Control Protocol (MCP) and IndexStoreDB. This provides exhaustive lists of function call sites to help your agent with refactoring and code navigation.

## Example prompt

"Remove `myParameter` from the initializer on line 48 of `MyViewController.swift`. Use the Xcode Index MCP to ensure all references are updated."

## Prerequisites

- **Xcode** (required for IndexStoreDB access)
- **Python 3.8+** with `uv` package manager
- **A compiled iOS/macOS project** (the service reads Xcode's compiled index data)

## Installation

1. **Install `uv` and dependencies**
    ```bash
    brew install uv
    cd <PROJECT_PATH>  # Replace with your actual path to this repository
    uv sync
    ```

2. **Build the Swift service**

    **For development (debug build):**
    ```bash
    cd swift-service
    swift build
    ```

    **For production (optimized release build):**
    ```bash
    cd swift-service
    swift build -c release
    ```

    Or use the Makefile:
    ```bash
    make service        # Debug build
    make release        # Release build (recommended for production)
    ```

## Connection Modes

The service supports two communication modes:

### TCP Mode (Default)
- **Benefits**: Traditional network-based communication
- **Use case**: Standard setups, compatible with existing configurations
- **Port**: 7949 (configurable)

### STDIO Mode (Recommended)
- **Benefits**: Better handling of large responses, simpler architecture, no network configuration
- **Use case**: Large codebases, avoiding "chunk exceed limit" errors
- **Configuration**: Set `SWIFT_INDEX_CONNECTION_MODE=stdio`

## Agent Configuration

### Goose

Go to settings and add a custom extension. In the modal that pops up, under the `command` field, add this line:

**TCP Mode (Default):**
```bash
uv run <PROJECT_PATH>/.venv/bin/xcode-index-mcp
```

**STDIO Mode (Recommended):**
```bash
SWIFT_INDEX_CONNECTION_MODE=stdio uv run <PROJECT_PATH>/.venv/bin/xcode-index-mcp
```

**With Custom Derived Data Path (Optional):**
```bash
SWIFT_INDEX_CONNECTION_MODE=stdio XCODE_DERIVED_DATA_PATH=/custom/path/to/DerivedData uv run <PROJECT_PATH>/.venv/bin/xcode-index-mcp
```

*Note: Replace `<PROJECT_PATH>` with the actual path to this repository on your system.*

<img src="goose-config-screenshot.png" width="400">

### Cursor

Go to `Settings > MCP > Add new global MCP server`. Update your `mcp.json` configuration:

**Basic Configuration (TCP Mode):**
```json
{
    "mcpServers": {
        "swift-index": {
            "command": "uv",
            "args": ["run", "<PROJECT_PATH>/.venv/bin/xcode-index-mcp"]
        }
    }
}
```

**STDIO Mode (Recommended):**
```json
{
    "mcpServers": {
        "swift-index": {
            "command": "uv",
            "args": ["run", "<PROJECT_PATH>/.venv/bin/xcode-index-mcp"],
            "env": {
                "SWIFT_INDEX_CONNECTION_MODE": "stdio"
            }
        }
    }
}
```

**With Custom Derived Data Path (Optional):**
```json
{
    "mcpServers": {
        "swift-index": {
            "command": "uv",
            "args": ["run", "<PROJECT_PATH>/.venv/bin/xcode-index-mcp"],
            "env": {
                "SWIFT_INDEX_CONNECTION_MODE": "stdio",
                "XCODE_DERIVED_DATA_PATH": "/custom/path/to/DerivedData"
            }
        }
    }
}
```

### Claude Code

Create or update your `.mcp.json` configuration file:

**Basic Configuration (STDIO Mode - Recommended):**
```json
{
    "swift-index": {
        "command": "uv",
        "args": ["run", "<PROJECT_PATH>/.venv/bin/xcode-index-mcp"],
        "env": {
            "SWIFT_INDEX_CONNECTION_MODE": "stdio"
        }
    }
}
```

**With Custom Derived Data Path (Optional):**
```json
{
    "swift-index": {
        "command": "uv",
        "args": ["run", "<PROJECT_PATH>/.venv/bin/xcode-index-mcp"],
        "env": {
            "SWIFT_INDEX_CONNECTION_MODE": "stdio",
            "XCODE_DERIVED_DATA_PATH": "/custom/path/to/DerivedData"
        }
    }
}
```

**Note:** The `XCODE_DERIVED_DATA_PATH` is **optional**. By default, the service automatically uses the standard Xcode Derived Data location (`~/Library/Developer/Xcode/DerivedData`). Only set this if you use a custom Derived Data location.

## Project Configuration

Update your project's AI agent configuration to use the MCP service effectively:

### For Goose (`.gooseHints`)
```text
Use tool `swift-index` if available. Use project name <YOUR_PROJECT_NAME>.
The tool can locate call sites of functions, and function definitions from call sites.
If you need a filepath to make a request, use `rg` to find the file and `rg -n` to find the line number.
Use the absolute path when requesting symbols from a file.
```

### For Cursor (`cursorRules`)
```text
Use MCP tool `swift-index` when working with Swift/iOS/macOS projects.
Project name: <YOUR_PROJECT_NAME>
The tool provides:
- Function call site discovery
- Symbol definitions and references
- Code navigation and refactoring support
Always use absolute file paths when querying symbols.
```

### For Claude Code (`CLAUDE.md`)
The service includes built-in instructions for Claude Code. You can also add project-specific guidance:
```markdown
## Swift Index MCP Usage
- Project name: <YOUR_PROJECT_NAME>
- Use absolute file paths for symbol queries
- Available tools: load_index, symbol_occurrences, get_occurrences, search_pattern
```

**Note:** Replace `<YOUR_PROJECT_NAME>` with your actual project name as it appears in Xcode's Derived Data folder.

## Environment Variables

All configuration options can be customized via environment variables:

| Variable | Description | Default | Required |
|----------|-------------|---------|----------|
| `SWIFT_INDEX_CONNECTION_MODE` | Communication mode (`tcp` or `stdio`) | `tcp` | No |
| `XCODE_DERIVED_DATA_PATH` | Custom Derived Data location | `~/Library/Developer/Xcode/DerivedData` | **No** |
| `SWIFT_INDEX_TCP_PORT` | TCP port (TCP mode only) | `7949` | No |
| `SWIFT_INDEX_TCP_HOST` | TCP host (TCP mode only) | `localhost` | No |
| `SWIFT_INDEX_RESTART_ON_CRASH` | Enable automatic restart on crashes | `true` | No |
| `SWIFT_INDEX_MAX_RESTART_ATTEMPTS` | Maximum restart attempts | `3` | No |
| `SWIFT_INDEX_LOG_LEVEL` | Logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`) | `INFO` | No |
| `SWIFT_INDEX_ENABLE_DEBUG_LOGGING` | Enable detailed debug logging | `false` | No |

**Key Points:**
- **`XCODE_DERIVED_DATA_PATH` is optional** - the service automatically finds projects in the default Xcode location
- STDIO mode is recommended for large codebases to avoid buffer limitations
- Debug logging should only be enabled during troubleshooting due to performance impact

## Testing

### Swift Service Tests
```bash
cd swift-service
swift test
```

### Full Integration Tests
```bash
make test  # Builds service and runs all tests
```

### Manual Testing
```bash
python test_mcp.py  # Test MCP integration
```

## Performance Considerations

### Debug vs Release Builds
- **Debug builds** (`swift build`): Include debug symbols, slower execution
- **Release builds** (`swift build -c release`): Optimized for performance, recommended for production

### Binary Locations
- Debug: `swift-service/.build/debug/IndexStoreMCPService`
- Release: `swift-service/.build/release/IndexStoreMCPService`

### When to Use Release Builds
- Large codebases (>10k files)
- Frequent MCP queries
- Production AI agent deployments

## How it works

The tool consists of two main components:

1. **Python MCP Server** (`src/` directory): Handles MCP protocol communication with AI agents
2. **Swift Service** (`swift-service/` directory): Interfaces with Xcode's index using Apple's `IndexStoreDB` package

### Architecture Flow

```
AI Agent (Goose/Cursor/Claude Code)
            ↓ MCP Protocol
    Python MCP Server
            ↓ TCP/STDIO
    Swift IndexStoreDB Service
            ↓ IndexStoreDB API
    Xcode Derived Data Index
```

When an AI agent calls `load_index`, the Swift service searches the Derived Data directory for the specified project. Once found, it loads the project's compiled index. Subsequent queries are processed through a subset of methods from [IndexStoreDB](https://github.com/swiftlang/indexstore-db/blob/main/Sources/IndexStoreDB/IndexStoreDB.swift).

### Index Location Discovery

The service automatically searches for projects in:
1. **Default Location**: `~/Library/Developer/Xcode/DerivedData/<ProjectName>/Index/DataStore`
2. **Custom Location** (if `XCODE_DERIVED_DATA_PATH` is set): `<CUSTOM_PATH>/<ProjectName>/Index/DataStore`

## Verification & Troubleshooting

### Quick Installation Check
```bash
# Build and install with configuration output
make install

# Test the service manually
python test_mcp.py
```

### Common Issues

**"Store path not found for project"**
- Ensure your project has been built in Xcode (the index is created during compilation)
- Check that the project name matches exactly as it appears in Derived Data
- Verify Derived Data location: `defaults read com.apple.dt.Xcode IDECustomDerivedDataLocation`

**"Command not found: swift"**
- Install Xcode and Xcode Command Line Tools
- Run: `xcode-select --install`

**"Failed to start Swift process"**
- Check Swift service builds correctly: `cd swift-service && swift build`
- Verify binary exists: `ls swift-service/.build/debug/IndexStoreMCPService`

**Buffer/Chunk Limit Errors**
- Switch to STDIO mode: `SWIFT_INDEX_CONNECTION_MODE=stdio`
- Use release builds for better performance: `make release`

### Debug Mode
Enable detailed logging for troubleshooting:
```bash
SWIFT_INDEX_ENABLE_DEBUG_LOGGING=true SWIFT_INDEX_LOG_LEVEL=DEBUG uv run <PROJECT_PATH>/.venv/bin/xcode-index-mcp
```

## Quick Start Summary

1. **Install**: `brew install uv && uv sync`
2. **Build**: `make release` (or `make install` for everything)
3. **Configure AI Agent**: Use STDIO mode with generated paths from `make install`
4. **Test**: Load your project index and start querying symbols

For detailed configuration examples, see the [Agent Configuration](#agent-configuration) section above.
