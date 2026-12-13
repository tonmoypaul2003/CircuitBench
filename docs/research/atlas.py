"""Generate the implementation atlas and offline, searchable Python reference."""
from pathlib import Path
import ast, collections, html, json, re, textwrap, subprocess, csv
here = Path(__file__).resolve().parent
root = here.parents[1]
groups = ['circuitbench','circuitbench_gui','handwritten']
rev = 'f84c050b8eb4516d651409fcdd080e9f7dfde808'
from io import BytesIO
from zipfile import ZipFile
archive = subprocess.check_output(['git','archive','--format=zip',rev],cwd=root)
with ZipFile(BytesIO(archive)) as z:
    source = {p:z.read(p).decode('utf-8-sig') for p in z.namelist() if p.endswith('.py')}
trees = {p:ast.parse(s) for p,s in source.items()}
defs = (ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)
def walk(node,prefix=''):
    for n in ast.iter_child_nodes(node):
        if isinstance(n,defs):
            yield prefix+n.name,n
            yield from walk(n,prefix+n.name+'.')
        else:
            yield from walk(n,prefix)
def calls(n):
    return list(dict.fromkeys(ast.unparse(k.func) for k in ast.walk(n) if isinstance(k,ast.Call) and isinstance(k.func,(ast.Attribute,ast.Name)) and len(ast.unparse(k.func))<49))
e=html.escape
out=['''<!DOCTYPE html><meta charset="UTF-8"><title>CircuitBench · Source companion</title>
<style>body{margin:auto;max-width:1050px;padding:22px;font:16px/1.55 system-ui;color:#152f48}header{position:sticky;top:0;background:white;padding:14px 0;border-bottom:2px solid #00827b}input{width:95%;padding:12px;font-size:16px}summary{cursor:pointer;padding:8px;overflow-wrap:anywhere}small,a{color:#056961}details{border-bottom:1px solid #dde5ed}pre{padding:14px;background:#eef4f6;overflow:auto}code{overflow-wrap:anywhere}h2{margin-top:40px}</style>
<h1>CircuitBench / Source companion</h1>Desktop and engine · f84c050 · Python definitions including private methods and nested helpers. Expand a signature for the implementation. Calls are syntactic candidates including nested scopes. Line numbers refer to the pinned revision.
<header><input type="search" placeholder="Filter by module, identifier or signature" aria-label="Filter definitions" oninput="filterRows(this.value)"><div id="count"></div></header>''']
tot=collections.Counter()
index={}
for p,t in trees.items():
    rows=list(walk(t))
    index[p]=rows
    if not rows:continue
    out.append('<section><h2>'+e(p)+'</h2>')
    lines=source[p].splitlines()
    for name,n in rows:
        c=isinstance(n,ast.ClassDef)
        tot['classes' if c else 'functions']+=1
        sig=name+('' if c else '('+ast.unparse(n.args)+')'+(' -> '+ast.unparse(n.returns) if n.returns else ''))
        line=min([n.lineno]+[d.lineno for d in n.decorator_list])
        body='\n'.join(lines[line-1:n.end_lineno])
        out.append(f'<details><summary><small>{"class" if c else "def"} · L{line}</small> <code>{e(sig)}</code></summary>')
        if c:out.append('Members · '+e(', '.join(m.name for m in n.body if isinstance(m,defs)) or 'No explicit methods'))
        else:out.append('Call sites · '+e(', '.join(calls(n)) or 'No explicit named calls'))
        out.append('<pre>'+e(body)+'</pre></details>')
    out.append('</section>')
