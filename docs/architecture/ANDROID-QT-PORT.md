# CircuitBench Android Qt port

The current port checkpoint stages the desktop Qt Widgets sources and shared CB-Engine for Qt for Python. The existing Windows launcher and source imports retain PyQt6. The legacy Android WebView is a separate build and does not satisfy the desktop parity requirement.

From the desktop repository, run `python scripts/stage_android_qt.py`. The default destination is `build/android/qt-port`. Pass an unused destination to regenerate without overwriting a previous staging tree. The generated `main.py` is the entry point for [Qt for Python Android deployment](https://doc.qt.io/qtforpython-6/deployment/deployment-pyside6-android-deploy.html). Deployment requires a supported Linux or macOS host, Android SDK/NDK/JDK and matching PySide6/Shiboken Android wheels. Windows-only payloads are excluded from staging.

## Verification and remaining acceptance

Windows host verification used Python 3.12, PySide6 Essentials 6.12.1 and offscreen Qt. The staged editor rendered the schematic and passed a DC divider run at 5.0 V using the Windows ngspice runtime. The packaged smoke test rejects externally resolved solver paths by design, so this result comes from a separate host-only smoke. No native Qt Android APK has been built or tested at this checkpoint.

| Area | Android parity still to verify |
| --- | --- |
| Editor and files | Touch placement, wiring, selection, rotation, undo/redo, multitouch navigation, dialogs, document tabs, Android document access and lossless desktop project round-trip. |
| Analog and mixed signal | Target ngspice/XSPICE packaging, model discovery, all analysis types, design studies, numerical parity, cancellation and saved runs. |
| Digital and HDL | Native logic, interactive simulation, Icarus compiler/runtime and persistent VPI bridge, waveform traces, testbenches and lifecycle cleanup. |
| Output and automation | Plot interactions, exports, measurements, Python API, command palette and console. |
| Platform services | Handwriting and OCR equivalents, sharing, application lifecycle, notifications, settings and Android package update workflow. |

Acceptance requires running those workflows on Android with representative desktop fixtures and checking the desktop suite for regressions before calling the package feature-complete.

## Packaging probe

On a supported host, install the Qt for Python deployment tools and use the SDK,
NDK and matched Android wheels recommended by the documentation for that release.

```sh
python scripts/build_android_qt_probe.py --pyside-wheel /path/to/PySide6-android.whl --shiboken-wheel /path/to/shiboken6-android.whl --sdk /path/to/sdk --ndk /path/to/ndk
```

The probe stages and builds under `build/android/qt-probe` by default. It is for
verifying Qt packaging and startup. It does not package the solver runtimes.
Android 10 and later block direct execution of binaries from writable app
storage for modern target SDKs. Package native runtime code through the
installed APK or use an in-process native adapter, then verify it under the
app UID. Verify ngspice code-model loading and Icarus compiler helpers, vvp
and VPI loading individually before enabling simulation.

On the Windows workspace host, WSL was absent, its installer did not enable
it, and DISM returned error 740 (administrator elevation required). ADB listed
no connected targets. The probe's host guard and mocked deployment dispatch
were verified, but real deployment and Android execution remain pending.
