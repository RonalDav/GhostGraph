import os
import re
from html.parser import HTMLParser

class HTMLScanner(HTMLParser):
    def __init__(self, repo_root):
        super().__init__()
        self.repo_root = repo_root
        self.nodes = []
        self.edges = []
        self.sequence_id = 0
        self.module_name = ""
        self.filepath = ""
        self.in_script = False
        self.script_data = []

    def scan(self, filepath):
        self.filepath = filepath
        rel_path = os.path.relpath(filepath, self.repo_root)
        self.module_name = rel_path.replace(os.sep, '.')
        self.nodes = []
        self.edges = []
        self.sequence_id = 0
        self.in_script = False
        self.script_data = []

        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                code = f.read()
            
            # Module node
            lines = code.splitlines()
            module_code = "\n".join(lines[:100])
            if len(lines) > 100:
                module_code += "\n# ... (truncated)"
            
            endpoints = set(re.findall(r'/(?:[a-zA-Z0-9_\-\.]+)(?:/[a-zA-Z0-9_\-\.\*]+)+', code))

            self.nodes.append({
                "id": self.module_name,
                "label": self.module_name,
                "type": "module",
                "language": "html",
                "filepath": rel_path,
                "goal": "",
                "signature": f"document {self.module_name}",
                "is_public": True,
                "_raw_code": module_code,
                "_api_endpoints": list(endpoints)
            })
            
            self.feed(code)

            return self.nodes, self.edges
        except Exception as e:
            print(f"Error reading HTML file {filepath}: {e}")
            return [], []

    def handle_starttag(self, tag, attrs):
        attr_dict = dict(attrs)

        if tag == 'script':
            self.in_script = True
            self.script_data = []
            return

        # Extract external jumps directly
        for k, v in attr_dict.items():
            if v and isinstance(v, str) and (v.startswith('http://') or v.startswith('https://')):
                ext_id = f"ext_{hash(v)}"
                self.nodes.append({
                    "id": ext_id,
                    "label": v,
                    "type": "external",
                    "language": "html",
                    "filepath": self.filepath,
                    "goal": "",
                    "signature": v,
                    "is_public": True,
                    "_raw_code": v
                })
                self.edges.append({
                    "id": f"{self.module_name}->{ext_id}",
                    "source": self.module_name,
                    "target": ext_id,
                    "type": "lateral",
                    "layout_type": "lateral"
                })

    def handle_data(self, data):
        if hasattr(self, 'in_script') and self.in_script:
            self.script_data.append(data)

    def handle_endtag(self, tag):
        if tag == 'script':
            self.in_script = False
            script_code = "".join(self.script_data)
            self.parse_script_code(script_code)

    def parse_script_code(self, js_code):
        if not js_code.strip():
            return
            
        self.sequence_id += 1
        node_id = f"{self.module_name}.script_{self.sequence_id}"
        
        # Extract endpoints using completely generalized path regex
        endpoints = set(re.findall(r'/(?:[a-zA-Z0-9_\-\.]+)(?:/[a-zA-Z0-9_\-\.\*]+)+', js_code))
        
        # We encapsulate the entire JS script block into one node instead of digging down 
        # and generating noisy, detached internal function blocks.
        self.nodes.append({
            "id": node_id,
            "label": f"<script block {self.sequence_id}>",
            "type": "function", # We label it a function so semantic enricher maps internal logic
            "language": "javascript",
            "filepath": os.path.relpath(self.filepath, self.repo_root),
            "goal": "",
            "signature": f"<script_{self.sequence_id}>",
            "is_public": True,
            "_raw_code": js_code,
            "_api_endpoints": list(endpoints)
        })
        
        self.edges.append({
            "id": f"{self.module_name}->{node_id}",
            "source": self.module_name,
            "target": node_id,
            "type": "contains"
        })
