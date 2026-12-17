"""Generate only fixed standard speech into the persistent cache before a show.
Run offline or on a trusted host with the same model/version/settings as production.
"""
import argparse
from pathlib import Path
from quippy.ai.provider import synthesize_speech
from quippy.server.static_voice import StaticVoice,STATIC_LINES
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--dir",type=Path,required=True)
    p.add_argument("--voice",choices=list(STATIC_LINES),action="append")
    args=p.parse_args()
    cache=StaticVoice(args.dir)
    failures=0
    for voice in args.voice or STATIC_LINES:
        for text in sorted(STATIC_LINES[voice]):
            if cache.render(voice,text,lambda:synthesize_speech(text,voice=voice)) is None:
                failures+=1
    print(cache.snapshot())
    if failures: raise SystemExit(f"{failures} cues failed")
if __name__=="__main__":
    main()
