import os
import json
import asyncio
import urllib.request
import re
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn
from parser import scan_repo, enrich_single_node, write_graph, DEFAULT_PROVIDER, DEFAULT_API_URL, DEFAULT_MODEL
from trace_parser import parse_trace_file

PORT = 8080

def has_path(start, end, adjacency):
    """DFS to check if there is a path from start to end in the adjacency list."""
    visited = set()
    queue = [start]
    while queue:
        curr = queue.pop(0)
        if curr == end:
            return True
        if curr not in visited:
            visited.add(curr)
            for neighbor in adjacency.get(curr, []):
                if neighbor not in visited:
                    queue.append(neighbor)
    return False

def ensure_default_presets(chains_dir):
    """Seed the default Tri-furcation and Sequential loop preset chains if they do not exist."""
    os.makedirs(chains_dir, exist_ok=True)
    
    # 1. Tri-furcation Pipeline
    trifurcation_path = os.path.join(chains_dir, "Tri-furcation_Pipeline.json")
    if not os.path.exists(trifurcation_path):
        trifurcation_data = {
            "name": "Tri-furcation_Pipeline",
            "nodes": [
                {
                    "id": "stash-1",
                    "type": "stashInputNode",
                    "position": {"x": 50, "y": 250},
                    "data": {
                        "stashed_node_ids": [],
                        "payload": "",
                        "input_vector": "dynamic"
                    }
                },
                {
                    "id": "agent-sec",
                    "type": "agentNode",
                    "position": {"x": 300, "y": 100},
                    "data": {
                        "label": "Security Auditor",
                        "prompt": "Analyze this code for security vulnerabilities:\n{input}",
                        "system_prompt": "You are a Security Auditor agent. Identify vulnerabilities like SQL injection, XSS, or hardcoded secrets.",
                        "model": "",
                        "temperature": 0.2,
                        "status": "idle",
                        "output": "",
                        "post_processor": "",
                        "expected_input_shape": "text"
                    }
                },
                {
                    "id": "agent-arch",
                    "type": "agentNode",
                    "position": {"x": 300, "y": 250},
                    "data": {
                        "label": "Architect Specialist",
                        "prompt": "Analyze this code for structural improvements and class design:\n{input}",
                        "system_prompt": "You are a software Architect. Focus on class structures, modular design, clean dependencies, and patterns.",
                        "model": "",
                        "temperature": 0.2,
                        "status": "idle",
                        "output": "",
                        "post_processor": "",
                        "expected_input_shape": "text"
                    }
                },
                {
                    "id": "agent-ref",
                    "type": "agentNode",
                    "position": {"x": 300, "y": 400},
                    "data": {
                        "label": "Refactor Specialist",
                        "prompt": "Suggest clean code refactoring and DRY principles for this code:\n{input}",
                        "system_prompt": "You are a Refactor Specialist. Provide actionable, clean refactored alternative snippets.",
                        "model": "",
                        "temperature": 0.2,
                        "status": "idle",
                        "output": "",
                        "post_processor": "",
                        "expected_input_shape": "text"
                    }
                },
                {
                    "id": "agent-merge",
                    "type": "agentNode",
                    "position": {"x": 580, "y": 250},
                    "data": {
                        "label": "Consolidator Agent",
                        "prompt": "Synthesize the following security, architectural, and refactoring reviews into a cohesive report:\n{input}",
                        "system_prompt": "You are a senior compiler agent. Summarize multiple reviews into a clean, markdown-formatted report.",
                        "model": "",
                        "temperature": 0.3,
                        "status": "idle",
                        "output": "",
                        "post_processor": "",
                        "expected_input_shape": "text"
                    }
                },
                {
                    "id": "output-1",
                    "type": "globalOutputNode",
                    "position": {"x": 820, "y": 250},
                    "data": {
                        "output": ""
                    }
                }
            ],
            "edges": [
                {
                    "id": "e-stash-1-agent-sec",
                    "source": "stash-1",
                    "target": "agent-sec",
                    "type": "customEdge",
                    "animated": True,
                    "style": {"stroke": "var(--accent-purple)", "strokeWidth": 2.5},
                    "markerEnd": {"type": "arrowclosed", "width": 20, "height": 20, "color": "var(--accent-purple)"}
                },
                {
                    "id": "e-stash-1-agent-arch",
                    "source": "stash-1",
                    "target": "agent-arch",
                    "type": "customEdge",
                    "animated": True,
                    "style": {"stroke": "var(--accent-purple)", "strokeWidth": 2.5},
                    "markerEnd": {"type": "arrowclosed", "width": 20, "height": 20, "color": "var(--accent-purple)"}
                },
                {
                    "id": "e-stash-1-agent-ref",
                    "source": "stash-1",
                    "target": "agent-ref",
                    "type": "customEdge",
                    "animated": True,
                    "style": {"stroke": "var(--accent-purple)", "strokeWidth": 2.5},
                    "markerEnd": {"type": "arrowclosed", "width": 20, "height": 20, "color": "var(--accent-purple)"}
                },
                {
                    "id": "e-agent-sec-agent-merge",
                    "source": "agent-sec",
                    "target": "agent-merge",
                    "type": "customEdge",
                    "animated": True,
                    "style": {"stroke": "var(--accent-purple)", "strokeWidth": 2.5},
                    "markerEnd": {"type": "arrowclosed", "width": 20, "height": 20, "color": "var(--accent-purple)"}
                },
                {
                    "id": "e-agent-arch-agent-merge",
                    "source": "agent-arch",
                    "target": "agent-merge",
                    "type": "customEdge",
                    "animated": True,
                    "style": {"stroke": "var(--accent-purple)", "strokeWidth": 2.5},
                    "markerEnd": {"type": "arrowclosed", "width": 20, "height": 20, "color": "var(--accent-purple)"}
                },
                {
                    "id": "e-agent-ref-agent-merge",
                    "source": "agent-ref",
                    "target": "agent-merge",
                    "type": "customEdge",
                    "animated": True,
                    "style": {"stroke": "var(--accent-purple)", "strokeWidth": 2.5},
                    "markerEnd": {"type": "arrowclosed", "width": 20, "height": 20, "color": "var(--accent-purple)"}
                },
                {
                    "id": "e-agent-merge-output-1",
                    "source": "agent-merge",
                    "target": "output-1",
                    "type": "customEdge",
                    "animated": True,
                    "style": {"stroke": "var(--accent-purple)", "strokeWidth": 2.5},
                    "markerEnd": {"type": "arrowclosed", "width": 20, "height": 20, "color": "var(--accent-purple)"}
                }
            ]
        }
        try:
            with open(trifurcation_path, "w", encoding="utf-8") as f:
                json.dump(trifurcation_data, f, indent=2)
        except Exception as e:
            print(f"Error seeding Tri-furcation preset: {e}")

    # 2. Sequential Review Loop
    loop_path = os.path.join(chains_dir, "Sequential_Review_Loop.json")
    if not os.path.exists(loop_path):
        loop_data = {
            "name": "Sequential_Review_Loop",
            "nodes": [
                {
                    "id": "stash-1",
                    "type": "stashInputNode",
                    "position": {"x": 50, "y": 250},
                    "data": {
                        "stashed_node_ids": [],
                        "payload": "",
                        "input_vector": "dynamic"
                    }
                },
                {
                    "id": "agent-gen",
                    "type": "agentNode",
                    "position": {"x": 250, "y": 250},
                    "data": {
                        "label": "Generator Agent",
                        "prompt": "Write a clean implementation or analysis of the following stashed code:\n{input}",
                        "system_prompt": "You are a code generator agent. Output only well-commented code snippet options.",
                        "model": "",
                        "temperature": 0.3,
                        "status": "idle",
                        "output": "",
                        "post_processor": "",
                        "expected_input_shape": "text"
                    }
                },
                {
                    "id": "agent-audit",
                    "type": "agentNode",
                    "position": {"x": 470, "y": 250},
                    "data": {
                        "label": "Auditor Agent",
                        "prompt": "Review the following implementation, check for correctness and edge cases:\n{input}",
                        "system_prompt": "You are an audit reviewer agent. Look for edge cases, missing errors, or logic flaws.",
                        "model": "",
                        "temperature": 0.2,
                        "status": "idle",
                        "output": "",
                        "post_processor": "",
                        "expected_input_shape": "text"
                    }
                },
                {
                    "id": "agent-refine",
                    "type": "agentNode",
                    "position": {"x": 690, "y": 250},
                    "data": {
                        "label": "Refiner Agent",
                        "prompt": "Refine the implementation by incorporating the review feedback:\n{input}",
                        "system_prompt": "You are a code refiner agent. Incorporate review suggestions to produce optimized production-grade code.",
                        "model": "",
                        "temperature": 0.2,
                        "status": "idle",
                        "output": "",
                        "post_processor": "",
                        "expected_input_shape": "text"
                    }
                },
                {
                    "id": "agent-format",
                    "type": "agentNode",
                    "position": {"x": 910, "y": 250},
                    "data": {
                        "label": "Formatter Agent",
                        "prompt": "Format the refined implementation nicely in Markdown code fences:\n{input}",
                        "system_prompt": "You are a formatter agent. Output clean markdown code blocks with syntax highlighting tags.",
                        "model": "",
                        "temperature": 0.1,
                        "status": "idle",
                        "output": "",
                        "post_processor": "",
                        "expected_input_shape": "text"
                    }
                },
                {
                    "id": "output-1",
                    "type": "globalOutputNode",
                    "position": {"x": 1130, "y": 250},
                    "data": {
                        "output": ""
                    }
                }
            ],
            "edges": [
                {
                    "id": "e-stash-1-agent-gen",
                    "source": "stash-1",
                    "target": "agent-gen",
                    "type": "customEdge",
                    "animated": True,
                    "style": {"stroke": "var(--accent-purple)", "strokeWidth": 2.5},
                    "markerEnd": {"type": "arrowclosed", "width": 20, "height": 20, "color": "var(--accent-purple)"}
                },
                {
                    "id": "e-agent-gen-agent-audit",
                    "source": "agent-gen",
                    "target": "agent-audit",
                    "type": "customEdge",
                    "animated": True,
                    "style": {"stroke": "var(--accent-purple)", "strokeWidth": 2.5},
                    "markerEnd": {"type": "arrowclosed", "width": 20, "height": 20, "color": "var(--accent-purple)"}
                },
                {
                    "id": "e-agent-audit-agent-refine",
                    "source": "agent-audit",
                    "target": "agent-refine",
                    "type": "customEdge",
                    "animated": True,
                    "style": {"stroke": "var(--accent-purple)", "strokeWidth": 2.5},
                    "markerEnd": {"type": "arrowclosed", "width": 20, "height": 20, "color": "var(--accent-purple)"}
                },
                {
                    "id": "e-agent-refine-agent-format",
                    "source": "agent-refine",
                    "target": "agent-format",
                    "type": "customEdge",
                    "animated": True,
                    "style": {"stroke": "var(--accent-purple)", "strokeWidth": 2.5},
                    "markerEnd": {"type": "arrowclosed", "width": 20, "height": 20, "color": "var(--accent-purple)"}
                },
                {
                    "id": "e-agent-format-output-1",
                    "source": "agent-format",
                    "target": "output-1",
                    "type": "customEdge",
                    "animated": True,
                    "style": {"stroke": "var(--accent-purple)", "strokeWidth": 2.5},
                    "markerEnd": {"type": "arrowclosed", "width": 20, "height": 20, "color": "var(--accent-purple)"}
                }
            ]
        }
        try:
            with open(loop_path, "w", encoding="utf-8") as f:
                json.dump(loop_data, f, indent=2)
        except Exception as e:
            print(f"Error seeding Sequential Review preset: {e}")

class ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    """Server class that handles requests in separate threads for non-blocking execution."""
    allow_reuse_address = True

class GhostGraphRequestHandler(BaseHTTPRequestHandler):
    """Custom request handler implementing REST endpoints and CORS headers."""

    def _send_cors_headers(self, status_code=200, content_type="application/json"):
        """Send response code, CORS headers, optional Content-Type, and end headers."""
        self.send_response(status_code)
        self.send_header("Access-Control-Allow-Origin", "http://127.0.0.1:5173")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        if content_type:
            self.send_header("Content-Type", content_type)
        self.end_headers()

    def do_OPTIONS(self):
        """Handle preflight requests from standard browser fetches."""
        self._send_cors_headers(200, content_type=None)

    def do_GET(self):
        """Handle GET requests for server health and graph retrieval."""
        if self.path == "/" or self.path == "/health":
            self._send_cors_headers(200)
            response = {"status": "ok", "app": "GhostGraph Backend Server"}
            self.wfile.write(json.dumps(response).encode("utf-8"))

        elif self.path == "/api/graph":
            graph_path = ".local-understand/graph.json"
            if os.path.exists(graph_path):
                try:
                    with open(graph_path, "r") as f:
                        graph_data = json.load(f)
                    self._send_cors_headers(200)
                    self.wfile.write(json.dumps(graph_data).encode("utf-8"))
                except Exception as e:
                    self._send_error(500, f"Error reading graph file: {e}")
            else:
                # Return empty baseline graph if none has been scanned yet
                self._send_cors_headers(200)
                empty_graph = {"nodes": [], "edges": []}
                self.wfile.write(json.dumps(empty_graph).encode("utf-8"))
        elif self.path == "/api/chains/list":
            chains_dir = ".local-understand/chains"
            ensure_default_presets(chains_dir)
            chains = []
            try:
                for filename in os.listdir(chains_dir):
                    if filename.endswith(".json"):
                        filepath = os.path.join(chains_dir, filename)
                        with open(filepath, "r", encoding="utf-8") as f:
                            chains.append(json.load(f))
                self._send_cors_headers(200)
                self.wfile.write(json.dumps({"chains": chains}).encode("utf-8"))
            except Exception as e:
                self._send_error(500, f"Failed to list chains: {e}")
        elif self.path == "/api/scan/logs":
            log_path = ".local-understand/scan.log"
            if os.path.exists(log_path):
                try:
                    with open(log_path, "r", encoding="utf-8") as f:
                        lines = f.readlines()
                    last_lines = lines[-40:]
                    self._send_cors_headers(200)
                    self.wfile.write(json.dumps({"logs": last_lines}).encode("utf-8"))
                except Exception as e:
                    self._send_error(500, f"Error reading log file: {e}")
            else:
                self._send_cors_headers(200)
                self.wfile.write(json.dumps({"logs": ["No scans executed yet. Run a scan to generate progress logs."]}).encode("utf-8"))
        else:
            self._send_error(404, "Endpoint not found")

    def do_POST(self):
        """Handle POST requests for scanning directories and merging agent trace files."""
        if self.path == "/api/scan":
            try:
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length)
                payload = json.loads(body.decode("utf-8")) if body else {}

                directory = payload.get("directory")
                if not directory:
                    self._send_error(400, "Missing directory in request payload")
                    return

                provider = payload.get("provider", DEFAULT_PROVIDER)
                api_url = payload.get("api_url", DEFAULT_API_URL)
                model = payload.get("model", DEFAULT_MODEL)
                api_key = payload.get("api_key", None)
                force_rescan = payload.get("force", False)

                print(f"Server triggered scan on: {directory} (Provider: {provider})")

                # Execute async scanning engine synchronously in this handler's thread
                _, _, _, llm_call_count = asyncio.run(scan_repo(directory, provider, api_url, model, api_key=api_key, force_rescan=force_rescan))

                self._send_cors_headers(200)
                response = {
                    "status": "success", 
                    "message": "Repository scan completed successfully",
                    "llm_call_count": llm_call_count
                }
                self.wfile.write(json.dumps(response).encode("utf-8"))

            except Exception as e:
                self._send_error(500, f"Scan operation failed: {e}")

        elif self.path == "/api/enrich-node":
            try:
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length)
                payload = json.loads(body.decode("utf-8")) if body else {}

                node_id = payload.get("node_id")
                directory = payload.get("directory")
                if not node_id or not directory:
                    self._send_error(400, "Missing node_id or directory in request payload")
                    return

                provider = payload.get("provider", DEFAULT_PROVIDER)
                api_url = payload.get("api_url", DEFAULT_API_URL)
                model = payload.get("model", DEFAULT_MODEL)
                api_key = payload.get("api_key", None)

                print(f"Server triggered on-demand enrichment for node: {node_id} (Provider: {provider})")

                # Run single node enrichment synchronously in this handler's thread
                updated_node, new_edges = asyncio.run(enrich_single_node(
                    directory, node_id, provider, api_url, model, api_key=api_key
                ))

                self._send_cors_headers(200)
                response = {
                    "status": "success",
                    "node": updated_node,
                    "edges": new_edges
                }
                self.wfile.write(json.dumps(response).encode("utf-8"))

            except Exception as e:
                self._send_error(500, f"Node enrichment failed: {e}")

        elif self.path == "/api/graph/save":
            try:
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length)
                payload = json.loads(body.decode("utf-8")) if body else {}

                nodes = payload.get("nodes")
                edges = payload.get("edges")

                if nodes is None or edges is None:
                    self._send_error(400, "Missing nodes or edges in request payload")
                    return

                print(f"Server saving graph state with {len(nodes)} nodes and {len(edges)} edges.")

                # Write the graph to disk
                write_graph({"nodes": nodes, "edges": edges})

                self._send_cors_headers(200)
                response = {
                    "status": "success",
                    "message": "Graph persisted to disk successfully"
                }
                self.wfile.write(json.dumps(response).encode("utf-8"))

            except Exception as e:
                self._send_error(500, f"Graph save operation failed: {e}")

        elif self.path == "/api/trace":
            try:
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length)
                payload = json.loads(body.decode("utf-8")) if body else {}

                trace_file = payload.get("trace_file")
                if not trace_file:
                    self._send_error(400, "Missing trace_file path in request payload")
                    return

                if not os.path.exists(trace_file):
                    self._send_error(400, f"Trace file does not exist: {trace_file}")
                    return

                print(f"Server parsing and merging agent trace file: {trace_file}")
                
                # Execute the trace parsing routine
                parse_trace_file(trace_file)

                self._send_cors_headers(200)
                response = {"status": "success", "message": "Agent traces parsed and merged successfully"}
                self.wfile.write(json.dumps(response).encode("utf-8"))

            except Exception as e:
                self._send_error(500, f"Trace ingestion failed: {e}")

        elif self.path == "/api/agent/analyze":
            try:
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length)
                payload = json.loads(body.decode("utf-8")) if body else {}

                prompt = payload.get("prompt")
                agent_profile = payload.get("agent_profile", "Architect")
                stashed_node_ids = payload.get("stashed_node_ids", [])

                if not prompt:
                    self._send_error(400, "Missing prompt in request payload")
                    return

                # Compile context snippet block from local source files
                context_block = ""
                
                # Load current graph to find files and lines
                graph_path = ".local-understand/graph.json"
                nodes_lookup = {}
                if os.path.exists(graph_path):
                    try:
                        with open(graph_path, "r", encoding="utf-8") as f:
                            graph_data = json.load(f)
                            nodes_lookup = {node['id']: node for node in graph_data.get('nodes', [])}
                    except Exception:
                        pass

                for node_id in stashed_node_ids:
                    node = nodes_lookup.get(node_id)
                    if node:
                        filepath = node.get("filepath")
                        if filepath and os.path.exists(filepath):
                            try:
                                with open(filepath, "r", encoding="utf-8") as f:
                                    lines = f.readlines()
                                if node.get("type") == "module":
                                    code_content = "".join(lines)
                                else:
                                    sl = node.get("start_line")
                                    el = node.get("end_line")
                                    if sl is not None and el is not None:
                                        code_content = "".join(lines[sl-1:el])
                                    else:
                                        code_content = f"# Lines not mapped for node {node_id}"
                                
                                context_block += f"### File: {filepath} | Entity: {node_id} ({node.get('type')})\n"
                                context_block += f"```{node.get('language') or 'text'}\n"
                                context_block += code_content
                                if not code_content.endswith('\n'):
                                    context_block += '\n'
                                context_block += "```\n\n"
                            except Exception as e:
                                context_block += f"### Entity: {node_id}\n# Error reading file: {e}\n\n"
                        else:
                            context_block += f"### Entity: {node_id}\n# File not found: {filepath}\n\n"
                    else:
                        context_block += f"### Entity: {node_id}\n# Node metadata not found in graph\n\n"

                # Profile instructions
                profile_system_prompts = {
                    "Architect": "You are a software Architect agent. Analyze the provided codebase context and outline high-level design improvements, class hierarchies, structure, and modularity principles.",
                    "Security Auditor": "You are a Security Auditor agent. Analyze the provided codebase context for security issues, vulnerabilities (e.g. Injection, XSS, insecure state, credentials leak), and suggest secure code remediation.",
                    "Refactor Specialist": "You are a Refactor Specialist agent. Analyze the codebase context and write clean, optimized, DRY, and well-refactored alternatives for the code."
                }
                system_prompt = profile_system_prompts.get(agent_profile, profile_system_prompts["Architect"])

                # CORS and headers for streaming event-stream
                self.send_response(200)
                self.send_header("Access-Control-Allow-Origin", "http://127.0.0.1:5173")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.end_headers()

                # Dynamic OpenAI / vLLM model auto-detection
                vllm_api_url = "http://127.0.0.1:8000/v1/chat/completions"
                model_name = DEFAULT_MODEL
                
                try:
                    models_url = "http://127.0.0.1:8000/v1/models"
                    req = urllib.request.Request(models_url)
                    with urllib.request.urlopen(req, timeout=3) as resp:
                        models_data = json.loads(resp.read().decode('utf-8'))
                        if models_data and 'data' in models_data and len(models_data['data']) > 0:
                            model_name = models_data['data'][0]['id']
                            print(f"Agent dynamic model selection: {model_name}")
                except Exception:
                    pass

                llm_prompt = f"Codebase Context:\n{context_block}\nUser Request:\n{prompt}"
                
                openai_payload = {
                    "model": model_name,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": llm_prompt}
                    ],
                    "stream": True,
                    "temperature": 0.2
                }

                # Streaming request
                req = urllib.request.Request(
                    vllm_api_url,
                    data=json.dumps(openai_payload).encode('utf-8'),
                    headers={'Content-Type': 'application/json'}
                )

                try:
                    with urllib.request.urlopen(req, timeout=60) as resp:
                        while True:
                            line = resp.readline()
                            if not line:
                                break
                            self.wfile.write(line)
                            self.wfile.flush()
                except Exception as stream_err:
                    print(f"Error streaming from vLLM: {stream_err}")
                    err_payload = {"error": str(stream_err)}
                    self.wfile.write(f"data: {json.dumps(err_payload)}\n\n".encode('utf-8'))
                    self.wfile.flush()

            except Exception as e:
                self._send_error(500, f"Agent analysis failed: {e}")

        elif self.path == "/api/chains/save":
            try:
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length)
                payload = json.loads(body.decode("utf-8")) if body else {}

                name = payload.get("name")
                if not name:
                    self._send_error(400, "Missing chain name")
                    return

                # Sanitize name
                safe_name = re.sub(r'[^a-zA-Z0-9_\-]', '', name)
                if not safe_name:
                    self._send_error(400, "Invalid chain name")
                    return

                chains_dir = ".local-understand/chains"
                os.makedirs(chains_dir, exist_ok=True)
                filepath = os.path.join(chains_dir, f"{safe_name}.json")

                payload["name"] = safe_name
                with open(filepath, "w", encoding="utf-8") as f:
                    json.dump(payload, f, indent=2)

                self._send_cors_headers(200)
                response = {"status": "success", "message": f"Chain '{safe_name}' saved successfully"}
                self.wfile.write(json.dumps(response).encode("utf-8"))
            except Exception as e:
                self._send_error(500, f"Save chain failed: {e}")

        elif self.path == "/api/agent/chat":
            try:
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length)
                payload = json.loads(body.decode("utf-8")) if body else {}

                messages = payload.get("messages", [])
                node_id = payload.get("node_id", "chat")
                model_override = payload.get("model", "")
                temperature = float(payload.get("temperature", 0.2))
                provider = payload.get("provider", DEFAULT_PROVIDER)
                api_url = payload.get("api_url", DEFAULT_API_URL)
                api_key = payload.get("api_key", None)

                # Send CORS & Event-Stream headers
                self.send_response(200)
                self.send_header("Access-Control-Allow-Origin", "http://127.0.0.1:5173")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.end_headers()

                # Execute stream helper
                asyncio.run(self._run_llm_stream_helper(
                    messages=messages,
                    model=model_override,
                    temperature=temperature,
                    node_id=node_id,
                    provider=provider,
                    api_url=api_url,
                    api_key=api_key
                ))

                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()

            except Exception as e:
                print(f"Agent chat error: {e}")
                err_payload = {"error": str(e)}
                try:
                    self.wfile.write(f"data: {json.dumps(err_payload)}\n\n".encode('utf-8'))
                    self.wfile.flush()
                except Exception:
                    pass

        elif self.path == "/api/chains/execute":
            try:
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length)
                payload = json.loads(body.decode("utf-8")) if body else {}

                nodes = payload.get("nodes", [])
                edges = payload.get("edges", [])
                stashed_node_ids = payload.get("stashed_node_ids", [])
                
                provider = payload.get("provider", DEFAULT_PROVIDER)
                api_url = payload.get("api_url", DEFAULT_API_URL)
                api_key = payload.get("api_key", None)

                # Send CORS & Event-Stream headers
                self.send_response(200)
                self.send_header("Access-Control-Allow-Origin", "http://127.0.0.1:5173")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.end_headers()

                # Execute the chain asynchronously
                asyncio.run(self._execute_chain_async(nodes, edges, stashed_node_ids, provider, api_url, api_key, payload))

            except Exception as e:
                print(f"Chain execution error: {e}")
                err_payload = {"error": str(e)}
                try:
                    self.wfile.write(f"data: {json.dumps(err_payload)}\n\n".encode('utf-8'))
                    self.wfile.flush()
                except Exception:
                    pass
        else:
            self._send_error(404, "Endpoint not found")

    async def _execute_chain_async(self, nodes, edges, stashed_node_ids, provider, api_url, api_key, payload):
        max_hops = int(payload.get("max_hops", 5))

        # Load current graph to find files and lines
        graph_path = ".local-understand/graph.json"
        nodes_lookup = {}
        if os.path.exists(graph_path):
            try:
                with open(graph_path, "r", encoding="utf-8") as f:
                    graph_data = json.load(f)
                    nodes_lookup = {node['id']: node for node in graph_data.get('nodes', [])}
            except Exception:
                pass

        # Build adjacency lists
        parent_ids = {} # node_id -> list of parent node_ids
        child_ids = {}  # node_id -> list of child node_ids
        for node in nodes:
            nid = node["id"]
            parent_ids[nid] = []
            child_ids[nid] = []

        for edge in edges:
            src = edge["source"]
            tgt = edge["target"]
            if src in parent_ids and tgt in parent_ids:
                child_ids[src].append(tgt)
                parent_ids[tgt].append(src)

        # Outputs store: node_id -> output text
        node_outputs = {}
        visit_counts = {node["id"]: 0 for node in nodes}
        
        # Versioning to support cycle execution and prevent redundant multi-parent runs
        output_versions = {node["id"]: 0 for node in nodes}
        last_consumed_versions = {node["id"]: {p: 0 for p in parent_ids[node["id"]]} for node in nodes}

        # Queue for execution
        # Start with all nodes that have no parents
        queue = [nid for nid in parent_ids if not parent_ids[nid]]

        if not queue:
            queue = [node["id"] for node in nodes if node["type"] == "stashInputNode"]
        if not queue and nodes:
            queue = [nodes[0]["id"]]

        inference_count = 0
        trace_steps = []

        while queue:
            current_id = queue.pop(0)
            current_node = next((n for n in nodes if n["id"] == current_id), None)
            if not current_node:
                continue
                
            # If the node has already executed at least once, check if it needs to re-run.
            # A node needs to re-run if any parent has a newer output version than what was last consumed.
            if current_id in node_outputs:
                parents = parent_ids.get(current_id, [])
                needs_rerun = False
                for p in parents:
                    if output_versions.get(p, 0) > last_consumed_versions.get(current_id, {}).get(p, 0):
                        needs_rerun = True
                        break
                if not needs_rerun:
                    continue

            # Cycle-Aware Topological Ordering Guardrail:
            # Check if all forward parent nodes have executed and yielded output.
            # We skip checking feedback loop back-edges on the first pass to avoid deadlocks.
            parents = parent_ids.get(current_id, [])
            unsatisfied_parents = []
            for p in parents:
                if p not in node_outputs:
                    # Check if p is downstream of current_id (forms a cycle/feedback loop)
                    if not has_path(current_id, p, child_ids):
                        unsatisfied_parents.append(p)
            
            if unsatisfied_parents:
                # Defer execution: we do not execute this node yet.
                # It will be queued again when the remaining parent nodes complete.
                continue
                
            node_type = current_node.get("type")
            node_data = current_node.get("data", {})
            
            if node_type == "stashInputNode":
                input_vector = node_data.get("input_vector", "static")
                if input_vector == "dynamic":
                    node_stashed = stashed_node_ids
                else:
                    node_stashed = node_data.get("stashed_node_ids", [])
                    if not node_stashed:
                        node_stashed = stashed_node_ids
                
                context_block = ""
                # Context caching hierarchy level 1: Check stash's direct static payload
                if input_vector == "static" and node_data.get("payload"):
                    context_block = node_data.get("payload")
                else:
                    # Level 2 & 3: Resolve node payloads from graph metadata or files
                    for snid in node_stashed:
                        node_meta = nodes_lookup.get(snid)
                        payload_content = None
                        if node_meta:
                            payload_content = node_meta.get("payload")
                        
                        if payload_content:
                            filepath = node_meta.get("filepath", "Unknown")
                            lang = node_meta.get("language", "text")
                            context_block += f"### File: {filepath} | Entity: {snid} ({node_meta.get('type')})\n"
                            context_block += f"```{lang}\n{payload_content}\n"
                            if not payload_content.endswith('\n'):
                                context_block += '\n'
                            context_block += "```\n\n"
                        else:
                            if node_meta:
                                filepath = node_meta.get("filepath")
                                if filepath and os.path.exists(filepath):
                                    try:
                                        with open(filepath, "r", encoding="utf-8") as f:
                                            lines = f.readlines()
                                        if node_meta.get("type") == "module":
                                            code_content = "".join(lines)
                                        else:
                                            sl = node_meta.get("start_line")
                                            el = node_meta.get("end_line")
                                            if sl is not None and el is not None:
                                                code_content = "".join(lines[sl-1:el])
                                            else:
                                                code_content = f"# Lines not mapped for node {snid}"
                                        
                                        context_block += f"### File: {filepath} | Entity: {snid} ({node_meta.get('type')})\n"
                                        context_block += f"```{node_meta.get('language') or 'text'}\n{code_content}"
                                        if not code_content.endswith('\n'):
                                            context_block += '\n'
                                        context_block += "```\n\n"
                                    except Exception as e:
                                        context_block += f"### Entity: {snid}\n# Error reading file: {e}\n\n"
                                else:
                                    context_block += f"### Entity: {snid}\n# File not found: {filepath}\n\n"
                            else:
                                context_block += f"### Entity: {snid}\n# Node metadata not found in graph\n\n"

                node_outputs[current_id] = context_block
                
                # Update output versions and consumed parent versions
                output_versions[current_id] = output_versions.get(current_id, 0) + 1
                for p in parent_ids.get(current_id, []):
                    last_consumed_versions[current_id][p] = output_versions.get(p, 0)
                
                self.wfile.write(f"data: {json.dumps({'node_id': current_id, 'status': 'completed', 'output': context_block})}\n\n".encode('utf-8'))
                self.wfile.flush()
                
                for child in child_ids[current_id]:
                    if visit_counts.get(child, 0) < max_hops:
                        queue.append(child)
                        
            elif node_type == "textSlicerNode":
                parent_outputs = []
                for pid in parent_ids[current_id]:
                    if pid in node_outputs:
                        parent_outputs.append(node_outputs[pid])
                input_content = "\n\n".join(parent_outputs)

                slice_type = node_data.get("slice_type", "delimiter")
                rule = node_data.get("rule", "")
                index = node_data.get("index", "0")

                sliced_content = input_content
                try:
                    if slice_type == "delimiter" and rule:
                        unescaped_rule = rule.replace('\\n', '\n').replace('\\t', '\t')
                        parts = input_content.split(unescaped_rule)
                        try:
                            idx = int(index)
                            if 0 <= idx < len(parts):
                                sliced_content = parts[idx]
                            elif idx < 0 and abs(idx) <= len(parts):
                                sliced_content = parts[idx]
                            else:
                                sliced_content = parts[0] if parts else ""
                        except ValueError:
                            sliced_content = parts[0] if parts else ""
                    elif slice_type == "regex" and rule:
                        match = re.search(rule, input_content, re.DOTALL)
                        if match:
                            try:
                                idx = int(index)
                                if idx < len(match.groups()) + 1:
                                    sliced_content = match.group(idx)
                                else:
                                    sliced_content = match.group(0)
                            except ValueError:
                                sliced_content = match.group(0)
                        else:
                            sliced_content = ""
                    elif slice_type == "substring" and rule:
                        idx = input_content.find(rule)
                        if idx != -1:
                            sliced_content = input_content[idx:]
                except Exception as e:
                    sliced_content = f"Error slicing text: {e}"

                node_outputs[current_id] = sliced_content

                # Update output versions and consumed parent versions
                output_versions[current_id] = output_versions.get(current_id, 0) + 1
                for p in parent_ids.get(current_id, []):
                    last_consumed_versions[current_id][p] = output_versions.get(p, 0)

                self.wfile.write(f"data: {json.dumps({'node_id': current_id, 'status': 'completed', 'output': sliced_content})}\n\n".encode('utf-8'))
                self.wfile.flush()

                for child in child_ids[current_id]:
                    if visit_counts.get(child, 0) < max_hops:
                        queue.append(child)

            elif node_type == "contextPadderNode":
                parent_outputs = []
                for pid in parent_ids[current_id]:
                    if pid in node_outputs:
                        parent_outputs.append(node_outputs[pid])
                input_content = "\n\n".join(parent_outputs)

                pad_format = node_data.get("pad_format", "markdown")
                lang = node_data.get("language_tag", "python")
                prefix = node_data.get("prefix_template", "")
                suffix = node_data.get("suffix_template", "")

                padded_content = ""
                if prefix:
                    padded_content += prefix + "\n"
                
                if pad_format == "markdown":
                    padded_content += f"```{lang}\n{input_content}\n```"
                else:
                    padded_content += input_content
                
                if suffix:
                    padded_content += "\n" + suffix

                node_outputs[current_id] = padded_content

                # Update output versions and consumed parent versions
                output_versions[current_id] = output_versions.get(current_id, 0) + 1
                for p in parent_ids.get(current_id, []):
                    last_consumed_versions[current_id][p] = output_versions.get(p, 0)

                self.wfile.write(f"data: {json.dumps({'node_id': current_id, 'status': 'completed', 'output': padded_content})}\n\n".encode('utf-8'))
                self.wfile.flush()

                for child in child_ids[current_id]:
                    if visit_counts.get(child, 0) < max_hops:
                        queue.append(child)

            elif node_type == "agentNode":
                if visit_counts.get(current_id, 0) >= max_hops:
                    self.wfile.write(f"data: {json.dumps({'node_id': current_id, 'status': 'error', 'output': f'Max hops limit ({max_hops}) reached.'})}\n\n".encode('utf-8'))
                    self.wfile.flush()
                    continue
                    
                visit_counts[current_id] = visit_counts.get(current_id, 0) + 1
                inference_count += 1
                
                parent_outputs = []
                for pid in parent_ids[current_id]:
                    if pid in node_outputs:
                        parent_outputs.append(node_outputs[pid])
                
                input_content = "\n\n".join(parent_outputs)
                prompt_template = node_data.get("prompt", "")
                
                if "{input}" in prompt_template:
                    formatted_prompt = prompt_template.replace("{input}", input_content)
                elif "{{input}}" in prompt_template:
                    formatted_prompt = prompt_template.replace("{{input}}", input_content)
                else:
                    formatted_prompt = f"{prompt_template}\n\nContext / Input:\n{input_content}"
                
                self.wfile.write(f"data: {json.dumps({'node_id': current_id, 'status': 'running'})}\n\n".encode('utf-8'))
                self.wfile.flush()
                
                temperature = float(node_data.get("temperature", 0.2))
                model_override = node_data.get("model", "")
                system_prompt = node_data.get("system_prompt", "You are an AI agent step in a visual pipeline.")
                
                full_output = ""
                try:
                    messages = [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": formatted_prompt}
                    ]
                    full_output = await self._run_llm_stream_helper(
                        messages=messages,
                        model=model_override,
                        temperature=temperature,
                        node_id=current_id,
                        provider=provider,
                        api_url=api_url,
                        api_key=api_key
                    )
                except Exception as e:
                    full_output = f"Error during inference: {e}"
                    err_token = f"\n[Error: {e}]"
                    self.wfile.write(f"data: {json.dumps({'node_id': current_id, 'token': err_token})}\n\n".encode('utf-8'))
                    self.wfile.flush()
                
                post_proc = node_data.get("post_processor", "")
                if post_proc == "strip_markdown":
                    full_output = re.sub(r'```[a-zA-Z0-9]*\n', '', full_output)
                    full_output = full_output.replace('```', '')
                elif post_proc == "clean_json":
                    json_match = re.search(r'```json\n(.*?)\n```', full_output, re.DOTALL)
                    if json_match:
                        full_output = json_match.group(1).strip()
                    else:
                        outer_json = re.search(r'(\{.*\})', full_output, re.DOTALL)
                        if outer_json:
                            full_output = outer_json.group(1).strip()
                
                node_outputs[current_id] = full_output
                
                # Update output versions and consumed parent versions
                output_versions[current_id] = output_versions.get(current_id, 0) + 1
                for p in parent_ids.get(current_id, []):
                    last_consumed_versions[current_id][p] = output_versions.get(p, 0)
                
                referenced_files = []
                active_stashed = node_data.get("stashed_node_ids", [])
                if not active_stashed:
                    active_stashed = stashed_node_ids
                for snid in active_stashed:
                    node_meta = nodes_lookup.get(snid)
                    if node_meta and node_meta.get("filepath"):
                        referenced_files.append(node_meta["filepath"])
                referenced_files = list(set(referenced_files))
                
                trace_step = {
                    "agent_name": node_data.get("label", f"Agent Node {current_id}"),
                    "id": f"chain_step_{current_id}_{inference_count}",
                    "prompt": formatted_prompt,
                    "output": full_output,
                    "tools": [],
                    "files": referenced_files
                }
                trace_steps.append(trace_step)
                
                self.wfile.write(f"data: {json.dumps({'node_id': current_id, 'status': 'completed', 'output': full_output, 'prompt': formatted_prompt})}\n\n".encode('utf-8'))
                self.wfile.flush()
                
                for child in child_ids[current_id]:
                    if visit_counts.get(child, 0) < max_hops:
                        queue.append(child)
 
            elif node_type == "globalOutputNode":
                # Collect parent outputs
                parent_outputs = []
                for pid in parent_ids[current_id]:
                    if pid in node_outputs:
                        parent_outputs.append(node_outputs[pid])
                
                combined_output = "\n\n".join(parent_outputs)
                node_outputs[current_id] = combined_output
                
                # Update output versions and consumed parent versions
                output_versions[current_id] = output_versions.get(current_id, 0) + 1
                for p in parent_ids.get(current_id, []):
                    last_consumed_versions[current_id][p] = output_versions.get(p, 0)
                
                self.wfile.write(f"data: {json.dumps({'node_id': current_id, 'status': 'completed', 'output': combined_output})}\n\n".encode('utf-8'))
                self.wfile.flush()
                
                for child in child_ids[current_id]:
                    if visit_counts.get(child, 0) < max_hops:
                        queue.append(child)

        if trace_steps:
            trace_dir = ".local-understand/traces"
            os.makedirs(trace_dir, exist_ok=True)
            trace_path = os.path.join(trace_dir, "run_trace.json")
            with open(trace_path, "w", encoding="utf-8") as f:
                json.dump(trace_steps, f, indent=2)
            try:
                parse_trace_file(trace_path)
            except Exception as e:
                print(f"Error parsing chain trace: {e}")
                
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()

    async def _run_llm_stream_helper(self, messages, model, temperature, node_id, provider, api_url, api_key):
        url = api_url if api_url else "http://127.0.0.1:8000/v1/chat/completions"
        headers = {'Content-Type': 'application/json'}
        if api_key:
            headers['Authorization'] = f"Bearer {api_key}"
            
        model_name = model
        if not model_name or model_name == DEFAULT_MODEL:
            # Auto-detect model if using vLLM/OpenAI compatible or local providers
            if provider in ('vllm', 'public') or "127.0.0.1:8000" in url or "localhost:8000" in url or "chat/completions" in url:
                try:
                    if "/v1/chat/completions" in url:
                        base_url = url.split("/v1/chat/completions")[0]
                        models_url = f"{base_url}/v1/models"
                    elif "/v1" in url:
                        base_url = url.split("/v1")[0]
                        models_url = f"{base_url}/v1/models"
                    else:
                        models_url = "http://127.0.0.1:8000/v1/models"
                    
                    req_models = urllib.request.Request(models_url)
                    if api_key:
                        req_models.add_header('Authorization', f"Bearer {api_key}")
                    with urllib.request.urlopen(req_models, timeout=3) as resp:
                        models_data = json.loads(resp.read().decode('utf-8'))
                        if models_data and 'data' in models_data and len(models_data['data']) > 0:
                            model_name = models_data['data'][0]['id']
                            print(f"Auto-detected OpenAI/vLLM model: {model_name}")
                except Exception as e:
                    print(f"Error auto-detecting vLLM model: {e}")
                    pass
            elif provider == 'ollama' or "11434" in url:
                try:
                    if "/api/" in url:
                        base_url = url.split("/api/")[0]
                        models_url = f"{base_url}/api/tags"
                    else:
                        models_url = "http://127.0.0.1:11434/api/tags"
                    
                    req_models = urllib.request.Request(models_url)
                    with urllib.request.urlopen(req_models, timeout=3) as resp:
                        models_data = json.loads(resp.read().decode('utf-8'))
                        if models_data and 'models' in models_data and len(models_data['models']) > 0:
                            model_name = models_data['models'][0]['name']
                            print(f"Auto-detected Ollama model: {model_name}")
                except Exception as e:
                    print(f"Error auto-detecting Ollama model: {e}")
                    pass

        # Fallback if still empty or un-resolved default
        if not model_name:
            model_name = DEFAULT_MODEL
            
        if provider in ('vllm', 'public') or "chat/completions" in url:
            openai_payload = {
                "model": model_name,
                "messages": messages,
                "stream": True,
                "temperature": temperature
            }
            
            req = urllib.request.Request(
                url,
                data=json.dumps(openai_payload).encode('utf-8'),
                headers=headers
            )
            
            full_output = ""
            def perform_request():
                return urllib.request.urlopen(req, timeout=60)
                
            loop = asyncio.get_event_loop()
            resp = await loop.run_in_executor(None, perform_request)
            
            with resp:
                while True:
                    line = await loop.run_in_executor(None, resp.readline)
                    if not line:
                        break
                    line_str = line.decode('utf-8').strip()
                    if not line_str:
                        continue
                    if line_str.startswith('data: '):
                        data_str = line_str[6:]
                        if data_str == '[DONE]':
                            continue
                        try:
                            parsed = json.loads(data_str)
                            if parsed.get('choices') and parsed['choices'][0].get('delta') and 'content' in parsed['choices'][0]['delta']:
                                token = parsed['choices'][0]['delta']['content']
                                full_output += token
                                self.wfile.write(f"data: {json.dumps({'node_id': node_id, 'token': token})}\n\n".encode('utf-8'))
                                self.wfile.flush()
                        except Exception:
                            pass
            return full_output
        else:
            # Format prompt for non-chat Ollama if it is /api/generate
            prompt_parts = []
            for msg in messages:
                role = msg.get("role", "user").capitalize()
                content = msg.get("content", "")
                prompt_parts.append(f"{role}: {content}")
            prompt_text = "\n\n".join(prompt_parts)

            ollama_payload = {
                "model": model_name or "qwen2.5-coder",
                "prompt": prompt_text,
                "stream": True,
                "options": {
                    "temperature": temperature
                }
            }
            if "/api/chat" in url:
                ollama_payload = {
                    "model": model_name or "qwen2.5-coder",
                    "messages": messages,
                    "stream": True,
                    "options": {
                        "temperature": temperature
                    }
                }
                
            req = urllib.request.Request(
                url,
                data=json.dumps(ollama_payload).encode('utf-8'),
                headers=headers
            )
            
            full_output = ""
            def perform_request():
                return urllib.request.urlopen(req, timeout=60)
                
            loop = asyncio.get_event_loop()
            resp = await loop.run_in_executor(None, perform_request)
            
            with resp:
                while True:
                    line = await loop.run_in_executor(None, resp.readline)
                    if not line:
                        break
                    line_str = line.decode('utf-8').strip()
                    if not line_str:
                        continue
                    try:
                        parsed = json.loads(line_str)
                        if "/api/chat" in url:
                            token = parsed.get("message", {}).get("content", "")
                        else:
                            token = parsed.get("response", "")
                        full_output += token
                        self.wfile.write(f"data: {json.dumps({'node_id': node_id, 'token': token})}\n\n".encode('utf-8'))
                        self.wfile.flush()
                    except Exception:
                        pass
            return full_output

    def _send_error(self, status_code, message):
        """Helper to send a formatted JSON error response."""
        self._send_cors_headers(status_code)
        err_res = {"status": "error", "message": message}
        self.wfile.write(json.dumps(err_res).encode("utf-8"))

def run_server():
    """Start and run the HTTP socket listener."""
    os.makedirs(".local-understand/chains", exist_ok=True)
    os.makedirs(".local-understand/traces", exist_ok=True)
    server_address = ("127.0.0.1", PORT)
    httpd = ThreadedHTTPServer(server_address, GhostGraphRequestHandler)
    print(f"GhostGraph backend server running at http://127.0.0.1:{PORT}...")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping GhostGraph server...")
        httpd.server_close()

if __name__ == "__main__":
    run_server()
