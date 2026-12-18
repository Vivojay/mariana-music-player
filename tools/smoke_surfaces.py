"""Install local debug builds on dedicated simulators and capture launch evidence.

Run once per emulator with a built APK or simulator .app. Never uses a USB device.
"""
import argparse
import json
import re
import subprocess
import time
from pathlib import Path


def run_bytes(*args) -> bytes:
    print(f"[{time.time_ns() // 1_000_000}] {' '.join(map(str, args))}", flush=True)
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, timeout=180).stdout


def run(*args) -> str:
    return run_bytes(*args).decode().strip()


def apple(kind, build, device, image):
    platform, identifier = {
        "iphone": ("iOS", "org.marianaplayer.phone"),
        "watch": ("watchOS", "org.marianaplayer.watch"),
        "tv": ("tvOS", "org.marianaplayer.tv"),
    }[kind]
    if not build.is_dir() or build.suffix != ".app":
        raise ValueError("Choose an unpacked simulator .app")
    sim = ("xcrun","simctl")
    available = json.loads(run(*sim,"list","devices","available","--json"))["devices"]
    devices = [row for os,rows in available.items() if f".{platform}-" in os for row in rows
               if kind!="iphone" or row["name"].startswith("iPhone")]
    selected = next((d for d in devices if device == d["udid"]),None)
    if not selected:
        raise ValueError(f"Choose a dedicated {platform} simulator with --device from xcrun simctl list devices")
    booted = selected["state"] == "Booted"
    try:
        if not booted:
            run(*sim,"boot",device)
        run(*sim,"bootstatus",device,"-b")
        run(*sim,"install",device,str(build.resolve()))
        response=run(*sim,"launch","--terminate-running-process",device,identifier)
        pid = response.rpartition(":")[2].strip()
        if not pid.isdigit():
            raise RuntimeError("The app did not launch")
        time.sleep(6)
        run("kill","-0",pid)
        run(*sim,"io",device,"screenshot",str(image))
    finally:
        if not booted:
            run(*sim,"shutdown",device)


def android(kind, build, device, image):
    if not re.fullmatch(r"emulator-\d+", device):
        raise ValueError("Provide a dedicated local Android emulator serial from adb devices")
    if not build.is_file() or build.suffix != ".apk":
        raise ValueError("Choose a debug APK")
    adb = ("adb","-s",device)
    if run(*adb,"shell","getprop","ro.kernel.qemu") != "1":
        raise ValueError("Emulator required")
    is_watch = "android.hardware.type.watch" in run(*adb,"shell","pm","list","features")
    if is_watch != (kind == "wear"):
        raise ValueError("Choose the matching Wear or phone image")
    package = "org.marianaplayer.wear" if is_watch else "org.marianaplayer.app"
    activity = "WatchPlayer" if is_watch else "MainActivity"
    if "Success" not in run(*adb,"install","-r",str(build.resolve())):
        raise RuntimeError("APK install failed")
    response = run(*adb,"shell","am","start","-W","-S","-n",package+"/."+activity)
    if "Status: ok" not in response:
        raise RuntimeError("Activity failed to launch")
    time.sleep(5)
    run(*adb,"shell","pidof",package)
    image.write_bytes(run_bytes(*adb, "exec-out", "screencap", "-p"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("surface",choices=["android","wear","iphone","watch","tv"])
    parser.add_argument("build",type=Path)
    parser.add_argument("--device",required=True)
    parser.add_argument("--output",type=Path,default=Path("build/surface-smoke"))
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    capture=args.output/f"{args.surface}-{time.time_ns()//1_000_000}.png"
    runner=android if args.surface in {"android","wear"} else apple
    runner(args.surface,args.build,args.device,capture)
    if not capture.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
        raise RuntimeError("Invalid screenshot")
    print(f"[{time.time_ns()//1_000_000}] Saved {capture}. Inspect the screen before accepting this build.")
