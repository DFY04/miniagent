# -*- coding: utf-8 -*-
"""根据北交大 B5 模板生成开题报告 docx。"""
import os
import re
import sys

from docx import Document
from docx.shared import Pt, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proposal_content as C
import refs_data as R   # REFS 列表 + MAP 占位符 -> 引用号

TEMPLATE = r'E:\迅雷下载\硕士学位研究生选题报告及论文工作计划_模板.docx'
OUT_DOCX = r'E:\agent-study\miniagent\work\output\开题报告-丁凤阳.docx'

EA = '宋体'
LATIN = 'Times New Roman'


def style_run(run, size=10.5, bold=False):
    run.font.name = LATIN
    run.font.size = Pt(size)
    run.font.bold = bold
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn('w:rFonts'))
    if rFonts is None:
        rFonts = OxmlElement('w:rFonts')
        rPr.insert(0, rFonts)
    rFonts.set(qn('w:ascii'), LATIN)
    rFonts.set(qn('w:hAnsi'), LATIN)
    rFonts.set(qn('w:eastAsia'), EA)
    rFonts.set(qn('w:cs'), LATIN)


def clear_cell(cell):
    ps = cell.paragraphs
    for p in ps[1:]:
        p._p.getparent().remove(p._p)
    p0 = cell.paragraphs[0]
    for r in list(p0.runs):
        r._element.getparent().remove(r._element)
    return p0


CITE_RE = re.compile(r'\{([a-z0-9_]+)\}')


def add_rich_text(p, text, size=10.5, bold=False):
    pos = 0
    for m in CITE_RE.finditer(text):
        if m.start() > pos:
            r = p.add_run(text[pos:m.start()])
            style_run(r, size, bold)
        num = R.MAP[m.group(1)]
        r = p.add_run('[%d]' % num)
        style_run(r, size, bold)
        r.font.superscript = True
        pos = m.end()
    if pos < len(text):
        r = p.add_run(text[pos:])
        style_run(r, size, bold)


def fmt_para(p, align=WD_ALIGN_PARAGRAPH.JUSTIFY, first_indent=None, line=1.15,
             space_before=0, space_after=0):
    pf = p.paragraph_format
    pf.alignment = align
    if first_indent is not None:
        pf.first_line_indent = Pt(first_indent)
    pf.line_spacing = line
    pf.space_before = Pt(space_before)
    pf.space_after = Pt(space_after)


def fill_cell(cell, paras, size=10.5, first_indent=21, align=WD_ALIGN_PARAGRAPH.JUSTIFY,
              line=1.15, bold=False):
    p0 = clear_cell(cell)
    for i, text in enumerate(paras):
        p = p0 if i == 0 else cell.add_paragraph()
        add_rich_text(p, text, size=size, bold=bold)
        fmt_para(p, align=align, first_indent=first_indent, line=line)
    cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP


def tiny_page_break_paragraph(doc):
    p = doc.add_paragraph()
    pPr = p._p.get_or_add_pPr()
    pPr.append(OxmlElement('w:pageBreakBefore'))
    pf = p.paragraph_format
    pf.line_spacing = Pt(1)
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    pf.first_line_indent = Pt(0)
    style_run(p.add_run(''), 1)
    return p


def set_cant_split(table):
    for row in table.rows:
        trPr = row._tr.get_or_add_trPr()
        el = OxmlElement('w:cantSplit')
        trPr.append(el)


