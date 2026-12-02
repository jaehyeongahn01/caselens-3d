"""Bedrock settings. Model verified by a real Converse call (see .agents/tasks/caselens-build/bedrock.md)."""
from caselens_config import get_settings
from caselens_config.settings import DEFAULT_MODEL_ID, DEFAULT_REGION
# [V] verified with a real converse call in ap-northeast-2 (inference profile id, global.*).
MODEL_ID = get_settings().model_id
REGION = get_settings().aws_region
MAX_STEPS = 8
MAX_STEPS_COMPARE = 12      # two patients are read case by case, so a comparison needs more tool rounds
MAX_TOKENS = 3000
MAX_MESSAGE_CHARS = 2000
MAX_HISTORY_TURNS = 6
def make_client():
    import boto3
    from botocore.config import Config
    return boto3.client("bedrock-runtime", region_name=REGION, config=Config(read_timeout=120, retries={"max_attempts": 3}))
