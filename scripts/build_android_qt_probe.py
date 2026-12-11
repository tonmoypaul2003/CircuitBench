"""Build a Qt Android packaging probe from a fresh CircuitBench staging tree."""
from argparse import ArgumentParser
from pathlib import Path
import shutil
import subprocess
import sys

from stage_android_qt import ROOT, stage


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--pyside-wheel", type=Path, required=True)
    parser.add_argument("--shiboken-wheel", type=Path, required=True)
    parser.add_argument("--sdk", type=Path, required=True)
    parser.add_argument("--ndk", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=ROOT / "build/android/qt-probe")
    args = parser.parse_args()
    if sys.platform not in {"linux", "darwin"}:
        parser.error("Qt Android deployment requires Linux or macOS")
    deploy = shutil.which("pyside6-android-deploy")
    if deploy is None:
        parser.error("Install the host Qt for Python deployment tools and activate their environment")
    wheels = [path.resolve() for path in (args.pyside_wheel, args.shiboken_wheel)]
    for wheel in wheels:
        if not wheel.is_file() or wheel.suffix != ".whl" or "android" not in wheel.name.lower():
            parser.error(f"Expected an Android wheel: {wheel}")
    sdk, ndk = args.sdk.resolve(), args.ndk.resolve()
    if not sdk.is_dir() or not (ndk / "source.properties").is_file():
        parser.error("Supply the installed Android SDK and NDK directories")
    output = args.output.resolve()
    if output.exists():
        parser.error(f"Choose an unused output directory: {output}")
    stage(output)
    subprocess.run([
        deploy, "--name", "CircuitBench Qt Probe",
        "--wheel-pyside", str(wheels[0]), "--wheel-shiboken", str(wheels[1]),
        "--sdk-path", str(sdk), "--ndk-path", str(ndk),
    ], cwd=output, check=True)
    apks = sorted(output.glob("*.apk"))
    if len(apks) != 1:
        parser.error(f"Expected one APK in {output}, found {len(apks)}")
    print(apks[0])


if __name__ == "__main__":
    main()
