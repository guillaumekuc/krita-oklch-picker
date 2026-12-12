# OKLCH Color Picker for Krita

A Krita docker that picks colors in OKLCH, which Krita's own selectors do not offer (Krita 5.3.2: HSV, HSL, HSI, HSY' only). Equal steps in L look equally lighter whatever the hue, so value studies and palettes hold together.

![](docs/docker.jpg)

- **Ring:** hue, each at its most chromatic sRGB color. It never changes; sRGB red sits at 9 o'clock like Krita's own selector.
- **Triangle:** points right, as Photoshop's wheel: the hue's most chromatic color at the right tip, white top-left, black bottom-left. Lightness is linear across it; chroma runs from the grey edge to the gamut edge, stretched per row so every in-gamut color of the hue fits. So the triangle is not to scale in chroma: equal distances are equal fractions of the gamut, not equal C.
- **Sliders:** L, C, h, one row each, with the value on the right (type to set it). L and C are drawn at the current other values (C ends at the gamut maximum); h is fixed, so the hue stays readable at low chroma.
- **Swatch:** foreground and background. Click one to edit it with the picker: it comes to the front, outlined. Nothing is swapped: Krita still paints with the foreground.
- **Sync:** picks set the active one of Krita's foreground and background colors. A color set elsewhere (other selectors, color sampler) is read back about 4 times a second; greys keep the last hue. Moving L or h keeps the chroma you asked for when the gamut allows it again.

Colors are sRGB: Krita converts them to the image's color space. Pure Python, no numpy (Krita ships none).

## Install (Windows)
Close Krita (it rewrites its settings on exit), then:

```powershell
powershell -ExecutionPolicy Bypass -File .\Install-OklchPicker.ps1
```

Start Krita, then **Settings → Dockers → OKLCH Color**. Remove with `-Uninstall`. Other systems: copy `pykrita/*` into Krita's `pykrita` resource folder and enable *OKLCH Color Picker* in *Configure Krita → Python Plugin Manager*.

| File | Installed to |
|---|---|
| `pykrita/oklch_picker.desktop`, `pykrita/oklch_picker/` | `%APPDATA%\krita\pykrita\` |
| `[python] enable_oklch_picker=true` | `%LOCALAPPDATA%\kritarc` (backup `kritarc.bak-oklch-<time>` first) |

## Develop
- `pykrita/oklch_picker/oklab.py`: conversions, gamut test, max chroma (binary search). Tests: `python -m unittest discover -s tests`.
- `pykrita/oklch_picker/docker.py`: the docker.
- OKLab: Björn Ottosson, [A perceptual color space for image processing](https://bottosson.github.io/posts/oklab/), 2020-12-23.
