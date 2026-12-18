from typing import Optional
from fastapi import APIRouter, File, HTTPException, UploadFile, status
from fastapi.responses import Response

from backend.src.services.pipelines.arquives.arquives_type import ArchiveType, detect_archive_type
from backend.src.database.session_manager.session_manager import DuckDBSession
from backend.src.schemas.api_schema import ErrorResponseSchema, HealthResponseSchema
from backend.src.schemas.export_schema import ReportFiltersSchema
from backend.src.services.export.exporter import ReportExporter
from backend.src.services.pipelines.fiscal_pipeline import FiscalPipeline

router = APIRouter(prefix="/fiscal", tags=["Fiscal"])

ALLOWED_ARCHIVE_EXTENSIONS = (".zip", ".rar")


def _validate_archive_file(upload: Optional[UploadFile]) -> None:
    if upload and upload.filename and not upload.filename.lower().endswith(ALLOWED_ARCHIVE_EXTENSIONS):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"O arquivo '{upload.filename}' é inválido. Envie apenas arquivos .zip ou .rar.",
        )


async def _build_archive_from_upload(
    upload: Optional[UploadFile],
    required: bool = False,
) -> Optional[ArchiveType]:
    if upload is None:
        return None

    _validate_archive_file(upload)
    raw_bytes = await upload.read()

    if not raw_bytes:
        if required:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="O arquivo principal está vazio.",
            )
        return None

    filename = upload.filename or "arquivo_upload"
    try:
        return detect_archive_type(path=filename, data=raw_bytes)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get(
    "/health",
    response_model=HealthResponseSchema,
    status_code=status.HTTP_200_OK,
    summary="Verifica disponibilidade da API",
)
async def health_check() -> HealthResponseSchema:
    return HealthResponseSchema(status="ok", database="duckdb-in-memory")


@router.post(
    "/export-reports",
    response_class=Response,
    status_code=status.HTTP_200_OK,
    summary="Processa XMLs (.zip ou .rar) e gera relatórios fiscais em PDF (.zip)",
    responses={
        200: {
            "content": {"application/zip": {}},
            "description": "Arquivo .zip contendo os PDFs gerados.",
        },
        400: {
            "model": ErrorResponseSchema,
            "description": "Arquivo inválido, vazio ou CNPJ/CPF da empresa não identificado.",
        },
        422: {
            "model": ErrorResponseSchema,
            "description": "Erro de validação dos dados fiscais extraídos.",
        },
        500: {
            "model": ErrorResponseSchema,
            "description": "Erro interno ao processar banco DuckDB, extrair RAR ou gerar PDFs.",
        },
    },
)
async def export_fiscal_reports(
    file: UploadFile = File(..., description="Arquivo .zip ou .rar principal contendo XMLs."),
    file_2: Optional[UploadFile] = File(default=None, description="Segundo arquivo .zip ou .rar (opcional)."),
    file_3: Optional[UploadFile] = File(default=None, description="Terceiro arquivo .zip ou .rar (opcional)."),
) -> Response:
    archive_1 = await _build_archive_from_upload(file, required=True)
    archive_2 = await _build_archive_from_upload(file_2, required=False)
    archive_3 = await _build_archive_from_upload(file_3, required=False)

    pipeline = FiscalPipeline(
        file=archive_1,
        file_2=archive_2,
        file_3=archive_3,
    )

    try:
        with DuckDBSession() as session:
            pipeline.run_pipeline(session.executemany_sql)

            if not pipeline.company_cnpj:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Não foi possível identificar o CNPJ/CPF da empresa nos XMLs enviados.",
                )

            filters = ReportFiltersSchema(
                company_cnpj=pipeline.company_cnpj,
                cliente_nome=pipeline.company_name or "Não informado",
            )

            exporter = ReportExporter(session)
            export_bytes, export_filename = exporter.export_zip_bytes(
                company_cnpj=filters.company_cnpj,
                cliente_nome=filters.cliente_nome,
            )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    return Response(
        content=export_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{export_filename}"',
        },
    )