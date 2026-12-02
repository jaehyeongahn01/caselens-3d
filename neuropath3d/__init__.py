"""NeuroPath 3D: 교육용 가상 접근 방향 비교 시뮬레이터 (Phase 1)."""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BRATS_ROOT = PROJECT_ROOT / "data" / "BraTS2024" / "training_data1_v2"
OUT_ROOT = PROJECT_ROOT / "outputs" / "neuropath"
