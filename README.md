# OnmyB 도면 변환기

![icon](src/icon.png)

DWG ↔ DXF 일괄 변환, DWG/DXF → PDF 출력용 윈도우 프로그램입니다. Total CAD Converter를 대신하려고 만들었습니다.

- PC에 설치된 AutoCAD의 화면 없는 엔진(accoreconsole)을 호출해서 변환합니다
- AutoCAD가 없으면 무료 ODA File Converter를 엔진으로 지정할 수 있습니다
- 끌어다 놓기, 하위 폴더 포함 일괄 변환, 저장 버전 선택(기본 AutoCAD 2013), 같은 이름이 있으면 번호를 붙여 저장
- 명령줄 모드: `도면변환기.exe --convert dxf|dwg|pdf [--out 폴더] [--report 결과.json] 파일또는폴더`

자세한 사용법은 [사용법.md](사용법.md)를 보세요.

## 직접 빌드
```
pip install PySide6 ezdxf pymupdf pyinstaller pillow
python src\build.py
```
아이콘 다시 그리기: `python src\make_icon.py`