def main():
    doc = Document(TEMPLATE)
    # 先固定后部元素引用（后面插入段落会让索引漂移）
    p_plan_head = doc.paragraphs[31]
    assert p_plan_head.text.strip() == '工作计划', repr(p_plan_head.text)
    p_after_plan = doc.paragraphs[32]
    p_after_plan2 = doc.paragraphs[33]

    # ---------------- 封面 ----------------
    def cover_fill(pidx, run_idx, text, orig_spaces, size):
        """在原有下划线空格 run 内填入文字，保持下划线视觉长度。"""
        p = doc.paragraphs[pidx]
        space_w = size / 2.0          # 半角空格宽度（pt）
        text_w = sum(size if ord(ch) > 127 else size / 2.0 for ch in text)
        available = orig_spaces * space_w
        pad = max(0, int(round((available - text_w) / space_w)))
        run = p.runs[run_idx]
        run.text = text + ' ' * pad
        style_run(run, size)

    cover_fill(8, 3, C.COVER['name'], 18, 14)          # 研究生
    cover_fill(8, 9, C.COVER['student_id'], 13, 14)    # 学 号
    cover_fill(10, 5, C.COVER['college'], 30, 14)      # 学 院
    cover_fill(16, 3, C.COVER['advisor'], 30, 14)      # 指导教师
    cover_fill(18, 3, C.COVER['enroll'], 30, 14)       # 入学日期

    # 研究方向
    p14 = doc.paragraphs[14]
    p14.runs[4].text = C.COVER['direction']
    p14.runs[5].text = ' ' * 15

    # 填表日期
    p27 = doc.paragraphs[27]
    p27.runs[1].text = '  2026  '
    p27.runs[3].text = '   11   '
    p27.runs[5].text = '    4    '

    # ---------------- 表 0 ----------------
    t0 = doc.tables[0]
    p = clear_cell(t0.cell(0, 2))
    add_rich_text(p, C.TITLE, size=12, bold=True)
    fmt_para(p, align=WD_ALIGN_PARAGRAPH.CENTER, first_indent=0, line=1.0)

    cell_src = t0.cell(1, 0)
    p_ans = cell_src.add_paragraph()
    add_rich_text(p_ans, C.SOURCE, size=10.5)
    fmt_para(p_ans, align=WD_ALIGN_PARAGRAPH.JUSTIFY, first_indent=21, line=1.15,
             space_before=6, space_after=6)

    p = clear_cell(t0.cell(3, 0))
    add_rich_text(p, C.TYPE_CHECK, size=12)
    fmt_para(p, align=WD_ALIGN_PARAGRAPH.CENTER, first_indent=0, line=1.0)

    # ---------------- 表 1 ----------------
    t1 = doc.tables[1]
    fill_cell(t1.cell(0, 1), C.GOALS, size=9.0, line=1.0)
    fill_cell(t1.cell(1, 1), C.STATUS, size=9.0, line=1.0)
    fill_cell(t1.cell(2, 1), C.SOLUTION, size=9.0, line=1.0)
    fill_cell(t1.cell(3, 1), C.VALUE, size=9.0, line=1.0)
    fill_cell(t1.cell(4, 1), C.DONE, size=9.0, line=1.0)

    # ---------------- 参考文献页 ----------------
    heading = doc.add_paragraph()
    add_rich_text(heading, '参考文献', size=14, bold=True)
    fmt_para(heading, align=WD_ALIGN_PARAGRAPH.CENTER, first_indent=0, line=1.0,
             space_before=0, space_after=8)
    heading._p.get_or_add_pPr().append(OxmlElement('w:pageBreakBefore'))
    t1._tbl.addnext(heading._p)
    anchor = heading._p

    for i, ref in enumerate(R.REFS, 1):
        p = doc.add_paragraph()
        add_rich_text(p, '[%d]  ' % i + ref, size=9.5)
        pf = p.paragraph_format
        pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        pf.left_indent = Cm(0.75)
        pf.first_line_indent = Cm(-0.75)
        pf.line_spacing = 0.97
        pf.space_before = Pt(0)
        pf.space_after = Pt(0.5)
        anchor.addnext(p._p)
        anchor = p._p

    # ---------------- 工作计划 ----------------
    p_plan_head.paragraph_format.page_break_before = True
    p_plan_head.paragraph_format.space_before = Pt(0)
    p_plan_head.paragraph_format.space_after = Pt(6)

    t2 = doc.tables[2]
    for c in range(1, 4):
        cell = t2.cell(0, c)
        p = clear_cell(cell)
        add_rich_text(p, C.PLAN_STAGE[c - 1], size=10.5, bold=True)
        fmt_para(p, align=WD_ALIGN_PARAGRAPH.CENTER, first_indent=0, line=1.0)
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER

        fill_cell(t2.cell(1, c), [C.PLAN_CONTENT[c - 1]], size=10.5,
                  first_indent=0, line=1.0, align=WD_ALIGN_PARAGRAPH.LEFT)
        fill_cell(t2.cell(2, c), [C.PLAN_METHOD[c - 1]], size=10.5,
                  first_indent=0, line=1.0, align=WD_ALIGN_PARAGRAPH.LEFT)
        fill_cell(t2.cell(3, c), [C.PLAN_TIME[c - 1]], size=10.5,
                  first_indent=0, line=1.0, align=WD_ALIGN_PARAGRAPH.CENTER)
        fill_cell(t2.cell(4, c), [C.PLAN_NOTE[c - 1]], size=10.5,
                  first_indent=0, line=1.0, align=WD_ALIGN_PARAGRAPH.CENTER)
    set_cant_split(t2)

    # ---------------- 评语页 ----------------
    # 删除工作计划表后的一个空段，保证评语表仍在一页内
    p_after_plan2._p.getparent().remove(p_after_plan2._p)
    p_after_plan.paragraph_format.page_break_before = True
    p_after_plan.paragraph_format.line_spacing = Pt(1)
    p_after_plan.paragraph_format.space_before = Pt(0)
    p_after_plan.paragraph_format.space_after = Pt(0)
    style_run(p_after_plan.add_run(''), 1)

    os.makedirs(os.path.dirname(OUT_DOCX), exist_ok=True)
    doc.save(OUT_DOCX)
    print('SAVED', OUT_DOCX)


if __name__ == '__main__':
    main()




