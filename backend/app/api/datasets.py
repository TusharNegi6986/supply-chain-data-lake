
from pathlib import Path
import hashlib
import json
import logging

from fastapi import APIRouter, File, HTTPException, UploadFile

from ..db import execute_query, fetch_one

from ..core.storage import (
    create_dataset_id,
    ensure_storage_directories,
    get_processed_dataset_dir,
    get_raw_dataset_dir,
    RAW_DIR,
    PROCESSED_DIR,
)

from ..services.profiler import (
    SUPPORTED_EXTENSIONS,
    load_dataset,
    profile_dataset,
)

from ..services.semantic_mapper import map_dataset_semantics


router = APIRouter(
    prefix="/api/datasets",
    tags=["Datasets"],
)

logger = logging.getLogger(__name__)

MAX_FILE_SIZE = 100 * 1024 * 1024  # 100 MB


def calculate_file_hash(file_path: Path) -> str:
    """Calculate SHA-256 hash without loading the entire file."""
    sha256 = hashlib.sha256()

    with file_path.open("rb") as file:
        while chunk := file.read(1024 * 1024):
            sha256.update(chunk)

    return sha256.hexdigest()


def cleanup_failed_upload(
    raw_path: Path,
    parquet_path: Path,
    raw_dir: Path,
    processed_dir: Path,
) -> None:
    """Remove failed-upload artifacts without masking the original error."""

    for path in (raw_path, parquet_path):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.warning(
                "Could not remove failed-upload file: %s",
                path,
                exc_info=True,
            )

    # Remove only empty dataset directories.
    for directory in (raw_dir, processed_dir):
        try:
            directory.rmdir()
        except OSError:
            pass


@router.post("/upload")
async def upload_dataset(file: UploadFile = File(...)):
    """Upload, validate, profile, and store a generic dataset."""

    ensure_storage_directories()

    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail="No filename provided.",
        )

    safe_filename = Path(file.filename).name
    extension = Path(safe_filename).suffix.lower()

    if extension not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Unsupported file format. Please upload CSV, XLSX, or XLS.",
        )

    dataset_id = create_dataset_id()

    raw_dir = get_raw_dataset_dir(dataset_id)
    processed_dir = get_processed_dataset_dir(dataset_id)

    raw_path = raw_dir / safe_filename
    parquet_path = processed_dir / "data.parquet"

    raw_dir.mkdir(parents=True, exist_ok=True)
    processed_dir.mkdir(parents=True, exist_ok=True)

    total_size = 0

    try:
        # Save the uploaded file in chunks and enforce the size limit.
        with raw_path.open("wb") as output:
            while chunk := await file.read(1024 * 1024):
                total_size += len(chunk)

                if total_size > MAX_FILE_SIZE:
                    raise HTTPException(
                        status_code=413,
                        detail="File exceeds the 100 MB upload limit.",
                    )

                output.write(chunk)

        if total_size == 0:
            raise HTTPException(
                status_code=400,
                detail="The uploaded file is empty.",
            )

        file_hash = calculate_file_hash(raw_path)

        # Load and profile the generic dataset.
        dataframe = load_dataset(raw_path)
        profile = profile_dataset(dataframe)

        # Infer semantic types without assuming a fixed schema.
        semantic_mapping = map_dataset_semantics(dataframe)

        # Save the processed Parquet copy.
        try:
            dataframe.to_parquet(
                parquet_path,
                index=False,
                engine="pyarrow",
            )
        except ImportError as exc:
            raise HTTPException(
                status_code=500,
                detail=(
                    "Parquet support is unavailable. "
                    "Install a supported Parquet engine such as pyarrow."
                ),
            ) from exc

        # Normalize profile data for PostgreSQL metadata storage.
        profile_data = (
            profile
            if isinstance(profile, dict)
            else profile.to_dict()
        )

        # Insert dataset metadata into PostgreSQL.
        execute_query(
            """
            INSERT INTO metadata.uploaded_datasets (
                dataset_id,
                filename,
                file_type,
                file_size_bytes,
                sha256,
                row_count,
                column_count,
                duplicate_rows,
                missing_values,
                completeness_percentage,
                semantic_mapping,
                raw_path,
                parquet_path,
                processing_status
            )
            VALUES (
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s::jsonb, %s, %s, %s
            )
            ON CONFLICT (dataset_id) DO NOTHING
            """,
            (
                dataset_id,
                safe_filename,
                extension.lstrip("."),
                total_size,
                file_hash,
                profile_data.get("rows"),
                profile_data.get("columns"),
                profile_data.get("duplicate_rows"),
                profile_data.get("total_missing_values"),
                profile_data.get("completeness_percentage"),
                json.dumps(semantic_mapping),
                str(raw_path),
                str(parquet_path),
                "completed",
            ),
        )

        return {
            "status": "success",
            "dataset_id": dataset_id,
            "filename": safe_filename,
            "file_type": extension.lstrip("."),
            "file_size_bytes": total_size,
            "sha256": file_hash,
            "rows": int(dataframe.shape[0]),
            "columns": int(dataframe.shape[1]),
            "column_names": [
                str(column) for column in dataframe.columns
            ],
            "profile": profile,
            "semantic_mapping": semantic_mapping,
            "storage": {
                "raw": str(raw_path),
                "processed": str(parquet_path),
            },
        }

    except HTTPException:
        cleanup_failed_upload(
            raw_path,
            parquet_path,
            raw_dir,
            processed_dir,
        )
        raise

    except Exception as exc:
        logger.exception(
            "Dataset upload failed for dataset_id=%s",
            dataset_id,
        )

        cleanup_failed_upload(
            raw_path,
            parquet_path,
            raw_dir,
            processed_dir,
        )

        raise HTTPException(
            status_code=500,
            detail=f"Dataset processing failed: {str(exc)}",
        ) from exc

    finally:
        await file.close()


