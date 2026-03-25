"""
API for Unity Catalog operations in Databricks.

Provides functions to list and describe Unity Catalog assets (catalogs, schemas, tables)
and optionally retrieve table lineage information via system.access.table_lineage.
"""

import json
import logging
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from src.core.utils import DatabricksAPIError, make_api_request

logger = logging.getLogger(__name__)


def _is_valid_uc_identifier(name: str) -> bool:
    """Return True if *name* is a valid single UC identifier (no dots, safe chars only)."""
    return bool(name) and all(c.isalnum() or c in ("_", "-") for c in name)


def _is_valid_table_name(full_name: str) -> bool:
    """Validate a three-part UC table name (catalog.schema.table) to prevent injection."""
    parts = full_name.split(".")
    if len(parts) != 3:
        return False
    return all(_is_valid_uc_identifier(p) for p in parts)


def _fmt_columns(columns: List[Dict[str, Any]]) -> List[str]:
    """Format a list of column dicts into Markdown bullet lines."""
    if not columns:
        return ["  - *No column information available.*"]
    lines = []
    for col in columns:
        col_type = col.get("type_text") or col.get("type_name") or "N/A"
        nullable = "nullable" if col.get("nullable", True) else "not nullable"
        col_comment = col.get("comment", "")
        desc = f": {col_comment}" if col_comment else ""
        lines.append(f"  - **{col.get('name', '')}** (`{col_type}`, {nullable}){desc}")
    return lines


async def list_catalogs() -> str:
    """
    List all Unity Catalog catalogs with their names, descriptions, and types.

    Returns:
        Markdown-formatted string listing all accessible catalogs.
    """
    logger.info("Listing UC catalogs")
    data = make_api_request("GET", "/api/2.1/unity-catalog/catalogs")
    catalogs = data.get("catalogs", [])

    lines = ["# Unity Catalogs\n"]
    if not catalogs:
        lines.append("*No catalogs found.*")
        return "\n".join(lines)

    lines.append(f"Found {len(catalogs)} catalog(s):\n")
    for cat in catalogs:
        name = cat.get("name", "Unknown")
        comment = cat.get("comment", "")
        cat_type = cat.get("catalog_type", "")
        type_str = f" `[{cat_type}]`" if cat_type else ""
        desc = f" — {comment}" if comment else ""
        lines.append(f"- **{name}**{type_str}{desc}")

    return "\n".join(lines)


async def describe_catalog(catalog_name: str) -> str:
    """
    Describe a Unity Catalog by listing all its schemas with names and descriptions.

    Args:
        catalog_name: Name of the Unity Catalog to describe.

    Returns:
        Markdown-formatted string summarising the catalog's schemas.
    """
    logger.info(f"Describing UC catalog: {catalog_name}")
    data = make_api_request(
        "GET",
        "/api/2.1/unity-catalog/schemas",
        params={"catalog_name": catalog_name},
    )
    schemas = data.get("schemas", [])

    lines = [f"# Catalog Summary: **{catalog_name}**\n"]
    if not schemas:
        lines.append(f"*No schemas found in catalog `{catalog_name}`.*")
        return "\n".join(lines)

    lines.append(f"Showing {len(schemas)} schema(s) found in catalog `{catalog_name}`:\n")
    for schema in schemas:
        name = schema.get("name", "Unknown")
        comment = schema.get("comment", "")
        desc = f" — {comment}" if comment else ""
        lines.append(f"- **{name}**{desc}")

    return "\n".join(lines)


async def describe_schema(
    catalog_name: str,
    schema_name: str,
    include_columns: bool = False,
) -> str:
    """
    Describe a Unity Catalog schema by listing its tables and optionally their columns.

    Args:
        catalog_name: Name of the catalog containing the schema.
        schema_name: Name of the schema to describe.
        include_columns: If True, include column details for each table.

    Returns:
        Markdown-formatted string describing the schema and its tables.
    """
    full_schema = f"{catalog_name}.{schema_name}"
    logger.info(f"Describing UC schema: {full_schema}")

    lines = [f"# Schema Details: **{full_schema}**\n"]

    # Fetch schema-level description
    try:
        schema_data = make_api_request(
            "GET",
            f"/api/2.1/unity-catalog/schemas/{quote(full_schema, safe='')}",
        )
        comment = schema_data.get("comment", "")
        if comment:
            lines.append(f"**Description**: {comment}\n")
    except Exception:
        pass

    # Fetch tables
    tables_data = make_api_request(
        "GET",
        "/api/2.1/unity-catalog/tables",
        params={"catalog_name": catalog_name, "schema_name": schema_name},
    )
    tables = tables_data.get("tables", [])

    lines.append(f"## Tables in Schema `{schema_name}`\n")
    if not tables:
        lines.append("*No tables found in this schema.*")
        return "\n".join(lines)

    for i, table in enumerate(tables):
        full_name = table.get("full_name", "")
        table_name = table.get("name", "Unknown")
        comment = table.get("comment", "")
        table_type = table.get("table_type", "")

        lines.append(f"### Table: **{full_name or table_name}**")
        if comment:
            lines.append(f"\n**Description**: {comment}")
        if table_type:
            lines.append(f"\n**Type**: `{table_type}`")

        if include_columns:
            columns = table.get("columns", [])
            # Table listing may not include columns — fetch full details if needed
            if not columns and full_name:
                try:
                    detail = make_api_request(
                        "GET",
                        f"/api/2.1/unity-catalog/tables/{quote(full_name, safe='')}",
                    )
                    columns = detail.get("columns", [])
                except Exception:
                    pass
            lines.append("\n#### Columns")
            lines.extend(_fmt_columns(columns))

        if i < len(tables) - 1:
            lines.append("\n=============\n")
        else:
            lines.append("")

    return "\n".join(lines)


