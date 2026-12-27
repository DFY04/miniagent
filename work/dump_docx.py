import sys
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.oxml.ns import qn


def iter_block_items(parent):
    from docx.document import Document as _Document
    if isinstance(parent, _Document):
        parent_elm = parent.element.body
    else:
        parent_elm = parent._tc
    for child in parent_elm.iterchildren():
        if child.tag == qn('w:p'):
            yield Paragraph(child, parent)
        elif child.tag == qn('w:tbl'):
            yield Table(child, parent)


def dump(path):
    doc = Document(path)
    print("=" * 80)
    print("FILE:", path)
    print("=" * 80)
    for i, block in enumerate(iter_block_items(doc)):
        if isinstance(block, Paragraph):
            t = block.text.strip()
            if t:
                print(f"[P{i}][{block.style.name}] {t}")
        else:
            print(f"[TABLE {i}] rows={len(block.rows)} cols={len(block.columns)}")
            for r_i, row in enumerate(block.rows):
                cells = []
                for cell in row.cells:
                    cells.append(" ".join(p.text.strip() for p in cell.paragraphs if p.text.strip()))
                print(f"   R{r_i}: " + " | ".join(cells))
    print()


for p in sys.argv[1:]:
    dump(p)
