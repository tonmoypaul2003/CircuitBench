"""Convert verbose unittest output to a sanitized replication register."""
from pathlib import Path
import csv,re,sys,ast
folder = Path(__file__).resolve().parent
if len(sys.argv)>1:
    raw=Path(sys.argv[1]).read_text(encoding='utf8')
    assert raw.strip().endswith('OK')
    tests=re.findall(r'^(test_\w+) \((\w+)\.(\w+)\.\1\) \.\.\. ok',raw,re.M)
    assert len(tests)==170
    with (folder/'tests.csv').open('w',newline='') as out:
        w=csv.writer(out)
        w.writerow(['module','class','test','line','outcome'])
        for name,module,cls in tests:
            tree=ast.parse((folder.parents[1]/'tests'/(module+'.py')).read_text(encoding='utf-8-sig'))
            node=next(m for c in tree.body if isinstance(c,ast.ClassDef) and c.name==cls for m in c.body if isinstance(m,ast.FunctionDef) and m.name==name)
            w.writerow([module,cls,name,node.lineno,'pass'])
with (folder/'tests.csv').open() as f:
    rows=list(csv.DictReader(f))
s=[r'\clearpage\section{Verification register}']
for i in range(0,len(rows),29):
    if i:s.append(r'\clearpage')
    s.append(r'\subsection{Cases '+str(i+1)+' to '+str(min(i+29,len(rows)))+'}')
    s.append(r'Isolated preferences, staged solvers. All listed cases passed. Each entry identifies the module under \texttt{tests/} and the method line at the studied revision. The companion CSV retains exact identifiers.\par\smallskip')
    s.append(r'\begingroup\fontsize{9.2}{11.4}\selectfont\renewcommand{\arraystretch}{1.32}\begin{tabular}{@{}rp{34mm}rp{101mm}@{}}\toprule ID & Module & Line & Tested behavior\\\midrule')
    for j,r in enumerate(rows[i:i+29],i+1):
        s.append(str(j)+r' & \textcolor{teal}{'+r['module'][5:].replace('_',' ')+r'} & '+r['line']+' & '+r['test'][5:].replace('_',' ')+r'\\')
    s.append(r'\bottomrule\end{tabular}\endgroup')
(folder/'ledger.tex').write_text('\n'.join(s))
