"""Run locally with voice requirements installed: python -m tools.benchmark_voice."""
import argparse
import io
import time
import wave
from quippy.ai.provider import synthesize_speech

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--voice",default="custom",choices=["custom","quipity","sidekick","gamer"])
    args=parser.parse_args()
    for text in ("Welcome to Quippy!","Three raccoons in a trench coat.","What is the worst thing to say on your first day of work?"):
        started=time.monotonic()
        audio=synthesize_speech(text,voice=args.voice)
        elapsed=time.monotonic()-started
        if audio is None:
            raise SystemExit("Voice unavailable; check model and environment.")
        with wave.open(io.BytesIO(audio[0])) as wav:
            duration=wav.getnframes()/wav.getframerate()
        print(f"{elapsed:.2f}s synthesis | {duration:.2f}s audio | {duration/max(elapsed,.001):.2f}x real-time | {text}")

if __name__=="__main__":
    main()
