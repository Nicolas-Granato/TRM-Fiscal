import re
import xml.etree.ElementTree as ET
from typing import Callable, Optional, Union

from backend.src.database.scripts.cancel_xml_query import CANCEL_XML
from backend.src.database.scripts.insert_xml_query import INSERT_XML
from backend.src.extractors.encoding.encoding_resolver import EncodingResolver
from backend.src.extractors.xml_parser import XmlParser
from backend.src.services.pipelines.arquives.arquives_type import ArchiveType, detect_archive_type

ArchiveInput = Union[ArchiveType, bytes]


class FiscalPipeline:
    CANCEL_EVENTS = {"canc", "-can", "_can"}
    CANCEL_EVENT_CODES = {"110111", "110112"}

    def __init__(
        self,
        file: ArchiveInput,
        file_2: Optional[ArchiveInput] = None,
        file_3: Optional[ArchiveInput] = None,
    ):
        self.archives: list[ArchiveType] = [
            self._normalize_archive(item, idx)
            for idx, item in enumerate((file, file_2, file_3), start=1)
            if item is not None
        ]

        self._xml_batch: list[tuple] = []
        self._event_canc: list[tuple] = []

        self._company_name: Optional[str] = None
        self._cnpj: Optional[str] = None

    @staticmethod
    def _normalize_archive(item: ArchiveInput, index: int) -> ArchiveType:
        if isinstance(item, ArchiveType):
            return item
        return detect_archive_type(path=f"lote_{index}", data=item)

    @classmethod
    def _extract_cancel_event_key(cls, xml_bytes: bytes) -> Optional[str]:
        try:
            root = EncodingResolver.parse_xml_root(xml_bytes)
        except (ET.ParseError, ValueError, TypeError):
            return None

        if root is None:
            return None

        tp_evento = XmlParser.get_tag_text(root, "tpEvento")
        if tp_evento in cls.CANCEL_EVENT_CODES:
            ch_nfe = XmlParser.get_tag_text(root, "chNFe")
            if len(ch_nfe) == 44 and ch_nfe.isdigit():
                return ch_nfe

        for tag in ("cancNFe", "retCancNFe", "infCanc"):
            if XmlParser._find_node(root, tag) is not None:
                ch_nfe = XmlParser.get_tag_text(root, "chNFe")
                if len(ch_nfe) == 44 and ch_nfe.isdigit():
                    return ch_nfe

        return None

    def _process_xml_entry(self, file_name: str, xml_bytes: bytes) -> None:
        cancel_key = self._extract_cancel_event_key(xml_bytes)
        if cancel_key:
            self._event_canc.append((cancel_key,))
            return

        if not self._cnpj or not self._company_name:
            name, doc = XmlParser.get_company_info(xml_bytes, file_name)
            if doc:
                self._company_name = name
                self._cnpj = doc

        XmlParser.parse_xml(xml_bytes, self._xml_batch)

        nfe_canceled_key = XmlParser.extract_canceled_key_from_nfe(xml_bytes)
        if nfe_canceled_key:
            self._event_canc.append((nfe_canceled_key,))

    def _process_archive(self, archive: ArchiveType) -> None:
        for entry in archive.extract_entries():
            file_name = entry.internal_path.replace("\\", "/")
            file_name_lower = file_name.lower()

            if file_name_lower.endswith((".zip", ".rar")):
                nested_archive = detect_archive_type(path=file_name, data=entry.data)
                self._process_archive(nested_archive)
                continue

            if any(event in file_name_lower for event in self.CANCEL_EVENTS):
                ch_nfe_matches = re.findall(r"\d{44}", file_name_lower)
                if ch_nfe_matches:
                    self._event_canc.append((ch_nfe_matches[0],))
                continue

            if file_name_lower.endswith(".xml"):
                self._process_xml_entry(file_name, entry.data)

    def _process_xmls(self) -> None:
        for archive in self.archives:
            self._process_archive(archive)

    @property
    def company_name(self) -> Optional[str]:
        return self._company_name

    @property
    def company_cnpj(self) -> Optional[str]:
        return self._cnpj

    def run_pipeline(self, executemany_sql: Callable) -> None:
        self._xml_batch.clear()
        self._event_canc.clear()

        try:
            self._process_xmls()

            if self._xml_batch:
                dedup_xmls = list({row[0]: row for row in self._xml_batch}.values())
                executemany_sql(INSERT_XML, dedup_xmls)

            if self._event_canc:
                unique_cancels = list(dict.fromkeys(self._event_canc))
                executemany_sql(CANCEL_XML, unique_cancels)
        finally:
            self._xml_batch.clear()
            self._event_canc.clear()