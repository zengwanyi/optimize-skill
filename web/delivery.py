"""Build a native Word document using the Open Packaging Conventions."""
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile
import re

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
ET.register_namespace('w', W)


def node(parent, tag, **attributes):
    return ET.SubElement(parent, f'{{{W}}}{tag}', {f'{{{W}}}{k}': v for k,v in attributes.items()})


def build_docx(project, episodes):
    doc = ET.Element(f'{{{W}}}document')
    body = node(doc, 'body')
    def paragraph(text, size='24', heading=False, new_page=False):
        p = node(body, 'p')
        props = node(p, 'pPr')
        if heading:
            node(props, 'keepNext')
        if new_page:
            node(props, 'pageBreakBefore')
        node(props, 'spacing', after='90', line='264', lineRule='auto')
        if heading:
            node(props, 'outlineLvl', val='0' if size=='36' else '1')
        run = node(p, 'r')
        fmt = node(run, 'rPr')
        node(fmt, 'rFonts', ascii='Times New Roman', hAnsi='Times New Roman', eastAsia='宋体')
        if heading:
            node(fmt, 'b')
        node(fmt, 'sz', val=size)
        t = node(run, 't')
        t.set('{http://www.w3.org/XML/1998/namespace}space','preserve')
        t.text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]', '', text)
    paragraph(project,'36',True)
    for i,(title,status,text) in enumerate(episodes):
        paragraph(title,'30',True,i>0)
        paragraph(status,'20')
        for line in text.splitlines():
            paragraph(line)
    section=node(body,'sectPr')
    node(section,'pgSz',w='12240',h='15840')
    node(section,'pgMar',top='1440',bottom='1440',left='1440',right='1440')
    output=BytesIO()
    with ZipFile(output,'w',ZIP_DEFLATED) as package:
        package.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        package.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        package.writestr('word/document.xml',ET.tostring(doc,encoding='utf-8',xml_declaration=True))
    return output.getvalue()
