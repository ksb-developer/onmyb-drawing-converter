"""변환 엔진 모음.

- AutoCAD 엔진: PC에 설치된 AutoCAD의 accoreconsole.exe(화면 없는 AutoCAD)를 스크립트로 실행
- ODA 엔진: ODA File Converter(무료)를 명령줄로 실행 (설치되어 있을 때만)
- ezdxf PDF: AutoCAD가 없을 때 DXF를 파이썬으로 직접 그려 PDF 출력

한글/특수문자 경로 문제를 피하려고, 모든 변환은 영문 임시 폴더에 복사한 뒤 실행하고
결과만 목적지로 옮긴다.
"""
from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import tempfile
import uuid

CREATE_NO_WINDOW = 0x08000000

# 화면 표시 이름 -> AutoCAD SAVEAS/DXFOUT 키워드, ODA 버전 문자열
VERSIONS = {
    "AutoCAD 2018": ("2018", "ACAD2018"),
    "AutoCAD 2013": ("2013", "ACAD2013"),
    "AutoCAD 2010": ("2010", "ACAD2010"),
    "AutoCAD 2007": ("2007", "ACAD2007"),
    "AutoCAD 2004": ("2004", "ACAD2004"),
    "AutoCAD 2000": ("2000", "ACAD2000"),
    "AutoCAD R12 (DXF 전용)": ("R12", "ACAD12"),
}
DEFAULT_VERSION = "AutoCAD 2013"

# 화면 표시 이름 -> DWG To PDF.pc3 표준 용지 이름(언어와 무관), ezdxf용 mm 크기(가로, 세로)
PAPERS = {
    "A4": ("ISO_full_bleed_A4_(297.00_x_210.00_MM)", (297, 210)),
    "A3": ("ISO_full_bleed_A3_(420.00_x_297.00_MM)", (420, 297)),
    "A2": ("ISO_full_bleed_A2_(594.00_x_420.00_MM)", (594, 420)),
    "A1": ("ISO_full_bleed_A1_(841.00_x_594.00_MM)", (841, 594)),
    "A0": ("ISO_full_bleed_A0_(1189.00_x_841.00_MM)", (1189, 841)),
}
DEFAULT_PAPER = "A3"


class ConvertError(Exception):
    pass


# ---------------------------------------------------------------- 엔진 찾기
def find_accoreconsole() -> str | None:
    cands = []
    for root in (r"C:\Program Files\Autodesk",):
        cands += glob.glob(os.path.join(root, "AutoCAD *", "accoreconsole.exe"))
    cands.sort(reverse=True)  # 최신 버전 우선
    return cands[0] if cands else None


def find_oda() -> str | None:
    cands = []
    for root in (r"C:\Program Files\ODA", r"C:\Program Files (x86)\ODA"):
        cands += glob.glob(os.path.join(root, "*", "ODAFileConverter.exe"))
    cands.sort(reverse=True)
    return cands[0] if cands else None


# ---------------------------------------------------------------- 공용
def _work_dir() -> str:
    base = tempfile.gettempdir()
    if not base.isascii():
        base = r"C:\Temp"
    d = os.path.join(base, "onmyb_conv", uuid.uuid4().hex[:10])
    os.makedirs(d, exist_ok=True)
    return d


def unique_path(path: str) -> str:
    """같은 이름이 있으면 '이름 (1).확장자' 식으로 번호를 붙인다."""
    if not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(path)
    n = 1
    while os.path.exists(f"{stem} ({n}){ext}"):
        n += 1
    return f"{stem} ({n}){ext}"


def _lisp_str(path: str) -> str:
    return '"' + path.replace("\\", "/") + '"'


class Job:
    """한 건의 변환 작업."""

    def __init__(self, src: str, target: str, dest: str, version: str = DEFAULT_VERSION,
                 paper: str = DEFAULT_PAPER, color: bool = False):
        self.src = src
        self.target = target  # 'dxf' | 'dwg' | 'pdf'
        self.dest = dest      # 최종 저장 경로(중복 처리 전)
        self.version = version
        self.paper = paper
        self.color = color


