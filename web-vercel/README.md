# CircuitBench Web · Vercel edition

This independent edition uses a browser editor and a Flask API backed by the desktop repository's headless CB-Engine. The interface starts from the existing web canvas and plotting code. The GitHub Pages edition has its own source in web/.

## Run locally

From the repository root:

    python -m pip install -r web-vercel/requirements.txt
    npm ci --prefix web-vercel --ignore-scripts
    npm run build --prefix web-vercel
    cd web-vercel
    python -m flask --app app run

Open http://127.0.0.1:5000/. Run npm test in web-vercel to exercise the Flask routes, browser ngspice runtime and desktop CMOS example. The test uses port 8766.

## Desktop parity checklist

| Area | Status |
| --- | --- |
| Analog schematic, wiring, component library, properties, CWB load/save, undo, markers and waveform views | Existing web workflows carried over. Desktop workspace layout and interaction parity remain open. |
| CB-Engine | Flask uses the repository package for project validation, netlists, waveform parsing, expressions and model imports. |
| Analog and edited SPICE runs | ngspice WebAssembly runs in the browser. Flask prepares the deck and parses waveforms. Native backend packaging remains open. |
| Workspace tabs, dock behavior, keyboard parity, hierarchical schematic editing, studies and report workflows | Pending. |
| Native digital, Verilog, XSPICE and desktop plugin integration | Pending. |
| Publication export, engineering annotations and motif inspection | Pending. |
| Handwriting recognition | Desktop-only. |

The Flask API has a 4 MB request limit, including uploaded waveform data. Public hosting and Vercel runtime limits require a separate verification pass.
