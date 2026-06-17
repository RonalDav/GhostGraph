# GhostGraph 👻🕸️

> ⚠️ **Work in Progress:** GhostGraph is currently an active experiment and prototype. It has bugs, incomplete edge cases, and rough edges. Play around with it, run it locally, and help make it better by telling me what should be handled next before a more open release!

GhostGraph is a lightweight developer tool designed to map codebases and orchestrate multi-agent LLM analysis pipelines directly from your browser (local connections only). 

The philosophy of the project is to minimize overhead. No build steps, no dependency hell—just pure web standards and Python standard libraries. This has the nice side effect of making the tool very easy to deploy and run locally.

---

## 📸 Visual Examples

Here is what GhostGraph looks like in action:

### 1. Code Connectivity Graph
*Mapping out local backend files and function dependencies (this example is from this project with a test repo inside it that is separated as there are no relationships between the two):*
![Code Connectivity Graph](images/code_map_example.png)

### 2. Default Agent Flow
*Connecting context stashes, text slicers, and LLM nodes in the Chain Builder:*
![Default Agent Flow](images/agent_chain_example.png)

---

## 🍃 (Nearly) Zero-Dependency Setup

To keep things as clean and lightweight as possible:
- **Zero npm Install**: The frontend runs entirely on browser-native ESM (using `<script type="importmap">` and fetching React & React Flow via `esm.sh`). There is no build step, no `package.json`, and no `node_modules` directory.
- **Zero pip Install**: The backend gateway is written in pure Python using only standard built-in libraries (such as `http.server`, `urllib.request`, and `ast`). No external python packages are required.

### Quick Start

1. **Start the backend server**:
   ```bash
   python3 backend/server.py
   ```
   *Runs on `http://127.0.0.1:8080` and stores local configurations in `.local-understand/`.*

2. **Serve the frontend**:
   ```bash
   python3 -m http.server 5173 --directory frontend --bind 127.0.0.1
   ```
   *Serves the ESM web interface on `http://127.0.0.1:5173`.*

3. **Open in your browser**:
   Navigate to [http://127.0.0.1:5173](http://127.0.0.1:5173).

---

## 🛠️ Requirements

- **Python 3.x**
- **A modern web browser**
- **A local LLM endpoint** (such as [Ollama](https://ollama.com) running on port `11434` or [vLLM](https://github.com/vllm-project/vllm) / OpenAI compatible API running on port `8000`).

---

## 🗺️ System Topology & Architecture

```mermaid
graph TD
    Browser["React Flow Canvas UI (Port 5173)"] <--> Backend["Python HTTP Gateway (Port 8080)"]
    Backend <--> LLM["vLLM / Ollama API (Port 8000/11434)"]
```

For detailed configurations, security posture, and exports, check out [architecture.md](architecture.md) and [ARCHITECTURE_MIRROR.md](ARCHITECTURE_MIRROR.md).

---

## 🤝 Contributing & Feedback

Since this is a work in progress, I would love your feedback! If you run into issues (e.g. custom model configuration issues, scan timeouts on very large repositories), communicate it in any way you deem appropriate such as via email: davies. notfound@osu.edu.

License: Currently licensed under GNU AGPLv3. Yes, it's a tight license for a janky tool. Consider it a friction layer while I clean up the code and make it better for more languages.