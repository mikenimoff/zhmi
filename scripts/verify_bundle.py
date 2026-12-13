#!/usr/bin/env python3
"""Check relocation and the actual codecs used by Zhmi, without Homebrew in PATH."""

import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile

from bundle_ffmpeg import dependencies, rpaths


def verify(app):
    app = app.resolve()
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)
    with (app / "Contents/Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    assert info["LSMinimumSystemVersion"] == "15.0", info
    helpers = app / "Contents/Helpers"
    frameworks = app / "Contents/Frameworks"
    binaries = list(helpers.iterdir()) + list(frameworks.iterdir())
    for binary in binaries:
        subprocess.run(["lipo", str(binary), "-verify_arch", "arm64"], check=True)
        load_commands = subprocess.check_output(["otool", "-l", str(binary)], text=True)
        for minimum in re.findall(r"\bminos (\d+(?:\.\d+)*)", load_commands):
            assert tuple(map(int, minimum.split(".")[:2])) <= (15, 0), (binary, minimum)
        for reference in dependencies(binary):
            if reference.startswith(("/System/Library/", "/usr/lib/")):
                continue
            assert reference.startswith("@loader_path/"), (binary, reference)
            target = (binary.parent / reference.removeprefix("@loader_path/")).resolve()
            assert target.is_relative_to(app) and target.is_file(), (binary, target)
        assert not rpaths(binary), (binary, rpaths(binary))
    environment = {key: value for key, value in os.environ.items() if not key.startswith("DYLD_")}
    environment["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
    ffmpeg, ffprobe = str(helpers / "ffmpeg"), str(helpers / "ffprobe")
    subprocess.run([ffmpeg, "-version"], env=environment, check=True, stdout=subprocess.DEVNULL)
    subprocess.run([ffprobe, "-version"], env=environment, check=True, stdout=subprocess.DEVNULL)
    formats = {
        "mp4": (["-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-tag:v", "avc1",
                 "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart"], "h264", "aac"),
        "mkv": (["-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-c:a", "aac"], "h264", "aac"),
        "avi": (["-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-c:a", "libmp3lame"], "h264", "mp3"),
        "webm": (["-c:v", "libvpx-vp9", "-deadline", "good", "-cpu-used", "4", "-crf", "28",
                  "-b:v", "0", "-c:a", "libopus", "-b:a", "128k"], "vp9", "opus"),
    }
    with tempfile.TemporaryDirectory(prefix="zhmi-codecs-") as temporary:
        for extension, (options, video_codec, audio_codec) in formats.items():
            output = str(Path(temporary) / f"Проверка сжатия.{extension}")
            subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                            "-f", "lavfi", "-i", "testsrc2=size=128x72:rate=10",
                            "-f", "lavfi", "-i", "sine=sample_rate=48000", "-t", "0.5",
                            "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-pix_fmt", "yuv420p",
                            *options, output], env=environment, check=True)
            metadata = json.loads(subprocess.check_output(
                [ffprobe, "-v", "error", "-show_streams", "-of", "json", output], env=environment))
            codecs = {stream["codec_name"] for stream in metadata["streams"]}
            assert {video_codec, audio_codec} <= codecs, metadata
    print(f"Проверены подпись, переносимость {len(binaries)} бинарников и MP4/MKV/AVI/WebM.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
