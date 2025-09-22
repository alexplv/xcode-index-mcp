import Foundation
import IndexStoreDB

// MARK: - STDIO-based MCP Server for Swift Index Store
// This server communicates via stdin/stdout instead of TCP, which better handles large responses

class StdioServer {
    private let symbolProvider: SymbolProvider

    init(symbolProvider: SymbolProvider = RealSymbolProvider()) {
        self.symbolProvider = symbolProvider
    }

    func start() {
        // Write startup message to stderr (not stdout to avoid interfering with protocol)
        fputs("StdioServer started, listening on stdin...\n", stderr)
        fflush(stderr)

        // Process requests line by line from stdin
        while let line = readLine() {
            processRequest(line)
        }
    }

    private func processRequest(_ line: String) {
        guard let data = line.data(using: .utf8) else {
            sendErrorResponse(id: "unknown", message: "Invalid UTF-8 encoding")
            return
        }

        do {
            let request = try JSONDecoder().decode(MCPRequest.self, from: data)
            let response = handleRequest(request)
            sendResponse(response)
        } catch {
            sendErrorResponse(id: "unknown", message: "Failed to decode JSON request: \(error.localizedDescription)")
        }
    }

    private func sendResponse(_ response: MCPResponse) {
        do {
            let encoder = JSONEncoder()
            // Don't use pretty printing for protocol efficiency
            let responseData = try encoder.encode(response)

            if let responseString = String(data: responseData, encoding: .utf8) {
                print(responseString)
                fflush(stdout)
            } else {
                sendErrorResponse(id: response.id, message: "Failed to encode response as UTF-8")
            }
        } catch {
            sendErrorResponse(id: response.id, message: "Failed to encode response: \(error.localizedDescription)")
        }
    }

    private func sendErrorResponse(id: String, message: String) {
        let errorResponse = MCPResponse(
            id: id,
            result: .status(ServiceStatus(available: false, error: message)),
            error: message
        )

        // Try to send error response, but don't recurse if this fails
        if let responseData = try? JSONEncoder().encode(errorResponse),
           let responseString = String(data: responseData, encoding: .utf8) {
            print(responseString)
            fflush(stdout)
        } else {
            // Last resort: send minimal error to stderr
            fputs("Failed to send error response: \(message)\n", stderr)
            fflush(stderr)
        }
    }

    // Reuse the same request handling logic as TCPServer
    func handleRequest(_ request: MCPRequest) -> MCPResponse {
        fputs("Received request: \(request.method)\n", stderr)
        fflush(stderr)

        switch request.method {
        case "is_available":
            guard let projectName = request.params["projectName"] else {
                return MCPResponse(
                    id: request.id,
                    result: .status(ServiceStatus(available: false, error: "Missing projectName parameter")),
                    error: "Missing projectName parameter"
                )
            }
            let status = symbolProvider.isAvailable(projectName: projectName)
            return MCPResponse(id: request.id, result: .status(status), error: status.error)

        case "symbol_occurrences":
            guard let filePath = request.params["filePath"],
                  let lineNumberStr = request.params["lineNumber"],
                  let lineNumber = Int(lineNumberStr) else {
                return MCPResponse(
                    id: request.id,
                    result: .symbols(SymbolOccurrences(symbols: [], location: "")),
                    error: "Missing or invalid parameters"
                )
            }
            let result = symbolProvider.symbolOccurrences(filePath: filePath, lineNumber: lineNumber)
            if let error = result.error {
                return MCPResponse(
                    id: request.id,
                    result: .symbols(result),
                    error: error
                )
            }
            return MCPResponse(id: request.id, result: .symbols(result), error: nil)

        case "get_occurrences":
            guard let usr = request.params["usr"],
                  let rolesStr = request.params["roles"] else {
                return MCPResponse(
                    id: request.id,
                    result: .occurrences(OccurrenceResults(occurrences: [], usr: "", roles: [])),
                    error: "Missing parameters"
                )
            }
            let roles = rolesStr.components(separatedBy: ",")
            let result = symbolProvider.getOccurrences(usr: usr, roles: roles)
            return MCPResponse(id: request.id, result: .occurrences(result), error: nil)

        case "search_pattern":
            guard let pattern = request.params["pattern"] else {
                return MCPResponse(
                    id: request.id,
                    result: .patternSearch(PatternSearchResults(occurrences: [], pattern: "", searchOptions: [])),
                    error: "Missing pattern parameter"
                )
            }
            let optionsStr = request.params["options"] ?? ""
            let options = optionsStr.isEmpty ? [] : optionsStr.components(separatedBy: ",")
            let result = symbolProvider.findCanonicalOccurrences(pattern: pattern, options: options)

            // Log result size to stderr for debugging
            fputs("Search pattern '\(pattern)' returned \(result.occurrences.count) results\n", stderr)
            fflush(stderr)

            return MCPResponse(id: request.id, result: .patternSearch(result), error: nil)

        default:
            return MCPResponse(
                id: request.id,
                result: .status(ServiceStatus(available: false, error: "Unknown method")),
                error: "Unknown method"
            )
        }
    }
}