"""Generated-only actual BCE descriptor journey, using the existing scoped HTTP fixture."""
import hashlib, json, os, random, subprocess, sys
from pathlib import Path
sys.path.insert(0,str(Path("rdte/r22").resolve()))
import inspection_fixture as r22
r20=r22.r20
NFO="╔═╗\r\nTitle: Generated nature study\r\nAudio: English\r\nNotes: <img src=x onerror=alert(1)>\r\n".encode("cp437")
parts=[random.Random(1).randbytes(12288),NFO,random.Random(2).randbytes(81920)]
r20.SIZES=tuple(map(len,parts))
r20.NAMES=("main.bin","study.NFO","Sample/clip.wav")
raw=b"".join(parts)
info=r20.bencode(r20.meta(parts))
m=r20.manifest(info)
hashes=[hashlib.sha1(raw[i:i+r20.P]).digest() for i in range(0,len(raw),r20.P)]
def fetch(selected,f,off,n):
    store=r20.VerifiedStore(len(raw),hashes,selected)
    for i in selected:store.admit(i,raw[i*r20.P:(i+1)*r20.P])
    return store.read(sum(r20.SIZES[:f])+off,n)
svc=r20.Service(m,fetch)
with r20.serve(r20.handler(svc)) as btse:
    env=dict(os.environ,BCE_AUTH_USER=r22.USER,BCE_AUTH_PASSWORD=r22.PASSWORD,
      BCE_BITMAGNET_GRAPHQL="",BCE_BTSE_PREVIEW_URL=btse,BCE_BTSE_PREVIEW_TOKEN=r20.TOKEN_A,
      BCE_BTSE_PREVIEW_TARGET=m["target"],BCE_BTSE_PREVIEW_EPOCH="1",BCE_BTSE_INSPECTION="1",
      R23_NFO_LENGTH=str(len(NFO)))
    with open("evidence/descriptor-server.log","wb") as log:
        proc=subprocess.Popen(["./bin/bce","-listen","127.0.0.1:3086"],env=env,stdout=log,stderr=log)
        try:
            r22.wait_server(proc)
            out=r22.cli(env,"inspect-manifest","-query",m["target"])
            assert out["descriptor_authority"]=="FILENAME_HINTS_ONLY_NO_ACQUISITION"
            candidates=out["descriptor_candidates"]
            assert len(candidates)==2 and candidates[0]["kind"]=="nfo"
            assert candidates[0]["length"]==len(NFO) and candidates[1]["mode"]=="FORMAT_AWARE_REQUIRED"
            assert svc.calls==0
            subprocess.run(["node","rdte/r23/descriptor_browser.mjs"],env=env,check=True,timeout=120)
            assert svc.calls==1
            print("R23_JOURNEY "+json.dumps({"actual_bce":True,"descriptor_candidates":2,"native_manifest_fixture":False,"explicit_fetches":svc.calls,"implicit_fetches":0,"nfo_bytes":len(NFO),"media_deferred":True}),flush=True)
        finally:r22.stop(proc)
