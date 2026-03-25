#!/usr/bin/env python
"""
Databricks MCP Server - Direct Usage Example

This example tests the Databricks MCP server end-to-end by launching it as a
subprocess and communicating with it over the MCP stdio protocol.
"""

import asyncio
import json
import logging
import os
import sys
from typing import Any, Dict, List

# Add the parent directory to the Python path so the server module is importable
root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, root)

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


def print_section_header(title: str) -> None:
    print(f"\n{title}")
    print("=" * len(title))


def print_clusters(clusters: List[Dict[str, Any]]) -> None:
    print_section_header("Databricks Clusters")
    for i, cluster in enumerate(clusters, 1):
        print(f"\nCluster {i}:")
        print(f"  ID: {cluster.get('cluster_id')}")
        print(f"  Name: {cluster.get('cluster_name')}")
        print(f"  State: {cluster.get('state')}")
        print(f"  Spark Version: {cluster.get('spark_version')}")
        print(f"  Node Type: {cluster.get('node_type_id')}")


def print_notebooks(notebooks: List[Dict[str, Any]], path: str) -> None:
    print_section_header(f"Databricks Notebooks in {path}")
    for item in notebooks:
        if item.get("object_type") == "NOTEBOOK":
            print(f"\nNotebook: {item.get('path')}")
        elif item.get("object_type") == "DIRECTORY":
            print(f"Directory: {item.get('path')}")


def print_jobs(jobs: List[Dict[str, Any]]) -> None:
    print_section_header("Databricks Jobs")
    for i, job in enumerate(jobs, 1):
        print(f"\nJob {i}:")
        print(f"  ID: {job.get('job_id')}")
        print(f"  Name: {job.get('settings', {}).get('name')}")
        print(f"  Created: {job.get('created_time')}")


async def call_tool(session: ClientSession, tool_name: str, arguments: dict) -> Any:
    result = await session.call_tool(tool_name, arguments)
    if result.content:
        text = result.content[0].text
        try:
            outer = json.loads(text)
            # Server returns [{"text": json.dumps(data)}]; FastMCP serialises
            # the dict as the TextContent text, so unwrap one extra layer.
            if isinstance(outer, dict) and "text" in outer:
                return json.loads(outer["text"])
            return outer
        except json.JSONDecodeError:
            return text
    return None


async def main() -> None:
    print("\nDatabricks MCP Server - Direct Usage Example")
    print("=============================================")

    if not os.environ.get("DATABRICKS_HOST") or not os.environ.get("DATABRICKS_TOKEN"):
        logger.error("Please set DATABRICKS_HOST and DATABRICKS_TOKEN environment variables")
        sys.exit(1)

    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "src.server.databricks_mcp_server"],
        env={**os.environ, "PYTHONPATH": root},
    )

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            logger.info("MCP session initialized")

            # List clusters
            logger.info("Listing Databricks clusters...")
            data = await call_tool(session, "list_clusters", {})
            if data and "error" not in data:
                print_clusters(data.get("clusters", []))
            else:
                logger.error(f"Error listing clusters: {data}")

            # List notebooks at root
            logger.info("Listing Databricks notebooks...")
            data = await call_tool(session, "list_notebooks", {"path": "/"})
            if data and "error" not in data:
                print_notebooks(data.get("objects", []), "/")
            else:
                logger.error(f"Error listing notebooks: {data}")

            # List jobs
            logger.info("Listing Databricks jobs...")
            data = await call_tool(session, "list_jobs", {})
            if data and "error" not in data:
                print_jobs(data.get("jobs", []))
            else:
                logger.error(f"Error listing jobs: {data}")


if __name__ == "__main__":
    asyncio.run(main())
