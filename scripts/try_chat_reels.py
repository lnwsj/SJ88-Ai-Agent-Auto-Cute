"""Exercise the actual local skill on the bundled, fingerprinted demonstration. Uses no TTS."""
import argparse
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
tool = root / ".agents/skills/sj88-chat-reels/scripts"
sys.path.insert(0, str(tool))
from chat_batch import load, save, sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=Path, required=True, help="A new, writable batch directory")
    args = parser.parse_args()
    batch = args.batch.resolve()
    example = root / "example"
    if not example.is_dir():
        example = root / "distribution/chat-reels/example"
    source = example / "sj88-demo/cheese-dip.mp4"
    review = load(example / "review.json")
    storyboard = example / "storyboard.json"
    if sha(source) != review["source_sha256"] or load(storyboard)["source_sha256"] != review["source_sha256"]:
        sys.exit("Demo footage and sample review do not match. Restore the original example from the ZIP.")
    def run(script, *arguments):
        subprocess.run([sys.executable, str(script), *map(str, arguments)], cwd=root, check=True)
    run(tool / "chat_batch.py", "start", "--input", source.parent, "--batch", batch)
    run(tool.parents[1] / "sj88-auto-cute/scripts/tts_only_frames.py", "--input", source,
        "--out", batch / "frames" / source.stem)
    data = load(batch / "content.json")
    data.update(extra_tokens=review["extra_tokens"], pronunciation=review["pronunciation"])
    clip = data["clips"][source.stem]
    clip.update(review["clip"])
    clip["args"].extend(["--from-timeline", str(storyboard)])
    save(batch / "content.json", data)
    run(tool / "chat_batch.py", "script", "--batch", batch, "--stem", source.stem)
    run(tool / "chat_batch.py", "check", "--batch", batch)
    print(f"Demo ready in {batch}. Frames, script and 8-shot storyboard verified for this source. TTS requests: 0.")


if __name__ == "__main__":
    main()
