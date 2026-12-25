"""Rebuild the fictional lab results and open the dashboard locally."""

import webbrowser

from examples.demo import DEST, generate
from tracefold import BASE, main

if __name__ == "__main__":
    generate()
    output = BASE / "demo"
    result = main([str(DEST), "--output", str(output)])
    if not result:
        webbrowser.open((output / "review.html").as_uri())
    raise SystemExit(result)
