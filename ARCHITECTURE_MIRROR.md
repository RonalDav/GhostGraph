# Codebase Architecture Mirror Map

This file tracks all modules, files, key classes/functions, and dependencies added to the **Repo-Mapper-Remake** project.

## Directory Tree

```text
GhostGraph/
├── tasks.md                    # Progress checklist
├── ARCHITECTURE_MIRROR.md      # Codebase architecture mirror
├── architecture.md             # Network topology & secure proxy boundary mapping
├── .gitignore                  # Git ignore patterns
├── backend/
│   ├── parser.py               # Deterministic & Semantic LLM codebase parser
│   ├── html_scanner.py         # Native HTML document scanner
│   ├── lua_scanner.py          # State-tracking Lua module scanner
│   ├── trace_parser.py         # Agent execution trace parser
│   └── server.py               # HTTP REST server endpoint
└── frontend/
    └── index.html              # Consolidated single-file ESM UI (no local build required)
```

## Module Definitions
 
| Path | Type | Description | Dependencies |
| :--- | :--- | :--- | :--- |
| `tasks.md` | Document | Tracker for engineering milestones and check-offs. | None |
| `ARCHITECTURE_MIRROR.md` | Document | Human-readable map of the workspace structure. | None |
| `architecture.md` | Document | Diagrammatic mapping of the local network ports, boundaries, and components. | None |
| `.gitignore` | Config | Configuration for ignoring local cache/build outputs. | None |
| `backend/parser.py` | Python Script | Parsing engine using standard Python `ast` (for Python), regex matching (for Rust), and delegates to native HTML/Lua scanners. Asynchronously enqueues functions and parent file modules to a local vLLM, Ollama, or Public API endpoint for goals and dependency resolution. Resolves external/missing imports dynamically, and matches client API endpoint calls to server handlers. | `os`, `re`, `ast`, `json`, `hashlib`, `asyncio`, `argparse`, `urllib.request`, `concurrent.futures`, `html_scanner`, `lua_scanner` |
| `backend/html_scanner.py` | Python Script | Native HTML parser leveraging `html.parser` to map nesting depth, extract Javascript functions from script tags, and isolate framework attributes, collecting precise API endpoints. | `os`, `re`, `html.parser` |
| `backend/lua_scanner.py` | Python Script | Native Lua line-scanner tracking keywords and multi-line strings/comments states to extract functions, block definitions, and collect API endpoints. | `os`, `re` |
| `backend/trace_parser.py` | Python Script | Parses agent execution traces (Prompts -> Outputs -> Tools) from JSON or text logs, generating agent nodes, tool nodes, sequence edges, and code association links. | `os`, `re`, `json`, `argparse` |
| `backend/server.py` | Python Script | Lightweight threaded HTTP REST API exposing endpoints to fetch the graph, trigger scans, ingest trace files, manage presets, run multi-agent chats, and execute multi-agent pipelines (chain builder) via streaming SSE events. Traverses DAG topology sequentially using Topological Execution Ordering Guardrails, resolving code contexts using the Context Caching Hierarchy, and executing text slicer and context padder nodes. Serves LLM metrics counters locally. | `os`, `json`, `asyncio`, `urllib.request`, `re`, `http.server`, `socketserver` |
| `frontend/index.html` | HTML / React | Self-contained HTML UI utilizing React and React Flow. Features tab navigation, spring layouts, custom StashInputNode/AgentNode/GlobalOutputNode rendering, `TextSlicerNode` and `ContextPadderNode` custom elements, and `CustomChainingEdge` rendering connection lines with a circular delete eraser and mismatch warning badges. Exposes toggles for Input Selection Vector and Expected Input Shape in the sidebar. Restricts node box widths to `160px` with early text word wrapping. Includes visual layers for external APIs, missing imports, and Map Legend. | `react`, `react-dom`, `reactflow`, `htm` (via `esm.sh` CDN) |
 
