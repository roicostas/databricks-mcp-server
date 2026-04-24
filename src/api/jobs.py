"""
API for managing Databricks jobs.
"""

import base64
import json
import logging
from typing import Any, Dict, List, Optional

import requests

from src.core.config import settings
from src.core.utils import DatabricksAPIError, make_api_request, _scrub_token

# Configure logging
logger = logging.getLogger(__name__)


async def create_job(job_config: Dict[str, Any]) -> Dict[str, Any]:
    """
    Create a new Databricks job.
    
    Args:
        job_config: Job configuration
        
    Returns:
        Response containing the job ID
        
    Raises:
        DatabricksAPIError: If the API request fails
    """
    logger.info("Creating new job")
    return make_api_request("POST", "/api/2.0/jobs/create", data=job_config)


async def run_job(job_id: int, notebook_params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Run a job now.
    
    Args:
        job_id: ID of the job to run
        notebook_params: Optional parameters for the notebook
        
    Returns:
        Response containing the run ID
        
    Raises:
        DatabricksAPIError: If the API request fails
    """
    logger.info(f"Running job: {job_id}")
    
    run_params = {"job_id": job_id}
    if notebook_params:
        run_params["notebook_params"] = notebook_params
        
    return make_api_request("POST", "/api/2.0/jobs/run-now", data=run_params)


async def list_jobs() -> Dict[str, Any]:
    """
    List all jobs.
    
    Returns:
        Response containing a list of jobs
        
    Raises:
        DatabricksAPIError: If the API request fails
    """
    logger.info("Listing all jobs")
    return make_api_request("GET", "/api/2.0/jobs/list")


async def get_job(job_id: int) -> Dict[str, Any]:
    """
    Get information about a specific job.
    
    Args:
        job_id: ID of the job
        
    Returns:
        Response containing job information
        
    Raises:
        DatabricksAPIError: If the API request fails
    """
    logger.info(f"Getting information for job: {job_id}")
    return make_api_request("GET", "/api/2.0/jobs/get", params={"job_id": job_id})


async def update_job(job_id: int, new_settings: Dict[str, Any]) -> Dict[str, Any]:
    """
    Update an existing job.
    
    Args:
        job_id: ID of the job to update
        new_settings: New job settings
        
    Returns:
        Empty response on success
        
    Raises:
        DatabricksAPIError: If the API request fails
    """
    logger.info(f"Updating job: {job_id}")
    
    update_data = {
        "job_id": job_id,
        "new_settings": new_settings
    }
    
    return make_api_request("POST", "/api/2.0/jobs/update", data=update_data)


async def delete_job(job_id: int) -> Dict[str, Any]:
    """
    Delete a job.
    
    Args:
        job_id: ID of the job to delete
        
    Returns:
        Empty response on success
        
    Raises:
        DatabricksAPIError: If the API request fails
    """
    logger.info(f"Deleting job: {job_id}")
    return make_api_request("POST", "/api/2.0/jobs/delete", data={"job_id": job_id})


async def get_run(run_id: int) -> Dict[str, Any]:
    """
    Get information about a specific job run.
    
    Args:
        run_id: ID of the run
        
    Returns:
        Response containing run information
        
    Raises:
        DatabricksAPIError: If the API request fails
    """
    logger.info(f"Getting information for run: {run_id}")
    return make_api_request("GET", "/api/2.0/jobs/runs/get", params={"run_id": run_id})


async def list_runs(
    job_id: Optional[int] = None,
    active_only: bool = False,
    completed_only: bool = False,
    limit: int = 25,
) -> Dict[str, Any]:
    """
    List job runs, optionally filtered by job.

    Args:
        job_id: Optional job ID to filter runs
        active_only: Return only active runs
        completed_only: Return only completed runs
        limit: Maximum number of runs to return (max 1000)

    Returns:
        Response containing a list of runs

    Raises:
        DatabricksAPIError: If the API request fails
    """
    logger.info(f"Listing runs (job_id={job_id})")
    params: Dict[str, Any] = {"limit": limit}
    if job_id is not None:
        params["job_id"] = job_id
    if active_only:
        params["active_only"] = True
    if completed_only:
        params["completed_only"] = True
    return make_api_request("GET", "/api/2.1/jobs/runs/list", params=params)


async def get_run_output(run_id: int) -> Dict[str, Any]:
    """
    Get the output of a job run.

    For single-task runs, returns the task output directly.
    For multi-task runs, fetches output for each task run individually and
    returns them keyed by task_key.

    Args:
        run_id: ID of the parent run (or individual task run)

    Returns:
        Response containing the run output(s)

    Raises:
        DatabricksAPIError: If the API request fails
    """
    logger.info(f"Getting output for run: {run_id}")
    run = make_api_request("GET", "/api/2.1/jobs/runs/get", params={"run_id": run_id})
    tasks = run.get("tasks", [])
    if not tasks:
        # Single-task or legacy run — call get-output directly
        return make_api_request("GET", "/api/2.1/jobs/runs/get-output", params={"run_id": run_id})

    # Multi-task run: collect output for every task that has its own run_id
    task_outputs: Dict[str, Any] = {}
    for task in tasks:
        task_key = task.get("task_key", str(task.get("run_id", "")))
        task_run_id = task.get("run_id")
        if task_run_id is None:
            task_outputs[task_key] = {"error": "no run_id for task"}
            continue
        try:
            out = make_api_request(
                "GET", "/api/2.1/jobs/runs/get-output", params={"run_id": task_run_id}
            )
            task_outputs[task_key] = out
        except Exception as exc:
            task_outputs[task_key] = {"error": str(exc)}

    return {"run_id": run_id, "task_outputs": task_outputs}


async def get_spark_metrics(run_id: int) -> Dict[str, Any]:
    """
    Read the Spark event log for a completed job run and return structured metrics.

    Requires the job cluster to have:
        spark.eventLog.enabled = true
        spark.eventLog.dir     = /Volumes/<catalog>/<schema>/<volume>/...

    The event log path is discovered automatically from the run's cluster spec.
    The log is read via the Databricks Files API (Unity Catalog Volumes).

    Args:
        run_id: ID of the job run

    Returns:
        Dict with keys:
            event_log_path    – resolved path of the log file
            application       – app name, start/end ms
            jobs              – list of Spark jobs (id, name, stages, duration_ms, status)
            stages            – list of stages (id, name, tasks, duration_ms, shuffle_read_bytes,
                                shuffle_write_bytes, input_bytes, output_bytes, failed_tasks)
            executors         – executor peak metrics
            task_summary      – aggregated task-level stats

    Raises:
        DatabricksAPIError: If the API request or log read fails
        ValueError: If spark.eventLog.dir is not configured on the cluster
    """
    logger.info(f"Getting Spark metrics for run: {run_id}")
    run = make_api_request("GET", "/api/2.0/jobs/runs/get", params={"run_id": run_id})

    # --- 1. Resolve event log directory from cluster spec ----------------------
    spark_conf: Dict[str, str] = {}
    cluster_spec = run.get("cluster_spec", {})
    new_cluster = cluster_spec.get("new_cluster", {})
    spark_conf = new_cluster.get("spark_conf", {})

    # Also check task-level cluster specs (first task wins)
    if not spark_conf:
        for task in run.get("tasks", []):
            tc = task.get("new_cluster", {})
            if tc.get("spark_conf", {}).get("spark.eventLog.dir"):
                spark_conf = tc["spark_conf"]
                break

    event_log_dir = spark_conf.get("spark.eventLog.dir") or spark_conf.get("spark.eventLog.dir ")
    if not event_log_dir:
        raise ValueError(
            f"spark.eventLog.dir is not configured on the cluster for run {run_id}. "
            "Add spark.eventLog.enabled=true and spark.eventLog.dir=/Volumes/... "
            "to the job cluster spark_conf."
        )

    # --- 2. Determine the Spark application (context) ID ----------------------
    ci = run.get("cluster_instance") or {}
    spark_context_id = ci.get("spark_context_id")
    if not spark_context_id:
        raise ValueError(
            f"spark_context_id is not available for run {run_id}. "
            "The run may still be starting or did not start a Spark context."
        )

    # --- 3. Read the event log file via Files API ------------------------------
    # Strip trailing slash; Spark writes the file named after the app ID
    base_dir = event_log_dir.rstrip("/")
    # Unity Catalog path: /Volumes/cat/schema/vol/... → api path drops leading /
    if base_dir.startswith("/Volumes/"):
        api_path = base_dir[1:]  # → Volumes/cat/schema/vol/...
    elif base_dir.startswith("dbfs:/Volumes/"):
        api_path = base_dir[len("dbfs:/"):]  # → Volumes/...
    else:
        raise ValueError(f"Unsupported event log path scheme: {base_dir}")

    host = settings.DATABRICKS_HOST.rstrip("/")
    token = settings.DATABRICKS_TOKEN
    headers = {"Authorization": f"Bearer {token}"}

    # List directory to find the file matching spark_context_id
    list_url = f"{host}/api/2.0/fs/files/{api_path}"
    try:
        list_resp = requests.get(list_url, headers=headers, timeout=15)
        if list_resp.status_code == 404:
            raise DatabricksAPIError(
                f"Event log directory not found: {base_dir}. "
                "Ensure at least one run has completed with event logging enabled.",
                404, {}
            )
        list_resp.raise_for_status()
    except requests.RequestException as exc:
        raise DatabricksAPIError(_scrub_token(str(exc))) from None
    files = list_resp.json().get("files", [])

    # Find the file whose name contains the spark_context_id
    log_file = next(
        (f for f in files if spark_context_id in f.get("name", "") or spark_context_id in f.get("path", "")),
        None
    )
    if log_file is None:
        # List available names to help debugging
        available = [f.get("name", f.get("path", "")) for f in files[:10]]
        raise DatabricksAPIError(
            f"Event log file for spark_context_id={spark_context_id} not found in {base_dir}. "
            f"Available files: {available}",
            404, {}
        )

    log_path_api = log_file.get("path", "").lstrip("/")
    logger.info(f"Reading event log: {log_path_api}")
    download_url = f"{host}/api/2.0/fs/files/{log_path_api}"
    try:
        dl_resp = requests.get(download_url, headers=headers, timeout=60)
        dl_resp.raise_for_status()
    except requests.RequestException as exc:
        raise DatabricksAPIError(_scrub_token(str(exc))) from None
    raw_log = dl_resp.text

    # --- 4. Parse the event log (newline-delimited JSON) -----------------------
    application: Dict[str, Any] = {}
    spark_jobs: Dict[int, Dict] = {}
    stages: Dict[int, Dict] = {}
    executors: Dict[str, Dict] = {}
    task_durations: List[int] = []
    task_gc_times: List[int] = []

    for line in raw_log.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        etype = ev.get("Event", "")

        if etype == "SparkListenerApplicationStart":
            application["name"] = ev.get("App Name")
            application["id"] = ev.get("App ID")
            application["start_ms"] = ev.get("Timestamp")

        elif etype == "SparkListenerApplicationEnd":
            application["end_ms"] = ev.get("Timestamp")
            if application.get("start_ms"):
                application["duration_ms"] = application["end_ms"] - application["start_ms"]

        elif etype == "SparkListenerJobStart":
            jid = ev.get("Job ID")
            spark_jobs[jid] = {
                "job_id": jid,
                "description": ev.get("Properties", {}).get("spark.job.description") or ev.get("Properties", {}).get("callSite.short", ""),
                "stage_ids": [s.get("Stage ID") for s in ev.get("Stage Infos", [])],
                "submission_ms": ev.get("Submission Time"),
                "status": "RUNNING",
            }

        elif etype == "SparkListenerJobEnd":
            jid = ev.get("Job ID")
            if jid in spark_jobs:
                spark_jobs[jid]["completion_ms"] = ev.get("Completion Time")
                spark_jobs[jid]["duration_ms"] = (
                    ev.get("Completion Time", 0) - spark_jobs[jid].get("submission_ms", 0)
                )
                result_obj = ev.get("Job Result", {})
                spark_jobs[jid]["status"] = "SUCCEEDED" if result_obj.get("Result") == "JobSucceeded" else "FAILED"

        elif etype == "SparkListenerStageCompleted":
            si = ev.get("Stage Info", {})
            sid = si.get("Stage ID")
            metrics = si.get("Accumulables", [])
            stages[sid] = {
                "stage_id": sid,
                "name": si.get("Stage Name", ""),
                "num_tasks": si.get("Number of Tasks", 0),
                "attempt_id": si.get("Stage Attempt ID", 0),
                "submission_ms": si.get("Submission Time"),
                "completion_ms": si.get("Completion Time"),
                "duration_ms": (
                    (si.get("Completion Time") or 0) - (si.get("Submission Time") or 0)
                ),
                "failure_reason": si.get("Failure Reason"),
            }

        elif etype == "SparkListenerTaskEnd":
            tm = ev.get("Task Metrics", {})
            if tm:
                task_durations.append(ev.get("Task Info", {}).get("Finish Time", 0) - ev.get("Task Info", {}).get("Launch Time", 0))
                task_gc_times.append(tm.get("JVM GC Time", 0))
                sid = ev.get("Stage ID")
                if sid in stages:
                    s = stages[sid]
                    s["executor_run_time_ms"] = s.get("executor_run_time_ms", 0) + tm.get("Executor Run Time", 0)
                    s["input_bytes"] = s.get("input_bytes", 0) + tm.get("Input Metrics", {}).get("Bytes Read", 0)
                    s["output_bytes"] = s.get("output_bytes", 0) + tm.get("Output Metrics", {}).get("Bytes Written", 0)
                    s["shuffle_read_bytes"] = s.get("shuffle_read_bytes", 0) + tm.get("Shuffle Read Metrics", {}).get("Remote Bytes Read", 0) + tm.get("Shuffle Read Metrics", {}).get("Local Bytes Read", 0)
                    s["shuffle_write_bytes"] = s.get("shuffle_write_bytes", 0) + tm.get("Shuffle Write Metrics", {}).get("Shuffle Bytes Written", 0)
                    s["failed_tasks"] = s.get("failed_tasks", 0) + (1 if ev.get("Task End Reason", {}).get("Reason", "") != "Success" else 0)

        elif etype == "SparkListenerExecutorAdded":
            eid = ev.get("Executor ID")
            executors[eid] = {
                "executor_id": eid,
                "host": ev.get("Executor Info", {}).get("Host"),
                "cores": ev.get("Executor Info", {}).get("Total Cores"),
                "added_ms": ev.get("Timestamp"),
            }

        elif etype == "SparkListenerExecutorRemoved":
            eid = ev.get("Executor ID")
            if eid in executors:
                executors[eid]["removed_ms"] = ev.get("Timestamp")
                if executors[eid].get("added_ms"):
                    executors[eid]["lifetime_ms"] = ev.get("Timestamp") - executors[eid]["added_ms"]

    task_summary: Dict[str, Any] = {}
    if task_durations:
        task_durations.sort()
        n = len(task_durations)
        task_summary = {
            "total_tasks": n,
            "min_duration_ms": task_durations[0],
            "median_duration_ms": task_durations[n // 2],
            "p95_duration_ms": task_durations[int(n * 0.95)],
            "max_duration_ms": task_durations[-1],
            "total_gc_time_ms": sum(task_gc_times),
        }

    return {
        "event_log_path": log_file.get("path"),
        "application": application,
        "jobs": list(spark_jobs.values()),
        "stages": list(stages.values()),
        "executors": list(executors.values()),
        "task_summary": task_summary,
    }


async def cancel_run(run_id: int) -> Dict[str, Any]:
    """
    Cancel a job run.
    
    Args:
        run_id: ID of the run to cancel
        
    Returns:
        Empty response on success
        
    Raises:
        DatabricksAPIError: If the API request fails
    """
    logger.info(f"Cancelling run: {run_id}")
    return make_api_request("POST", "/api/2.0/jobs/runs/cancel", data={"run_id": run_id})