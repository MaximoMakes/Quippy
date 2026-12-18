"""Compare Quippy's persistent Python voice model and optional native Pocket TTS.
Native CLI samples include process/model startup, not steady-state native serving.
Run on the target hardware with dependencies and the official binary installed.
"""
import argparse
import io
import os
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from quippy.ai.provider import (synthesize_speech, prepare_spoken_text, _speech_temperature,
    _speech_steps, NARRATOR_PRESETS, resolve_narrator_reference, resolve_voice_prompt_path, _plausible_speech, _shape_quipity)

LINES=("Welcome to Quippy!","Three raccoons in a trench coat.","What is the worst thing to say on your first day of work?")

def native_clip(binary,voice,text,quantize=False,language=None):
    speaker=(NARRATOR_PRESETS.get(voice) or resolve_narrator_reference(voice)) if voice!="custom" else resolve_voice_prompt_path()
    if not speaker: raise RuntimeError("Voice state unavailable.")
    with tempfile.TemporaryDirectory() as tmp:
        output=Path(tmp)/"speech.wav"
        cmd=[str(binary),"generate","--text",prepare_spoken_text(text),"--voice",str(speaker),
             "--output-path",str(output),"--temperature",str(_speech_temperature()),
             "--sampler-decode-steps",str(_speech_steps()),"--max-tokens","35","--frames-after-eos","3"]
        if language: cmd+=["--language",language]
        if quantize: cmd.append("--quantize")
        subprocess.run(cmd,check=True,timeout=180,stdout=subprocess.DEVNULL)
        wav=output.read_bytes()
        if voice=="quipity": wav=_shape_quipity(wav)
        return wav,"audio/wav"

def run(label, synth, repeat):
    for i,text in enumerate(LINES*repeat):
        started=time.monotonic()
        audio=synth(text)
        elapsed=time.monotonic()-started
        if not audio or not _plausible_speech(audio[0],prepare_spoken_text(text)):
            raise RuntimeError(label+" returned invalid or implausible audio")
        with wave.open(io.BytesIO(audio[0])) as wav:
            duration=wav.getnframes()/wav.getframerate()
        print(f"{label} | sample {i+1} | {elapsed:.3f}s wall | {duration:.3f}s audio | {duration/max(elapsed,.001):.2f}x real-time",flush=True)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--voice",default="sidekick",choices=["custom","quipity","sidekick","gamer","rfk"])
    parser.add_argument("--native",type=Path,help="Official standalone Pocket TTS executable")
    parser.add_argument("--native-only",action="store_true")
    parser.add_argument("--quantize",action="store_true",help="Experimental native int8 comparison")
    parser.add_argument("--native-language",help="Optional alternate native model, not an apples-to-apples comparison")
    parser.add_argument("--repeat",type=int,default=1)
    args=parser.parse_args()
    for name in ("QUIPPY_TTS_THREADS","OMP_NUM_THREADS","MKL_NUM_THREADS","OPENBLAS_NUM_THREADS","RAYON_NUM_THREADS"):
        os.environ.setdefault(name,"1")
    if not args.native_only:
        run("Python (first cold, following warm)",lambda t:synthesize_speech(t,voice=args.voice),max(1,args.repeat))
    if args.native:
        run("Native CLI (cold process each sample)",lambda t:native_clip(args.native,args.voice,t,args.quantize,args.native_language),max(1,args.repeat))
    elif args.native_only:
        parser.error("--native-only requires --native")

if __name__=="__main__":
    main()
