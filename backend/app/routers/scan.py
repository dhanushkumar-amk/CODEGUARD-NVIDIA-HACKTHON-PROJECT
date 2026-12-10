"""
Scan Router: Endpoints to initiate repository accessibility audits, clone repos, prepare batches, and manage scan state.
"""
import asyncio
import logging
from fastapi import APIRouter, HTTPException, status

from app.models.schemas import ScanRequest, ScanStartResponse
from app.services.git_service import (
    clone_repo,
    find_frontend_files,
    get_repo_commit_sha,
    get_repo_metadata,
    cleanup_repo,
    InvalidRepoUrlError,
    RepoNotFoundError,
    RepoTooLargeError,
    CloneFailedError,
)
from app.services.scanner_service import prepare_scan_batch
from app.services.sandbox_orchestrator import cleanup_scan_sandboxes
from app.db.repository import create_or_update_scan, get_scan_row, update_scan_fields
from app.state import create_scan, get_scan, update_scan, remove_scan

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Scanning"])
_background_tasks: set = set()


@router.post(
    "/start",
    response_model=ScanStartResponse,
    status_code=status.HTTP_200_OK,
    summary="Clone repository, extract markup, and prepare scan batches",
)
async def start_scan(request: ScanRequest) -> ScanStartResponse:
    """
    Validates, shallow-clones the remote repository, discovers frontend UI files,
    detects framework, extracts relevant markup into chunks, and initializes scan state.
    """
    branch = request.branch or "main"
    scan_id = create_scan(repo_url=request.repo_url, branch=branch)

    try:
        # 1. Perform shallow clone (depth=1) without blocking the event loop
        repo_path = await asyncio.to_thread(clone_repo, repo_url=request.repo_url, scan_id=scan_id, branch=branch)
        source_commit_sha = await asyncio.to_thread(get_repo_commit_sha, repo_path)

        # 2. Discover scannable frontend files
        scannable_files = await asyncio.to_thread(find_frontend_files, repo_path)

        # 3. Detect framework and metadata
        metadata = await asyncio.to_thread(get_repo_metadata, repo_path)

        # 4. Prepare scan batches (read, extract markup, chunk large files)
        scan_batch = await asyncio.to_thread(prepare_scan_batch, repo_path, scannable_files)

        # 5. Save metadata and scan batches to in-memory + durable DB state
        import time
        start_time_val = time.time()
        update_scan(
            scan_id=scan_id,
            repo_path=repo_path,
            source_commit_sha=source_commit_sha,
            files=scannable_files,
            file_count=len(scannable_files),
            framework=metadata.get("framework", "Vanilla HTML/JS"),
            metadata=metadata,
            scan_batch=scan_batch,
            batch_count=len(scan_batch),
            violations=[],
            diagnosed_violations=[],
            fixes=[],
            verification_results=[],
            report=None,
            overall_score_before=None,
            overall_score_after=None,
            progress=10,
            status="prepared",
            is_active_real_scan=True,
            start_timestamp=start_time_val,
        )
        await create_or_update_scan(
            scan_id=scan_id,
            repo_url=request.repo_url,
            branch=branch,
            source_commit_sha=source_commit_sha,
            repo_path=repo_path,
            status="prepared",
            current_stage="detect",
            scannable_files=scannable_files,
            scan_batch=scan_batch,
        )

        # 6. Kick off durable orchestrated pipeline as background task
        async def run_detection_pipeline():
            try:
                from app.services.orchestrator import run_orchestrated_scan
                await run_orchestrated_scan(scan_id)
            except Exception as bg_err:
                logger.error(f"Error during background violation pipeline for {scan_id}: {bg_err}", exc_info=True)
                update_scan(scan_id=scan_id, status="error", progress=0)
                try:
                    await update_scan_fields(scan_id, status="error")
                except Exception:
                    pass
                try:
                    from app.routers.websocket import broadcast_progress
                    await broadcast_progress(
                        scan_id=scan_id,
                        stage="error",
                        progress=0,
                        message=f"Pipeline error: {str(bg_err)}",
                    )
                except Exception:
                    pass
            finally:
                await cleanup_scan_sandboxes(scan_id)

        task = asyncio.create_task(run_detection_pipeline())
        _background_tasks.add(task)
        task.add_done_callback(_background_tasks.discard)

        return ScanStartResponse(
            scan_id=scan_id,
            status="queued",
            message=f"Repository cloned. Prepared {len(scan_batch)} scan chunks across {len(scannable_files)} UI files.",
            repo_url=request.repo_url,
            branch=branch,
            file_count=len(scannable_files),
            framework=metadata.get("framework", "Vanilla HTML/JS"),
            scannable_files=scannable_files,
            batch_count=len(scan_batch),
        )

    except InvalidRepoUrlError as exc:
        await cleanup_scan_sandboxes(scan_id)
        cleanup_repo(scan_id)
        remove_scan(scan_id)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    except RepoNotFoundError as exc:
        await cleanup_scan_sandboxes(scan_id)
        cleanup_repo(scan_id)
        remove_scan(scan_id)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        )
    except RepoTooLargeError as exc:
        await cleanup_scan_sandboxes(scan_id)
        cleanup_repo(scan_id)
        remove_scan(scan_id)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=str(exc),
        )
    except CloneFailedError as exc:
        await cleanup_scan_sandboxes(scan_id)
        cleanup_repo(scan_id)
        remove_scan(scan_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        )
    except Exception as exc:
        await cleanup_scan_sandboxes(scan_id)
        cleanup_repo(scan_id)
        remove_scan(scan_id)
        logger.error(f"Unexpected error in start_scan: {exc}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal error preparing repository for scan: {str(exc)}",
        )


