# Two-stage CMOS op-amp

Open **CMOS op-amp follower.cwb** and press **Run**. The active transient profile applies a 100 mV step from 2.5 V to 2.6 V at 2 µs. Plot **v(inp)** and **v(out)**. Use **Operating point** to inspect the DC bias. VDD is 5 V and the output load is 100 kΩ in parallel with 10 pF.

The circuit uses ten four-terminal MOSFETs. M1/M2 form the differential input pair, M3/M4 form the active load, M5 is the tail sink, and M6/M7 form the second stage. M8–M10 distribute bias from a 50 µA reference. CC (35 pF) and RZ (12 kΩ) form the series Miller compensation network. The Level 1 models use effective KP values to represent relative device sizing. This is a nominal behavioral process model for circuit exploration.

Open **CMOS op-amp loop gain.cwb** for the AC test. VIN has zero small-signal drive and VFB inserts 1 V AC between OUT and FB with zero DC drop. This preserves the follower bias and the output load. For the ideal MOS gate model used here, the voltage return ratio is −V(out)/V(fb). Add the traces **db(v(out)/v(fb))** and **phase(-v(out)/v(fb))**. The verification script unwraps phase and interpolates around the 0 dB crossing. The two benches share identical devices and wiring.

| Nominal result | Measured |
|---|---:|
| DC output at 2.5 V input | 2.501207 V |
| Low-frequency return ratio at 1 Hz | 49.80 dB |
| 0 dB crossing | 378 kHz |
| Phase margin | 89.25° |
| Rising-step final output | 2.601084 V |
| Rising-step overshoot | Below 0.01% |
| Rising-step settling to 1% of the output step | Approximately 1.86 µs |

Run **python examples/cmos-opamp/design.py** from the repository root to reproduce the files and solver checks. You can pass an ngspice executable path as the first argument. The script checks the net attached to every component pin before running the AC and transient analyses. These measurements cover the stated load, bias and step. Device parasitics, process corners and other load conditions require separate verification.
