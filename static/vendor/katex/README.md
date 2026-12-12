# KaTeX 0.19.1

`katex.mjs` is the unmodified `package/dist/katex.mjs` from the official [KaTeX npm release](https://www.npmjs.com/package/katex/v/0.19.1). The accompanying `LICENSE` is from the same package.

To refresh the bundle, use `npm pack katex@0.19.1` (or the chosen version) and copy `package/dist/katex.mjs` and `package/LICENSE` from the archive. Scriba uses native MathML output, so no KaTeX CSS, fonts, or runtime network requests to third parties are needed.
