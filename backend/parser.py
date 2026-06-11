import os
import re
import ast
import json
import hashlib
import asyncio
import argparse
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor

from html_scanner import HTMLScanner
from lua_scanner import LuaScanner

COMMON_BUILTINS_AND_METHODS = {
    # Python builtins
    'print', 'len', 'range', 'str', 'int', 'dict', 'list', 'set', 'tuple', 'open', 'abs', 'next', 'iter', 
    'any', 'all', 'sum', 'min', 'max', 'enumerate', 'zip', 'map', 'filter', 'dir', 'getattr', 'setattr', 
    'hasattr', 'isinstance', 'issubclass', 'super', 'type', 'id', 'hash', 'round', 'pow', 'divmod', 
    'repr', 'format', 'input', 'sorted', 'reversed', 'slice', 'self', 'args', 'kwargs', 'id', 'exit', 'quit',
    # Common variable methods / attributes
    'get', 'append', 'extend', 'insert', 'pop', 'remove', 'clear', 'index', 'count', 'sort', 'reverse', 
    'copy', 'keys', 'values', 'items', 'update', 'split', 'join', 'replace', 'find', 'rfind', 
    'startswith', 'endswith', 'strip', 'lstrip', 'rstrip', 'lower', 'upper', 'title', 'capitalize', 
    'isalpha', 'isdigit', 'isalnum', 'isspace', 'encode', 'decode', 'read', 'write', 'close', 'flush', 
    'add', 'union', 'intersection', 'difference', 'symmetric_difference', 'discard', 'groups', 'group', 
    'match', 'search', 'sub', 'test', 'run', 'start', 'stop', 'execute', 'apply', 'call',
    # Rust common methods / functions
    'unwrap', 'expect', 'clone', 'as_ref', 'as_mut', 'to_string', 'to_owned', 'len', 'is_empty', 'contains',
    'insert', 'remove', 'get_mut', 'push', 'pop', 'clear', 'split_whitespace', 'collect', 'map', 'and_then',
    # Lua builtins & methods
    'print', 'pairs', 'ipairs', 'next', 'tostring', 'tonumber', 'type', 'select', 'pcall', 'xpcall', 
    'require', 'insert', 'concat', 'remove', 'sort', 'match', 'gmatch', 'gsub', 'find', 'format',
}

CACHE_DIR = ".local-understand"
CACHE_FILE = os.path.join(CACHE_DIR, "cache.json")
GRAPH_FILE = os.path.join(CACHE_DIR, "graph.json")

# Default LLM Configurations
DEFAULT_PROVIDER = "vllm"
DEFAULT_API_URL = "http://127.0.0.1:8000/v1/chat/completions"
DEFAULT_MODEL = "Qwen/Qwen2.5-Coder-7B-Instruct"

# Thread pool executor for running synchronous urllib calls in threads
thread_pool = ThreadPoolExecutor(max_workers=10)

def compute_md5(filepath):
    """Compute MD5 hash of a file."""
    hasher = hashlib.md5()
    try:
        with open(filepath, 'rb') as f:
            buf = f.read()
            hasher.update(buf)
        return hasher.hexdigest()
    except Exception as e:
        print(f"Error computing MD5 for {filepath}: {e}")
        return None

def read_cache():
    """Load the caching metadata from disk."""
    if not os.path.exists(CACHE_DIR):
        os.makedirs(CACHE_DIR)
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, 'r') as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def write_cache(cache):
    """Save the caching metadata to disk."""
    if not os.path.exists(CACHE_DIR):
        os.makedirs(CACHE_DIR)
    with open(CACHE_FILE, 'w') as f:
        json.dump(cache, f, indent=2)

def write_graph(graph):
    """Write the fully-resolved graph to graph.json.

    This function is a deterministic JSON serializer only. All node creation,
    edge resolution, missing-file classification, and external resource grouping
    must be completed upstream in scan_repo before this is called. No implicit
    node or edge mutations are performed here.
    """
    if not os.path.exists(CACHE_DIR):
        os.makedirs(CACHE_DIR)
    with open(GRAPH_FILE, 'w') as f:
        json.dump(graph, f, indent=2)
    print(f"Graph written: {len(graph['nodes'])} nodes, {len(graph['edges'])} edges.")

def _reconstruct_name(func_node):
    """Reconstruct function/method name from AST node."""
    if isinstance(func_node, ast.Name):
        return func_node.id
    elif isinstance(func_node, ast.Attribute):
        val = _reconstruct_name(func_node.value)
        if val:
            return f"{val}.{func_node.attr}"
        return func_node.attr
    return None

