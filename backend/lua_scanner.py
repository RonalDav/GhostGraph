import os
import re

class LuaScanner:
    def __init__(self, repo_root):
        self.repo_root = os.path.abspath(repo_root)
        self.stdlib_modules = {'os', 'sys', 'math', 'string', 'table', 'coroutine', 'debug', 'io', 'package', 'utf8'}

    def get_module_name(self, filepath):
        rel_path = os.path.relpath(filepath, self.repo_root)
        if rel_path.endswith('.lua'):
            rel_path = rel_path[:-4]
        return rel_path.replace(os.sep, '.')

    def scan(self, filepath):
        self.filepath = filepath
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                code = f.read()
        except Exception as e:
            print(f"Error reading Lua file {filepath}: {e}")
            return [], []

        module_name = self.get_module_name(filepath)
        nodes = []
        edges = []

        lines = code.splitlines()
        module_code = "\n".join(lines[:100])
        if len(lines) > 100:
            module_code += "\n-- ... (truncated)"

        # Generalized path segment matching
        module_endpoints = set(re.findall(r'/(?:[a-zA-Z0-9_\-\.]+)(?:/[a-zA-Z0-9_\-\.\*]+)+', code))

        nodes.append({
            "id": module_name,
            "label": module_name,
            "type": "module",
            "language": "lua",
            "filepath": os.path.relpath(filepath, self.repo_root),
            "goal": "",
            "signature": f"module {module_name}",
            "is_public": True,
            "_raw_code": module_code,
            "_api_endpoints": list(module_endpoints)
        })

        # State tracking loop
        i = 0
        n = len(code)
        
        state = 'NORMAL'
        string_char = ''
        
        # Track depth of blocks
        block_stack = []
        
        # Helper to push a block
        def push_block(btype, name=None, idx=0):
            block_stack.append({'type': btype, 'name': name, 'start': idx})
            
        def pop_block(idx):
            if block_stack:
                popped = block_stack.pop()
                if popped['type'] == 'function':
                    # Extract function node
                    func_name = popped['name'] or 'anonymous'
                    func_code = code[popped['start']:idx+3] # include 'end'
                    func_endpoints = set(re.findall(r'/(?:[a-zA-Z0-9_\-\.]+)(?:/[a-zA-Z0-9_\-\.\*]+)+', func_code))
                    node_id = f"{module_name}.{func_name}"
                    nodes.append({
                        "id": node_id,
                        "label": func_name,
                        "type": "function",
                        "language": "lua",
                        "filepath": os.path.relpath(filepath, self.repo_root),
                        "goal": "",
                        "signature": f"function {func_name}()",
                        "is_public": True,
                        "_raw_code": func_code[:500] + ("..." if len(func_code) > 500 else ""),
                        "_api_endpoints": list(func_endpoints)
                    })
                    edges.append({
                        "id": f"{module_name}->{node_id}",
                        "source": module_name,
                        "target": node_id,
                        "type": "contains"
                    })

        while i < n:
            char = code[i]
            
            if state == 'NORMAL':
                if char in ("'", '"'):
                    state = 'STRING'
                    string_char = char
                    i += 1
                    continue
                elif char == '-' and i + 1 < n and code[i+1] == '-':
                    if i + 3 < n and code[i+2] == '[' and code[i+3] in ('[', '='):
                        state = 'MULTI_COMMENT'
                        i += 4
                    else:
                        state = 'COMMENT'
                        i += 2
                    continue
                elif char == '[' and i + 1 < n and code[i+1] in ('[', '='):
                    state = 'MULTI_STRING'
                    i += 2
                    continue
                
                # Check for keywords (very naive word boundaries)
                def is_word_boundary(idx):
                    if idx < 0 or idx >= n: return True
                    return not (code[idx].isalnum() or code[idx] == '_')
                
                if is_word_boundary(i-1):
                    if code.startswith("function", i) and is_word_boundary(i+8):
                        j = i + 8
                        while j < n and code[j].isspace(): j += 1
                        name_start = j
                        while j < n and (code[j].isalnum() or code[j] in ('_', '.', ':')): j += 1
                        func_name = code[name_start:j] if j > name_start else "anonymous"
                        push_block('function', func_name, i)
                        i += 8
                        continue
                    elif code.startswith("do", i) and is_word_boundary(i+2):
                        push_block('do', idx=i)
                        i += 2
                        continue
                    elif code.startswith("if", i) and is_word_boundary(i+2):
                        push_block('if', idx=i)
                        i += 2
                        continue
                    elif code.startswith("while", i) and is_word_boundary(i+5):
                        push_block('while', idx=i)
                        i += 5
                        continue
                    elif code.startswith("for", i) and is_word_boundary(i+3):
                        push_block('for', idx=i)
                        i += 3
                        continue
                    elif code.startswith("repeat", i) and is_word_boundary(i+6):
                        push_block('repeat', idx=i)
                        i += 6
                        continue
                    elif code.startswith("end", i) and is_word_boundary(i+3):
                        pop_block(i)
                        i += 3
                        continue
                    elif code.startswith("until", i) and is_word_boundary(i+5):
                        if block_stack and block_stack[-1]['type'] == 'repeat':
                            pop_block(i)
                        i += 5
                        continue
                    elif code.startswith("require", i) and is_word_boundary(i+7):
                        j = i + 7
                        while j < n and code[j] in ' ("\'': j += 1
                        req_start = j
                        while j < n and code[j] not in ' )"\'': j += 1
                        req_name = code[req_start:j]
                        if req_name and req_name not in self.stdlib_modules:
                            node_type = 'external' if req_name.startswith('http') else 'missing_file'
                            nodes.append({
                                "id": req_name,
                                "label": req_name,
                                "type": node_type,
                                "language": "lua",
                                "filepath": self.filepath if hasattr(self, 'filepath') else "",
                                "goal": "",
                                "signature": req_name,
                                "is_public": True,
                                "_raw_code": req_name
                            })
                            edges.append({
                                "id": f"{module_name}->{req_name}",
                                "source": module_name,
                                "target": req_name,
                                "type": "import"
                            })
                        i = j
                        continue

            elif state == 'STRING':
                if char == '\\': i += 2; continue
                if char == string_char: state = 'NORMAL'
            
            elif state == 'COMMENT':
                if char == '\n': state = 'NORMAL'
            
            elif state == 'MULTI_COMMENT':
                if char == ']' and i + 1 < n and code[i+1] == ']':
                    state = 'NORMAL'
                    i += 1
            
            elif state == 'MULTI_STRING':
                if char == ']' and i + 1 < n and code[i+1] == ']':
                    state = 'NORMAL'
                    i += 1
                    
            i += 1

        return nodes, edges
