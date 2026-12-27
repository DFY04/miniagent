from docx import Document
from docx.oxml.ns import qn

doc = Document(r'E:\迅雷下载\硕士学位研究生选题报告及论文工作计划_模板.docx')
for i in [8, 10, 12, 14, 16, 18, 27]:
    p = doc.paragraphs[i]
    print(f"\nP{i}: {p.text!r}")
    for j, r in enumerate(p.runs):
        u = r._element.rPr.find(qn('w:u')) if r._element.rPr is not None else None
        print(f"  run{j}: text={r.text!r} len={len(r.text)} underline={u is not None} sz={r.font.size}")
