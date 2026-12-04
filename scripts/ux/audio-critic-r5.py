"""R5 prospective acoustic and ASR criticism. Actual synthetic PCM, not NVDA playback."""
import hashlib, json, math, os, pathlib, re, subprocess, time, unicodedata, wave
import numpy as np
from scipy.signal import resample_poly
from huggingface_hub import snapshot_download
from faster_whisper import WhisperModel

root=pathlib.Path("build/bce-audio-r5");root.mkdir(parents=True,exist_ok=True)
taskfile=pathlib.Path("docs/ux/audio-critic-r5.json")
task=json.loads(taskfile.read_text(encoding="utf-8"))
sha=lambda b:hashlib.sha256(b).hexdigest()
def save_json(name,value):
    (root/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def normalize(s):
    return " ".join("".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in unicodedata.normalize("NFC",s).lower()).split())
def distance(a,b):
    v=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        nv=[i]
        for j,y in enumerate(b,1): nv.append(min(nv[-1]+1,v[j]+1,v[j-1]+(x!=y)))
        v=nv
    return v[-1]
def read_wave(path):
    with wave.open(str(path),"rb") as f:
        assert f.getnchannels()==1 and f.getsampwidth()==2
        return f.getframerate(), np.frombuffer(f.readframes(f.getnframes()),dtype="<i2").copy()
