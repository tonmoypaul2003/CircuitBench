"""Run an existing CircuitBench schematic without the desktop."""
import argparse

import circuitbench as cb


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("schematic")
    parser.add_argument("node")
    parser.add_argument("--solver", help="Path to ngspice or ngspice_con.exe")
    args = parser.parse_args()
    session = cb.EngineSession(backend=cb.NgspiceBackend(args.solver))
    project = cb.circuit.construct(args.schematic, session=session)
    validation = cb.circuit.validate(project)
    if not validation.valid:
        raise SystemExit(validation)
    result = session.simulate(analysis="ac_sweep", start=10, end=10000)
    voltage = result.voltage(args.node)
    print(f"{len(voltage)} samples. Midpoint at {result.frequency[len(voltage) // 2]:g} Hz:")
    print(voltage[len(voltage) // 2])


if __name__ == "__main__":
    main()
