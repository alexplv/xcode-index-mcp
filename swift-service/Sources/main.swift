import Foundation

// MARK: - Main

let arguments = CommandLine.arguments
let useStdio = arguments.contains("--stdio")

if useStdio {
    // Write startup message to stderr to avoid interfering with stdio protocol
    fputs("Starting IndexStore MCP Server in STDIO mode...\n", stderr)
    fflush(stderr)

    let server = StdioServer()
    server.start()
} else {
    // Default to TCP mode for backwards compatibility
    fputs("Starting IndexStore MCP Server in TCP mode on port 7949...\n", stderr)
    fflush(stderr)

    let server = TCPServer(port: 7949)
    server.start()
}