out.append('''<script>function filterRows(q){let k=0;for(let s of document.querySelectorAll('section')){let j=0;for(let d of s.querySelectorAll('details')){d.hidden=!(s.firstChild.textContent+' '+d.firstChild.textContent).toLowerCase().includes(q.toLowerCase());if(!d.hidden)j++}s.hidden=!j;k+=j}document.getElementById('count').textContent=k+' definitions' }filterRows('')</script>''')
(here/'Reference.html').write_text('\n'.join(out),encoding='utf8')
print(len(source),tot)
def tex(s):
    return ''.join({'\\':r'\textbackslash{}','~':r'\textasciitilde{}','^':r'\textasciicircum{}','<':r'\textless{}','>':r'\textgreater{}'}.get(c,'\\'+c if c in '#$%&_{}' else c) for c in s)
def plain(s):
    return s.translate(str.maketrans({'→':'->','×':'*','−':'-','…':'...','°':' deg','µ':'u','Ω':'ohm','–':'-','—':'-','Δ':'delta','≤':'<=','≥':'>='})).encode('ascii','backslashreplace').decode()
def fit(names,width):
    ans=''
    for name in names:
        if len(ans)+len(name)>width:return ans+' ...'
        ans+=(', ' if ans else '')+name
    return ans
def code(lines):
    return '\n'.join(plain(s.expandtabs(4)).rstrip() for s in lines)
pages=[]
notes=(here/'notes.txt').read_text(encoding='utf8').splitlines()
for g,group in enumerate(groups):
    pages.append(r'\clearpage\section{'+['Engine implementation','Desktop implementation','Handwriting and reconstruction'][g]+'}')
    mods=[p for p in index if p.startswith(group+'/') and index[p]]
    for i,p in enumerate(mods):
        stem=Path(p).stem
        row=next(x for x in notes if x.startswith(str(g)+' '+stem+'|'))
        _,title,key,body,check=row.split('|')
        entries=index[p]
        functions=[(name,n) for name,n in entries if not isinstance(n,ast.ClassDef)]
        name,n=next(((a,b) for a,b in functions if b.name==key),functions[0])
        if n.name!=key:print('check',p,key,n.name)
        lines=source[p].splitlines()
        lineset=lines[n.lineno-1:n.end_lineno]
        if len(lineset)<12 and len(lines)<29:lineset=lines
        clip=textwrap.dedent('\n'.join(lineset)).splitlines()
        budget=25 if i else 22
        while sum(max(1,(len(plain(s))+88)//89) for s in clip)>budget:clip.pop()
        if len(clip)<len(lineset):clip.append('    # excerpt continues in Reference.html')
        label=tex(group+'/'+stem+'.py')
        titles=tex(title)
        classes=sum(isinstance(b,ast.ClassDef) for a,b in entries)
        others=[a for a,b in functions if b!=n]
        if i:pages.append(r'\clearpage')
        pages.append(r'\begingroup\plate{'+titles+'}{'+label+'}{'+str(len(lines))+' lines / '+str(classes)+(' class / ' if classes==1 else ' classes / ')+str(len(functions))+(' function}' if len(functions)==1 else ' functions}'))
        pages.append(tex(body)+r'\par\smallskip\textbf{Reconstruction check.} '+tex(check))
        pages.append(r'\subsubsection*{Implementation detail}\small \texttt{'+tex(name)+r'} \hfill Definition at line '+str(n.lineno)+r'\par\begin{lstlisting}'+'\n'+code(clip)+'\n'+r'\end{lstlisting}')
        if others:pages.append(r'\footnotesize\raggedright\textbf{Related definitions}\quad '+tex(fit(others,130)).replace('.',r'.\allowbreak{}').replace(r'\_',r'\_\allowbreak{}')+r'\par')
        deps=sorted({k.module for k in ast.walk(trees[p]) if isinstance(k,ast.ImportFrom) and k.module and k.module!='__future__'})
        if deps:pages.append(r'\footnotesize\raggedright\textbf{Selected imports}\quad '+tex(fit(deps,110)).replace('.',r'.\allowbreak{}')+r'\par')
        pages.append(r'\endgroup')
    print(group,len(mods),sum(len(source[p].splitlines()) for p in mods),sum(len(index[p]) for p in mods))
(here/'atlas.tex').write_text('\n'.join(pages),encoding='utf8')
