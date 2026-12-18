import { MAX_ARCHIVE_FILES, triggerBlobDownload } from "../utils/fileUtils";

const API_BASE_URL =
  import.meta.env.VITE_API_URL ?? "http://localhost:8001";
const EXPORT_ENDPOINT = `${API_BASE_URL}/api/v1/fiscal/export-reports`;

const FILE_FIELD_KEYS = ["file", "file_2", "file_3"] as const;

export async function generateFiscalReports(files: File[]): Promise<string> {
  if (files.length === 0) {
    throw new Error(
      "Selecione pelo menos 1 arquivo (.zip ou .rar) para continuar."
    );
  }

  if (files.length > MAX_ARCHIVE_FILES) {
    throw new Error(
      `Você pode enviar no máximo ${MAX_ARCHIVE_FILES} arquivos (.zip ou .rar).`
    );
  }

  const formData = new FormData();
  files.forEach((file, index) => {
    const fieldName = FILE_FIELD_KEYS[index];
    if (fieldName) {
      formData.append(fieldName, file);
    }
  });

  const response = await fetch(EXPORT_ENDPOINT, {
    method: "POST",
    body: formData,
  });

  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(
      errorData?.detail ||
        `Erro ${response.status}: ${response.statusText || "Not Found"}`
    );
  }

  const disposition = response.headers.get("Content-Disposition");
  const filenameMatch = disposition?.match(/filename="?([^"]+)"?/);
  const filename = filenameMatch?.[1] || "relatorios_fiscais.zip";

  const blob = await response.blob();
  triggerBlobDownload(blob, filename);

  return filename;
}