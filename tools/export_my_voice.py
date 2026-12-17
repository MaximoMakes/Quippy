"""Export a fast Pocket TTS voice state (my_voice.safetensors) and announcer cues on Windows/desktop."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ANNOUNCER_CUES: dict[str, str] = {
    "lobby": "Welcome to Quippy! Grab your phones, scan the code on the screen, and get ready to prove you're actually funny.",
    "intro": "New round starting now!",
    "answering": "Time is ticking down—lock in your best answer before it's too late!",
    "voting": "Time to vote!",
    "reveal": "Ooh, that was a rough matchup...",
    "landslide": "Unbelievable! That's a total landslide victory!",
    "final": "Final round—The Last Lash!",
    "winner": "Give it up for tonight's undisputed Quippy champion!",
}


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    default_ref = repo_root / "quippy" / "assets" / "default_voice_cues" / "reference_voice.wav"
    default_out = repo_root / "quippy" / "assets" / "default_voice_cues" / "my_voice.safetensors"
    default_cues_dir = repo_root / "output_cues"

    parser = argparse.ArgumentParser(
        description="Export a Pocket TTS voice-state embedding (.safetensors) and announcer cue WAVs from reference_voice.wav."
    )
    parser.add_argument("--input", type=Path, default=default_ref, help="Path to reference WAV/audio sample.")
    parser.add_argument("--output", type=Path, default=default_out, help="Output path for my_voice.safetensors.")
    parser.add_argument("--cues-dir", type=Path, default=default_cues_dir, help="Directory for generated cue WAVs.")
    parser.add_argument("--skip-cues", action="store_true", help="Only export my_voice.safetensors without generating cue WAVs.")
    args = parser.parse_args()

    if not args.input.exists():
        print(f"ERROR: Reference voice file not found: {args.input}", file=sys.stderr)
        return 1

    try:
        from pocket_tts import TTSModel, export_model_state
        import scipy.io.wavfile as wavfile
    except ImportError as exc:
        print(
            f"ERROR: Missing dependency ({exc}). Run tools\\setup_my_voice.bat or `pip install pocket-tts scipy`.",
            file=sys.stderr,
        )
        return 1

    print(f"Loading Pocket TTS model on CPU...")
    try:
        model = TTSModel.load_model()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print("Accept model terms at https://huggingface.co/kyutai/pocket-tts and run hf auth login.", file=sys.stderr)
        return 1

    print(f"Extracting voice state from: {args.input}")
    try:
        voice_state = model.get_state_for_audio_prompt(str(args.input.resolve()))
    except Exception as exc:
        print(f"ERROR: Could not clone reference audio: {exc}", file=sys.stderr)
        return 1

    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_name(args.output.stem + ".tmp.safetensors")
    try:
        export_model_state(voice_state, str(temporary))
        model.get_state_for_audio_prompt(str(temporary))
        temporary.replace(args.output)
    finally:
        temporary.unlink(missing_ok=True)
    print(f"Saved voice state: {args.output}")

    if not args.skip_cues:
        args.cues_dir.mkdir(parents=True, exist_ok=True)
        for cue, line in ANNOUNCER_CUES.items():
            out_wav = args.cues_dir / f"{cue}.wav"
            print(f"  Generating {out_wav.name}...")
            audio = model.generate_audio(voice_state, line)
            pcm = audio.detach().cpu().numpy() if hasattr(audio, "detach") else audio
            wavfile.write(str(out_wav), model.sample_rate, pcm)
        print(f"Saved {len(ANNOUNCER_CUES)} cue WAVs to: {args.cues_dir}")

    print("\n=== Next Step ===")
    print(f"Send back: {args.output}")
    if not args.skip_cues:
        print(f"And/or the generated clips folder: {args.cues_dir}")
    print("Once placed in quippy/assets/default_voice_cues/my_voice.safetensors (with pocket-tts installed),")
    print("Quippy's /api/voice/speak endpoint will synthesize dynamic lines in your cloned voice on CPU.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
