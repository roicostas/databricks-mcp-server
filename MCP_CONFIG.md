# Configuring the Databricks MCP Server in VS Code

This guide covers how to set up and use the Databricks MCP server in VS Code so that GitHub Copilot can interact with your Databricks workspace via the tools exposed by this server.

---

## Prerequisites

- **VS Code** with the **GitHub Copilot** extension installed and signed in
- **Python 3.10+**
- **`uv`** *(optional)* — a faster alternative to `pip` for creating the venv and installing packages. Plain `pip` works equally well.

---

## Step 1 – Clone the repository

Clone the `master` branch to a fixed, permanent location on your machine. The path you choose here is the one you will reference in every `.vscode/mcp.json` you create.

```bash
git clone -b master https://github.com/roicostas/databricks-mcp-server.git ~/tools/databricks-mcp-server
cd ~/tools/databricks-mcp-server
```

> **Tip:** Keep this clone separate from the projects that consume it. A good location is `~/tools/` or `~/.local/share/`.

---

## Step 2 – Set up the virtual environment

**With `uv` (recommended for speed):**
```bash
cd ~/tools/databricks-mcp-server
uv venv
source .venv/bin/activate          # macOS / Linux
# .\.venv\Scripts\activate          # Windows (PowerShell)
uv pip install -e .
```

**With standard `pip`:**
```bash
cd ~/tools/databricks-mcp-server
python3 -m venv .venv
source .venv/bin/activate          # macOS / Linux
# .\.venv\Scripts\activate          # Windows (PowerShell)
pip install -e .
```

Once the venv is created, `uv` is no longer needed — the MCP server runs directly via the venv Python interpreter.

---

## Step 3 – Configure `mcp.json`

The `mcp.json` file tells VS Code how to launch the server. It contains a `servers` object with one entry per MCP server. For this server you need to provide:

- **`command` / `args`**: how to invoke the Python interpreter from the venv and start the server module.
- **`cwd`**: the root of the cloned repo (required so the `src` package is importable).
- **`env`**: the Databricks credentials. Set `DATABRICKS_HOST` to your workspace URL and `DATABRICKS_TOKEN` to a personal access token (generate one at **User Settings → Developer → Access tokens** in the Databricks UI).

> **Security:** Avoid committing a `mcp.json` that contains hard-coded tokens. Either add it to `.gitignore`, or replace the literal values with `"${env:DATABRICKS_HOST}"` / `"${env:DATABRICKS_TOKEN}"` — VS Code substitutes those from your OS environment at runtime.

### Where to place `mcp.json`

Choose the scope that fits your needs:

| Scope | Linux path | Windows path |
|---|---|---|
| **All workspaces (user-wide)** | `~/.config/Code/User/mcp.json` | `%USERPROFILE%\AppData\Roaming\Code\User\mcp.json` |
| **Single project only** | `<project-root>/.vscode/mcp.json` | `<project-root>\.vscode\mcp.json` |

> User-wide configuration is recommended — you set it up once and every project has access. If both locations define a server with the same name, the project-level entry takes precedence.

### Linux configuration

```json
{
  "servers": {
    "databricks": {
      "type": "stdio",
      "command": "$HOME/tools/databricks-mcp-server/.venv/bin/python",
      "args": ["-m", "src.server.databricks_mcp_server"],
      "cwd": "$HOME/tools/databricks-mcp-server",
      "env": {
        "DATABRICKS_HOST": "https://<your-workspace>.azuredatabricks.net",
        "DATABRICKS_TOKEN": "<your-personal-access-token>"
      }
    }
  }
}
```

### Windows configuration

```json
{
  "servers": {
    "databricks": {
      "type": "stdio",
      "command": "C:\\Users\\<you>\\tools\\databricks-mcp-server\\.venv\\Scripts\\python.exe",
      "args": ["-m", "src.server.databricks_mcp_server"],
      "cwd": "C:/Users/<you>/tools/databricks-mcp-server",
      "env": {
        "DATABRICKS_HOST": "https://<your-workspace>.azuredatabricks.net",
        "DATABRICKS_TOKEN": "<your-personal-access-token>"
      }
    }
  }
}
```

---

## Step 4 – Enable the MCP server in VS Code

1. Open the project folder in VS Code.
2. Open the **Chat** panel (`Ctrl+Alt+I` / `⌃⌥I`).
3. Switch the chat mode to **Agent** (click the mode selector in the chat input bar).
4. Click the **Tools** button (wrench icon) to confirm that a `databricks` section is listed and its tools are visible.

If the server is not listed, open **Output → MCP** to inspect startup errors.

---

## Customizations

### Change the server name

Edit the `"databricks"` key in `mcp.json` to any name you prefer. Update references in chat prompts accordingly.

### Override the log level

Add `LOG_LEVEL` to the `env` block:
```json
"env": {
  "LOG_LEVEL": "DEBUG",
  ...
}
```

Logs are written to `databricks_mcp.log` in the repo root.

### Point to a non-default SQL warehouse

```json
"env": {
  "DATABRICKS_SQL_WAREHOUSE_ID": "<warehouse-id>",
  ...
}
```

### Use a workspace-specific clone

If different projects need to target different Databricks workspaces, clone the repo multiple times (or use git worktrees) and point each project's `mcp.json` to the appropriate clone with its own `.env`.

---

## Available Tools

| Tool | Description |
|--- |--- |
| `list_clusters` | List all clusters |
| `get_cluster` | Get details of a specific cluster |
| `start_cluster` | Start a terminated cluster |
| `terminate_cluster` | Terminate a running cluster |
| `list_jobs` | List all jobs |
| `run_job` | Trigger a job run |
| `list_runs` | List job runs (filterable by job, active/completed) |
| `get_run` | Get details of a specific run |
| `get_run_output` | Get results/logs of a completed run |
| `get_spark_metrics` | Parse Spark event log and return performance metrics |
| `list_notebooks` | List notebooks in a workspace path |
| `export_notebook` | Export a notebook (SOURCE / HTML / JUPYTER / DBC) |
| `import_notebook` | Create or overwrite a notebook |
| `move_notebook` | Move or rename a notebook |
| `run_notebook` | Run a notebook on an existing shared cluster (Runs Submit API) |
| `list_files` | List DBFS files |
| `list_sql_warehouses` | List SQL warehouses |
| `execute_sql` | Execute SQL and return results |
| `list_uc_catalogs` | List Unity Catalog catalogs |
| `describe_uc_catalog` | List schemas in a catalog |
| `describe_uc_schema` | List tables in a schema |
| `describe_uc_table` | Full column details and optional lineage |
| `search_uc_tables` | Search tables by name pattern across catalogs |

---

## Troubleshooting

| Symptom | Resolution |
|--- |--- |
| Server not listed in Tools panel | Check that `.vscode/mcp.json` is valid JSON and VS Code is reloaded (`Developer: Reload Window`) |
| `ModuleNotFoundError: No module named 'src'` | Verify `cwd` in `mcp.json` points to the cloned repo root |
| `DATABRICKS_HOST must start with http://` | The host environment variable is not set; check your shell profile and restart VS Code |
| `401 Unauthorized` from Databricks | Token is invalid or expired; generate a new one in the Databricks UI |
| Tools visible but calls time out | Confirm network connectivity to the Databricks host and that the token has the required permissions |
