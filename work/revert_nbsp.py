import io

p = r'E:\agent-study\miniagent\work\build_proposal.py'
s = io.open(p, encoding='utf-8').read()
s = s.replace("run.text = text + ' ' * pad + '\u00A0'", "run.text = text + ' ' * pad")
s = s.replace("p14.runs[5].text = ' ' * 15 + '\u00A0'", "p14.runs[5].text = ' ' * 15")
io.open(p, 'w', encoding='utf-8').write(s)
print('reverted; nbsp left:', s.count('\u00A0'))
