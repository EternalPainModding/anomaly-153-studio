# 3D Asset & OGF Viewer — How-To (Anomaly Studio, English)

Tab **3. 3D Asset & OGF Viewer** previews `.ogf` models and their `.dds`
textures read straight from the mounted `.db0` archives. This How-To walks the
existing workflow: find a model, inspect it, toggle display modes, and send it
to the 3D World for placement. It describes existing behavior only.

## 1. Browse models

1. Open Tab **3. 3D Asset & OGF Viewer**.
2. Left sidebar **OGF 3D Models**: type in **Search model (e.g. ak74, stalker,
   boar)...** to filter the lazy folder tree, then click a model to load it.
   The tree is lazy: folders load on demand (up to 400 direct files per folder)
   and search returns up to 2000 matches per query. Larger result sets are
   marked in the panel ("showing first N of M" / "first N shown — refine
   search") instead of being silently capped at 250.
3. The viewport toolbar shows the model path (for example
   `dynamics/weapons/wpn_ak74/wpn_ak74.ogf`) above the 3D canvas.

## 2. Display modes

- **Real .DDS Textures** (on by default) renders the model's textures;
  untick for an untextured view.
- **Wireframe** toggles the wireframe overlay.

## 3. Inspector details

Right sidebar **OGF Mesh, UV & Bone Details** shows:

- **Vertices / Triangles / Submeshes**: vertex count, triangle count and
  submesh count.
- The texture card lists the model's textures (the backend caps the list at
  30 entries and says so when truncated).
- **Skeleton Bones** (count): bone name with its parent (`← root` for the root
  bone). Static meshes show **Static Mesh**.

## 4. Hand off to the 3D World

1. Inspect the asset you want to place.
2. Click **Place in 3D World** in the inspector's action card.
   The studio reuses the place-palette mechanism: it sets the placement spec,
   enters **Add (R)** place mode and switches to Tab **2. World** so you can
   click terrain to place the model in the level.
3. From the World tab you can also open a spawn's mesh back here:
   **Open mesh** in the spawn Inspector sends that spawn's `.ogf` to this tab.

## What is NOT in this build

- The viewer is read-only preview: it does not edit meshes, UVs or bones.
- Honest fallbacks: when a texture or model cannot be read, the panel says so
  instead of fabricating a result.
- Only vanilla/base S.T.A.L.K.E.R. Anomaly 1.5.3 is supported. Do not point
  the studio at Zona or non-vanilla packs.
