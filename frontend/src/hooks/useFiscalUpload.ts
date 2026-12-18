import { useState } from "react";
import { generateFiscalReports } from "../services/fiscalApi";
import { isArchiveFile, MAX_ARCHIVE_FILES } from "../utils/fileUtils";

export function useFiscalUpload() {
  const [files, setFiles] = useState<File[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const clearFeedback = () => {
    setErrorMsg(null);
    setSuccessMsg(null);
  };

  const addFiles = (incomingFiles: FileList | null) => {
    if (!incomingFiles) return;
    clearFeedback();

    const selected = Array.from(incomingFiles);
    const validArchives = selected.filter(isArchiveFile);

    if (validArchives.length !== selected.length) {
      setErrorMsg("Apenas arquivos nos formatos .zip ou .rar são permitidos.");
    }

    setFiles((prev) => {
      const combined = [...prev];

      for (const archive of validArchives) {
        const alreadyExists = combined.some(
          (item) => item.name === archive.name && item.size === archive.size
        );
        if (!alreadyExists && combined.length < MAX_ARCHIVE_FILES) {
          combined.push(archive);
        }
      }

      if (prev.length + validArchives.length > MAX_ARCHIVE_FILES) {
        setErrorMsg(
          `Limite máximo de ${MAX_ARCHIVE_FILES} arquivos (.zip ou .rar) atingido.`
        );
      }

      return combined;
    });
  };

  const removeFile = (indexToRemove: number) => {
    setFiles((prev) => prev.filter((_, idx) => idx !== indexToRemove));
    clearFeedback();
  };

  const submitReports = async () => {
    if (files.length === 0 || isLoading) return;

    setIsLoading(true);
    clearFeedback();

    try {
      const downloadedFilename = await generateFiscalReports(files);
      setSuccessMsg(`Relatórios gerados com sucesso: ${downloadedFilename}`);
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Falha inesperada ao processar.";
      setErrorMsg(message);
    } finally {
      setIsLoading(false);
    }
  };

  return {
    files,
    isLoading,
    errorMsg,
    successMsg,
    remainingSlots: MAX_ARCHIVE_FILES - files.length,
    isFull: files.length >= MAX_ARCHIVE_FILES,
    addFiles,
    removeFile,
    submitReports,
  };
}