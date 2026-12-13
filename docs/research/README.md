# CircuitBench and CB-Engine

[Read the research monograph](CircuitBench.pdf) · [Download the offline source companion](Reference.html)

The study targets desktop revision `f84c050b8eb4516d651409fcdd080e9f7dfde808`. Start with the research questions and results, then use the PDF bookmarks for individual modules. Open Reference.html locally in a browser and search by module, method, argument or class. The companion includes repository Python source and is covered by the repository [license](../../LICENSE).

## Build the document

Run in this directory with pdfLaTeX, BibTeX, Latin Modern, TikZ, PGFPlots, listings, fancyhdr, geometry, hyperref, booktabs and amsmath available.

```sh
pdflatex -interaction=nonstopmode -halt-on-error CircuitBench.tex
bibtex CircuitBench
pdflatex -interaction=nonstopmode -halt-on-error CircuitBench.tex
pdflatex -interaction=nonstopmode -halt-on-error CircuitBench.tex
```

The checked-in extracts, bibliography and observations suffice. No solver or private model is needed to typeset the paper. CircuitBench.tex defines the typography. Study text and experiments are in study.tex and bridges.tex. The module notes in notes.txt supply the commentary in atlas.tex.

## Repeat the research

Use a separate working copy matching the studied commit with Git history, the research directory and the runtime setup in the replication protocol. Keep the published data for comparison. From the desktop repository root run

```powershell
python docs/research/suite.py *> suite-output.txt
python tests/regression/numerical_matrix.py
python docs/research/experiment.py
```

The suite redirects the standard desktop QSettings constructor to a temporary file. Standard unittest discovery with existing preferences is a separate control. The numerical matrix requires revision d36f965 and ngspice. The experiment overwrites AC.csv, TRAN.csv and contacts.csv. Their axes are Hz, seconds and wire rows respectively. Timing columns are milliseconds. A new timing run needs updated medians and prose in study.tex before being presented as a new edition.

Run `python docs/research/atlas.py` to regenerate the source extracts and HTML from the pinned Git archive. The HTML shows code and lexical call candidates including nested helpers. It does not execute the examples. Run `python docs/research/register.py` to regenerate the ledger from tests.csv. An optional verbose unittest output filename refreshes that CSV for the same passing suite. Avoid publishing raw test logs or absolute local paths.
