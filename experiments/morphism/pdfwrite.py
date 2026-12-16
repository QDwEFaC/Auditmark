"""Текстовый PDF через LibreOffice. Второе окружение Python не ставится."""

from __future__ import annotations

import subprocess
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape


def write_odt(path: Path, pages: list[list[str]]) -> None:
    styles = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-styles xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0"
 xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0"
 xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0">
 <office:styles>
  <style:style style:name="Standard" style:family="paragraph">
   <style:text-properties style:font-name="DejaVu Sans" fo:font-size="11pt"/>
  </style:style>
  <style:style style:name="Break" style:family="paragraph">
   <style:paragraph-properties fo:break-before="page"/>
   <style:text-properties style:font-name="DejaVu Sans" fo:font-size="11pt"/>
  </style:style>
 </office:styles>
</office:document-styles>
"""
    body = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"',
        ' xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">',
        "<office:body><office:text>",
    ]
    for index, page in enumerate(pages):
        lines = page or ["\u00a0"]
        for line_index, line in enumerate(lines):
            style = "Break" if index and line_index == 0 else "Standard"
            shown = line if line else "\u00a0"
            body.append(f'<text:p text:style-name="{style}">{escape(shown)}</text:p>')
    body.append("</office:text></office:body></office:document-content>")
    manifest = """<?xml version="1.0" encoding="UTF-8"?>
<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0">
 <manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.text"/>
 <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>
 <manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>
</manifest:manifest>
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        info = zipfile.ZipInfo("mimetype")
        info.compress_type = zipfile.ZIP_STORED
        archive.writestr(info, "application/vnd.oasis.opendocument.text")
        archive.writestr("content.xml", "".join(body))
        archive.writestr("styles.xml", styles)
        archive.writestr("META-INF/manifest.xml", manifest)


def convert_odt(odt_path: Path, pdf_path: Path, profile: Path) -> None:
    profile.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "soffice",
            f"-env:UserInstallation=file://{profile}",
            "--headless",
            "--norestore",
            "--convert-to",
            "pdf",
            "--outdir",
            str(pdf_path.parent),
            str(odt_path),
        ],
        check=True,
        capture_output=True,
    )
    produced = pdf_path.parent / (odt_path.stem + ".pdf")
    if produced != pdf_path:
        produced.replace(pdf_path)
