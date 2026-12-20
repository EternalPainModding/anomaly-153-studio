# Vendored third-party libraries

Three.js is vendored locally so the studio works offline and does not
depend on a CDN at runtime. Do not edit these files by hand; replace
them wholesale when upgrading and update the hashes below.

## Files

| File | Version | Source URL |
| --- | --- | --- |
| `three.min.js` | r128 (0.128.0) | https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js |
| `OrbitControls.js` | 0.128.0 (`examples/js/controls/`) | https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/OrbitControls.js |
| `TransformControls.js` | 0.128.0 (`examples/js/controls/`) | https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/TransformControls.js |
| `LICENSE` | three@0.128.0 MIT license | https://cdn.jsdelivr.net/npm/three@0.128.0/LICENSE |

Downloaded 2026-12-20. `three.min.js` was cross-checked against the
jsDelivr copy of the same release
(`https://cdn.jsdelivr.net/npm/three@0.128.0/build/three.min.js`):
both files are byte-identical (same SHA-256 below).

## SHA-256

```
9274bbcec8d96168626c732b5d31c775aa8cfb7eaa0599bec0c175908a2c1ce2  three.min.js
02bb4ade710f3e607329e37a21f098bc3ac70eb6e33daf8a65e79f4db785e7b2  OrbitControls.js
67bdcd71fb398e746fe83491ad43b15af06c3754bd7d6eb0b036594132d7bcda  TransformControls.js
7dddf7c5b8fd10ee654db8857d75d104b5557889aa5a91fc4ca545ea7c07062f  LICENSE
```

Verify with `sha256sum -c` on the block above (run inside this folder).

## License

MIT, Copyright (c) 2010-2021 three.js authors. Full text in `LICENSE`
next to this file. The license header is also kept inside
`three.min.js`.
