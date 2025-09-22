import asyncio
import json
import logging
from logging.handlers import TimedRotatingFileHandler
import subprocess
from typing import Dict, List, Optional, Any, Union
from mcp.server.fastmcp import FastMCP
from mcp.shared.exceptions import McpError
from mcp.types import ErrorData, INTERNAL_ERROR, INVALID_PARAMS
import os
import signal
import atexit

from .exceptions import (
    SwiftServiceError,
    ProcessCrashedError,
    ProcessStartupError,
    CommunicationError,
    ProcessTimeoutError,
    JSONDecodeError,
    SwiftIndexError,
    ProcessRestartLimitExceededError,
    wrap_subprocess_error,
    wrap_json_error,
    is_recoverable_error,
    get_error_severity
)
from .config import SwiftIndexConfig, load_config
from .logging import create_logger, request_logging, StructuredLogger

mcp = FastMCP("xcode-index-mcp", instructions="""
This tool helps you browse and search through Xcode's project index store, which contains information about symbols in your codebase.

It only works on Xcode projects by loading an index file produced by Xcode in the Derived Data folder.

Use `load_index` with the project name to load the store. Ask if you do not know the project name.

When making changes to a symbol, e.g. a function definition, use search_pattern to get the USR ("Unified Symbol Resolution" - a unique identifier) for the symbol. Then use get_occurrances to find references. This will give you file paths and line numbers for each reference.

When requesting symbols from a file use the absoulute path.
     
Example prompt: Show me where "myFunction" is used in my Xcode project.
1. Use search_pattern to find the USR for "myFunction".
2. Use get_occurrences with the USR to find all references to "myFunction" in your codebase.
              
Example prompt: Show me where "myFunction", on line 45 of `source/myClass.swift` is used.
1. Use symbol_occurrences with the filepath and line number to get the USR for "myFunction".
2. Use get_occurrences with the USR to find all references to "myFunction" in your codebase.
              
Example prompt: Remove/rename/reorder/refactor myParameter in myFunction.
1. Use search_pattern to find the USR for "myFunction".
2. Use get_occurrences with the USR to find all references to "myFunction" and the definition. 
3. Remove/refactor the parameter from the definition and all references.
              
Example prompt: refactor the initializer of myClass.
1. Use search_pattern to find the USR for "myClass".
2. Use get_occurrences with the USR to find the definition of "myClass".
3. Use rg -n to search for the initializer in the class's filepath
4. Use symbol_occurrences with the filepath and line number to get the USR for the initializer.
5. Use get_occurrences with the USR to find all references to the initializer.
6. Refactor the intializer in the class and all references.
              
Example prompt: Refactor myProperty in myClass.
1. Use search_pattern to find filepath for "myClass".
2. Use `rg -n` to search for the property in the class's filepath
3. Use symbol_occurrences with the filepath and line number to get the USR for the property.
4. Use get_occurrences with the USR to find all references to the property.
5. Refactor the property in the class and all references.
""")

# Log directory and file setup
log_dir = os.path.join(os.path.expanduser("~"), ".local", "state", "goose", "logs", "mcps")
os.makedirs(log_dir, exist_ok=True)
log_file = os.path.join(log_dir, "xcode_index_mcp.log")