async def describe_table(
    full_table_name: str,
    include_lineage: bool = False,
    warehouse_id: Optional[str] = None,
) -> str:
    """
    Describe a Unity Catalog table including columns, partitioning, and optional lineage.

    Args:
        full_table_name: Fully qualified three-part table name (catalog.schema.table).
        include_lineage: If True, fetch upstream/downstream lineage and notebook dependencies.
        warehouse_id: SQL warehouse ID required for lineage queries. If not provided and
                      include_lineage is True, lineage is skipped.

    Returns:
        Markdown-formatted string describing the table.
    """
    logger.info(f"Describing UC table: {full_table_name}")

    try:
        table = make_api_request(
            "GET",
            f"/api/2.1/unity-catalog/tables/{quote(full_table_name, safe='')}",
        )
    except DatabricksAPIError as e:
        return (
            f"# Error: Could Not Retrieve Table Details\n"
            f"**Table:** `{full_table_name}`\n"
            f"**Details:**\n```\n{e.message}\n```"
        )

    lines = [f"# Table: **{full_table_name}**\n"]

    comment = table.get("comment", "")
    table_type = table.get("table_type", "")
    data_source_format = table.get("data_source_format", "")

    if comment:
        lines.append(f"**Description**: {comment}\n")

    meta_parts = []
    if table_type:
        meta_parts.append(f"**Type**: `{table_type}`")
    if data_source_format:
        meta_parts.append(f"**Format**: `{data_source_format}`")
    if meta_parts:
        lines.append(" | ".join(meta_parts) + "\n")

    # Partition columns
    columns = table.get("columns", [])
    partition_cols = sorted(
        [c for c in columns if c.get("partition_index") is not None],
        key=lambda c: c.get("partition_index", 0),
    )

    lines.append("## Partition Columns")
    if partition_cols:
        for col in partition_cols:
            lines.append(f"- `{col.get('name')}`")
    else:
        lines.append("- *This table is not partitioned or partition key information is unavailable.*")

    lines.append("\n## Columns")
    lines.extend(_fmt_columns(columns))

    # Lineage section
    lines.append("\n## Lineage Information")
    if not include_lineage:
        lines.append("- *Lineage fetching skipped as per request.*")
    elif not warehouse_id:
        lines.append(
            "- *Lineage fetching skipped: `warehouse_id` is required to query lineage. "
            "Pass the `warehouse_id` parameter to enable this.*"
        )
    else:
        lineage = await _get_table_lineage(full_table_name, warehouse_id)
        _append_lineage_md(lines, lineage)

    return "\n".join(lines)


async def _get_table_lineage(table_full_name: str, warehouse_id: str) -> Dict[str, Any]:
    """
    Query system.access.table_lineage for upstream/downstream tables and notebook deps.

    Args:
        table_full_name: Fully qualified table name (catalog.schema.table).
        warehouse_id: SQL warehouse ID to run the lineage query.

    Returns:
        Dict with upstream_tables, downstream_tables, notebooks_reading, notebooks_writing.
    """
    from src.api import sql as sql_api

    if not _is_valid_table_name(table_full_name):
        return {"error": f"Invalid table name format: '{table_full_name}'. Expected catalog.schema.table."}

    lineage_sql = (
        "SELECT source_table_full_name, target_table_full_name, entity_type, entity_metadata "
        "FROM system.access.table_lineage "
        f"WHERE source_table_full_name = '{table_full_name}' "
        f"   OR target_table_full_name = '{table_full_name}' "
        "ORDER BY event_time DESC LIMIT 100"
    )

    try:
        raw = await sql_api.execute_and_wait(statement=lineage_sql, warehouse_id=warehouse_id)
        formatted = sql_api.format_sql_results(raw)
    except Exception as e:
        return {"error": str(e)}

    upstream: set = set()
    downstream: set = set()
    nb_reading: Dict[str, str] = {}
    nb_writing: Dict[str, str] = {}

    for row in formatted.get("rows", []):
        src = row.get("source_table_full_name")
        tgt = row.get("target_table_full_name")
        meta_raw = row.get("entity_metadata")

        if tgt == table_full_name and src and src != table_full_name:
            upstream.add(src)
        if src == table_full_name and tgt and tgt != table_full_name:
            downstream.add(tgt)

        if meta_raw:
            try:
                meta = json.loads(meta_raw) if isinstance(meta_raw, str) else meta_raw
                nb_id = meta.get("notebook_id")
                nb_path = meta.get("notebook_path", "")
                if nb_id:
                    label = f"`{nb_path}`" if nb_path.startswith("/") else f"notebook_id:{nb_id}"
                    if tgt == table_full_name:
                        nb_writing[nb_id] = label
                    elif src == table_full_name:
                        nb_reading[nb_id] = label
            except Exception:
                pass

    return {
        "upstream_tables": sorted(upstream),
        "downstream_tables": sorted(downstream),
        "notebooks_reading": sorted(nb_reading.values()),
        "notebooks_writing": sorted(nb_writing.values()),
    }


