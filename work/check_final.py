# -*- coding: utf-8 -*-
"""对最终 docx 做自动化内容检查。"""
import re
import sys
from docx import Document
from docx.oxml.ns import qn

sys.path.insert(0, r'E:\agent-study\miniagent\work')
import refs_data as R

doc = Document(r'E:\agent-study\miniagent\work\output\开题报告-丁凤阳.docx')

# 全文（含表格）
texts = []
for p in doc.paragraphs:
    texts.append(p.text)
for t in doc.tables:
    for row in t.rows:
        for cell in row.cells:
            for p in cell.paragraphs:
                texts.append(p.text)
full = '\n'.join(texts)

errors = []
# 1. 占位符残留
if '{' in full or '}' in full:
    errors.append('存在未替换的 {} 占位符')
if '占位' in full:
    errors.append('存在“占位”字样')
# 2. 参考文献条数
refs = [p.text for p in doc.paragraphs if re.match(r'^\[\d+\]\s', p.text)]
if len(refs) != len(R.REFS):
    errors.append('参考文献条数 %d != %d' % (len(refs), len(R.REFS)))
if len(refs) < 20:
    errors.append('参考文献少于 20 条')
# 3. 正文引用编号覆盖
sup = []
for t in doc.tables:
    for row in t.rows:
        for cell in row.cells:
            for p in cell.paragraphs:
                for r in p.runs:
                    if r.font.superscript and re.match(r'^\[\d+\]$', r.text):
                        sup.append(int(r.text.strip('[]')))
missing = sorted(set(range(1, len(R.REFS) + 1)) - set(sup))
if missing:
    errors.append('正文未引用的文献编号: %s' % missing)
if sup and max(sup) > len(R.REFS):
    errors.append('引用编号超出文献总数')
# 4. 必填字段
checks = {
    '学号': '26126573', '姓名': '丁凤阳', '学院': '软件学院',
    '专业': '软件工程', '导师': '党凡', '入学': '2026年9月',
    '选题名称': '面向边缘智能的大模型智能体系统设计与实现',
}
for k, v in checks.items():
    if v not in full:
        errors.append('缺少字段 %s=%s' % (k, v))
# 5. 各标题栏
for label in ['论文拟解决的问题', '国内外同类产品研发现状', '问题解决方案简述',
              '项目价值和应用意义', '本人准备做过哪些工作', '工作计划',
              '参考文献', '导师对选题报告', '考核小组对该选题的意见', '学院对选题报告和工作计划的意见']:
    norm = full.replace('\n', '').replace(' ', '')
    if label.replace(' ', '') not in norm:
        errors.append('缺少栏目: %s' % label)

print('参考文献条数:', len(refs))
print('正文引用编号数:', len(sup), '唯一:', len(set(sup)), '缺失:', missing)
print('总字符数:', len(full))
print('ERRORS:', errors if errors else 'NONE')