# ---------------------------------------------------------------- AutoCAD
class AutoCADEngine:
    name = "AutoCAD"

    def __init__(self, exe: str, timeout: int = 900):
        self.exe = exe
        self.timeout = timeout
        self._proc = None

    def cancel(self):
        if self._proc and self._proc.poll() is None:
            self._proc.kill()

    def _run(self, work: str, script_lines: list[str], open_file: str | None) -> str:
        scr = os.path.join(work, "run.scr")
        with open(scr, "w", encoding="ascii", newline="\r\n") as f:
            f.write("\n".join(script_lines) + "\n")
        args = [self.exe]
        if open_file:
            args += ["/i", open_file]
        args += ["/s", scr]
        self._proc = subprocess.Popen(args, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
        try:
            out, _ = self._proc.communicate(timeout=self.timeout)
        except subprocess.TimeoutExpired:
            self._proc.kill()
            raise ConvertError(f"시간 초과({self.timeout}초) - 도면이 너무 크거나 AutoCAD가 응답하지 않습니다")
        log = out.decode("utf-16-le", errors="replace") if out else ""
        if self._proc.returncode not in (0, None) and self._proc.returncode < 0:
            raise ConvertError("변환이 취소되었습니다")
        return log

    @staticmethod
    def _reason(log: str, default: str = "AutoCAD가 결과 파일을 만들지 못했습니다") -> str:
        keys = ["찾을 수 없습니다", "잘못된", "오류", "ERROR", "Error", "손상", "열 수 없", "실패"]
        lines = [l.strip() for l in log.splitlines() if l.strip()]
        for l in lines:
            if any(k in l for k in keys) and "LogFilePath" not in l:
                return f"{default} - {l[:160]}"
        return default

    def _open_lines(self, src_ext: str, inp: str) -> tuple[list[str], str | None]:
        """DWG는 /i로 열고, DXF는 빈 도면에 DXFIN으로 불러온다."""
        if src_ext == ".dwg":
            return [], inp
        return ["_.DXFIN", f'"{inp}"'], None

    def convert(self, job: Job) -> str:
        work = _work_dir()
        try:
            ext = os.path.splitext(job.src)[1].lower()
            inp = os.path.join(work, "in" + ext)
            shutil.copyfile(job.src, inp)
            out = os.path.join(work, "out." + job.target)
            lines = ["FILEDIA", "0", "CMDDIA", "0", "SECURELOAD", "0"]
            opn, open_file = self._open_lines(ext, inp)
            lines += opn
            # 불러온 객체 수를 기록 (0이면 읽기 실패로 판단)
            lines += ['(princ (strcat "\\nONMYB_COUNT=" (itoa (if (setq _ss (ssget "_X")) (sslength _ss) 0)) "\\n"))']
            acad_ver = VERSIONS.get(job.version, VERSIONS[DEFAULT_VERSION])[0]
            if job.target == "dxf":
                lines += ["_.DXFOUT", f'"{out}"', "_V", acad_ver, "16"]
            elif job.target == "dwg":
                if acad_ver == "R12":
                    acad_ver = "2000"
                lines += ["_.SAVEAS", acad_ver, f'"{out}"']
            elif job.target == "pdf":
                paper = PAPERS.get(job.paper, PAPERS[DEFAULT_PAPER])[0]
                ctb = "acad.ctb" if job.color else "monochrome.ctb"
                lines += [
                    "BACKGROUNDPLOT", "0",
                    "_.ZOOM", "_E",
                    "(setq _mn (getvar \"EXTMIN\") _mx (getvar \"EXTMAX\"))",
                    "(setq _or (if (>= (- (car _mx) (car _mn)) (- (cadr _mx) (cadr _mn))) \"_L\" \"_P\"))",
                    f'(command "_.-PLOT" "_Y" "" "DWG To PDF.pc3" "{paper}" "_M" _or "_N" "_E" "_F" "_C" '
                    f'"_Y" "{ctb}" "_Y" "_A" {_lisp_str(out)} "_N" "_Y")',
                ]
            else:
                raise ConvertError(f"지원하지 않는 변환: {job.target}")
            lines += ["_.QUIT", "_Y"]
            log = self._run(work, lines, open_file)
            m = re.search(r"ONMYB_COUNT=(\d+)", log)
            if m is None or m.group(1) == "0":
                raise ConvertError(self._reason(log, "도면을 읽지 못했습니다 (손상되었거나 빈 도면)"))
            if not os.path.exists(out) or os.path.getsize(out) == 0:
                raise ConvertError(self._reason(log))
            final = unique_path(job.dest)
            os.makedirs(os.path.dirname(final), exist_ok=True)
            shutil.move(out, final)
            return final
        finally:
            shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------- ODA
class ODAEngine:
    name = "ODA"

    def __init__(self, exe: str, timeout: int = 900):
        self.exe = exe
        self.timeout = timeout
        self._proc = None

    def cancel(self):
        if self._proc and self._proc.poll() is None:
            self._proc.kill()

    def convert(self, job: Job) -> str:
        if job.target == "pdf":
            raise ConvertError("ODA 엔진은 PDF를 만들 수 없습니다")
        work = _work_dir()
        try:
            ext = os.path.splitext(job.src)[1].lower()
            indir = os.path.join(work, "in")
            outdir = os.path.join(work, "out")
            os.makedirs(indir)
            os.makedirs(outdir)
            shutil.copyfile(job.src, os.path.join(indir, "in" + ext))
            ver = VERSIONS.get(job.version, VERSIONS[DEFAULT_VERSION])[1]
            if job.target == "dwg" and ver == "ACAD12":
                ver = "ACAD2000"
            args = [self.exe, indir, outdir, ver, job.target.upper(), "0", "1", "*" + ext.upper()]
            self._proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                          stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
            try:
                self._proc.communicate(timeout=self.timeout)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                raise ConvertError(f"시간 초과({self.timeout}초)")
            out = os.path.join(outdir, "in." + job.target)
            if not os.path.exists(out):
                errs = glob.glob(os.path.join(outdir, "*.err"))
                msg = "ODA가 결과 파일을 만들지 못했습니다"
                if errs:
                    with open(errs[0], encoding="utf-8", errors="replace") as f:
                        txt = f.read().strip()
                    if txt:
                        msg = txt.splitlines()[0][:200]
                raise ConvertError(msg)
            final = unique_path(job.dest)
            os.makedirs(os.path.dirname(final), exist_ok=True)
            shutil.move(out, final)
            return final
        finally:
            shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------- ezdxf PDF
def _korean_font_hint():
    try:
        from ezdxf.fonts import fonts
        fonts.font_manager  # noqa: B018  (글꼴 캐시 초기화)
    except Exception:
        pass


def ezdxf_pdf(src_dxf: str, dest: str, paper: str = DEFAULT_PAPER, color: bool = False) -> str:
    import ezdxf
    from ezdxf import recover
    from ezdxf.addons.drawing import Frontend, RenderContext, layout, pymupdf
    from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
    from ezdxf.bbox import extents

    try:
        doc, _aud = recover.readfile(src_dxf)
    except Exception as e:  # noqa: BLE001
        raise ConvertError(f"DXF를 읽을 수 없습니다: {e}")
    msp = doc.modelspace()
    box = extents(msp, fast=True)
    w, h = PAPERS.get(paper, PAPERS[DEFAULT_PAPER])[1]
    if box.has_data and box.size.x < box.size.y:
        w, h = h, w
    cfg = Configuration(
        background_policy=BackgroundPolicy.WHITE,
        color_policy=ColorPolicy.COLOR if color else ColorPolicy.BLACK,
    )
    backend = pymupdf.PyMuPdfBackend()
    Frontend(RenderContext(doc), backend, config=cfg).draw_layout(msp, finalize=True)
    page = layout.Page(w, h, layout.Units.mm, margins=layout.Margins.all(5))
    data = backend.get_pdf_bytes(page, settings=layout.Settings(fit_page=True))
    final = unique_path(dest)
    os.makedirs(os.path.dirname(final), exist_ok=True)
    with open(final, "wb") as f:
        f.write(data)
    return final


def safe_stem(path: str) -> str:
    return re.sub(r"\s+$", "", os.path.splitext(os.path.basename(path))[0])