class _PythonScopeVisitor(ast.NodeVisitor):
    """Single-pass O(N) AST visitor that tracks lexical class scope via a LIFO stack.

    Replaces the previous O(N²) pattern in which every function node triggered a
    full re-traversal of the entire tree to locate its containing class.  Instead,
    the visitor pushes the current class name onto `_class_stack` when entering a
    ClassDef and pops it on exit.  Methods that are *directly* inside a class body
    (func_depth == 0 relative to the enclosing class) receive the class prefix;
    nested functions inside other functions do not, preserving the previous
    ID-assignment semantics while reducing complexity to a single linear pass.
    """

    def __init__(self, module_name, filepath, repo_root, lines):
        self.module_name = module_name
        self.filepath = filepath
        self.repo_root = repo_root
        self.lines = lines
        self.nodes = []
        self.edges = []
        # LIFO stack of class names currently in lexical scope
        self._class_stack = []
        # Depth of function nesting; 0 means we are at the top level of a class body
        self._func_depth = 0

    # -------------------------------------------------------------------------
    # Import handlers
    # -------------------------------------------------------------------------

    def visit_Import(self, node):
        for alias in node.names:
            self.edges.append({
                "id": f"{self.module_name}->{alias.name}",
                "source": self.module_name,
                "target": alias.name,
                "type": "import"
            })
        self.generic_visit(node)

    def visit_ImportFrom(self, node):
        if node.module:
            imported_mod = node.module
            if node.level > 0:
                # Simple relative resolution
                mod_parts = self.module_name.split('.')
                imported_mod = ".".join(mod_parts[:-node.level] + [node.module])
            self.edges.append({
                "id": f"{self.module_name}->{imported_mod}",
                "source": self.module_name,
                "target": imported_mod,
                "type": "import"
            })
        self.generic_visit(node)

    # -------------------------------------------------------------------------
    # Class handler — pushes / pops the lexical scope stack
    # -------------------------------------------------------------------------

    def visit_ClassDef(self, node):
        class_name = node.name
        full_class_name = f"{self.module_name}.{class_name}"
        is_public = not class_name.startswith('_')

        start_line = node.lineno
        end_line = getattr(node, 'end_lineno', start_line)
        block_lines = self.lines[start_line - 1:end_line]
        class_code = "\n".join(block_lines)

        docstring = ast.get_docstring(node) or ""
        self.nodes.append({
            "id": full_class_name,
            "label": class_name,
            "type": "class",
            "language": "python",
            "filepath": os.path.relpath(self.filepath, self.repo_root),
            "goal": docstring if docstring else "",
            "signature": f"class {class_name}",
            "is_public": is_public,
            "start_line": start_line,
            "end_line": end_line,
            "_raw_code": class_code
        })

        self.edges.append({
            "id": f"{self.module_name}->{full_class_name}",
            "source": self.module_name,
            "target": full_class_name,
            "type": "contains"
        })

        # Push class scope before visiting children so direct methods see it
        self._class_stack.append(class_name)
        self.generic_visit(node)
        self._class_stack.pop()

    # -------------------------------------------------------------------------
    # Function handlers — resolves parent class from the scope stack in O(1)
    # -------------------------------------------------------------------------

    def _visit_function(self, node):
        func_name = node.name
        # Only attribute a class prefix to functions that sit *directly* inside
        # a class body (func_depth == 0 when called from class scope).  Functions
        # nested inside other functions are treated as module-level to match the
        # previous ID-assignment behaviour.
        parent_class = (
            self._class_stack[-1]
            if (self._class_stack and self._func_depth == 0)
            else None
        )

        full_func_name = (
            f"{self.module_name}.{parent_class}.{func_name}"
            if parent_class else
            f"{self.module_name}.{func_name}"
        )
        is_public = not func_name.startswith('_')

        start_line = node.lineno
        end_line = getattr(node, 'end_lineno', start_line)
        block_lines = self.lines[start_line - 1:end_line]
        line_count = len(block_lines)
        func_code_block = "\n".join(block_lines)

        sig_args = [arg.arg for arg in node.args.args]
        sig = f"def {func_name}({', '.join(sig_args)})"
        if isinstance(node, ast.AsyncFunctionDef):
            sig = "async " + sig

        docstring = ast.get_docstring(node) or ""
        func_endpoints = set(re.findall(r'/(?:[a-zA-Z0-9_\-\.]+)(?:/[a-zA-Z0-9_\-\.\*]+)+', func_code_block))

        self.nodes.append({
            "id": full_func_name,
            "label": f"{parent_class}.{func_name}" if parent_class else func_name,
            "type": "function",
            "language": "python",
            "filepath": os.path.relpath(self.filepath, self.repo_root),
            "goal": docstring if docstring else "",
            "signature": sig,
            "is_public": is_public,
            "line_count": line_count,
            "start_line": start_line,
            "end_line": end_line,
            # Storing code block for semantic queue extraction
            "_raw_code": func_code_block if line_count <= 100 else f"# Block truncated due to limit (Lines: {line_count})\n{sig}\n    # Docstring: {docstring}",
            "_api_endpoints": list(func_endpoints)
        })

        # Contains edge from module to this function
        self.edges.append({
            "id": f"{self.module_name}->{full_func_name}",
            "source": self.module_name,
            "target": full_func_name,
            "type": "contains"
        })

        # Walk this function's body for call edges
        seen_calls = set()
        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                called_name = _reconstruct_name(child.func)
                if not called_name:
                    continue
                parts = called_name.split('.')
                last_part = parts[-1]
                # Filter out common language builtins or variable methods
                if last_part in COMMON_BUILTINS_AND_METHODS:
                    continue
                if called_name not in seen_calls:
                    seen_calls.add(called_name)
                    self.edges.append({
                        "id": f"{full_func_name}->{called_name}",
                        "source": full_func_name,
                        "target": called_name,
                        "type": "calls"
                    })
                if len(parts) > 1 and last_part not in seen_calls:
                    seen_calls.add(last_part)
                    self.edges.append({
                        "id": f"{full_func_name}->{last_part}",
                        "source": full_func_name,
                        "target": last_part,
                        "type": "calls"
                    })

        # Descend into the function body so the visitor can capture any nested
        # class or function definitions at the next scope level
        self._func_depth += 1
        self.generic_visit(node)
        self._func_depth -= 1

    def visit_FunctionDef(self, node):
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node):
        self._visit_function(node)


