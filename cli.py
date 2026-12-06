"""Command line: python cli.py my_products.csv out.csv --platforms google_ads meta tiktok"""
import argparse
from collections import Counter

from generator import AnthropicProvider, DemoProvider, read_products, run_batch, to_csv
from validator import load_rules


def main() -> None:
    rules = load_rules()
    parser = argparse.ArgumentParser(description="Generate and validate ad copy from a CSV of products.")
    parser.add_argument("input", help="CSV with columns: product, usp (optional: brand, cta, language)")
    parser.add_argument("output", help="Where to write the results CSV")
    parser.add_argument("--platforms", nargs="+", default=list(rules["platforms"]), choices=list(rules["platforms"]))
    parser.add_argument("--provider", choices=["demo", "claude"], default="demo")
    parser.add_argument("--n", type=int, default=5, help="candidates per field")
    args = parser.parse_args()

    provider = AnthropicProvider() if args.provider == "claude" else DemoProvider()
    results = run_batch(read_products(args.input), args.platforms, provider, rules, n=args.n)
    with open(args.output, "w", encoding="utf-8", newline="") as f:
        f.write(to_csv(results))
    print(f"Wrote {len(results)} rows to {args.output}")
    for status, count in Counter(r["status"] for r in results).most_common():
        print(f"  {status}: {count}")


if __name__ == "__main__":
    main()
