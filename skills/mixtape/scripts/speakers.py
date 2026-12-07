# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["numpy<2", "scipy", "soundfile", "speechbrain", "torch<2.9", "torchaudio<2.9", "scikit-learn"]
# ///
"""Who speaks when: groups the segments of a transcript by voice (SpeechBrain ECAPA voice prints + agglomerative
clustering). Run by studio.py; the last printed line is JSON.

  uv run speakers.py AUDIO.wav TRANSCRIPT.json
  -> {"segments": [[start, end], ...], "etiquettes": [voice of each segment], "voix": [{id, part, exemples: [{debut, fin, texte}]}]}

Voice 0 is the one that speaks the most. The model (~80 MB) is downloaded on first run.
"""
import json
import sys
from math import gcd
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

THRESHOLD = 0.62


def main(audio, transcript):
    import torch
    from sklearn.cluster import AgglomerativeClustering
    from speechbrain.inference.speaker import EncoderClassifier

    segs = [s for s in json.loads(Path(transcript).read_text(encoding="utf-8"))["segments"] if s["end"] - s["start"] > 0.2 and s["text"].strip()]
    x, sr = sf.read(audio, dtype="float32", always_2d=True)
    g = gcd(sr, 16000)
    x16 = resample_poly(x.mean(axis=1), 16000 // g, sr // g).astype("float32")
    enc = EncoderClassifier.from_hparams(source="speechbrain/spkrec-ecapa-voxceleb", savedir=str(Path.home() / ".cache" / "mixtape" / "ecapa"))
    embs = []
    for s in segs:
        piece = x16[int(max(0, s["start"] - 0.05) * 16000):int((s["end"] + 0.05) * 16000)]
        piece = np.pad(piece, (0, max(0, 4800 - len(piece))))
        with torch.no_grad():
            e = enc.encode_batch(torch.from_numpy(piece)[None]).squeeze().cpu().numpy()
        embs.append(e / (np.linalg.norm(e) + 1e-9))
    embs = np.array(embs)
    if len(segs) < 2:
        labels = np.zeros(len(segs), dtype=int)
    else:
        long_ = [i for i, s in enumerate(segs) if s["end"] - s["start"] >= 0.8]
        base = long_ if len(long_) >= 2 else list(range(len(segs)))
        l_base = AgglomerativeClustering(n_clusters=None, distance_threshold=THRESHOLD, metric="cosine",
                                         linkage="average").fit_predict(embs[base])
        centres = {k: embs[[base[j] for j in range(len(base)) if l_base[j] == k]].mean(0) for k in set(l_base)}
        for k in [k for k in centres if (l_base == k).sum() < 2 and len(centres) > 1]:  # near-silent voices: merged
            target = max((j for j in centres if j != k), key=lambda j: float(centres[k] @ centres[j]))
            l_base[l_base == k] = target
            del centres[k]
            centres[target] = embs[[base[j] for j in range(len(base)) if l_base[j] == target]].mean(0)
        labels = np.array([max(centres, key=lambda k: float(embs[i] @ centres[k])) for i in range(len(segs))])
        for j, i in enumerate(base):
            labels[i] = l_base[j]
    # renumber: the voice that speaks the most = 0
    duration = {k: sum(s["end"] - s["start"] for s, e in zip(segs, labels) if e == k) for k in set(labels.tolist())}
    order = {k: n for n, k in enumerate(sorted(duration, key=lambda k: -duration[k]))}
    total = sum(duration.values()) or 1
    voices = []
    for k, n in sorted(order.items(), key=lambda kv: kv[1]):
        mine = sorted((s for s, e in zip(segs, labels) if e == k), key=lambda s: -(min(s["end"] - s["start"], 6)))
        voices.append({"id": n, "part": round(duration[k] / total, 3),
                       "exemples": [{"debut": round(s["start"], 2), "fin": round(s["end"], 2), "texte": s["text"].strip()} for s in mine[:3]]})
    return {"segments": [[round(s["start"], 3), round(s["end"], 3)] for s in segs], "etiquettes": [order[int(e)] for e in labels], "voix": voices}


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    print(json.dumps(main(*sys.argv[1:3]), ensure_ascii=False))