@router.get("")
def list_datasets():
    """List datasets available in raw storage."""

    ensure_storage_directories()

    datasets = []

    for raw_dir in RAW_DIR.iterdir():
        if not raw_dir.is_dir() or not raw_dir.name.startswith("ds_"):
            continue

        processed_dir = PROCESSED_DIR / raw_dir.name

        raw_files = [
            path
            for path in raw_dir.iterdir()
            if path.is_file()
        ]

        if not raw_files:
            continue

        for raw_file in raw_files:
            parquet_file = processed_dir / "data.parquet"

            datasets.append(
                {
                    "dataset_id": raw_dir.name,
                    "filename": raw_file.name,
                    "file_type": raw_file.suffix.lower().lstrip("."),
                    "file_size_bytes": raw_file.stat().st_size,
                    "processed": parquet_file.is_file(),
                }
            )

    datasets.sort(
        key=lambda item: item["dataset_id"],
        reverse=True,
    )

    return {
        "total": len(datasets),
        "datasets": datasets,
    }


@router.get("/{dataset_id}")
def get_dataset_details(dataset_id: str):
    """Retrieve PostgreSQL metadata, with filesystem fallback."""

    ensure_storage_directories()

    # First, retrieve metadata from PostgreSQL.
    dataset = fetch_one(
        """
        SELECT
            dataset_id,
            filename,
            file_type,
            file_size_bytes,
            sha256,
            row_count,
            column_count,
            duplicate_rows,
            missing_values,
            completeness_percentage,
            semantic_mapping,
            raw_path,
            parquet_path,
            processing_status,
            uploaded_at
        FROM metadata.uploaded_datasets
        WHERE dataset_id = %s
        """,
        (dataset_id,),
    )

    if dataset is not None:
        return {
            "status": "success",
            "dataset": dataset,
        }

    # Fall back to filesystem if database metadata is missing.
    if not dataset_id.startswith("ds_"):
        raise HTTPException(
            status_code=404,
            detail="Dataset not found.",
        )

    raw_dir = RAW_DIR / dataset_id
    processed_dir = PROCESSED_DIR / dataset_id

    if not raw_dir.is_dir() or not processed_dir.is_dir():
        raise HTTPException(
            status_code=404,
            detail="Dataset not found.",
        )

    raw_files = [
        path
        for path in raw_dir.iterdir()
        if path.is_file()
        and path.suffix.lower() in SUPPORTED_EXTENSIONS
    ]

    parquet_path = processed_dir / "data.parquet"

    if not raw_files or not parquet_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Dataset files not found.",
        )

    raw_path = raw_files[0]

    try:
        dataframe = load_dataset(raw_path)
        profile = profile_dataset(dataframe)
        semantic_mapping = map_dataset_semantics(dataframe)

        profile_data = (
            profile
            if isinstance(profile, dict)
            else profile.to_dict()
        )

        return {
            "status": "success",
            "dataset": {
                "dataset_id": dataset_id,
                "filename": raw_path.name,
                "file_type": raw_path.suffix.lower().lstrip("."),
                "file_size_bytes": raw_path.stat().st_size,
                "sha256": calculate_file_hash(raw_path),
                "row_count": profile_data.get("rows"),
                "column_count": profile_data.get("columns"),
                "duplicate_rows": profile_data.get("duplicate_rows"),
                "missing_values": profile_data.get(
                    "total_missing_values"
                ),
                "completeness_percentage": profile_data.get(
                    "completeness_percentage"
                ),
                "semantic_mapping": semantic_mapping,
                "raw_path": str(raw_path),
                "parquet_path": str(parquet_path),
                "processing_status": "completed",
                "uploaded_at": None,
            },
        }

    except HTTPException:
        raise

    except Exception as exc:
        logger.exception(
            "Could not retrieve dataset details for dataset_id=%s",
            dataset_id,
        )

        raise HTTPException(
            status_code=500,
            detail=f"Could not retrieve dataset details: {str(exc)}",
        ) from exc
