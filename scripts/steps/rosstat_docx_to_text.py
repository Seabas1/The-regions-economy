# -*- coding: utf-8 -*-
"""Распаковка сборника: docx -> текст (общий шаг для всех регионов).

Распакованные архивы и текстовые дампы лежат в shared/rosstat — они не зависят
от региона, поэтому делаются один раз. Регион отбирается следующим шагом.
"""
import os, sys

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paths
from source_data import atomic_output

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
P = paths.get()
D = P.shared_docx
OUT = P.shared_txt
os.makedirs(OUT, exist_ok=True)


def iter_block_items(parent):
    from docx.oxml.ns import qn
    body = parent.element.body
    for child in body.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, parent)
        elif child.tag == qn("w:tbl"):
            yield Table(child, parent)


def dump(path, dest):
    doc = Document(path)
    n_tab = 0
    with atomic_output(dest) as f:
        for block in iter_block_items(doc):
            if isinstance(block, Paragraph):
                t = block.text.strip()
                if t:
                    f.write(t + "\n")
            else:
                n_tab += 1
                f.write("\n--- ТАБЛИЦА %d ---\n" % n_tab)
                for row in block.rows:
                    cells = [c.text.strip().replace("\n", " ").replace("\xa0", " ") for c in row.cells]
                    f.write(" | ".join(cells) + "\n")
                f.write("--- КОНЕЦ ТАБЛИЦЫ %d ---\n\n" % n_tab)
    return n_tab


files = [os.path.join(D, stem + ".docx") for stem in paths.ROSSTAT_CHAPTERS]
if not all(map(os.path.isfile, files)):
    raise SystemExit("в %s нет полного набора R_*.docx — сначала распакуйте архив сборника" % D)

for f in files:
    name = os.path.splitext(os.path.basename(f))[0]
    dest = os.path.join(OUT, name + ".txt")
    n = dump(f, dest)
    print("%-12s таблиц=%-3d  %d КБ -> %s" % (name, n, os.path.getsize(dest) // 1024, os.path.basename(dest)))
