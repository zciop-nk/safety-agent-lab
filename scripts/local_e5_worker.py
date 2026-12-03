"""CPU E5 worker: local safetensors only; no network or runtime labels."""
import os
os.environ.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1")
import hashlib
import json
import sys
from pathlib import Path

def main():
    import torch
    import transformers
    from transformers import AutoModel, AutoTokenizer
    import numpy as np
    request=json.load(sys.stdin)
    model_path=Path(request["model_path"]).resolve()
    if not (model_path/"model.safetensors").is_file():
        raise RuntimeError("Local safetensors model required")
    hashes={}
    for name in ("config.json","model.safetensors","tokenizer.json","tokenizer_config.json","sentencepiece.bpe.model","special_tokens_map.json"):
        path=model_path/name
        if path.is_file():
            with path.open("rb") as f:
                hashes[name]=hashlib.file_digest(f,"sha256").hexdigest()
    tokenizer=AutoTokenizer.from_pretrained(str(model_path),local_files_only=True,trust_remote_code=False)
    model=AutoModel.from_pretrained(str(model_path),local_files_only=True,trust_remote_code=False,use_safetensors=True).cpu().eval()
    if model.config.hidden_size!=384:
        raise RuntimeError("Unexpected embedding dimension")
    def encode(texts,prefix):
        vectors=[]
        for i in range(0,len(texts),8):
            batch=tokenizer([prefix+t for t in texts[i:i+8]],max_length=512,padding=True,truncation=True,return_tensors="pt")
            with torch.inference_mode():
                hidden=model(**batch).last_hidden_state
                mask=batch["attention_mask"].unsqueeze(-1)
                pooled=(hidden*mask).sum(dim=1)/mask.sum(dim=1).clamp(min=1)
                vectors.extend(torch.nn.functional.normalize(pooled,p=2,dim=1).cpu().numpy().tolist())
        return vectors
    result={"passages":encode(request["passages"],"passage: "),"queries":encode(request["queries"],"query: "),
            "files_sha256":hashes,"torch":torch.__version__,"transformers":transformers.__version__}
    print(json.dumps(result,allow_nan=False))
if __name__=="__main__":
    main()
