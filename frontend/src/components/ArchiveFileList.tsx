import { ArchiveFileItem } from "./ArchiveFileItem";

interface ArchiveFileListProps {
  files: File[];
  disabled: boolean;
  onRemoveFile: (index: number) => void;
}

export function ArchiveFileList({
  files,
  disabled,
  onRemoveFile,
}: ArchiveFileListProps) {
  if (files.length === 0) return null;

  return (
    <ul className="file-list" aria-label="Pacotes fiscais selecionados">
      {files.map((file, index) => (
        <ArchiveFileItem
          key={`${file.name}-${file.size}-${index}`}
          file={file}
          index={index}
          disabled={disabled}
          onRemove={onRemoveFile}
        />
      ))}
    </ul>
  );
}