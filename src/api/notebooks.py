"""
API for managing Databricks notebooks.
"""

import base64
import logging
from typing import Any, Dict, List, Optional

from src.core.utils import DatabricksAPIError, make_api_request

# Configure logging
logger = logging.getLogger(__name__)


async def import_notebook(
    path: str,
    content: str,
    format: str = "SOURCE",
    language: Optional[str] = None,
    overwrite: bool = False,
) -> Dict[str, Any]:
    """
    Import a notebook into the workspace.
    
    Args:
        path: The path where the notebook should be stored
        content: The content of the notebook (base64 encoded)
        format: The format of the notebook (SOURCE, HTML, JUPYTER, DBC)
        language: The language of the notebook (SCALA, PYTHON, SQL, R)
        overwrite: Whether to overwrite an existing notebook
        
    Returns:
        Empty response on success
        
    Raises:
        DatabricksAPIError: If the API request fails
    """
    logger.info(f"Importing notebook to path: {path}")
    
    # Ensure content is base64 encoded
    if not is_base64(content):
        content = base64.b64encode(content.encode("utf-8")).decode("utf-8")
    
    import_data = {
        "path": path,
        "format": format,
        "content": content,
        "overwrite": overwrite,
    }
    
    if language:
        import_data["language"] = language
        
    return make_api_request("POST", "/api/2.0/workspace/import", data=import_data)


async def export_notebook(
    path: str,
    format: str = "SOURCE",
) -> Dict[str, Any]:
    """
    Export a notebook from the workspace.
    
    Args:
        path: The path of the notebook to export
        format: The format to export (SOURCE, HTML, JUPYTER, DBC)
        
    Returns:
        Response containing the notebook content
        
    Raises:
        DatabricksAPIError: If the API request fails
    """
    logger.info(f"Exporting notebook from path: {path}")
    
    params = {
        "path": path,
        "format": format,
    }
    
    response = make_api_request("GET", "/api/2.0/workspace/export", params=params)
    
    # Optionally decode base64 content
    if "content" in response and format in ["SOURCE", "JUPYTER"]:
        try:
            response["decoded_content"] = base64.b64decode(response["content"]).decode("utf-8")
        except Exception as e:
            logger.warning(f"Failed to decode notebook content: {str(e)}")
            
    return response


async def list_notebooks(path: str) -> Dict[str, Any]:
    """
    List notebooks in a workspace directory.
    
    Args:
        path: The path to list
        
    Returns:
        Response containing the directory listing
        
    Raises:
        DatabricksAPIError: If the API request fails
    """
    logger.info(f"Listing notebooks in path: {path}")
    return make_api_request("GET", "/api/2.0/workspace/list", params={"path": path})


async def delete_notebook(path: str, recursive: bool = False) -> Dict[str, Any]:
    """
    Delete a notebook or directory.
    
    Args:
        path: The path to delete
        recursive: Whether to recursively delete directories
        
    Returns:
        Empty response on success
        
    Raises:
        DatabricksAPIError: If the API request fails
    """
    logger.info(f"Deleting path: {path}")
    return make_api_request(
        "POST", 
        "/api/2.0/workspace/delete", 
        data={"path": path, "recursive": recursive}
    )


async def create_directory(path: str) -> Dict[str, Any]:
    """
    Create a directory in the workspace.
    
    Args:
        path: The path to create
        
    Returns:
        Empty response on success
        
    Raises:
        DatabricksAPIError: If the API request fails
    """
    logger.info(f"Creating directory: {path}")
    return make_api_request("POST", "/api/2.0/workspace/mkdirs", data={"path": path})


async def move_notebook(source_path: str, destination_path: str, overwrite: bool = False) -> Dict[str, Any]:
    """
    Move or rename a notebook or directory in the workspace.

    Args:
        source_path: The current path of the notebook or directory.
        destination_path: The target path (new name/location).
        overwrite: If True, overwrite an existing item at the destination.

    Returns:
        Empty response on success.

    Raises:
        DatabricksAPIError: If the API request fails.
    """
    logger.info(f"Moving workspace item: {source_path!r} -> {destination_path!r}")
    return make_api_request(
        "POST",
        "/api/2.0/workspace/move",
        data={"source_path": source_path, "destination_path": destination_path, "overwrite": overwrite},
    )


async def run_notebook(
    notebook_path: str,
    existing_cluster_id: str,
    parameters: Optional[Dict[str, str]] = None,
    run_name: Optional[str] = None,
    timeout_seconds: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Run a notebook on an existing (shared) cluster using the Runs Submit API.

    Args:
        notebook_path: The workspace path of the notebook to run.
        existing_cluster_id: The ID of the shared cluster to run the notebook on.
        parameters: Optional key/value notebook parameters (base_parameters).
        run_name: Optional display name for the run.
        timeout_seconds: Optional timeout for the run in seconds.

    Returns:
        Response containing the run_id of the submitted run.

    Raises:
        DatabricksAPIError: If the API request fails.
    """
    logger.info(f"Running notebook '{notebook_path}' on cluster '{existing_cluster_id}'")

    notebook_task: Dict[str, Any] = {"notebook_path": notebook_path}
    if parameters:
        notebook_task["base_parameters"] = parameters

    payload: Dict[str, Any] = {
        "existing_cluster_id": existing_cluster_id,
        "notebook_task": notebook_task,
    }
    if run_name:
        payload["run_name"] = run_name
    if timeout_seconds is not None:
        payload["timeout_seconds"] = timeout_seconds

    return make_api_request("POST", "/api/2.1/jobs/runs/submit", data=payload)


def is_base64(content: str) -> bool:
    """
    Check if a string is already base64 encoded.
    
    Args:
        content: The string to check
        
    Returns:
        True if the string is base64 encoded, False otherwise
    """
    try:
        return base64.b64encode(base64.b64decode(content)) == content.encode('utf-8')
    except Exception:
        return False 