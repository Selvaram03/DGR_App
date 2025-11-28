# pdf_utils.py
import shutil
import subprocess
from pathlib import Path

def excel_to_pdf_soffice(xlsx_path: str, out_dir: str = "/tmp", timeout: int = 60) -> str:
    """
    Convert an xlsx file to pdf using LibreOffice headless (soffice).
    Returns the output pdf path.
    Raises RuntimeError on failure.
    """
    xlsx = Path(xlsx_path)
    if not xlsx.exists():
        raise FileNotFoundError(f"Excel file not found: {xlsx}")

    out_dir_p = Path(out_dir)
    out_dir_p.mkdir(parents=True, exist_ok=True)

    soffice = shutil.which("soffice") or shutil.which("libreoffice") or shutil.which("soffice.bin")
    if not soffice:
        raise RuntimeError("LibreOffice 'soffice' binary not found in PATH. Install libreoffice in container.")

    cmd = [
        soffice,
        "--headless",
        "--invisible",
        "--nologo",
        "--nodefault",
        "--convert-to", "pdf",
        "--outdir", str(out_dir_p),
        str(xlsx)
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(f"soffice failed: rc={proc.returncode}, stdout={proc.stdout.decode(errors='ignore')}, stderr={proc.stderr.decode(errors='ignore')}")

    pdf_path = out_dir_p / (xlsx.stem + ".pdf")
    if not pdf_path.exists():
        raise RuntimeError(f"Expected output PDF not found: {pdf_path}")
    return str(pdf_path)
