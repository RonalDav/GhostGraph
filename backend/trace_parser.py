import os
import re
import json

GRAPH_FILE = ".local-understand/graph.json"

def load_graph():
    """Load the existing code graph from graph.json."""
    if os.path.exists(GRAPH_FILE):
        try:
            with open(GRAPH_FILE, 'r') as f:
                return json.load(f)
        except Exception:
            pass
    return {"nodes": [], "edges": []}

def save_graph(graph):
    """Write the updated graph back to graph.json."""
    os.makedirs(os.path.dirname(GRAPH_FILE), exist_ok=True)
    with open(GRAPH_FILE, 'w') as f:
        json.dump(graph, f, indent=2)
    print(f"Agent Trace Nodes merged. Graph now contains {len(graph['nodes'])} nodes and {len(graph['edges'])} edges.")

class TraceParser:
    """Parses agent traces (prompts -> outputs -> tools) and merges them into the code graph."""

    def __init__(self):
        pass

    def parse_json_trace(self, filepath):
        """Parse structured JSON traces containing agent interaction logs."""
        nodes = []
        edges = []
        try:
            with open(filepath, 'r') as f:
                traces = json.load(f)
                if not isinstance(traces, list):
                    traces = [traces]
        except Exception as e:
            print(f"Error reading JSON trace {filepath}: {e}")
            return [], []

        for idx, trace in enumerate(traces):
            agent_name = trace.get("agent_name", "UnknownAgent")
            step_id = trace.get("id", f"agent_step_{idx}_{os.path.basename(filepath)}")
            prompt = trace.get("prompt", "")
            output = trace.get("output", "")
            tools = trace.get("tools", [])
            files = trace.get("files", [])

            # Summary for display
            goal_summary = prompt[:80] + "..." if len(prompt) > 80 else prompt

            # 1. Create Agent Trace Node
            agent_node = {
                "id": step_id,
                "label": f"{agent_name} (Step {idx+1})",
                "type": "agent",
                "language": "agent_trace",
                "filepath": os.path.basename(filepath),
                "goal": goal_summary,
                "prompt": prompt,
                "output": output,
                "tools": tools,
                "signature": f"agent {agent_name}",
                "is_public": True
            }
            nodes.append(agent_node)

            # 2. Create Tool Nodes and link agent to tools
            for tool in tools:
                tool_node_id = f"tool:{tool}"
                tool_node = {
                    "id": tool_node_id,
                    "label": tool,
                    "type": "tool",
                    "language": "agent_tool",
                    "filepath": "",
                    "goal": f"System tool: {tool}",
                    "signature": f"tool {tool}",
                    "is_public": True
                }
                nodes.append(tool_node)

                edges.append({
                    "id": f"{step_id}->{tool_node_id}",
                    "source": step_id,
                    "target": tool_node_id,
                    "type": "calls_tool"
                })

            # 3. Connect agent nodes to source files they touched/referenced
            for ref_file in files:
                # We try to link directly to the python/rust module if possible
                # If ref_file is a filepath, normalize it to match code node ids
                norm_file = os.path.normpath(ref_file)
                edges.append({
                    "id": f"{step_id}->{norm_file}",
                    "source": step_id,
                    "target": norm_file,
                    "type": "agent_link"
                })

            # Link consecutive agent steps chronologically
            if idx > 0:
                prev_step_id = traces[idx-1].get("id", f"agent_step_{idx-1}_{os.path.basename(filepath)}")
                edges.append({
                    "id": f"{prev_step_id}->{step_id}",
                    "source": prev_step_id,
                    "target": step_id,
                    "type": "sequence"
                })

        return nodes, edges

    def parse_text_trace(self, filepath):
        """Regex parse raw unstructured text logs for agent, file, and tool interactions."""
        nodes = []
        edges = []
        try:
            with open(filepath, 'r') as f:
                content = f.read()
        except Exception as e:
            print(f"Error reading text trace {filepath}: {e}")
            return [], []

        # Split content into step-like sections or scan sequentially
        # Look for patterns like:
        # Agent: PlannerAgent
        # Prompt: ...
        # Output: ...
        # Tools: [write_to_file, grep_search]
        # Files: [backend/parser.py]
        
        # Simple step matching based on "Agent: "
        step_pattern = re.compile(
            r'Agent:\s*(\w+).*?Prompt:\s*(.*?)(?=Agent:|$)', 
            re.DOTALL
        )
        
        steps = step_pattern.findall(content)
        
        for idx, (agent_name, raw_block) in enumerate(steps):
            step_id = f"text_agent_step_{idx}_{os.path.basename(filepath)}"
            
            # Extract output
            output_match = re.search(r'Output:\s*(.*?)(?=Tools:|Files:|$)', raw_block, re.DOTALL)
            output = output_match.group(1).strip() if output_match else ""
            
            # Extract tools
            tools_match = re.search(r'Tools:\s*\[(.*?)\]', raw_block)
            tools = [t.strip() for t in tools_match.group(1).split(',')] if tools_match and tools_match.group(1) else []
            
            # Extract files
            files_match = re.search(r'Files:\s*\[(.*?)\]', raw_block)
            files = [f.strip() for f in files_match.group(1).split(',')] if files_match and files_match.group(1) else []

            # Clean prompts
            prompt_match = re.search(r'^(.*?)(?=Output:|Tools:|Files:|$)', raw_block, re.DOTALL)
            prompt = prompt_match.group(1).strip() if prompt_match else ""
            
            goal_summary = prompt[:80] + "..." if len(prompt) > 80 else prompt

            agent_node = {
                "id": step_id,
                "label": f"{agent_name} (Text Step {idx+1})",
                "type": "agent",
                "language": "agent_trace",
                "filepath": os.path.basename(filepath),
                "goal": goal_summary,
                "prompt": prompt,
                "output": output,
                "tools": tools,
                "signature": f"agent {agent_name}",
                "is_public": True
            }
            nodes.append(agent_node)

            for tool in tools:
                if not tool:
                    continue
                tool_node_id = f"tool:{tool}"
                tool_node = {
                    "id": tool_node_id,
                    "label": tool,
                    "type": "tool",
                    "language": "agent_tool",
                    "filepath": "",
                    "goal": f"System tool: {tool}",
                    "signature": f"tool {tool}",
                    "is_public": True
                }
                nodes.append(tool_node)

                edges.append({
                    "id": f"{step_id}->{tool_node_id}",
                    "source": step_id,
                    "target": tool_node_id,
                    "type": "calls_tool"
                })

            for ref_file in files:
                if not ref_file:
                    continue
                norm_file = os.path.normpath(ref_file)
                edges.append({
                    "id": f"{step_id}->{norm_file}",
                    "source": step_id,
                    "target": norm_file,
                    "type": "agent_link"
                })

            if idx > 0:
                prev_step_id = f"text_agent_step_{idx-1}_{os.path.basename(filepath)}"
                edges.append({
                    "id": f"{prev_step_id}->{step_id}",
                    "source": prev_step_id,
                    "target": step_id,
                    "type": "sequence"
                })

        return nodes, edges