def _append_lineage_md(lines: List[str], lineage: Dict[str, Any]) -> None:
    """Append lineage details to a Markdown lines list."""
    if lineage.get("error"):
        lines.append(f"- *Could not retrieve lineage: {lineage['error']}*")
        return

    upstream = lineage.get("upstream_tables", [])
    downstream = lineage.get("downstream_tables", [])
    nb_reading = lineage.get("notebooks_reading", [])
    nb_writing = lineage.get("notebooks_writing", [])

    if upstream:
        lines.append("\n### Upstream Tables (tables this table reads from):")
        lines.extend([f"- `{t}`" for t in upstream])

    if downstream:
        lines.append("\n### Downstream Tables (tables that read from this table):")
        lines.extend([f"- `{t}`" for t in downstream])

    if nb_reading:
        lines.append("\n### Notebooks Reading from this Table:")
        lines.extend([f"- {nb}" for nb in nb_reading])

    if nb_writing:
        lines.append("\n### Notebooks Writing to this Table:")
        lines.extend([f"- {nb}" for nb in nb_writing])

    if not any([upstream, downstream, nb_reading, nb_writing]):
        lines.append("- *No table or notebook dependencies found in the lineage system.*")


async def search_tables(
    name_pattern: str,
    catalog_name: Optional[str] = None,
    schema_name_pattern: Optional[str] = None,
    max_results: int = 50,
) -> str:
    """
    Search Unity Catalog tables by name pattern across all (or a specific) catalog/schema.

    Uses the Unity Catalog ``/tables/summary`` endpoint which supports SQL LIKE-style
    patterns (``%`` and ``_`` wildcards) for the table and schema name filters.

    Args:
        name_pattern: LIKE-style pattern applied to the table name (e.g. ``%sales%``).
        catalog_name: Optional catalog to restrict the search.
        schema_name_pattern: Optional LIKE-style pattern applied to the schema name.
        max_results: Maximum number of results to return (default 50, max 200).

    Returns:
        Markdown-formatted string listing matching tables.
    """
    logger.info(
        f"Searching UC tables: pattern={name_pattern!r} catalog={catalog_name!r} "
        f"schema_pattern={schema_name_pattern!r}"
    )

    params: Dict[str, Any] = {
        "table_name_pattern": name_pattern,
        "max_results": max(1, min(int(max_results), 200)),
    }
    if catalog_name:
        params["catalog_name"] = catalog_name
    if schema_name_pattern:
        params["schema_name_pattern"] = schema_name_pattern

    data = make_api_request("GET", "/api/2.1/unity-catalog/tables/summary", params=params)
    tables = data.get("tables", [])

    scope_parts = []
    if catalog_name:
        scope_parts.append(f"catalog `{catalog_name}`")
    if schema_name_pattern:
        scope_parts.append(f"schema pattern `{schema_name_pattern}`")
    scope = f" in {', '.join(scope_parts)}" if scope_parts else " across all catalogs/schemas"

    lines = [f"# Unity Catalog Table Search: `{name_pattern}`{scope}\n"]

    if not tables:
        lines.append("*No matching tables found.*")
        return "\n".join(lines)

    lines.append(f"Found {len(tables)} matching table(s):\n")
    for t in tables:
        full_name = t.get("full_name", "")
        table_type = t.get("table_type", "")
        type_str = f" `[{table_type}]`" if table_type else ""
        lines.append(f"- **{full_name}**{type_str}")

    next_token = data.get("next_page_token")
    if next_token:
        lines.append(f"\n*Results truncated — more tables exist beyond the {max_results} shown.*")

    return "\n".join(lines)
