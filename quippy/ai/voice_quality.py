"""Bounded audio checks for generated reference voices. No audio or text is logged."""
from array import array
from functools import lru_cache
import io
import math
import wave
from pathlib import Path


def measure(data):
    with wave.open(io.BytesIO(data),"rb") as source:
        if source.getnchannels()!=1 or source.getsampwidth()!=2:
            raise ValueError("Expected mono PCM16")
        rate=source.getframerate()
        samples=array("h",source.readframes(source.getnframes()))
    if not samples or not rate:raise ValueError("Empty speech")
    width=max(1,rate//20)
    levels=[]
    longest=0;last=None
    for i in range(0,len(samples),width):
        block=samples[i:i+width:4]
        level=math.sqrt(sum(x*x for x in block)/len(block))
        if level>140:
            levels.append(level)
            if last is not None:longest=max(longest,i//width-last-1)
            last=i//width
    levels.sort()
    return dict(seconds=len(samples)/rate,active=len(levels)*.05,
                level=levels[len(levels)//2] if levels else 0,
                peak=max(abs(x) for x in samples),gap=longest*.05)


@lru_cache(maxsize=8)
def reference_level(path,stamp):
    return measure(Path(path).read_bytes())["level"]


def match_level(data,path):
    """Match typical voiced level within ±3 dB while preserving peak headroom."""
    try:
        path=Path(path)
        if path.suffix.lower()!=".wav":return data
        target=reference_level(str(path),path.stat().st_mtime_ns)
        stats=measure(data)
        if not target or not stats["level"]:return data
        gain=min(31000/stats["peak"],max(.71,min(1.41,target/stats["level"])))
        if abs(gain-1)<.04:return data
        with wave.open(io.BytesIO(data),"rb") as src:
            params=src.getparams()
            pcm=array("h",src.readframes(src.getnframes()))
        output=io.BytesIO()
        with wave.open(output,"wb") as dst:
            dst.setparams(params)
            dst.writeframes(array("h",(round(v*gain) for v in pcm)).tobytes())
        return output.getvalue()
    except (ValueError,OSError,EOFError,wave.Error,TypeError):
        return data

def compare(data,path):
    """Report observable audio properties, never a speaker-identity percentage."""
    try:
        stats=measure(data)
        reference=reference_level(str(path),path.stat().st_mtime_ns)
        if not reference or not stats["level"]:return "No usable reference"
        db=20*math.log10(stats["level"]/reference)
        return f"{stats['seconds']:.1f}s audio | {db:+.1f} dB vs reference | longest pause {stats['gap']:.2f}s"
    except (AttributeError,ValueError,OSError,EOFError,wave.Error,TypeError):
        return "No comparable PCM reference"
