"""Bounded output-loopback capture only on disposable Windows CI.
No microphone fallback, synthetic speech injection, or fabricated WAV.
"""
import datetime, hashlib, json, os, pathlib, time, wave
import numpy as np
import soundcard as sc

out=pathlib.Path("build/native-at");out.mkdir(parents=True,exist_ok=True)
status=out/"loopback.json";stop=out/"stop-capture";ready=out/"capture-ready"
def utc():return datetime.datetime.now(datetime.timezone.utc).isoformat()
receipt={"source":os.environ.get("GITHUB_SHA","unbound"),"scope":"Windows WASAPI render loopback, synthetic fixture only","started_utc":utc(),"status":"STARTING","microphone":False}
def save():status.write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf-8")
save()
try:
    if os.name!="nt" or os.environ.get("GITHUB_ACTIONS")!="true":raise RuntimeError("Only disposable Windows CI")
    speaker=sc.default_speaker()
    if speaker is None:raise RuntimeError("No default render endpoint")
    endpoints=[m for m in sc.all_microphones(include_loopback=True) if getattr(m,"isloopback",False) and (m.id==speaker.id or m.name==speaker.name)]
    if len(endpoints)!=1:raise RuntimeError("Missing or ambiguous verified output-loopback endpoint; microphone fallback forbidden")
    mic=endpoints[0]
    sr=48000;channels=2;block=4800
    temp=out/"native-output.partial.wav";target=out/"native-output.wav"
    samples=0;ss=0.;peak=0.;clipped=0;active_blocks=0;blocks=0
    start=time.monotonic();receipt.update(endpoint_kind="verified render loopback",sample_rate=sr,channels=channels)
    with mic.recorder(samplerate=sr,channels=channels,blocksize=block) as rec, wave.open(str(temp),"wb") as w:
        w.setnchannels(channels);w.setsampwidth(2);w.setframerate(sr)
        receipt["capture_start_utc"]=utc();receipt["status"]="RECORDING";save();ready.touch()
        while not stop.exists() and time.monotonic()-start<270:
            a=np.asarray(rec.record(numframes=block),dtype=np.float64)
            if a.ndim!=2 or a.shape[1]!=channels or not np.isfinite(a).all():raise RuntimeError("Invalid loopback samples")
            b=np.clip(a,-1.,1.);pcm=np.rint(b*32767).astype("<i2")
            w.writeframes(pcm.tobytes());samples+=a.size;ss+=float(np.sum(b*b));peak=max(peak,float(np.max(np.abs(b))));clipped+=int(np.sum(np.abs(b)>=.9999))
            active_blocks+=int(float(np.sqrt(np.mean(b*b)))>=.001);blocks+=1
    if not samples:raise RuntimeError("No samples")
    temp.replace(target)
    rms=float(np.sqrt(ss/samples))
    receipt.update(ended_utc=utc(),frames=samples//channels,duration_seconds=samples/channels/sr,peak=peak,rms=rms,
        clipped_fraction=clipped/samples,active_block_fraction=active_blocks/max(1,blocks),sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
        file=target.name,status="CAPTURED_SIGNAL" if rms>=.001 and active_blocks else "CAPTURED_SILENCE")
    save()
    if receipt["status"]!="CAPTURED_SIGNAL":raise RuntimeError("No usable acoustic signal; speech logs are not playback evidence")
except Exception as exc:
    receipt.update(ended_utc=utc(),status="FAILED_OR_UNAVAILABLE",error=str(exc)[:800]);save();raise
