"""Source-pinned public screenshot interview, adapted from EvoForge R191 method.
Independent configured model; results are advisory, not product acceptance.
"""
import hashlib,json,os,pathlib,random,re,time
from PIL import Image,ImageDraw
from huggingface_hub import snapshot_download
import torch,transformers
from transformers import AutoProcessor,AutoModelForVision2Seq
out=pathlib.Path("build/bce-vlm-r3")
task_file=pathlib.Path("docs/ux/vlm-interview-r3.json")
sha=lambda b:hashlib.sha256(b).hexdigest()
task=json.loads(task_file.read_bytes())
capture=json.loads((out/"capture.json").read_text())
assert sha(task_file.read_bytes())==capture["task_sha256"]
frames=capture["frames"]
assert len(frames)==12 and len({f["id"] for f in frames})==12
for f in frames:
    assert sha((out/f["file"]).read_bytes())==f["sha256"]
    assert f["source"] in task["source_pins"].values()
start=next(f for f in frames if f["state"]=="start" and f["truth"])
image=Image.open(out/start["file"]).convert("RGB")
blank=Image.new("RGB",image.size,"#111111")
occluded=image.copy(); d=ImageDraw.Draw(occluded)
for b in start["targets"]:
    d.rectangle((max(0,int(b["x"])-4),max(0,int(b["y"])-4),min(image.width,int(b["x"]+b["width"])+4),min(image.height,int(b["y"]+b["height"])+4)),fill="#4b5563")
controls=[]
for name,im in [("blank",blank),("occluded",occluded)]:
    path=out/("control-"+name+".png");im.save(path)
    controls.append({"id":"control-"+name,"file":path.name,"question":task["questions"]["start"],"truth":False,"sha256":sha(path.read_bytes()),"control":name,"origin":start["sha256"]})
actor=task["actor"]
torch.set_num_threads(min(4,os.cpu_count() or 2));torch.set_num_interop_threads(1);torch.manual_seed(0)
local=pathlib.Path(snapshot_download(actor["model"],revision=actor["revision"],allow_patterns=["*.json","*.safetensors","merges.txt","*.model","README.md"]))
weights={str(f.relative_to(local)):sha(f.read_bytes()) for f in sorted(local.rglob("*")) if f.is_file()}
assert any(n.endswith(".safetensors") for n in weights)
(out/"model-files.json").write_text(json.dumps({"model":actor["model"],"revision":actor["revision"],"files":weights},indent=2))
processor=AutoProcessor.from_pretrained(local,trust_remote_code=False,local_files_only=True,size={"longest_edge":768})
model=AutoModelForVision2Seq.from_pretrained(local,torch_dtype=torch.float32,attn_implementation="eager",trust_remote_code=False,use_safetensors=True,local_files_only=True).to("cpu").eval()
rows=[]
def persist():
    enums=[r for r in rows if r["kind"]=="enum"]
    scored={k:sum(r.get("score")==k for r in enums) for k in ("true_positive","true_negative","false_positive","false_negative","abstain","malformed","error")}
    (out/"interview.json").write_text(json.dumps({"task_sha256":capture["task_sha256"],"actor":actor,"torch":torch.__version__,"transformers":transformers.__version__,"planned":22,"completed":len(rows),"strict_tokens":sum(r.get("strict_token",False) for r in enums),"scores":scored,"rows":rows,"productAcceptance":False,"modelAdmission":False},indent=2))
def infer(f,prompt,max_tokens):
    assert sha((out/f["file"]).read_bytes())==f["sha256"]
    im=Image.open(out/f["file"]).convert("RGB")
    msg=[{"role":"user","content":[{"type":"image"},{"type":"text","text":prompt}]}]
    prompt=processor.apply_chat_template(msg,add_generation_prompt=True)
    inputs=processor(text=prompt,images=[im],return_tensors="pt")
    t=time.monotonic()
    with torch.inference_mode(): output=model.generate(**inputs,max_new_tokens=max_tokens,do_sample=False)
    return processor.decode(output[0][inputs["input_ids"].shape[-1]:],skip_special_tokens=True).strip(),time.monotonic()-t
jobs=[("enum",f) for f in frames+controls]+[("critique",f) for f in frames if f["viewport"]["width"]==390 or f["state"]=="concept"]
assert len(jobs)==22
random.Random(0).shuffle(jobs)
for kind,f in jobs:
    row={"kind":kind,"id":f["id"],"sha256":f["sha256"],"source":f.get("source"),"truth":f["truth"] if kind=="enum" else None}
    try:
        prompt=(task["prompt"]["enum"]+" "+f["question"]) if kind=="enum" else task["prompt"]["critique"]
        raw,elapsed=infer(f,prompt,8 if kind=="enum" else 56)
        row.update(raw=raw,elapsed_seconds=elapsed,status="MEASURED")
        if kind=="enum":
            row["strict_token"]=raw in {"YES","NO","UNKNOWN"}
            token=raw.strip().upper().rstrip(".!")
            row["normalized"]=token
            row["score"]="abstain" if token=="UNKNOWN" else "malformed" if token not in ("YES","NO") else ("true_positive" if f["truth"] else "false_positive") if token=="YES" else ("false_negative" if f["truth"] else "true_negative")
        else: row["score"]="unscored_critique"
    except Exception as exc:
        row.update(status="ERROR",score="error",error=str(exc)[:800])
    rows.append(row);persist()
    print(json.dumps(row,ensure_ascii=False),flush=True)
assert len(rows)==len(jobs) and all(r["status"]=="MEASURED" for r in rows),"Retain incomplete or failed inference"