class SwiftService:
    _instance = None
    _initialized = False

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(SwiftService, cls).__new__(cls)
        return cls._instance

    def __init__(self, config: Optional[SwiftIndexConfig] = None):
        logger.info("Initialized Swift service object. Not loaded yet.")
        if not SwiftService._initialized:
            # Load configuration
            self.config = config or load_config()

            # Create structured logger
            self.structured_logger = create_logger("swift_service", self.config)
            self.structured_logger.info(f"Using configuration: {self.config}")

            # Connection settings
            self.connection_mode = self.config.connection_mode
            self.host = self.config.tcp_host
            self.port = self.config.tcp_port

            # Restart configuration
            self.max_restart_attempts = self.config.max_restart_attempts
            self.restart_delay = self.config.restart_delay
            self.restart_on_crash = self.config.restart_on_crash

            # Process management state
            self.restart_count = 0
            self.last_restart_time = 0.0
            self.process_start_time = 0.0

            if self.connection_mode == "stdio":
                logger.info("Using STDIO connection mode")
                # For stdio mode, we don't need TCP connection variables
                self.swift_process: Optional[subprocess.Popen] = None
            else:
                logger.info("Using TCP connection mode")
                # TCP mode variables
                self.reader: Optional[asyncio.StreamReader] = None
                self.writer: Optional[asyncio.StreamWriter] = None
                self.swift_process: Optional[subprocess.Popen] = None

            SwiftService._initialized = True
            # Register cleanup on Python process exit
            atexit.register(self._cleanup)

    def _cleanup(self):
        """Cleanup method that runs when Python process exits"""
        logger.info("Running Swift service cleanup on process exit")
        if self.swift_process:
            try:
                if self.connection_mode == "stdio":
                    # For stdio mode with async subprocess, use sync termination
                    # (atexit cleanup can't use async operations)
                    self.swift_process.terminate()
                    # For async subprocess, we can't use wait() directly in sync context
                    # Just terminate and let the OS clean up if needed
                    import time
                    time.sleep(0.5)  # Give process time to terminate
                    try:
                        # Try kill if still running
                        if self.swift_process.returncode is None:
                            self.swift_process.kill()
                    except:
                        pass
                else:
                    # For TCP mode, use process group termination (sync subprocess)
                    # Check if pid is actually an integer (not a Mock)
                    if isinstance(self.swift_process.pid, int):
                        os.killpg(os.getpgid(self.swift_process.pid), signal.SIGTERM)
                        self.swift_process.wait(timeout=2)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                # If process doesn't exist or doesn't terminate, try force kill
                try:
                    if self.connection_mode == "stdio":
                        self.swift_process.kill()
                    else:
                        # Check if pid is actually an integer (not a Mock)
                        if isinstance(self.swift_process.pid, int):
                            os.killpg(os.getpgid(self.swift_process.pid), signal.SIGKILL)
                except ProcessLookupError:
                    pass
            self.swift_process = None

    async def _check_process_health(self) -> bool:
        """Check if the Swift process is still running and healthy."""
        if not self.swift_process:
            return False

        # Check if process is still running
        if self.connection_mode == "stdio":
            # For async subprocess, check returncode
            if self.swift_process.returncode is not None:
                return False
        else:
            # For sync subprocess, use poll()
            if self.swift_process.poll() is not None:
                return False

        return True

    async def _restart_process(self) -> None:
        """Restart the Swift process with error handling and retry logic."""
        if not self.restart_on_crash:
            logger.info("Process restart is disabled")
            raise ProcessCrashedError()

        if self.restart_count >= self.max_restart_attempts:
            error = ProcessRestartLimitExceededError(self.max_restart_attempts)
            logger.error(str(error))
            raise error

        # Wait before restarting to avoid rapid restart loops
        if self.restart_count > 0:
            logger.info(f"Waiting {self.restart_delay}s before restart attempt {self.restart_count + 1}")
            await asyncio.sleep(self.restart_delay)

        self.restart_count += 1
        self.last_restart_time = asyncio.get_event_loop().time()

        logger.info(f"Attempting to restart Swift process (attempt {self.restart_count}/{self.max_restart_attempts})")

        try:
            # Clean up existing process
            await self.stop()

            # Start new process
            await self.start()

            logger.info(f"Swift process restarted successfully (attempt {self.restart_count})")

        except Exception as e:
            logger.error(f"Failed to restart Swift process: {e}")
            if self.restart_count >= self.max_restart_attempts:
                raise ProcessRestartLimitExceededError(self.max_restart_attempts, e)
            else:
                # Try again if we haven't exceeded the limit
                await self._restart_process()

    async def _ensure_process_healthy(self) -> None:
        """Ensure the process is healthy, restart if necessary."""
        if not await self._check_process_health():
            logger.warning("Swift process is unhealthy, attempting restart")

            # Determine the cause of the process failure
            exit_code = None
            stderr_output = None

            if self.swift_process:
                if self.connection_mode == "stdio":
                    exit_code = self.swift_process.returncode
                    # Try to read stderr if available
                    try:
                        if self.swift_process.stderr:
                            stderr_data = await asyncio.wait_for(
                                self.swift_process.stderr.read(),
                                timeout=1.0
                            )
                            stderr_output = stderr_data.decode() if stderr_data else None
                    except:
                        pass
                else:
                    exit_code = self.swift_process.returncode

            # Create appropriate error
            crash_error = ProcessCrashedError(exit_code, stderr_output)
            logger.error(f"Process crashed: {crash_error}")

            # Attempt restart
            await self._restart_process()

    async def health_check(self) -> dict:
        """Perform a comprehensive health check on the Swift service."""
        try:
            # Basic process health
            process_healthy = await self._check_process_health()

            # If process is healthy, try a simple ping request
            if process_healthy:
                start_time = asyncio.get_event_loop().time()
                try:
                    # Send a simple request to verify communication
                    result = await self.send_request("is_available", {"projectName": "health_check"})
                    response_time = asyncio.get_event_loop().time() - start_time
                    communication_healthy = True
                except:
                    response_time = None
                    communication_healthy = False
            else:
                response_time = None
                communication_healthy = False

            uptime = 0.0
            if self.process_start_time > 0:
                uptime = asyncio.get_event_loop().time() - self.process_start_time

            health_status = {
                "status": "healthy" if process_healthy and communication_healthy else "unhealthy",
                "process_healthy": process_healthy,
                "communication_healthy": communication_healthy,
                "connection_mode": self.connection_mode,
                "response_time_ms": response_time * 1000 if response_time else None,
                "process_pid": self.swift_process.pid if self.swift_process else None,
                "uptime_seconds": uptime,
                "restart_count": self.restart_count,
                "max_restart_attempts": self.max_restart_attempts,
                "restart_on_crash": self.restart_on_crash,
                "last_restart_time": self.last_restart_time if self.last_restart_time > 0 else None
            }

            # Log health check result
            self.structured_logger.log_health_check(health_status["status"], health_status)

            return health_status

        except Exception as e:
            return {
                "status": "unhealthy",
                "error": str(e),
                "connection_mode": self.connection_mode,
                "restart_count": self.restart_count
            }

    async def start(self):
        """Start the Swift MCP service and connect to it."""
        logger.info(f"Starting Swift service in {self.connection_mode} mode")
        if self.swift_process is None:
            # Set the PATH to include the directory containing the Swift executable
            env = os.environ.copy()
            script_dir = os.path.dirname(os.path.abspath(__file__))
            relative_swift_executable_dir = "../../swift-service/.build/debug"
            swift_executable_dir = os.path.abspath(os.path.join(script_dir, relative_swift_executable_dir))
            env["PATH"] = f"{swift_executable_dir}:{env.get('PATH', '')}"
            logger.info(f"Starting Swift service with executable at: {swift_executable_dir}")

            if self.connection_mode == "stdio":
                # Start the Swift MCP service in STDIO mode using async subprocess
                try:
                    self.swift_process = await asyncio.create_subprocess_exec(
                        "./IndexStoreMCPService", "--stdio",
                        cwd=swift_executable_dir,
                        env=env,
                        stdin=asyncio.subprocess.PIPE,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE
                    )
                    logger.info("Swift service started in STDIO mode (async)")
                    # Reset restart count on successful start
                    self.restart_count = 0
                    self.process_start_time = asyncio.get_event_loop().time()

                    # Log process start event
                    self.structured_logger.log_process_event("process_started", {
                        "mode": "stdio",
                        "pid": self.swift_process.pid if self.swift_process else None,
                        "restart_count": self.restart_count
                    })
                except Exception as e:
                    error = wrap_subprocess_error(e, "start_stdio", "stdio")
                    logger.error(f"Failed to start STDIO Swift service: {error}")
                    raise error
            else:
                # Start the Swift MCP service with a new process group (TCP mode)
                self.swift_process = subprocess.Popen(
                    ["./IndexStoreMCPService"],
                    cwd=swift_executable_dir,
                    env=env,
                    preexec_fn=os.setpgrp  # Create new process group for TCP mode
                )

                # Give the TCP service a moment to start
                await asyncio.sleep(2)

                # Connect to the TCP service
                await self.connect()

                # Reset restart count on successful start
                self.restart_count = 0
                self.process_start_time = asyncio.get_event_loop().time()

    async def stop(self):
        """Stop the Swift service and clean up connections."""
        logger.info(f"Stopping Swift service ({self.connection_mode} mode)")

        if self.connection_mode == "tcp" and hasattr(self, 'writer') and self.writer:
            self.writer.close()
            await self.writer.wait_closed()

        if self.swift_process:
            try:
                if self.connection_mode == "stdio":
                    # For stdio mode with async subprocess, gracefully terminate
                    self.swift_process.terminate()
                    try:
                        await asyncio.wait_for(self.swift_process.wait(), timeout=2.0)
                    except asyncio.TimeoutError:
                        # Force kill if graceful termination times out
                        self.swift_process.kill()
                        await self.swift_process.wait()
                else:
                    # For TCP mode, use process group termination (sync subprocess)
                    os.killpg(os.getpgid(self.swift_process.pid), signal.SIGTERM)
                    self.swift_process.wait(timeout=2)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                # If process doesn't exist or doesn't terminate, try force kill
                try:
                    if self.connection_mode == "stdio":
                        self.swift_process.kill()
                        await self.swift_process.wait()
                    else:
                        os.killpg(os.getpgid(self.swift_process.pid), signal.SIGKILL)
                except ProcessLookupError:
                    pass
            self.swift_process = None

    async def connect(self):
        """Connect to the Swift MCP service."""
        if not self.reader or not self.writer:
            try:
                self.reader, self.writer = await asyncio.open_connection(self.host, self.port)
                logger.info("Connected to Swift service")
            except Exception as e:
                raise McpError(
                    ErrorData(
                        code=INTERNAL_ERROR,
                        message=f"Failed to connect to Swift service: {str(e)}"
                    )
                )

    async def ensure_connected(self):
        """Ensure the service is started and connected."""
        if self.swift_process is None:
            await self.start()
        elif self.connection_mode == "tcp" and (not self.reader or not self.writer):
            await self.connect()

    async def send_request(self, method: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Send a request to the Swift service and get the response."""
        # Start request logging
        request_id = self.structured_logger.log_request_start(method, params, self.connection_mode)
        start_time = asyncio.get_event_loop().time()

        try:
            await self.ensure_connected()

            # Check process health before sending request
            try:
                await self._ensure_process_healthy()
            except SwiftServiceError as e:
                # If we can't restart the process, re-raise the error
                duration_ms = (asyncio.get_event_loop().time() - start_time) * 1000
                self.structured_logger.log_request_end(request_id, method, False, duration_ms, str(e))
                raise McpError(
                    ErrorData(
                        code=INTERNAL_ERROR,
                        message=str(e)
                    )
                )

            self.structured_logger.debug(f"Sending request to swift service: {method}({params})")

            request = {
                "id": str(id(params)),
                "method": method,
                "params": params
            }

            if self.connection_mode == "stdio":
                # STDIO communication (async)
                request_json = json.dumps(request)
                logger.debug(f"Sending STDIO request: {request_json}")

                # Write request to stdin with newline (async)
                self.swift_process.stdin.write((request_json + '\n').encode())
                await self.swift_process.stdin.drain()

                # Read response from stdout (async)
                response_bytes = await self.swift_process.stdout.readline()
                response_line = response_bytes.decode().strip()
                logger.debug(f"Received STDIO response: {response_line}")

                if not response_line:
                    error = CommunicationError("read_response", "Swift service closed stdout unexpectedly", "stdio")
                    logger.error(str(error))
                    raise McpError(
                        ErrorData(
                            code=INTERNAL_ERROR,
                            message=str(error)
                        )
                    )

                try:
                    response = json.loads(response_line)
                except json.JSONDecodeError as e:
                    error = wrap_json_error(e, response_line)
                    logger.error(str(error))
                    raise McpError(
                        ErrorData(
                            code=INTERNAL_ERROR,
                            message=str(error)
                        )
                    )
            else:
                # TCP communication (existing logic)
                self.writer.write(json.dumps(request).encode() + b'\n')
                await self.writer.drain()

                response_data = await self.reader.readline()
                response = json.loads(response_data.decode())
            
            if "error" in response and response["error"]:
                error = SwiftIndexError(method, str(response["error"]))
                logger.error(str(error))
                raise McpError(
                    ErrorData(
                        code=INTERNAL_ERROR,
                        message=str(error)
                    )
                )

            result = response["result"]
            if isinstance(result, dict) and "error" in result:
                error = SwiftIndexError(method, str(result["error"]))
                logger.error(str(error))
                raise McpError(
                    ErrorData(
                        code=INVALID_PARAMS,
                        message=str(error)
                    )
                )

            # Log successful completion
            duration_ms = (asyncio.get_event_loop().time() - start_time) * 1000
            response_size = len(json.dumps(result).encode()) if result else None
            self.structured_logger.log_request_end(request_id, method, True, duration_ms,
                                                 response_size=response_size)

            return result

        except json.JSONDecodeError as e:
            # This catches JSON errors from TCP mode (STDIO JSON errors are caught above)
            duration_ms = (asyncio.get_event_loop().time() - start_time) * 1000
            error = wrap_json_error(e, "")
            self.structured_logger.log_request_end(request_id, method, False, duration_ms, str(error))
            logger.error(str(error))
            raise McpError(
                ErrorData(
                    code=INTERNAL_ERROR,
                    message=str(error)
                )
            )
        except SwiftServiceError as e:
            # Re-raise our custom errors as MCP errors (already logged above)
            duration_ms = (asyncio.get_event_loop().time() - start_time) * 1000
            self.structured_logger.log_request_end(request_id, method, False, duration_ms, str(e))
            raise McpError(
                ErrorData(
                    code=INTERNAL_ERROR,
                    message=str(e)
                )
            )
        except Exception as e:
            # Wrap any other unexpected errors
            duration_ms = (asyncio.get_event_loop().time() - start_time) * 1000
            error = wrap_subprocess_error(e, f"send_request_{method}", self.connection_mode)
            self.structured_logger.log_request_end(request_id, method, False, duration_ms, str(error))
            logger.error(f"Unexpected error in send_request: {error}")
            raise McpError(
                ErrorData(
                    code=INTERNAL_ERROR,
                    message=str(error)
                )
            )

@mcp.tool()
async def load_index(projectName: str) -> bool:
    """
    Load the IndexStore for a project from the Derived Data folder.
    
    Args:
        projectName: Name of the project to load the index for.
    
    Returns:
        bool: True if the index was loaded successfully, False otherwise.
    """
    logger.info(f"Loading index for project: {projectName}")
    try:
        result = await swift_service.send_request("is_available", {"projectName": projectName})
        logger.error(f"Request sent successfully: {result}")
        return result
    except Exception as e:
        logger.error(f"Failed to load index for project '{projectName}': {str(e)}")
        raise McpError(
            ErrorData(
                code=INTERNAL_ERROR,
                message=f"Failed to load index for project '{projectName}': {str(e)}"
            )
        )

@mcp.tool()
async def symbol_occurrences(filePath: str, lineNumber: int) -> Dict[str, Any]:
    """
    Get symbols occurring at a specific location in a file.
    
    Args:
        filePath: Absolute path to the file
        lineNumber: Line number in the file
    
    Returns:
        Dict containing symbol information at the specified location
    """
    try:
        if not isinstance(lineNumber, int) or lineNumber < 1:
            raise McpError(
                ErrorData(
                    code=INVALID_PARAMS,
                    message="lineNumber must be a positive integer"
                )
            )

        params = {
            "filePath": str(filePath),
            "lineNumber": str(lineNumber)
        }
        return await swift_service.send_request("symbol_occurrences", params)

    except McpError:
        raise
    except Exception as e:
        raise McpError(
            ErrorData(
                code=INTERNAL_ERROR,
                message=f"Failed to get symbol occurrences: {str(e)}"
            )
        )

@mcp.tool()
async def get_occurrences(usr: str, roles: List[str]) -> Dict[str, Any]:
    """
    Get all occurrences of a symbol by its USR.
    
    Args:
        usr: The USR (Unified Symbol Resolution) of the symbol
        roles: The roles to search for (must be "reference" or "definition")
    
    Returns:
        Dict containing all occurrences of the symbol
    """
    try:
        valid_roles = ["reference", "definition"]
        invalid_roles = [role for role in roles if role not in valid_roles]
        if invalid_roles:
            raise McpError(
                ErrorData(
                    code=INVALID_PARAMS,
                    message=f"Invalid roles: {invalid_roles}. Must be one of: {valid_roles}"
                )
            )

        params = {
            "usr": str(usr),
            "roles": ",".join(roles)
        }
        return await swift_service.send_request("get_occurrences", params)

    except McpError:
        raise
    except Exception as e:
        raise McpError(
            ErrorData(
                code=INTERNAL_ERROR,
                message=f"Failed to get symbol occurrences: {str(e)}"
            )
        )

@mcp.tool()
async def search_pattern(pattern: str, options: Optional[List[str]] = None) -> Dict[str, Any]:
    """
    Search for symbol occurrences matching a pattern.
    
    Args:
        pattern: The pattern to search for
        options: Optional list of search options. Valid options are:
                - anchorStart: Match pattern at start of symbol name
                - anchorEnd: Match pattern at end of symbol name
                - subsequence: Match pattern as subsequence (not exact match)
                - ignoreCase: Case-insensitive matching
    
    Returns:
        Dict containing matching **canonical** symbol occurrences
    """
    try:
        valid_options = ["anchorStart", "anchorEnd", "subsequence", "ignoreCase"]
        if options:
            invalid_options = [opt for opt in options if opt not in valid_options]
            if invalid_options:
                raise McpError(
                    ErrorData(
                        code=INVALID_PARAMS,
                        message=f"Invalid options: {invalid_options}. Must be one of: {valid_options}"
                    )
                )

        params = {"pattern": str(pattern)}
        if options:
            params["options"] = ",".join(options)
            
        return await swift_service.send_request("search_pattern", params)

    except McpError:
        raise
    except Exception as e:
        raise McpError(
            ErrorData(
                code=INTERNAL_ERROR,
                message=f"Failed to search pattern: {str(e)}"
            )
        )

def configure_logger(log_file_path):
    """
    Removes all console (StreamHandler) loggers from the root logger,
    and attaches a TimedRotatingFileHandler so all logs go to file only.
    No logs will appear in the terminal.
    """
    # 1) Get the root logger
    root_logger = logging.getLogger()

    # 2) Set the overall logging level (DEBUG, INFO, etc.)
    #    If you want fewer messages in your log file, choose INFO or higher.
    root_logger.setLevel(logging.DEBUG)

    # 3) Remove *all* existing handlers (which usually includes the console)
    while root_logger.handlers:
        root_logger.removeHandler(root_logger.handlers[0])

    # 4) Create a rotating file handler
    #    - Rotates at midnight, keeps 30 backups
    #    - You can also use a plain FileHandler if you prefer
    file_handler = TimedRotatingFileHandler(
        filename=log_file_path,
        when="midnight",
        interval=1,
        backupCount=30,
    )

    # 5) Configure a log format
    formatter = logging.Formatter(
        "%(asctime)s - %(levelname)s - [ThreadId(%(thread)d)] %(filename)s:%(lineno)d: %(message)s"
    )
    file_handler.setFormatter(formatter)

    # 6) Attach the file handler to the root logger
    root_logger.addHandler(file_handler)

    return root_logger

logger = configure_logger(log_file)

logger.info("Logger configured successfully.")

# Create a global instance of SwiftService
swift_service = SwiftService()

# Set up signal handlers for clean shutdown
def handle_shutdown(signum, frame):
    logger.info(f"Received signal {signum}, shutting down Swift service...")
    asyncio.run(swift_service.stop())
    logger.info("Swift service shutdown complete")
    os._exit(0)

signal.signal(signal.SIGTERM, handle_shutdown)
signal.signal(signal.SIGINT, handle_shutdown)
