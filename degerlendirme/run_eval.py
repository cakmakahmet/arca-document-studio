"""Kullanım:
  .venv\\Scripts\\python run_eval.py --etiket taban
  .venv\\Scripts\\python run_eval.py --etiket yeni-chunking --taban sonuclar\\taban.json
  .venv\\Scripts\\python run_eval.py --ek-klasor "D:\\makaleler"   (çeldirici belgeler)
"""
import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from arca_eval import report, runner  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--etiket", default="deneme")
    ap.add_argument("--corpus", default=str(HERE / "corpus"))
    ap.add_argument("--ek-klasor", action="append", default=[], help="altın seti olmayan çeldirici belgeler")
    ap.add_argument("--taban", help="karşılaştırılacak önceki sonuç JSON'u")
    ap.add_argument("--esik", type=float, default=0.02, help="gerileme eşiği (mutlak)")
    ap.add_argument("--uzunluk", nargs="+", default=["short", "medium", "detailed"])
    ap.add_argument("--kaynak", help="ölçülecek kod klasörü (içinde backend/ olan); varsayılan: ../kaynak_kod")
    ap.add_argument("--haric", help="adı bu düzenli ifadeye uyan belgeleri dışarıda bırak (örn. \\.docx$)")
    args = ap.parse_args()

    results = runner.run(Path(args.corpus), [Path(p) for p in args.ek_klasor], tuple(args.uzunluk), args.etiket,
                         source=args.kaynak, exclude=args.haric)
    out = HERE / "sonuclar"
    out.mkdir(exist_ok=True)
    (out / f"{args.etiket}.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / f"{args.etiket}.md").write_text(report.markdown(results), encoding="utf-8")
    print(report.markdown(results))

    if args.taban:
        old = json.loads(Path(args.taban).read_text(encoding="utf-8"))
        lines, regressed = report.compare(results, old, args.esik)
        print(f"\n## Taban çizgisi karşılaştırması ({old['etiket']} → {results['etiket']})\n")
        print("| Ölçüt | Önce | Sonra | Fark | Durum |\n|---|---|---|---|---|")
        for key, before, after, delta, status in lines:
            print(f"| {key} | {before:.3f} | {after:.3f} | {delta:+.3f} | {status} |")
        sys.exit(1 if regressed else 0)


if __name__ == "__main__":
    main()
