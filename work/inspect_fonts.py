from docx import Document
from docx.oxml.ns import qn
from lxml import etree

doc = Document(r'E:\迅雷下载\硕士学位研究生选题报告及论文工作计划_模板.docx')

styles = doc.styles
for name in ['Normal']:
    st = styles[name]
    print("STYLE", name, "font:", st.font.name, "size:", st.font.size, "eastAsia:",
          st.element.rPr.rFonts.get(qn('w:eastAsia')) if st.element.rPr is not None and st.element.rPr.rFonts is not None else None)
print("DOC DEFAULTS:", etree.tostring(doc.styles.element.find(qn('w:docDefaults')), pretty_print=True).decode()[:1500])

print("\n=== raw XML of cover paragraphs ===")
for i in [2, 4, 8, 10, 12, 14, 16, 18, 27, 31, 34]:
    p = doc.paragraphs[i]
    print(f"\n--- P{i} {p.text!r}")
    print(etree.tostring(p._p, pretty_print=True).decode()[:2500])

print("\n=== table 1 value cell paragraph font ===")
tbl = doc.tables[1]
for ri in range(5):
    cell = tbl.rows[ri].cells[1]
    p = cell.paragraphs[0]
    print(f"R{ri}: style={p.style.name} pPr={etree.tostring(p._p.pPr, pretty_print=True).decode() if p._p.pPr is not None else None}")

print("\n=== table 0 cell fonts ===")
tbl0 = doc.tables[0]
for ri in range(5):
    for ci in [0,1,2,4]:
        try:
            cell = tbl0.rows[ri].cells[ci]
        except Exception:
            continue
        for p in cell.paragraphs[:1]:
            r = p.runs[0] if p.runs else None
            print(f"R{ri}C{ci}: style={p.style.name} text={p.text[:20]!r} run_font={r.font.name if r else None} sz={r.font.size if r else None}")

print("\n=== table 2/3 fonts ===")
for ti in [2,3]:
    tbl = doc.tables[ti]
    cell = tbl.rows[0].cells[0]
    for p in cell.paragraphs[:1]:
        r = p.runs[0] if p.runs else None
        print(f"T{ti}: style={p.style.name} text={p.text[:15]!r} font={r.font.name if r else None} sz={r.font.size if r else None}")

print("\n=== sections ===\n", doc.sections[0].page_width, doc.sections[0].page_height)
