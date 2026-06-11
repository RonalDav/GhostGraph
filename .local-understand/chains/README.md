# GhostGraph Preset Chains

This directory stores your custom visual agent pipelines created with the GhostGraph Agent Chain Builder. 

Each preset is saved as a single self-contained JSON file containing the React Flow nodes and edges layout and configuration.

## Migration & Sharing

To share or migrate a pipeline, simply copy its `.json` file from this folder into the `.local-understand/chains/` folder of another workspace. GhostGraph will automatically scan this folder on startup and make the presets available in the **Presets Directory** dropdown list.

## JSON File Format Specification

The saved JSON object adheres to the following structure:

```json
{
  "name": "example-pipeline",
  "nodes": [
    {
      "id": "stash-1716834000000",
      "type": "stashInputNode",
      "position": { "x": 100, "y": 150 },
      "data": {
        "stashed_node_ids": [
          "backend/parser.py:scan_repo",
          "frontend/index.html:App"
        ]
      }
    },
    {
      "id": "agent-1716834000001",
      "type": "agentNode",
      "position": { "x": 350, "y": 150 },
      "data": {
        "label": "Architect Agent",
        "system_prompt": "You are a software Architect agent. Focus on structural layout, abstraction design, and design patterns.",
        "prompt": "Evaluate this codebase stash for decoupling opportunities:\n\n{input}",
        "model": "Qwen/Qwen2.5-Coder-7B-Instruct",
        "temperature": 0.2,
        "status": "idle",
        "output": "",
        "post_processor": "strip_markdown"
      }
    }
  ],
  "edges": [
    {
      "id": "reactflow__edge-stash-1716834000000-agent-1716834000001",
      "source": "stash-1716834000000",
      "target": "agent-1716834000001"
    }
  ]
}
```

### Properties Reference

#### `stashInputNode` Data fields
* `stashed_node_ids` (Array of Strings): The list of entities stashed from the main Code Map.

#### `agentNode` Data fields
* `label` (String): Display name of the agent node.
* `system_prompt` (String): Persona or system instructions defining the agent's behavior.
* `prompt` (String): The query template. You must include `{input}` or `{{input}}` to specify where parent context/output flows will be injected.
* `model` (String): Optional model override (e.g. `Qwen/Qwen2.5-Coder-14B-Instruct-AWQ`). If left blank, it falls back to the active global provider endpoint's default model.
* `temperature` (Number): Float range `0.0` to `1.0` representing model generation temperature.
* `post_processor` (String): Optional response formatter:
  - `strip_markdown`: Strips code blocks fence tags (e.g. ` ```python ... ``` `).
  - `clean_json`: Extracts raw JSON strings from markdown outputs.
