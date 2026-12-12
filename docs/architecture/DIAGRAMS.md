# Diagrams in CircuitBench

## Signal path and pinout

Right-click an electrical net and choose **Signal path diagram** to see its
connected component pins. Digital input and output pins show their direction
where known. A subsystem port is identified at its top-level boundary. Use
**Select connected component** to return to a part on the current sheet.

Right-click a digital component or a SubCircuit and choose **Pinout diagram**.
Imported HDL and embedded SubCircuits include width and direction from stored
metadata. Diagrams can be exported as SVG.

## State machine from a digital run

Run a timing simulation or capture an interactive digital run. Open
**View → Diagrams → State machine from digital run**. CircuitBench generates
the graph with every captured signal selected. Use **Signals** to hide or
show the sidebar. The sidebar lets you search and add or drop signals.
**Fit** centers and scales the preview. SVG export uses the current
selection. If the selection has no simultaneous known states or exceeds
the viewer's 64-state limit, drop signals to simplify it. The graph lays out known states in first-observed order. Its filled dot marks
the first observed state. Arrows show transition counts and first occurrence
times, with dashed paths for transitions to earlier states. Updates at the same timestamp
are applied together. Intervals containing X or Z break the transition chain.
This is an observation of one run. Unexercised states and transitions need more
stimulus to appear.

Use the **Truth table** tab for exhaustive native combinational results
(up to eight input bits), or observed signal combinations for sequential,
timed, and HDL runs. **State truth table** lists observed present and next
states, occurrence counts, and the first time of each transition. It can
display up to 1,024 states independently of the drawing limit. In
**Export simulation report**, select **Digital truth table** and/or
**State transition truth table**. The report uses the latest digital capture
and the signal selection last used with that capture.

A failed timed digital testbench check can open a **Failure diagram** from the
testbench report. Use **Jump to failure in waveforms** to position the time
cursor on the failed check.

## Control-system design reference

Open **View → Diagrams → Controller block diagram** for a reference feedback
loop. This diagram describes the planned controller topology. It does not
create or simulate controller blocks.

![RC feedback controller reference](feedback-controller-flow.svg)

## Application architecture

Open **View → Diagrams → CircuitBench architecture** for the desktop and Python
paths through CB-Engine.

![CircuitBench simulation flow](circuitbench-flow.svg)

## PDF simulation report

The **Schematic and settings** section draws a white-background circuit figure
from the run's saved schematic when available. It excludes the viewport grid,
sheet guides, selections, and live readings.
