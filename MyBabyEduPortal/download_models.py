"""PaddleOCR 모델 수동 다운로드 — 모델 자동 다운로드가 막힌/느린 네트워크용.

HuggingFace(huggingface.co/PaddlePaddle)에서 모델 파일을 받아
프로젝트 `models/<모델명>/` 폴더에 넣습니다.
서버는 시작 시 이 폴더를 PaddleX 캐시로 복사해 자동 다운로드 없이 실행합니다(app/ocr.py).

실행:  python download_models.py            # PP-OCRv6 medium(권장, 영어 OCR)
       python download_models.py --cache    # 프로젝트 models/ 대신 ~/.paddlex 캐시로 바로 받기
"""
import os
import sys
import urllib.error
import urllib.request

HF = "https://huggingface.co/PaddlePaddle/{model}/resolve/main/{file}"

ORI_MODELS = [
    "PP-LCNet_x1_0_textline_ori",  # 텍스트 줄 방향
    "PP-LCNet_x1_0_doc_ori",       # 문서 방향
]
MODELS_V6 = ["PP-OCRv6_medium_det", "PP-OCRv6_medium_rec"] + ORI_MODELS
FILES = ["config.json", "inference.json", "inference.pdiparams", "inference.yml"]

_ROOT = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(_ROOT, "models")
CACHE = os.path.join(os.path.expanduser("~"), ".paddlex", "official_models")


def main():
    # --cache 면 PaddleX 캐시에 직접, 아니면 프로젝트 models/ 에 받는다(서버가 캐시로 복사).
    base = CACHE if "--cache" in sys.argv else MODELS_DIR
    os.makedirs(base, exist_ok=True)
    print("저장 위치:", base)

    for model in MODELS_V6:
        d = os.path.join(base, model)
        os.makedirs(d, exist_ok=True)
        print(f"\n[{model}]")
        for f in FILES:
            dst = os.path.join(d, f)
            if os.path.exists(dst) and os.path.getsize(dst) > 0:
                print(f"  스킵(이미 있음): {f} ({os.path.getsize(dst):,} B)")
                continue
            url = HF.format(model=model, file=f)
            try:
                urllib.request.urlretrieve(url, dst)
                print(f"  OK ({os.path.getsize(dst):,} B): {f}")
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    print(f"  이 모델에는 없는 파일 — 건너뜀: {f}")
                    continue
                print(f"  실패: {e}")
            except Exception as e:  # noqa: BLE001
                print(f"  실패: {e}")

    print("\n완료. 서버 재시작 시 모델이 사용됩니다.")


if __name__ == "__main__":
    main()
