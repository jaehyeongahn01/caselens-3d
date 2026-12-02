"""CaseLens RAG: Level 1 case fact sheets, document chunking, local index and filtered retrieval."""
from pathlib import Path

from caselens_config import get_settings

PROJECT_ROOT = Path(__file__).resolve().parents[1]
_S = get_settings()  # defaults equal the former hard-coded paths
DOCS_DIR = _S.docs_dir
CLINICAL_XLSX = _S.data_root / "ReMIND" / "ReMIND-Dataset-Clinical-Data-September-2023.xlsx"
SOURCES_MANIFEST = _S.data_root / "documents" / "documents_manifest.json"
IMAGING_DIR = _S.data_root / "caselens" / "imaging"
NIFTI_DIR = _S.data_root / "ReMIND" / "nifti"
