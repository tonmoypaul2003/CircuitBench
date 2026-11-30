"""Offline TrOCR inference using Studio's existing ONNX CPU runtime."""
from functools import lru_cache
import json

import cv2
import numpy as np

from .model_paths import MODELS

MODEL_DIR = MODELS / "handwriting"


@lru_cache(maxsize=1)
def load():
    import onnxruntime as ort

    options=ort.SessionOptions()
    options.intra_op_num_threads=2
    def session(name):
        return ort.InferenceSession(str(MODEL_DIR/name),sess_options=options,
                                    providers=["CPUExecutionProvider"])
    config=json.loads((MODEL_DIR/"config.json").read_text(encoding="utf-8"))
    processor=json.loads((MODEL_DIR/"preprocessor_config.json").read_text(encoding="utf-8"))
    tokenizer=json.loads((MODEL_DIR/"tokenizer.json").read_text(encoding="utf-8"))
    vocabulary=[piece for piece,_ in tokenizer["model"]["vocab"]]
    return (session("encoder_model_quantized.onnx"),session("decoder_model_quantized.onnx"),
            config["decoder"],processor,vocabulary)


def _recognize(regions):
    if not regions or not (MODEL_DIR/"decoder_model_quantized.onnx").is_file():
        return [""]*len(regions)
    try:
        encoder,decoder,config,processor,vocabulary=load()
    except Exception:
        # OCR is optional. Keep the system OCR and manual review available.
        return [""]*len(regions)
    size=processor["size"]["width"],processor["size"]["height"]
    texts=[]
    for start in range(0,len(regions),6):
        batch=[]
        for region in regions[start:start+6]:
            if not region.size:
                region=np.full((12,12),255,dtype=np.uint8)
            edge=max(3,round(region.shape[0]*.13))
            region=cv2.copyMakeBorder(region,edge,edge,edge,edge,cv2.BORDER_CONSTANT,value=255)
            region=cv2.resize(region,size,interpolation=cv2.INTER_CUBIC)
            batch.append(region)
        tensor=np.repeat(np.asarray(batch,dtype=np.float32)[:,None,:,:],3,axis=1)/127.5-1
        hidden=encoder.run(["last_hidden_state"],{"pixel_values":tensor})[0]
        eos=config["eos_token_id"]
        ids=np.full((len(batch),1),config["decoder_start_token_id"],dtype=np.int64)
        finished=np.zeros(len(batch),dtype=bool)
        for _ in range(20):
            logits=decoder.run(["logits"],{"input_ids":ids,"encoder_hidden_states":hidden})[0]
            tokens=np.where(finished,eos,logits[:,-1,:].argmax(axis=-1))
            ids=np.column_stack((ids,tokens))
            finished |= tokens==eos
            if finished.all():
                break
        for sequence in ids[:,1:]:
            words=[]
            for token in sequence:
                if token==eos:
                    break
                if token>3 and token<len(vocabulary):
                    words.append(vocabulary[token])
            texts.append("".join(words).replace("\u2581"," ").strip())
    return texts


def recognize(regions):
    try:
        return _recognize(regions)
    except (ValueError, RuntimeError, OSError):
        return [""]*len(regions)
