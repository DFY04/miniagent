import json
from docx import Document
from docx.shared import Pt
from docx.oxml.ns import qn


doc = Document(r'E:\迅雷下载\硕士学位研究生选题报告及论文工作计划_模板.docx')

print("SECTIONS:", len(doc.sections))
for i, s in enumerate(doc.sections):
    print(f"  sec{i}: page={s.page_width.cm:.2f}x{s.page_height.cm:.2f}cm "
          f"margins L{s.left_margin.cm:.2f} R{s.right_margin.cm:.2f} T{s.top_margin.cm:.2f} B{s.bottom_margin.cm:.2f} "
          f"start={s.start_type} header={s.header_distance.cm:.2f} footer={s.footer_distance.cm:.2f}")

print("\n=== PARAGRAPHS ===")
for i, p in enumerate(doc.paragraphs):
    runs_info = []
    for r in p.runs[:6]:
        rpr = r._element.rPr
        ea = None
        if rpr is not None and rpr.rFonts is not None:
            ea = rpr.rFonts.get(qn('w:eastAsia'))
        runs_info.append({
            't': r.text[:30],
            'font': r.font.name,
            'ea': ea,
            'sz': r.font.size.pt if r.font.size else None,
            'b': r.font.bold,
        })
    print(f"P{i}: align={p.alignment} style={p.style.name} text={p.text!r} runs={json.dumps(runs_info, ensure_ascii=False)}")

print("\n=== TABLES ===")
for ti, tbl in enumerate(doc.tables):
    print(f"\n--- TABLE {ti}: style={tbl.style.name if tbl.style else None} rows={len(tbl.rows)} cols={len(tbl.columns)}")
    grid = tbl._tbl.tblGrid
    widths = [int(g.get(qn('w:w'))) for g in grid.findall(qn('w:gridCol'))]
    print("  gridCols w:", widths)
    for ri, row in enumerate(tbl.rows):
        print(f"  R{ri}: height={row.height}")
        for ci, cell in enumerate(row.cells):
            tc = cell._tc
            tcpr = tc.tcPr
            span = tcpr.gridSpan.val if (tcpr is not None and tcpr.gridSpan is not None) else 1
            vm = tcpr.vMerge.val if (tcpr is not None and tcpr.vMerge is not None) else None
            vdir = tcpr.get(qn('w:textDirection'))
            w = tcpr.tcW.w if (tcpr is not None and tcpr.tcW is not None) else None
            print(f"    C{ci}: span={span} vmerge={vm} textdir={vdir} w={w} text={cell.text!r}")
            for pi, p in enumerate(cell.paragraphs):
                if p.text.strip() or pi == 0:
                    print(f"        para{pi}: align={p.alignment} style={p.style.name} text={p.text!r}")

print("\n=== BODY ORDER (paragraph/table indices) ===")
from docx.table import Table as T2
from docx.text.paragraph import Paragraph
from docx.oxml.ns import qn as _qn
body = doc.element.body
idx = 0
for child in body.iterchildren():
    if child.tag == _qn('w:p'):
        txt = Paragraph(child, doc).text.strip()
        print(f"{idx}: P {txt[:60]!r}")
    elif child.tag == _qn('w:tbl'):
        print(f"{idx}: TABLE")
    else:
        print(f"{idx}: {child.tag.split('}')[-1]}")
    idx += 1
