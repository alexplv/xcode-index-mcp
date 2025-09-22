.PHONY: service release clean test install

# Build Swift service (debug) and return MCP service path
service:
	@echo "Building Swift service (debug)..."
	@cd swift-service && swift build
	@echo "Swift service built successfully"
	@echo "Debug binary: $(PWD)/swift-service/.build/debug/IndexStoreMCPService"
	@echo "MCP service path: $(PWD)/.venv/bin/xcode-index-mcp"

# Build Swift service (release/optimized)
release:
	@echo "Building Swift service (release/optimized)..."
	@cd swift-service && swift build -c release
	@echo "Swift service built successfully (optimized)"
	@echo "Release binary: $(PWD)/swift-service/.build/release/IndexStoreMCPService"
	@echo "MCP service path: $(PWD)/.venv/bin/xcode-index-mcp"

# Install and show configuration
install: release
	@echo ""
	@echo "=== Installation Complete ==="
	@echo "MCP Service Path: $(PWD)/.venv/bin/xcode-index-mcp"
	@echo ""
	@echo "=== Configuration Examples ==="
	@echo "Basic (STDIO mode):"
	@echo "  SWIFT_INDEX_CONNECTION_MODE=stdio uv run $(PWD)/.venv/bin/xcode-index-mcp"
	@echo ""
	@echo "JSON Config (for Cursor/Claude Code):"
	@echo '  "swift-index": {'
	@echo '    "command": "uv",'
	@echo '    "args": ["run", "$(PWD)/.venv/bin/xcode-index-mcp"],'
	@echo '    "env": { "SWIFT_INDEX_CONNECTION_MODE": "stdio" }'
	@echo '  }'

# Clean build artifacts
clean:
	@echo "Cleaning Swift build artifacts..."
	@cd swift-service && swift package clean
	@echo "Clean complete"

# Build and test
test: service
	@echo "Running Swift tests..."
	@cd swift-service && swift test
	@echo "Running MCP integration test..."
	@python test_mcp.py