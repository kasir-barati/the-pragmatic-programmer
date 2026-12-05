#!/usr/bin/env python3
"""
Extract images from Instagram's posts.html, then (optionally) build a video.

You can export your personal data by following https://help.instagram.com/181231772500920

Two independent steps:
  1. extract_images(): copy every <img> in the HTML into `extracted_images/`,
     oldest post first (the HTML lists newest first, so the order is reversed).
     Files get a numeric prefix (0001_..., 0002_...) to keep that order.
  2. create_video(): turn the images in that folder into an mp4 with ffmpeg.
     It only reads the folder, so it can also be run on its own.

Usage (from the export root):
    python3 extract_images.py                 # extract + video
    python3 extract_images.py --no-video      # extract only
    python3 extract_images.py --video-only    # video from an existing folder
    python3 extract_images.py --fps 1 --size 1080x1920 --output out.mp4
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

DEFAULT_HTML = Path("logged_information/past_instagram_insights/posts.html")
IGNORED_SUFFIX = "instagram-logo.png"  # matches *Instagram-Logo.png, case-insensitive
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".gif"}


# --------------------------------------------------------------------------
# Step 1: image extraction
# --------------------------------------------------------------------------
class ImgCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.sources = []

    def handle_starttag(self, tag, attrs):
        if tag == "img":
            src = dict(attrs).get("src")
            if src and not src.startswith(("http://", "https://", "data:")):
                self.sources.append(unquote(src))


def resolve(src, bases):
    """Instagram exports use paths relative to the export root, not the HTML file,
    so try several base directories."""
    for base in bases:
        candidate = (base / src).resolve()
        if candidate.is_file():
            return candidate
    return None


def extract_images(html_path: Path, out_dir: Path) -> int:
    """Copy images referenced by `html_path` into `out_dir`. Returns the count."""
    if not html_path.is_file():
        sys.exit(f"HTML file not found: {html_path}")

    parser = ImgCollector()
    parser.feed(html_path.read_text(encoding="utf-8", errors="replace"))

    # De-duplicate while keeping order, then reverse: HTML has newest first.
    sources = list(dict.fromkeys(parser.sources))[::-1]
    # Skip the Instagram logo(s) that appear in the page.
    sources = [s for s in sources if not s.lower().endswith(IGNORED_SUFFIX)]
    print(f"Found {len(sources)} unique <img> sources")

    html_dir = html_path.resolve().parent
    bases = [html_dir, Path.cwd(), *html_dir.parents]

    out_dir.mkdir(parents=True, exist_ok=True)
    copied, missing = 0, []
    for i, src in enumerate(sources, 1):
        path = resolve(src, bases)
        if path is None:
            missing.append(src)
            continue
        if path.suffix.lower() not in IMAGE_EXTS:
            continue
        shutil.copy2(path, out_dir / f"{i:04d}_{path.name}")
        copied += 1

    print(f"Copied {copied} images to {out_dir}/")
    if missing:
        print(f"{len(missing)} referenced files not found, e.g. {missing[:3]}")
    return copied


# --------------------------------------------------------------------------
# Step 2: video creation (ffmpeg)
# --------------------------------------------------------------------------
def create_video(images_dir: Path, output: Path, fps: float, size: str) -> None:
    """Build an mp4 slideshow from the images in `images_dir` (sorted by name)."""
    if shutil.which("ffmpeg") is None:
        sys.exit("ffmpeg not found. Install it, e.g. `sudo apt install ffmpeg`.")

    images = sorted(
        p for p in images_dir.iterdir() if p.suffix.lower() in IMAGE_EXTS
    )
    if not images:
        sys.exit(f"No images found in {images_dir}")

    width, height = (int(v) for v in size.lower().split("x"))
    duration = 1 / fps

    # The concat demuxer handles mixed extensions (unlike a glob pattern).
    # The last file must be listed twice or its duration is ignored.
    lines = []
    for img in images:
        escaped = str(img.resolve()).replace("'", r"'\''")
        lines.append(f"file '{escaped}'\nduration {duration}")
    lines.append(lines[-1].split("\n")[0])

    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black,"
        "setsar=1,format=yuv420p"
    )

    with tempfile.TemporaryDirectory() as tmp:
        list_file = Path(tmp) / "images.txt"
        list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        cmd = [
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0", "-i", str(list_file),
            "-vf", vf,
            "-r", "30",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            str(output),
        ]
        print(f"Creating {output} from {len(images)} images...")
        subprocess.run(cmd, check=True)
    print(f"Video written to {output}")


# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--html", type=Path, default=DEFAULT_HTML)
    ap.add_argument("--out", type=Path, default=Path("extracted_images"),
                    help="folder for extracted images / source of the video")
    ap.add_argument("--output", type=Path, default=Path("out.mp4"),
                    help="video file to create")
    ap.add_argument("--fps", type=float, default=2,
                    help="images per second (2 = 0.5s per image)")
    ap.add_argument("--size", default="1080x1080", help="WIDTHxHEIGHT")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--no-video", action="store_true",
                       help="only extract images")
    group.add_argument("--video-only", action="store_true",
                       help="skip extraction, build video from --out folder")
    args = ap.parse_args()

    if not args.video_only:
        extract_images(args.html, args.out)
    if not args.no_video:
        create_video(args.out, args.output, args.fps, args.size)


if __name__ == "__main__":
    main()