def write_wave(path,sr,samples):
    with wave.open(str(path),"wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(sr)
        f.writeframes(np.asarray(samples,dtype="<i2").tobytes())
def signal(samples,sr):
    a=samples.astype(np.float64)/32768
    rms=float(np.sqrt(np.mean(a*a))) if len(a) else 0.
    peak=float(np.max(np.abs(a))) if len(a) else 0.
    frames=[a[i:i+max(1,sr//50)] for i in range(0,len(a),max(1,sr//50))]
    silent=sum(float(np.sqrt(np.mean(f*f)))<0.001 for f in frames)/max(1,len(frames))
    return {"seconds":round(len(a)/sr,4),"rms_dbfs":round(20*math.log10(max(rms,1e-12)),3),
        "peak_dbfs":round(20*math.log10(max(peak,1e-12)),3),
        "clipped_fraction":round(float(np.mean(np.abs(samples.astype(np.int32))>=32767)) if len(a) else 0,7),
        "silent_frame_fraction":round(silent,5),"sample_rate":sr}
voice_info=subprocess.check_output(["espeak-ng","--voices"],text=True)
version=subprocess.check_output(["espeak-ng","--version"],text=True).strip()
(root/"voices.txt").write_text(voice_info,encoding="utf-8")
voices={line.split()[1] for line in voice_info.splitlines()[1:] if len(line.split())>=2}
manifest=[]
byid={}
for case in task["cases"]:
    ident=case["id"];path=root/(ident+".wav")
    row={"id":ident,"kind":case["kind"],"truth":case["truth"],"language":case["language"],"reference":case["reference"],"required":case["required"]}
    try:
        if case["kind"] in {"clean","semantic"}:
            if case["voice"] not in voices:raise ValueError("voice unavailable: "+case["voice"])
            text=case.get("render_text",case["reference"])
            subprocess.run(["espeak-ng","-v",case["voice"],"-s","165","-a","100","-w",str(path),text],check=True,timeout=20)
        else:
            sr,samples=read_wave(root/(case["source_id"]+".wav"))
            if case["kind"]=="truncated": samples=samples[:int(len(samples)*.5)]
            elif case["kind"]=="silent": samples=np.zeros_like(samples)
            elif case["kind"]=="clipped": samples=np.clip(samples.astype(np.int32)*12,-32768,32767).astype("<i2")
            write_wave(path,sr,samples)
        sr,samples=read_wave(path); sig=signal(samples,sr)
        assert 0<sig["seconds"]<=task["caps"]["max_seconds_per_clip"]
        flags=[]
        if sig["rms_dbfs"] < -60:flags.append("silence")
        if sig["clipped_fraction"]>=.01:flags.append("clipping")
        if case.get("source_id") and sig["seconds"]<.7*byid[case["source_id"]]["signal"]["seconds"]:flags.append("duration-loss")
        row.update(status="CAPTURED",file=path.name,sha256=sha(path.read_bytes()),signal=sig,signal_flags=flags)
    except Exception as e:row.update(status="CAPTURE_ERROR",error=str(e)[:500])
    manifest.append(row);byid[ident]=row
save_json("capture.json",{"task_sha256":sha(taskfile.read_bytes()),"source":task["source"],"engine":version,"rows":manifest})
print(json.dumps({"captured":sum(x["status"]=="CAPTURED" for x in manifest),"planned":len(manifest),"engine":version}),flush=True)
assert all(r["status"]=="CAPTURED" and r["sha256"]==task["replay"]["input_sha256"][r["id"]] for r in manifest),"PCM replay drift: refuse inference"
actor=task["actor"]
local=pathlib.Path(snapshot_download(actor["model"],revision=actor["revision"],allow_patterns=["config.json","model.bin","tokenizer.json","vocabulary.txt"]))
weights={str(f.relative_to(local)):sha(f.read_bytes()) for f in local.rglob("*") if f.is_file()}
assert "model.bin" in weights
save_json("model-files.json",{"actor":actor,"files":weights})
model=WhisperModel(str(local),device="cpu",compute_type="int8",cpu_threads=4,num_workers=1,local_files_only=True)
rows=[]
for row in manifest:
    if row["status"]!="CAPTURED":
        rows.append(row);continue
    try:
        path=root/row["file"];assert sha(path.read_bytes())==row["sha256"]
        start=time.monotonic()
        sr,pcm=read_wave(path); divisor=math.gcd(16000,sr)
        audio=np.ascontiguousarray(resample_poly(pcm.astype(np.float32)/32768.,16000//divisor,sr//divisor),dtype=np.float32)
        row["model_input_sha256"]=sha(audio.tobytes()); row["model_input_samples"]=len(audio)
        seg,info=model.transcribe(audio,language=row["language"],beam_size=1,temperature=0,condition_on_previous_text=False,vad_filter=False)
        segments=[{"start":s.start,"end":s.end,"text":s.text,"avg_logprob":s.avg_logprob,"no_speech_prob":s.no_speech_prob} for s in seg]
        transcript=" ".join(x["text"].strip() for x in segments).strip()
        n=normalize(transcript); ref=normalize(row["reference"])
        markers=[any(normalize(v) in n for v in group) for group in row["required"]]
        semantic=all(markers) and bool(n)
        signal_ok=not row["signal_flags"]
        combined=semantic and signal_ok
        truth=row["truth"]=="message-preserved"
        score="correct" if combined==truth else ("false_approval" if combined else "false_flag")
        cer=distance(list(ref.replace(" ","")),list(n.replace(" ","")))/max(1,len(ref.replace(" ","")))
        wer=None if row["language"]=="th" else distance(ref.split(),n.split())/max(1,len(ref.split()))
        row={**row,"status":"MEASURED","transcript":transcript,"segments":segments,"seconds_inference":round(time.monotonic()-start,4),
            "markers":markers,"semantic_preserved":semantic,"signal_ok":signal_ok,"combined_preserved":combined,
            "cer":round(cer,4),"wer":None if wer is None else round(wer,4),"score":score}
    except Exception as e:row={**row,"status":"INFERENCE_ERROR","error":str(e)[:500]}
    rows.append(row)
    save_json("interview.json",{"task_sha256":sha(taskfile.read_bytes()),"source":task["source"],"actor":actor,"rows":rows,"productAcceptance":False,"modelAdmission":False})
    print(json.dumps({k:v for k,v in row.items() if k not in ("segments","required","reference")},ensure_ascii=False),flush=True)
scored=[r for r in rows if r["status"]=="MEASURED"]
summary={"planned":len(manifest),"measured":len(scored),"scores":{s:sum(r["score"]==s for r in scored) for s in ("correct","false_approval","false_flag")},
  "clean_measured":sum(r["truth"]=="message-preserved" for r in scored),"defects_measured":sum(r["truth"]=="defect" for r in scored),
  "acoustic_scope":"synthetic PCM only; no native AT playback evidence","product_acceptance":False}
save_json("summary.json",summary);print(json.dumps(summary),flush=True)
assert len(rows)==len(manifest) and len(scored)==len(manifest),"Incomplete capture/inference; retain first failures"