@router.get(
    "/{scan_id}",
    summary="Get scan metadata and status",
)
async def get_scan_status(scan_id: str):
    """Retrieve metadata and high-level progress for a given scan_id."""
    scan = get_scan(scan_id)
    return {
        "scan_id": scan_id,
        "repo_url": scan.get("repo_url"),
        "branch": scan.get("branch"),
        "status": scan.get("status"),
        "progress": scan.get("progress", 100),
        "file_count": scan.get("file_count", len(scan.get("files", []))),
        "batch_count": scan.get("batch_count", len(scan.get("scan_batch", []))),
        "framework": scan.get("framework"),
        "files": scan.get("files", []),
    }


@router.get(
    "/{scan_id}/batch",
    summary="Get extracted scan chunks ready for LLM processing",
)
async def get_scan_batch(scan_id: str):
    """Returns the prepared code chunks for a given scan_id."""
    scan = get_scan(scan_id)
    return {
        "scan_id": scan_id,
        "batch_count": len(scan.get("scan_batch", [])),
        "batch": scan.get("scan_batch", []),
    }


@router.post(
    "/{scan_id}/resume",
    summary="Resume an interrupted scan from its last completed durable stage",
)
async def resume_scan(scan_id: str):
    """Resume a scan using persisted PostgreSQL/SQLite stage checkpoints."""
    row = await get_scan_row(scan_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Scan '{scan_id}' not found in durable storage.",
        )
    if row.status == "completed":
        return {"scan_id": scan_id, "status": "completed", "completed_stages": row.completed_stages}

    async def _resume_task():
        try:
            from app.services.orchestrator import run_orchestrated_scan
            await run_orchestrated_scan(scan_id)
        finally:
            await cleanup_scan_sandboxes(scan_id)

    task = asyncio.create_task(_resume_task())
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return {
        "scan_id": scan_id,
        "status": "resuming",
        "completed_stages": row.completed_stages,
    }


@router.delete(
    "/{scan_id}",
    summary="Clean up temporary cloned repository and release disk space",
)
async def delete_scan(scan_id: str):
    """Deletes temporary repository clone and removes scan from memory."""
    await cleanup_scan_sandboxes(scan_id)
    cleanup_repo(scan_id)
    remove_scan(scan_id)
    return {
        "status": "success",
        "message": f"Cleaned up temporary workspace for scan {scan_id}",
    }
