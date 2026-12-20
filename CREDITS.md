# Credits & Acknowledgments — S.T.A.L.K.E.R. Anomaly 1.5.3 Studio

## Author & Lead Developer
- **`EternalPain`** — Project architecture, reverse engineering, native C accelerators (`libfast_cform`), `.db0` VFS pipeline, 3D level & object placement editor, visual Quest/Dialog builder, and QA automation.

## Engine Formats & Third-Party Libraries
- **S.T.A.L.K.E.R. Anomaly Team (64-bit Monolith Engine) & GSC Game World:**
  - Compatibility with S.T.A.L.K.E.R. Anomaly 1.5.3 and its binary/text formats (`level`, `level.cform`, `level.ai`, `level.details`, `level.geom`, `level.hom`, `all.spawn`, `.ogf`, `.dm`, `.thm`, `.ppe`, `.anm`, and `.db0` archives).
- **Three.js (MIT License):**
  - 3D WebGL rendering used for the 3D World viewport and `.ogf` model viewer.
- **lupa (MIT License):**
  - Optional Lua runtime for spawn-script simulation.
- **PyGObject / GTK / WebKit2 (LGPL):**
  - Optional native desktop window on Linux.
- **Pillow / Python Imaging Library (HPND License):**
  - On-the-fly `.dds` texture decoding and terrain splatmap compositing.
