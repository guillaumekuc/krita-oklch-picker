# OKLCH Color Picker for Krita

A Krita docker that picks colors in OKLCH, which Krita's own selectors do not offer (Krita 5.3.2: HSV, HSL, HSI, HSY' only). Equal steps in L look equally lighter whatever the hue, so value studies and palettes hold together.

![](docs/docker.jpg)

- **Square:** lightness (up) × chroma (right) at the current hue. The colored area is exactly the sRGB gamut: outside it the square shows the panel background.
- **Strip:** hue, at the current lightness and chroma (clipped to the gamut).
- **Fields:** L (%), C, h. C is clipped to the most the gamut allows at that L and h (tooltip shows the maximum).
- **Text field:** shows `oklch(L% C h)` and `#rrggbb`; type or paste either and press Enter.
- **Sync:** picks set Krita's foreground color. A foreground color set elsewhere (other selectors, color sampler) is read back about 4 times a second; greys keep the last hue.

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