class PythonScanner:
    """Deterministic parser for Python files using the standard ast library."""

    def __init__(self, repo_root):
        self.repo_root = os.path.abspath(repo_root)

    def get_module_name(self, filepath):
        """Derive python module name from relative filepath."""
        rel_path = os.path.relpath(filepath, self.repo_root)
        if rel_path.endswith('.py'):
            rel_path = rel_path[:-3]
        parts = rel_path.split(os.sep)
        if parts[-1] == '__init__':
            parts = parts[:-1]
        return ".".join(parts)

    def scan(self, filepath):
        """Parse Python file using a single-pass scope-aware visitor (O(N))."""
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                code = f.read()
        except Exception as e:
            print(f"Error reading python file {filepath}: {e}")
            return [], []

        module_name = self.get_module_name(filepath)
        lines = code.splitlines()

        # Extract file snippet for module architectural summary (max 100 lines)
        module_code = "\n".join(lines[:100])
        if len(lines) > 100:
            module_code += "\n# ... (truncated)"

        # Extract API endpoints from full Python code
        module_endpoints = set(re.findall(r'/(?:[a-zA-Z0-9_\-\.]+)(?:/[a-zA-Z0-9_\-\.\*]+)+', code))

        # Module node (built from file metadata, not the AST)
        module_node = {
            "id": module_name,
            "label": module_name,
            "type": "module",
            "language": "python",
            "filepath": os.path.relpath(filepath, self.repo_root),
            "goal": "",
            "signature": f"module {module_name}",
            "is_public": True,
            "_raw_code": module_code,
            "_api_endpoints": list(module_endpoints)
        }

        try:
            tree = ast.parse(code, filename=filepath)
        except SyntaxError as e:
            print(f"Syntax error in {filepath}: {e}")
            return [module_node], []

        # Single O(N) pass: the visitor tracks class scope with a LIFO stack
        visitor = _PythonScopeVisitor(module_name, filepath, self.repo_root, lines)
        visitor.visit(tree)

        return [module_node] + visitor.nodes, visitor.edges


def find_block_end(code, start):
    """Return the index just past the closing brace that matches the opening
    brace at `start`.  Used by RustScanner for brace-balanced block extraction."""
    depth = 0
    i = start
    n = len(code)
    while i < n:
        if code[i] == '{':
            depth += 1
        elif code[i] == '}':
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n  # unterminated block — return end of file as fallback


class RustScanner:
    """Deterministic parser for Rust files using regex and brace balancing."""
    
    def __init__(self, repo_root):
        self.repo_root = os.path.abspath(repo_root)

    def get_module_name(self, filepath):
        """Derive rust module name from relative filepath."""
        rel_path = os.path.relpath(filepath, self.repo_root)
        if rel_path.endswith('.rs'):
            rel_path = rel_path[:-3]
        parts = rel_path.split(os.sep)
        
        # Rust main/lib handling
        if parts[-1] in ("main", "lib"):
            if len(parts) > 1:
                parts = parts[:-1]
        
        # mod.rs pattern
        if parts[-1] == "mod":
            parts = parts[:-1]

        # In Rust, files in src/ are submodules of the crate root. Let's make it intuitive.
        if parts and parts[0] == "src":
            parts = parts[1:]
            
        return "::".join(parts) if parts else "crate"

    def scan(self, filepath):
        """Parse Rust file and extract nodes and edges."""
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                code = f.read()
        except Exception as e:
            print(f"Error reading rust file {filepath}: {e}")
            return [], []

        module_name = self.get_module_name(filepath)
        nodes = []
        edges = []

        # Extract file snippet for module architectural summary (max 100 lines)
        lines = code.splitlines()
        module_code = "\n".join(lines[:100])
        if len(lines) > 100:
            module_code += "\n// ... (truncated)"

        # Extract API endpoints from full Rust code
        module_endpoints = set(re.findall(r'/(?:[a-zA-Z0-9_\-\.]+)(?:/[a-zA-Z0-9_\-\.\*]+)+', code))

        # Create module node
        nodes.append({
            "id": module_name,
            "label": module_name,
            "type": "module",
            "language": "rust",
            "filepath": os.path.relpath(filepath, self.repo_root),
            "goal": "",
            "signature": f"mod {module_name}",
            "is_public": True,
            "_raw_code": module_code,
            "_api_endpoints": list(module_endpoints)
        })

        lines = code.splitlines()

        # 1. Deterministic Use Statements
        use_regex = re.compile(r'^\s*(?:pub\s+)?use\s+([^;]+);', re.MULTILINE)
        for match in use_regex.finditer(code):
            use_path = match.group(1).strip()
            # Simple rust pathways
            # E.g. std::collections::HashMap or crate::utils::helper
            # We will split multiple items inside braces if present, e.g., use path::{a, b};
            if '{' in use_path:
                prefix, suffix = use_path.split('{', 1)
                prefix = prefix.strip()
                suffix = suffix.rstrip('}').strip()
                items = [item.strip() for item in suffix.split(',')]
                for item in items:
                    target_id = f"{prefix}{item}"
                    edges.append({
                        "id": f"{module_name}->{target_id}",
                        "source": module_name,
                        "target": target_id,
                        "type": "import"
                    })
            else:
                edges.append({
                    "id": f"{module_name}->{use_path}",
                    "source": module_name,
                    "target": use_path,
                    "type": "import"
                })

        # 2. Extract structs and functions using sliding brace matching
        # Regex for rust functions: matches visibility, async, safety, and name
        fn_regex = re.compile(
            r'((?:pub(?:\([^)]+\))?\s+)?(?:const\s+)?(?:async\s+)?(?:unsafe\s+)?fn\s+(\w+)\s*(<[^>]+>)?\s*\(([^)]*)\)[^{;]*)\{', 
            re.MULTILINE
        )
        
        # Regex for rust structs
        struct_regex = re.compile(
            r'((?:pub(?:\([^)]+\))?\s+)?struct\s+(\w+)\s*(<[^>]+>)?\s*)\{',
            re.MULTILINE
        )

        # Walk through file and extract brace matching blocks for functions
        for match in fn_regex.finditer(code):
            full_header = match.group(1).strip()
            func_name = match.group(2)
            header_start = match.start()
            brace_start = match.end() - 1

            # Balance braces to find function body end
            body_end = find_block_end(code, brace_start)

            block_code = code[header_start:body_end]
            block_lines = block_code.splitlines()
            line_count = len(block_lines)
            start_line = code[:header_start].count('\n') + 1
            end_line = code[:body_end].count('\n') + 1
            
            full_func_id = f"{module_name}::{func_name}"
            is_public = "pub" in full_header

            # Extract any preceding documentation comment lines
            doc_lines = []
            header_line_idx = code[:header_start].count('\n')
            scan_idx = header_line_idx - 1
            while scan_idx >= 0:
                line_text = lines[scan_idx].strip()
                if line_text.startswith('///'):
                    doc_lines.insert(0, line_text[3:].strip())
                elif line_text.startswith('//'):
                    doc_lines.insert(0, line_text[2:].strip())
                else:
                    break
                scan_idx -= 1
            docstring = "\n".join(doc_lines)

            # Extract API endpoints from Rust function body (generalized path regex)
            func_endpoints = set(re.findall(r'/(?:[a-zA-Z0-9_\-\.]+)(?:/[a-zA-Z0-9_\-\.\*]+)+', block_code))

            nodes.append({
                "id": full_func_id,
                "label": func_name,
                "type": "function",
                "language": "rust",
                "filepath": os.path.relpath(filepath, self.repo_root),
                "goal": docstring if docstring else "",
                "signature": full_header.strip(),
                "is_public": is_public,
                "line_count": line_count,
                "start_line": start_line,
                "end_line": end_line,
                "_raw_code": block_code if line_count <= 100 else f"// Block truncated due to limit (Lines: {line_count})\n{full_header} {{ /* ... */ }}",
                "_api_endpoints": list(func_endpoints)
            })

            edges.append({
                "id": f"{module_name}->{full_func_id}",
                "source": module_name,
                "target": full_func_id,
                "type": "contains"
            })

        # Match structs
        for match in struct_regex.finditer(code):
            full_header = match.group(1).strip()
            struct_name = match.group(2)
            header_start = match.start()
            brace_start = match.end() - 1

            # Balance braces
            body_end = find_block_end(code, brace_start)

            full_struct_id = f"{module_name}::{struct_name}"
            is_public = "pub" in full_header
            start_line = code[:header_start].count('\n') + 1
            end_line = code[:body_end].count('\n') + 1

            struct_code = code[header_start:body_end]
            nodes.append({
                "id": full_struct_id,
                "label": struct_name,
                "type": "struct",
                "language": "rust",
                "filepath": os.path.relpath(filepath, self.repo_root),
                "goal": "",
                "signature": full_header.strip(),
                "is_public": is_public,
                "start_line": start_line,
                "end_line": end_line,
                "_raw_code": struct_code
            })

            edges.append({
                "id": f"{module_name}->{full_struct_id}",
                "source": module_name,
                "target": full_struct_id,
                "type": "contains"
            })

        return nodes, edges