def merge_traces_to_graph(trace_nodes, trace_edges):
    """Integrates trace nodes/edges with the main code graph, preventing duplicates."""
    graph = load_graph()
    
    # Track existing node/edge IDs to avoid duplication
    existing_node_ids = {node['id'] for node in graph.get('nodes', [])}
    existing_edge_ids = {edge['id'] for edge in graph.get('edges', [])}

    for node in trace_nodes:
        if node['id'] not in existing_node_ids:
            graph['nodes'].append(node)
            existing_node_ids.add(node['id'])

    for edge in trace_edges:
        if edge['id'] not in existing_edge_ids:
            graph['edges'].append(edge)
            existing_edge_ids.add(edge['id'])

    save_graph(graph)

def parse_trace_file(filepath):
    """Determines trace file format and runs trace analysis."""
    print(f"Parsing trace file: {filepath}")
    parser = TraceParser()
    if filepath.endswith('.json'):
        nodes, edges = parser.parse_json_trace(filepath)
    else:
        nodes, edges = parser.parse_text_trace(filepath)
    
    if nodes:
        merge_traces_to_graph(nodes, edges)
    else:
        print(f"No agent trace steps extracted from {filepath}.")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="GhostGraph Agent Trace Log Parser")
    parser.add_argument("--trace", required=True, help="Path to trace log file (.json or text log)")
    args = parser.parse_args()

    parse_trace_file(args.trace)
