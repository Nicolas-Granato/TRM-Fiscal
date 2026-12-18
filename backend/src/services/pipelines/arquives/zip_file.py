import io
import zipfile
    
from backend.src.services.pipelines.arquives.arquives_type import ArchiveEntry, ArchiveType


class ZipArchive(ArchiveType):
    def extract_entries(self) -> list[ArchiveEntry]:
        raw = self.read_file()
        entries: list[ArchiveEntry] = []

        with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
            for info in zf.infolist():
                if info.is_dir() or info.filename.endswith("/"):
                    continue
                entries.append(
                    ArchiveEntry(
                        internal_path=info.filename,
                        data=zf.read(info.filename),
                    )
                )

        return entries
