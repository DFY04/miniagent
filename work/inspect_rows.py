from docx import Document
from docx.oxml.ns import qn
from lxml import etree

doc = Document(r'E:\迅雷下载\硕士学位研究生选题报告及论文工作计划_模板.docx')
for ti, tbl in enumerate(doc.tables):
    print(f"--- TABLE {ti}")
    tblPr = tbl._tbl.tblPr
    print("tblPr:", etree.tostring(tblPr, pretty_print=True).decode() if tblPr is not None else None)
    for ri, row in enumerate(tbl.rows):
        trPr = row._tr.trPr
        print(f" R{ri} trPr:", etree.tostring(trPr, pretty_print=True).decode() if trPr is not None else None)
