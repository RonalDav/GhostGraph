# GhostGraph 👻🕸️

**GhostGraph is purpose built for solving code dependency webs and strives to be the go to tool for software engineers to understand and analyze codebases with custom agent flows.**

GhostGraph is an interactive, lightweight developer tool designed to map codebases deterministically and orchestrate multi-agent LLM analysis pipelines directly from your browser (no internet required). By compiling static code definitions and runtime execution traces into visual graph topologies, GhostGraph enables you to quickly understand codebase dependencies and use custom agent pipelines to ask questions about your codebase the way you want to ask them. 

---

## 🚀 Key Features

* **Visual Code Map**: Displays code dependencies, module imports, and function signatures in an interactive force-directed graph canvas powered by React Flow.
* **Chain Builder**: Connect agent nodes, context tools, text slicers, and output nodes graphically to design custom analysis chains.
* **Runtime Trace Ingestion**: Parses JSON or text-based agent execution traces and maps them directly onto the code canvas to track how agents interact with your files.
* **Seed Presets**: Includes default agent pipeline flows ready to run out of the box.

---

## 🛠️ Requirements & Setup

GhostGraph has minimal dependencies:
* **Python 3.x**
* **A modern web browser**
* **Local or Remote LLM Endpoint** (such as [Ollama](https://ollama.com) running on port `11434` or [vLLM](https://github.com/vllm-project/vllm) / OpenAI compatible API running on port `8000`).

### Running Locally

1. **Start the Backend Server**:
   ```bash
   python3 backend/server.py
   ```
   *By default, this runs on `http://127.0.0.1:8080` and creates your local workspace directory `.local-understand` to persist graphs, logs, and presets.*

2. **Serve the Frontend Canvas**:
   ```bash
   python3 -m http.server 5173 --directory frontend --bind 127.0.0.1
   ```
   *Serves the ESM web interface on `http://127.0.0.1:5173`.*

3. **Open in Browser**:
   Navigate to [http://127.0.0.1:5173](http://127.0.0.1:5173).

---

## 🗺️ System Topology

For detailed port configurations and security posture, refer to the [architecture.md](file:///home/fcon/Research/symphonyPort/architecture.md) document. A mirror of the codebase exports can be found in the [ARCHITECTURE_MIRROR.md](file:///home/fcon/Research/symphonyPort/ARCHITECTURE_MIRROR.md) map.

```mermaid
graph TD
    Browser["React Flow Canvas UI (Port 5173)"] <--> Backend["Python HTTP Gateway (Port 8080)"]
    Backend <--> LLM["vLLM / Ollama API (Port 8000/11434)"]
```

---

## ⚠️ Lingering Problems & Roadmap Notes


* **Custom Model Configuration**: Currently has some compatibility with local vLLM models/Ollama endpoints on standard local ports, though support for public APIs needs to be verified.
* **Async Scanning Blockers**: Repository scans execute synchronously inside request threads; large repositories may trigger timeouts depending on standard HTTP library response speeds. Workaround: start with a smaller subfolder of a repository for testing. 
* **Validation of Connectivity**: Further work is needed to ensure the parsing tools correctly extract all connectivity information and that the visual representation of the graph accurately reflects the codebase.
* **Compatibility**: GhostGraph has not been checked on systems outside of WSL2 yet. 
* **Code Accessibility**: GhostGraph is meant to make codebases more accessible, yet it lacks sufficient tooling for directly observing the code segment of interest.
* **Custom Agent Transparency**: In order to make GhostGraph agent tooling more effective, it will need to be more transparent, showing what the custom agents are doing, what inputs they are using, and enabling the user interventions feature to work correctly. 


---
## ⚖️ Licensing & Commercial Use

This project is dual-licensed to support both open-source innovation and independent creator (student) rights:

1. **Open-Source & Individual Use:** This project is licensed under the **GNU AGPLv3**. It is 100% free for students, hobbyists, researchers, and open-source contributors to run locally, modify, and explore. 
2. **Commercial & Enterprise Use:** The AGPLv3 copyleft provisions apply to all network-hosted, cloud, or closed-source enterprise applications. If you are a company looking to integrate this static code-graph parser, multi-agent chain orchestration, or semantic codebase analysis engine into a proprietary product or commercial workflow, **the AGPLv3 terms apply unless a commercial license is granted.**

### 💼 Open-Source Teams & Recruiters
I am an advocate for open-source AI infrastructure and code-intelligence tooling! I built this architecture to demonstrate modular agent pipeline execution, AST-based dependency mapping, and interactive graph visualizations that I believe are a critical component of the next generation of AI-driven software development.

If your team is working on similar code-graph mapping or agent/orchestration frameworks and you are interested in how I mapped this out, **I am actively seeking internships or full-time roles in AI** and would love to walk you through the system design. Let's chat: davies.notfound at osu.edu.