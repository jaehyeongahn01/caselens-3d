"""Prints the configured model id and a one-line reply from a real Bedrock Converse call."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from caselens_agent.config import MODEL_ID, REGION, make_client
r = make_client().converse(modelId=MODEL_ID, messages=[{"role": "user", "content": [{"text": "한 문장으로 인사해 주세요."}]}],
                           inferenceConfig={"maxTokens": 100})
print(MODEL_ID, REGION)
print(r["output"]["message"]["content"][0]["text"].strip().splitlines()[0])
