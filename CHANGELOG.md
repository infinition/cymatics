# Changelog

All notable changes to Cymatics are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
uses [semantic versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-08-25

First public release. Developed and verified against Blender 5.2 LTS, with
CI running the suites on Blender 5.0 as well.

Blender 4.5 was tried and does not work: its compositor is a different
system, and the noise node still calls its output Fac there. The declared
minimum is 5.0, which is verified rather than assumed.

### Surface shader

- Node group `CYM_Surface`: a single group carries the visual identity, so a
  rock, a skin and a metal answer light with the same grammar.
- Textures are kept. Base Color, Normal, Roughness and Alpha are reconnected
  as they were, and the original Principled is only unplugged, which makes
  the conversion reversible.
- Light and shadow split in COLOR mode rather than by multiplying, so shadow
  hue moves without flattening the albedo's value structure.
- `Light Wrap`, `Rim Backlight`, shadow hatching, emission, and an alpha
  path through a transparent shader.
- Eleven palettes and eight material types, each palette carrying a matching
  sky gradient.
- Rebuilding the group preserves every placed instance: values and links are
  snapshotted and restored, because `interface.clear()` destroys the sockets
  of live instances.

### Image grade

- Fourteen stages in traversal order: input, paint filter, flat bands,
  outline, atmosphere, depth blur, color grade, palette remap, glare, lens,
  vignette, film grain, canvas, sharpen.
- Every stage is always built. Its switch is a mix factor between the image
  before and after, so a stage comes back on without a rebuild.
- Every float setting lives in a named Value node, so moving a slider
  changes the image without rebuilding the graph.
- A diagnostic tap per stage, plus taps on the line, fog, depth, shadow,
  midtone, highlight and vignette masks.
- Solo and reset per stage.
- Outline combines silhouettes from the depth pass with interior creases
  from a Sobel on the normal pass.
- Palette remap: luminance drives an editable color ramp, with six starting
  palettes.
- Masks: four sources in one graph, chosen by index so switching is
  immediate. Cryptomatte by object or material name, object or material pass
  index, invertible, with a softenable edge. Any stage can be restricted.
- Relative sizes: pixel radii are read as values for a 1080 pixel high
  render and scale with the actual resolution, so a look tuned on a preview
  survives a full size render.
- Ten image looks.
- Automatic calibration of the mist range and the outline depth range from
  the geometry visible from the camera.
- Complete settings saved to and read from JSON.

### Sky and key light

- The sky lives in a shared node group rather than in the world, which is
  what lets a ground material sample exactly the same thing.
- Three zone gradient with an adjustable horizon height, or Blender's
  physical sky, switchable without a rebuild.
- Sun and moon, each with its own direction, disc and glow, and a phase
  terminator for the moon.
- Stars placed by Voronoi with varying brightness, horizon fade, and a Milky
  Way band.
- Clouds as a fractal noise band at an adjustable height.
- A sun lamp aligned on whichever body is lit, created and updated with the
  sky. Without it the surface shader has no dominant key and the render
  stays flat.
- Sun from View: turn the viewport until you see what should be lit, then
  click.
- Ground projection: the sky sampled on selected geometry from the eye point
  to the shaded point, so the horizon closes instead of leaving a seam.
- Nine skies.

### Camera

- Nine presets written in photographic terms, setting lens, sensor,
  aperture, focus, clipping and output ratio in one go, including a true
  isometric setup.
- Frame Selection moves the camera and keeps the lens, because backing off
  rather than zooming is what preserves the perspective.
- Focus linked to an object, so focus follows it when it moves.
- Composition guides and passepartout.

### Engine modes

- A mode sets shader palette, material type, image grade, sky and camera
  together, because none of them is enough on its own.
- Three World of Warcraft modes, following the client's published equation:
  additive ambient light so shadows never reach black, no specular in the
  model pipeline, and linear distance fog toward the sky color.

### Interface

- Sub-panels generated from the settings table, in traversal order.
- Live preview of the image grade in the 3D view.
- Explanation blocks on every panel, switchable off with one toggle.
- English and French, no hardcoded visible string. Tooltips go through
  `bpy.app.translations`, built from the same JSON files.

### Architecture

- `params.py` holds the settings table as the single source of truth. The
  graph builder, the scene properties and the panels all read it, so none of
  them keeps a list that can drift.
- Tolerant node access throughout, so the add-on spans Blender 4.2 to 5.x
  despite the compositor's renamed nodes and reshaped sockets.
