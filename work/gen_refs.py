# -*- coding: utf-8 -*-
"""从 work/agent_refs.md 抽取 26 条著录，生成 refs_data.py。"""
import re

SRC = r'E:\agent-study\miniagent\work\agent_refs.md'
OUT = r'E:\agent-study\miniagent\work\refs_data.py'

text = open(SRC, encoding='utf-8').read()
entries = re.findall(r'\*\*著录\*\*：(.+)', text)
entries = [e.strip() for e in entries if e.strip()]
print('found', len(entries))
assert len(entries) == 26, len(entries)

# 去掉每条前面可能残留的编号
entries = [re.sub(r'^\[\d+\]\s*', '', e) for e in entries]

MAP = {
    'react': 1, 'toolformer': 2, 'reflexion': 3, 'agentsurvey': 4,
    'autogen': 5, 'metagpt': 6, 'camel': 7, 'mcp': 8, 'toollm': 9,
    'toolsurvey': 10, 'rag': 11, 'rag_dpr': 12, 'bm25': 13, 'rrf': 14,
    'ragsurvey': 15, 'dapper': 16, 'temporal': 17, 'otel': 18,
    'agentbench': 19, 'taubench': 20, 'webarena': 21, 'frugalgpt': 22,
    'quant': 23, 'cn_rag': 24, 'cn_rca': 25, 'cn_code': 26,
}

with open(OUT, 'w', encoding='utf-8') as f:
    f.write('# -*- coding: utf-8 -*-\n')
    f.write('"""参考文献（由 agent_refs.md 自动生成，GB/T 7714-2015）。"""\n\n')
    f.write('REFS = [\n')
    for e in entries:
        f.write('    %r,\n' % e)
    f.write(']\n\nMAP = {\n')
    for k, v in MAP.items():
        f.write('    %r: %d,\n' % (k, v))
    f.write('}\n')
print('wrote', OUT)
for i, e in enumerate(entries, 1):
    print(i, e[:80])