class SemanticEnricher:
    """Uses local vLLM, Ollama, or OpenAI to compute semantic goals and flows."""
    def __init__(self, provider="vllm", api_url="http://127.0.0.1:8000/v1/chat/completions", model="Qwen/Qwen2.5-Coder-7B-Instruct", api_key=None, concurrency=3):
        self.provider = provider
        self.api_url = api_url
        self.model = model
        self.api_key = api_key
        self.llm_call_count = 0
        self.semaphore = asyncio.Semaphore(concurrency)

    async def extract_semantic_logic(self, node_id, node_label, code_block, node_type="function", allow_list=None):
        """Asynchronously call the LLM provider to extract business goals and sibling dependencies."""
        async with self.semaphore:
            guardrail_msg = ""
            if allow_list:
                allow_list_str = ", ".join(json.dumps(item) for item in sorted(allow_list))
                guardrail_msg = f"""
ALLOWED LOCAL SYMBOLS CONSTRAINT:
The code block can only reference or interact with specific local variables, states, or imported dependencies. You MUST select all elements in "data_flow" and "control_flow" strictly from the allowed symbols listed below. Do NOT invent, assume, or output any dependency or name not present in this list:
[{allow_list_str}]
"""
            system_prompt = (
                "You are a senior software architect. Analyze the provided code block/module and extract "
                "its high-level goal and dependencies. Keep descriptions extremely concise and return strictly valid JSON."
            )

            if node_type == "module":
                prompt = f"""Analyze the file/module named `{node_label}` (ID: `{node_id}`).
Module source snippet:
---
{code_block}
---
{guardrail_msg}

Extract:
1. "goal": A concise, one-sentence explanation of what this module does in plain business terms (max 20 words).
2. "data_flow": Important state variables or data structures mutated or updated.
3. "control_flow": Major functions, modules, or services called or triggered.

Return ONLY a valid JSON object matching this schema (do not wrap in markdown or add explanations):
{{
  "goal": "Architectural purpose of this module.",
  "data_flow": ["state_name_1", "state_name_2"],
  "control_flow": ["dependency_name_1", "dependency_name_2"]
}}
"""
            else:
                prompt = f"""Analyze the function/code block named `{node_label}` (ID: `{node_id}`).
Code block:
---
{code_block}
---
{guardrail_msg}

Extract:
1. "goal": A concise, one-sentence explanation of what this code block accomplishes (max 20 words).
2. "data_flow": Local variables, parameters, or states mutated/written to.
3. "control_flow": Functions or methods called/executed.

Return ONLY a valid JSON object matching this schema (do not wrap in markdown or add explanations):
{{
  "goal": "What this function accomplishes.",
  "data_flow": ["var_name_1", "var_name_2"],
  "control_flow": ["func_name_1", "func_name_2"]
}}
"""
            headers = {'Content-Type': 'application/json'}
            if self.api_key:
                headers['Authorization'] = f'Bearer {self.api_key}'

            # vLLM model auto-detection
            model_name = self.model
            if self.provider == "vllm":
                try:
                    # Query /v1/models to detect loaded model name
                    models_url = self.api_url.split('/chat/completions')[0] + '/models'
                    req = urllib.request.Request(models_url, headers=headers)
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        models_data = json.loads(resp.read().decode('utf-8'))
                        if models_data and 'data' in models_data and len(models_data['data']) > 0:
                            model_name = models_data['data'][0]['id']
                            print(f"Auto-detected active vLLM model: {model_name}")
                except Exception as e:
                    print(f"vLLM model auto-detection bypassed/failed: {e}")

            if self.provider == "ollama":
                payload = {
                    "model": model_name,
                    "prompt": f"System: {system_prompt}\n\nUser: {prompt}",
                    "stream": False,
                    "format": "json",
                    "options": {
                        "temperature": 0.0
                    }
                }
            else:  # vllm or public (both use OpenAI chat completions style)
                payload = {
                    "model": model_name,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": prompt}
                    ],
                    "temperature": 0.0
                }
            
            data = json.dumps(payload).encode('utf-8')
            
            def sync_post():
                req = urllib.request.Request(
                    self.api_url, 
                    data=data, 
                    headers=headers
                )
                try:
                    with urllib.request.urlopen(req, timeout=25) as response:
                        return json.loads(response.read().decode('utf-8'))
                except urllib.error.URLError as ue:
                    print(f"Connection error to {self.provider} on {node_id}: {ue}")
                    return None
                except Exception as ex:
                    print(f"Unexpected error querying {self.provider} on {node_id}: {ex}")
                    return None

            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(thread_pool, sync_post)

            if result:
                self.llm_call_count += 1
                try:
                    text_res = None
                    if self.provider == "ollama" and 'response' in result:
                        text_res = result['response']
                    elif (self.provider in ("vllm", "public")) and 'choices' in result:
                        text_res = result['choices'][0]['message']['content']
                    
                    if text_res:
                        # Robust regex parsing to isolate JSON body
                        json_match = re.search(r'(\{.*\})', text_res, re.DOTALL)
                        if json_match:
                            return json.loads(json_match.group(1))
                        return json.loads(text_res.strip())
                except Exception as pe:
                    print(f"Error parsing response for {node_id}: {pe}. Output: {result}")
            return None