### Detailed Component Exports: `backend/parser.py`
- **Global Helper Functions**:
  - `compute_md5(filepath)`: Computes file hash to skip unchanged code.
  - `read_cache()`, `write_cache(cache)`: Manages cache at `.local-understand/cache.json`.
  - `write_graph(graph)`: Validates and persists nodes and edges to `.local-understand/graph.json`.
  - `scan_repo(directory, ollama_url, model, force_rescan)`: Master orchestration logic.
- **`PythonScanner` (Class)**:
  - `get_module_name(filepath)`: Derives Python module names from relative paths.
  - `scan(filepath)`: Walks Python AST to extract module, class, function nodes, imports, and contains-relationships.
- **`RustScanner` (Class)**:
  - `get_module_name(filepath)`: Derives Rust module namespace.
  - `scan(filepath)`: Uses regex and brace counting to locate functions and structs and extract code blocks.
- **`HTMLScanner` (Class)**:
  - `scan(filepath)`: Inherits from `html.parser` to chunk structural elements, parsing script blocks for Javascript functions, and scanning tag attributes for endpoint connections.
- **`LuaScanner` (Class)**:
  - `scan(filepath)`: Robust state-tracker avoiding string/comment bleed while extracting functions, module bounds, and API endpoints.
- **`SemanticEnricher` (Class)**:
  - `extract_semantic_logic(node_id, node_label, code_block)`: Sends async requests using standard threads and `urllib` to local Ollama inference, extracting functional goals and implicit dependencies. Tracks local metrics count.
 
### Detailed Component Exports: `backend/trace_parser.py`
- **Global Helper Functions**:
  - `load_graph()`: Reads existing `graph.json` state.
  - `save_graph(graph)`: Saves updated graph with trace structures.
  - `merge_traces_to_graph(trace_nodes, trace_edges)`: Dedupes and inserts trace nodes/edges.
  - `parse_trace_file(filepath)`: Main orchestrator for parsing a log file.
- **`TraceParser` (Class)**:
  - `parse_json_trace(filepath)`: Parses structured JSON trace files containing step arrays.
  - `parse_text_trace(filepath)`: Uses regex to extract step blocks from plain text logs.
 
### Detailed Component Exports: `backend/server.py`
- **Global Helper Functions**:
  - `run_server()`: Resolves and runs the server instance on port 8080, creating cache, chain, and trace directories.
- **`ThreadedHTTPServer` (Class)**:
  - Simple mixin class enabling threaded request execution.
- **`GhostGraphRequestHandler` (Class)**:
  - `_send_cors_headers()`: Attaches Access-Control attributes to responses.
  - `do_OPTIONS()`: Completes CORS preflights.
  - `do_GET()`: Services `/`, `/api/graph`, and `/api/chains/list`.
  - `do_POST()`: Services `/api/scan`, `/api/trace`, `/api/chains/save`, `/api/chains/execute`, `/api/agent/analyze`, and `/api/agent/chat`.
  - `_execute_chain_async()`: Sequentially executes pipeline flows with loop protection and streams tokens.
  - `_run_llm_stream_helper()`: Handles concurrent LLM streaming for OpenAI, vLLM, and Ollama providers with dynamic active model name auto-detection.
  - `_send_error(status_code, message)`: Returns custom JSON error messages.
 
### Detailed Component Exports: `frontend/index.html` (ESM Script)
- **Global Helper Functions**:
  - `computeForceDirectedLayout(rawNodes, rawEdges, iterations)`: Spring physics simulation (capped at 90 iterations) run natively in-browser to position code and trace nodes.
- **Custom Components**:
  - `DotNode`: Renders custom circle nodes for code map view.
  - `StashInputNode`: Renders code entity inputs block from stash on builder canvas.
  - `AgentNode`: Renders high-contrast pipeline agent card with input/output handles and status indicators.
  - `GlobalOutputNode`: Renders custom compiled outputs card with target handle.
- **`App` (Functional Component)**:
  - Handles tabs routing state (`activeTab`), separate node/edge state collections for canvas views, presets directories, interactive chat steering, and forms editor panels.


