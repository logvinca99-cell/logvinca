"""Translate unique Chinese strings with NLLB (CTranslate2) on CPU.
Usage: translate_nllb.py <model_dir> <strings.json (list)> <out.json> [override.json ...]
Strings already in out.json or in any override file are skipped (resumable).
Override files (e.g. Claude-reviewed translations, <DEL> rules) always win."""
import sys, json, os, re
import ctranslate2
from transformers import AutoTokenizer

model_dir, src_p, out_p = sys.argv[1:4]
overrides = {}
for p in sys.argv[4:]:
    overrides.update(json.load(open(p)))

tok = AutoTokenizer.from_pretrained(model_dir, src_lang="zho_Hans")
tr = ctranslate2.Translator(model_dir, device="cpu", compute_type="int8", inter_threads=1, intra_threads=os.cpu_count())

strings = json.load(open(src_p))
out = json.load(open(out_p)) if os.path.exists(out_p) else {}
todo = [s for s in strings if s not in out and s not in overrides]
HAN = re.compile(r"[一-鿿]")

def clean(src):
    # OCR noise around the text: leading dashes/bullets/brackets
    return re.sub(r"^[\-—一·「」【】\s]+|[\-—·「」【】\s]+$", "", src) or src

B = 64
for i in range(0, len(todo), B):
    batch = todo[i:i + B]
    toks = [tok.convert_ids_to_tokens(tok.encode(clean(s))) for s in batch]
    res = tr.translate_batch(toks, target_prefix=[["kor_Hang"]] * len(batch), beam_size=2,
                             max_decoding_length=128, repetition_penalty=1.2)
    for s, r in zip(batch, res):
        ko = tok.decode(tok.convert_tokens_to_ids(r.hypotheses[0][1:]), skip_special_tokens=True).strip()
        out[s] = ko if not HAN.search(ko) else ""  # untranslated leftovers: leave image text alone
    if (i // B) % 20 == 0:
        json.dump(out, open(out_p, "w"), ensure_ascii=False)
        print(i + len(batch), len(todo), flush=True)
out.update({k: v for k, v in overrides.items() if k in set(strings)})
json.dump(out, open(out_p, "w"), ensure_ascii=False, indent=0)
print("done", len(out))