async def scan_repo(directory, provider, api_url, model, api_key=None, force_rescan=False):
    """Orchestrates deterministic scans, handles cache changes, and triggers LLM queue."""
    directory = os.path.abspath(directory)
    print(f"Scanning repository: {directory} (Provider: {provider}, Force: {force_rescan})")
    
    # Load cache and existing graph
    cache = {} if force_rescan else read_cache()
    
    existing_graph = {"nodes": [], "edges": []}
    if os.path.exists(GRAPH_FILE):
        try:
            with open(GRAPH_FILE, 'r') as f:
                existing_graph = json.load(f)
        except Exception:
            pass

    # Create mapping of node_id -> node from current graph state to reuse unchanged files
    node_lookup = {node['id']: node for node in existing_graph.get('nodes', [])}

    py_scanner = PythonScanner(directory)
    rust_scanner = RustScanner(directory)
    html_scanner = HTMLScanner(directory)
    lua_scanner = LuaScanner(directory)
    enricher = SemanticEnricher(provider, api_url, model, api_key)

    all_nodes = []
    all_edges = []
    
    # Collect all Python and Rust files in the target directory
    target_files = []
    for root, dirs, files in os.walk(directory):
        # Skip common directories
        if any(d in root for d in ['.git', 'node_modules', 'target', '__pycache__', '.local-understand']):
            continue
        for file in files:
            if file.endswith(('.py', '.rs', '.html', '.lua')):
                target_files.append(os.path.join(root, file))

    print(f"Found {len(target_files)} target source files.")

    # 1. Pre-scan all target files deterministically to build the global module_children map.
    #    Results are stored in file_scan_cache (filepath -> (nodes, edges, module_name)) so
    #    the main enrichment loop below can read from memory instead of re-parsing every file.
    module_children = {}
    file_scan_cache = {}  # filepath -> (nodes, edges, module_name)
    for filepath in target_files:
        if filepath.endswith('.py'):
            nodes, edges = py_scanner.scan(filepath)
            mod_name = py_scanner.get_module_name(filepath)
        elif filepath.endswith('.rs'):
            nodes, edges = rust_scanner.scan(filepath)
            mod_name = rust_scanner.get_module_name(filepath)
        elif filepath.endswith('.html'):
            nodes, edges = html_scanner.scan(filepath)
            mod_name = html_scanner.module_name
        elif filepath.endswith('.lua'):
            nodes, edges = lua_scanner.scan(filepath)
            mod_name = lua_scanner.get_module_name(filepath)
        else:
            continue
        file_scan_cache[filepath] = (nodes, edges, mod_name)
        module_children[mod_name] = [n['id'] for n in nodes if n['type'] in ('function', 'class', 'struct', 'module')]

    new_cache = {}
    pending_enrichments = [] # List of tuples: (node_dict, raw_code, allow_list)
    allow_list_by_module = {}
    
    cached_files_count = 0
    parsed_files_count = 0

    for filepath in target_files:
        md5_hash = compute_md5(filepath)
        cached_info = cache.get(filepath)
        
        # Check if file has changed
        is_changed = force_rescan or not cached_info or cached_info.get("hash") != md5_hash
        
        # Retrieve pre-scanned results from the in-memory cache — no second parse pass needed
        if filepath not in file_scan_cache:
            continue
        nodes, edges, module_name = file_scan_cache[filepath]

        # Compute allow-list of absolute IDs for this file/module
        local_symbols = set()
        for n in nodes:
            if n['type'] in ('function', 'class', 'struct'):
                local_symbols.add(n['id'])
        for edge in edges:
            if edge['type'] == 'import':
                imported_mod = edge['target']
                children = module_children.get(imported_mod, [])
                for child_id in children:
                    local_symbols.add(child_id)
        
        # Save to global mapping
        allow_list_by_module[module_name] = local_symbols

        # Apply Token Compression Rule: Strip absolute paths and keep only base names/terminal suffixes
        short_allow_list = set()
        for sym in local_symbols:
            short_name = sym.split('::')[-1].split('.')[-1]
            short_allow_list.add(short_name)

        if not is_changed and cached_info:
            cached_node_ids = cached_info.get("nodes", [])
            for node in nodes:
                node_id = node['id']
                if node_id in cached_node_ids and node_id in node_lookup:
                    node['goal'] = node_lookup[node_id].get('goal', node['goal'])
                    if 'enriched' in node_lookup[node_id]:
                        node['enriched'] = node_lookup[node_id]['enriched']
            all_nodes.extend(nodes)
            all_edges.extend(edges)
            new_cache[filepath] = cached_info
            cached_files_count += 1
        else:
            print(f"File modified/new: {os.path.basename(filepath)}. Running deterministic parse.")
            enriched_node_ids = []
            for node in nodes:
                node_id = node['id']
                enriched_node_ids.append(node_id)
                # LLM enrichment is bypassed during initial scan
                
            all_nodes.extend(nodes)
            all_edges.extend(edges)
            
            new_cache[filepath] = {
                "hash": md5_hash,
                "nodes": enriched_node_ids
            }
            parsed_files_count += 1

    # Preserve existing semantic edges for nodes that are still enriched and present
    active_enriched_node_ids = {node['id'] for node in all_nodes if node.get('enriched')}
    all_node_ids = {node['id'] for node in all_nodes}
    for edge in existing_graph.get('edges', []):
        if edge.get('type') in ('control_flow', 'data_flow', 'semantic_dependency'):
            if edge.get('source') in active_enriched_node_ids and edge.get('target') in all_node_ids:
                all_edges.append(edge)

    for node in all_nodes:
        if '_raw_code' in node:
            node['payload'] = node.pop('_raw_code')
        elif 'payload' not in node:
            node['payload'] = ''

    # 2. Dynamic API/network route matching to link client/frontend to backend handlers
    client_nodes = []
    server_endpoints = {}  # endpoint -> list of server node IDs
    
    for node in all_nodes:
        endpoints = node.get("_api_endpoints", [])
        if not endpoints:
            continue
            
        filepath = node.get("filepath", "")
        # Determine if client or server
        is_client = (
            node.get("language") in ("html", "lua", "javascript") or
            filepath.startswith("frontend") or
            filepath.startswith("test_project")
        )
        
        if is_client:
            client_nodes.append((node["id"], endpoints))
        else:
            for ep in endpoints:
                if ep not in server_endpoints:
                    server_endpoints[ep] = []
                server_endpoints[ep].append(node["id"])

    # Build a lookup of node_id -> node_dict
    node_lookup = {node['id']: node for node in all_nodes}

    # Create network/data flow edges
    for client_id, endpoints in client_nodes:
        # Find client node code context
        client_node = node_lookup.get(client_id, {})
        client_ctx = client_node.get('payload', '') or client_node.get('goal', '')
        
        for ep in endpoints:
            if ep in server_endpoints:
                for server_id in server_endpoints[ep]:
                    # Completely generalized HTTP/REST flow classifier (no hardcoded URLs)
                    client_ctx_lower = client_ctx.lower() if isinstance(client_ctx, str) else ''
                    server_id_lower = server_id.lower()
                    
                    is_mutation = (
                        any(kw in client_ctx_lower for kw in ('post', 'put', 'delete', 'patch', 'hx-post')) or
                        any(kw in server_id_lower for kw in ('post', 'put', 'delete', 'patch', 'execute', 'save', 'update', 'create'))
                    )
                    
                    edge_type = "control_flow" if is_mutation else "data_flow"
                    
                    edge_id = f"{client_id}->{server_id}"
                    all_edges.append({
                        "id": edge_id,
                        "source": client_id,
                        "target": server_id,
                        "type": edge_type
                    })

    # Post-processing pass to resolve and filter edges
    all_modules = {node['id'] for node in all_nodes if node['type'] == 'module'}
    node_ids = {node['id'] for node in all_nodes}
    
    # Pre-calculate structural sets for high-confidence checks
    contains_pairs = set()
    static_pairs = set()
    for edge in all_edges:
        if edge['type'] == 'contains':
            contains_pairs.add((edge['source'], edge['target']))
        elif edge['type'] in ('calls', 'import'):
            static_pairs.add((edge['source'], edge['target']))
            
    resolved_edges = []
    
    for edge in all_edges:
        target = edge['target']
        source = edge['source']
        edge_type = edge['type']
        
        # Self-Loop Prevention: Strip out any flow-based edges mapping a node directly back to itself
        if source == target:
            continue
            
        # If the target is already a valid node ID, check filters
        if target in node_ids:
            # Check Hierarchy Cleanliness filter
            if edge_type in ('control_flow', 'data_flow') and (source, target) in contains_pairs:
                continue
            # Check Static Precedence filter
            if edge_type in ('control_flow', 'data_flow') and (source, target) in static_pairs:
                continue
            resolved_edges.append(edge)
            continue
            
        # Target needs resolution (suffix matching)
        matches = []
        for nid in node_ids:
            if nid.endswith("." + target) or nid == target:
                matches.append(nid)
        if not matches:
            for nid in node_ids:
                if nid.endswith(target):
                    matches.append(nid)
                    
        # Apply filter based on allowed context list if it is a calls or semantic flow edge
        if edge_type in ('calls', 'control_flow', 'data_flow'):
            # Find containing module prefix for source
            module_prefix = None
            if source in all_modules:
                module_prefix = source
            else:
                for m in all_modules:
                    if source.startswith(m + ".") or source.startswith(m + "::"):
                        if module_prefix is None or len(m) > len(module_prefix):
                            module_prefix = m
            
            allowed_absolute_ids = allow_list_by_module.get(module_prefix, set())
            
            # Filter targets to match allow-list of absolute IDs
            matches = [m for m in matches if m in allowed_absolute_ids]
            
            if not matches:
                # Discard edge completely if resolved targets are out-of-scope (hallucinated)
                continue
                
        if matches:
            # Duplicate the edge for all potential matches (ambiguity handling)
            for match in matches:
                # Do not generate self-loops during resolution
                if source == match:
                    continue
                # Check Hierarchy Cleanliness filter for resolved target
                if edge_type in ('control_flow', 'data_flow') and (source, match) in contains_pairs:
                    continue
                # Check Static Precedence filter for resolved target
                if edge_type in ('control_flow', 'data_flow') and (source, match) in static_pairs:
                    continue
                    
                resolved_edges.append({
                    "id": f"{source}->{match}",
                    "source": source,
                    "target": match,
                    "type": edge_type
                })
        else:
            if edge_type == 'import':
                stdlib_modules = {
                    # Python stdlib
                    'os', 'sys', 'math', 'json', 're', 'asyncio', 'collections', 'typing', 'std', 'crate', 'core', 
                    'alloc', 'string', 'table', 'coroutine', 'concurrent', 'concurrent.futures', 'hashlib', 'urllib',
                    'urllib.request', 'urllib.error', 'argparse', 'time', 'datetime', 'subprocess', 'shutil', 
                    'tempfile', 'threading', 'multiprocessing', 'traceback', 'logging', 'html', 'html.parser', 
                    'xml', 'struct', 'socket', 'select', 'ssl', 'ctypes', 'inspect', 'pathlib', 'functools', 
                    'itertools', 'uuid', 'random', 'abc', 'unittest', 'mock', 'io', 'pickle', 'copy',
                    # Rust stdlib / common internal modules
                    'std', 'core', 'alloc', 'collections', 'env', 'fs', 'io', 'net', 'path', 'process', 
                    'sync', 'thread', 'time', 'convert', 'fmt', 'ops', 'cmp', 'iter', 'option', 'result',
                }
                base_target = target.split('.')[0].split('::')[0]
                if base_target in stdlib_modules or target in stdlib_modules:
                    continue # drop stdlib edge
                
                node_type = 'external' if target.startswith('http') else 'missing_file'
                if not any(n['id'] == target for n in all_nodes):
                    all_nodes.append({
                        "id": target,
                        "label": target,
                        "type": node_type,
                        "language": "unknown",
                        "filepath": "",
                        "goal": f"Unresolved import/resource: {target}",
                        "signature": target,
                        "is_public": True,
                        "payload": target
                    })
                resolved_edges.append(edge)
            else:
                # Discard unresolved call / flow edges to prevent cluttering the graph with language built-ins or variable methods
                pass
            
    # Deduplicate nodes by ID
    deduped_nodes = []
    seen_node_ids = set()
    for node in all_nodes:
        if node['id'] not in seen_node_ids:
            seen_node_ids.add(node['id'])
            deduped_nodes.append(node)
    all_nodes = deduped_nodes

    # Deduplicate edges by (source, target, type)
    deduped_edges = []
    seen_edge_keys = set()
    for edge in resolved_edges:
        key = (edge['source'], edge['target'], edge.get('type', 'dependency'))
        if key not in seen_edge_keys:
            seen_edge_keys.add(key)
            deduped_edges.append(edge)
    all_edges = deduped_edges

    # Save Graph and Cache
    write_cache(new_cache)
    write_graph({"nodes": all_nodes, "edges": all_edges})

    # Write scan progress and summary to scan.log
    try:
        import datetime
        log_path = os.path.join(directory, CACHE_DIR, "scan.log")
        
        # Calculate target file breakdown
        ext_breakdown = {}
        for filepath in target_files:
            _, ext = os.path.splitext(filepath)
            ext = ext.lower()
            ext_breakdown[ext] = ext_breakdown.get(ext, 0) + 1
        ext_str = ", ".join(f"{ext}: {count}" for ext, count in sorted(ext_breakdown.items()))
        
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
                    f"Scan directory: {directory} | "
                    f"Total files: {len(target_files)} ({ext_str}) | "
                    f"Parsed: {parsed_files_count} | "
                    f"Cached: {cached_files_count} | "
                    f"Nodes: {len(all_nodes)} | "
                    f"Edges: {len(all_edges)}\n")
    except Exception as e:
        print(f"Error writing to scan.log: {e}")

    return all_nodes, all_edges, new_cache, enricher.llm_call_count


