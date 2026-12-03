"""Optional local cross-encoder; paired relevance, not entailment."""
import os
os.environ.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1")
import hashlib
import json
import sys
from pathlib import Path

def main():
    import torch
    import transformers
    from transformers import AutoTokenizer,AutoModelForSequenceClassification
    req=json.load(sys.stdin)
    path=Path(req["model_path"]).resolve()
    required=("config.json","model.safetensors","tokenizer.json","tokenizer_config.json",
              "sentencepiece.bpe.model","special_tokens_map.json")
    hashes={}
    for name in required:
        with (path/name).open("rb") as f:
            hashes[name]=hashlib.file_digest(f,"sha256").hexdigest()
    tok=AutoTokenizer.from_pretrained(str(path),local_files_only=True,trust_remote_code=False)
    model=AutoModelForSequenceClassification.from_pretrained(str(path),local_files_only=True,
                 trust_remote_code=False,use_safetensors=True).cpu().eval()
    if model.config.num_labels!=1:
        raise RuntimeError("Expected single relevance logit")
    pairs=req["pairs"]
    if len(pairs)>1800:
        raise RuntimeError("Pair budget exceeded")
    scores=[]
    for i in range(0,len(pairs),8):
        batch=pairs[i:i+8]
        features=tok([q for q,p in batch],[p for q,p in batch],padding=True,truncation=True,max_length=512,return_tensors="pt")
        with torch.inference_mode():
            scores.extend(model(**features).logits.reshape(-1).cpu().tolist())
    print(json.dumps({"scores":scores,"files_sha256":hashes,"torch":torch.__version__,
                      "transformers":transformers.__version__},allow_nan=False))
if __name__=="__main__":
    main()
