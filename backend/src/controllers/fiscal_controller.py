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


class FiscalController:
    @staticmethod
    def validate_archive(upload: Optional[UploadFile]) -> None:
        if upload and upload.filename and not upload.filename.lower().endswith(ALLOWED_ARCHIVE_EXTENSIONS):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"O arquivo '{upload.filename}' é inválido. Envie apenas arquivos .zip ou .rar.",
            )

    @classmethod
    async def to_archive(cls, upload: Optional[UploadFile], required: bool = False) -> Optional[ArchiveType]:
        if upload is None:
            return None

        cls.validate_archive(upload)
        raw_bytes = await upload.read()

        if not raw_bytes:
            if required:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="O arquivo principal está vazio.",
                )
            return None

        try:
            return detect_archive_type(path=upload.filename or "arquivo_upload", data=raw_bytes)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

    @classmethod
    async def export_reports(
        cls,
        file: UploadFile,
        file_2: Optional[UploadFile] = None,
        file_3: Optional[UploadFile] = None,
    ) -> Response:
        archive_1 = await cls.to_archive(file, required=True)
        archive_2 = await cls.to_archive(file_2, required=False)
        archive_3 = await cls.to_archive(file_3, required=False)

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


@router.get("/health", response_model=HealthResponseSchema, status_code=status.HTTP_200_OK)
async def health_check() -> HealthResponseSchema:
    return HealthResponseSchema(status="ok", database="duckdb-in-memory")


@router.post(
    "/export-reports",
    response_class=Response,
    status_code=status.HTTP_200_OK,
    responses={
        200: {"content": {"application/zip": {}}, "description": "Arquivo .zip contendo os PDFs gerados."},
        400: {"model": ErrorResponseSchema, "description": "Arquivo inválido, vazio ou CNPJ/CPF não identificado."},
        422: {"model": ErrorResponseSchema, "description": "Erro de validação dos dados fiscais."},
        500: {"model": ErrorResponseSchema, "description": "Erro interno ao processar banco ou gerar PDFs."},
    },
)
async def export_fiscal_reports(
    file: UploadFile = File(...),
    file_2: Optional[UploadFile] = File(default=None),
    file_3: Optional[UploadFile] = File(default=None),
) -> Response:
    return await FiscalController.export_reports(file, file_2, file_3)