async def enrich_single_node(directory, node_id, provider, api_url, model, api_key=None):
    """Enriches a single node in the code graph with semantic details, returning the node and new edges."""
    directory = os.path.abspath(directory)
    graph_path = os.path.join(directory, CACHE_DIR, "graph.json")
    
    if not os.path.exists(graph_path):
        raise Exception("Code graph file (graph.json) does not exist. Run a scan first.")

    with open(graph_path, 'r', encoding='utf-8') as f:
        graph = json.load(f)

    target_node = None
    for node in graph.get('nodes', []):
        if node['id'] == node_id:
            target_node = node
            break

    if not target_node:
        raise Exception(f"Node '{node_id}' not found in the graph.")

    # Reconstruct code block from source file if possible, or fallback to saved payload
    code_block = target_node.get('payload', '')
    filepath = target_node.get('filepath')
    if filepath:
        abs_filepath = os.path.join(directory, filepath)
        if os.path.exists(abs_filepath):
            try:
                with open(abs_filepath, 'r', encoding='utf-8') as f:
                    lines = f.readlines()
                start_line = target_node.get('start_line')
                end_line = target_node.get('end_line')
                if start_line is not None and end_line is not None:
                    code_block = "".join(lines[start_line-1:end_line])
                else:
                    code_block = "".join(lines)
            except Exception as e:
                print(f"Fallback to node payload due to file read error: {e}")

    # Find parent module to compute allowed local symbols context
    module_id = None
    if target_node.get('type') == 'module':
        module_id = node_id
    else:
        for edge in graph.get('edges', []):
            if edge.get('type') == 'contains' and edge.get('target') == node_id:
                module_id = edge.get('source')
                break
        if not module_id:
            # Suffix split fallback
            module_id = node_id.split('::')[0].split('.')[0]

    # Gather local symbols and imported modules
    local_symbols = set()
    imported_modules = set()
    for edge in graph.get('edges', []):
        if edge.get('source') == module_id:
            if edge.get('type') == 'contains':
                local_symbols.add(edge.get('target'))
            elif edge.get('type') == 'import':
                imported_modules.add(edge.get('target'))

    # Gather child nodes of imported modules
    for edge in graph.get('edges', []):
        if edge.get('source') in imported_modules and edge.get('type') == 'contains':
            local_symbols.add(edge.get('target'))

    # Build token-compressed short allow list
    short_allow_list = set()
    for sym in local_symbols:
        short_name = sym.split('::')[-1].split('.')[-1]
        short_allow_list.add(short_name)

    enricher = SemanticEnricher(provider, api_url, model, api_key)
    res = await enricher.extract_semantic_logic(
        target_node['id'],
        target_node['label'],
        code_block,
        node_type=target_node['type'],
        allow_list=list(short_allow_list)
    )

    new_edges = []
    if res:
        if 'goal' in res and res['goal']:
            target_node['goal'] = res['goal']
        target_node['enriched'] = True

        all_node_ids = {node['id'] for node in graph.get('nodes', [])}
        contains_pairs = set()
        static_pairs = set()
        for edge in graph.get('edges', []):
            if edge.get('type') == 'contains':
                contains_pairs.add((edge['source'], edge['target']))
            elif edge.get('type') in ('calls', 'import'):
                static_pairs.add((edge['source'], edge['target']))

        source_id = target_node['id']

        def resolve_and_add_edges(target_names, edge_type):
            for tname in target_names:
                tname_clean = tname.strip()
                if not tname_clean:
                    continue

                matches = []
                for nid in all_node_ids:
                    if nid.endswith("." + tname_clean) or nid == tname_clean:
                        matches.append(nid)
                if not matches:
                    for nid in all_node_ids:
                        if nid.endswith(tname_clean):
                            matches.append(nid)

                # Filter by allowed local symbols
                matches = [m for m in matches if m in local_symbols]

                for match in matches:
                    if source_id == match:
                        continue
                    if (source_id, match) in contains_pairs:
                        continue
                    if (source_id, match) in static_pairs:
                        continue

                    edge_id = f"{source_id}->{match}"
                    new_edges.append({
                        "id": edge_id,
                        "source": source_id,
                        "target": match,
                        "type": edge_type
                    })

        if 'control_flow' in res and isinstance(res['control_flow'], list):
            resolve_and_add_edges(res['control_flow'], 'control_flow')
        if 'data_flow' in res and isinstance(res['data_flow'], list):
            resolve_and_add_edges(res['data_flow'], 'data_flow')
        if 'implicit_dependencies' in res and isinstance(res['implicit_dependencies'], list):
            resolve_and_add_edges(res['implicit_dependencies'], 'semantic_dependency')
    else:
        raise Exception("LLM returned no result or failed to parse.")

    return target_node, new_edges


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="GhostGraph Deterministic and Semantic Parser")
    parser.add_argument("--dir", required=True, help="Directory path to scan")
    parser.add_argument("--provider", default=DEFAULT_PROVIDER, choices=["vllm", "ollama", "public"], help="LLM API provider type")
    parser.add_argument("--api-url", default=DEFAULT_API_URL, help="Inference endpoint URL")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Inference model name")
    parser.add_argument("--api-key", default=None, help="Authorization API Key if using public API")
    parser.add_argument("--force", action="store_true", help="Force rescan and rerun LLM inference")

    args = parser.parse_args()

    asyncio.run(scan_repo(args.dir, args.provider, args.api_url, args.model, api_key=args.api_key, force_rescan=args.force))
