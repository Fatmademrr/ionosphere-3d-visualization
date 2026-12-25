# User guide

IONOLANDER shows the ionosphere during selected geomagnetic storms and quiet days on a 3D globe.
This guide is for people using the web client; to install and run it, see the
[README](../README.md#quickstart).

## What you are looking at

- **VTEC map**: vertical total electron content in TECU (1 TECU = 10¹⁶ electrons per m² column),
  merged from several global ionosphere maps (IGS, CODE, UPC) on a common grid. Where no product
  had data the merged map is left empty and the Earth shows through; the *VTEC (with model fill)*
  variable fills those cells from the background model, and *Model-filled cells* hatches them.
- **3D electron density**: an estimate of the electron density from 80 to 1000 km. It is a
  Chapman profile scaled so that its column matches the observed VTEC: **a model-based
  estimate, not a measurement or a tomographic reconstruction.** The peak height (hmF2) and the
  profile shape come from a simple background model. The interface repeats this note wherever the
  3D values appear.
- **Δ vs quiet day**: the storm minus its paired quiet day, in TECU or %. Blue is less, red is
  more, grey is no change.
- **Demo datasets** are marked SYNTHETIC: they are built from made-up products to show how the
  system works without downloads. Do not draw conclusions from them.

## A first look (three minutes)

1. **Choose an event** in the top bar: for example *storm-2024-05, observed*.
2. **Press play** on the timeline at the bottom. The bars are the Kp index, coloured by storm
   level; the line is the mean VTEC. Drag the scrubber to jump to a time.
3. **Turn on "3D electron density"** in the Layers panel. Use *log₁₀ Ne range* and *Opacity* to
   pick what you see, and *Vertical exaggeration* to stretch the altitude.
4. **Click a place on the globe.** The right panel shows the values there, the electron density
   profile with hmF2 and NmF2, the VTEC time series of each product with the quiet-day reference,
   and a sky map of slant TEC as a GNSS receiver at that place would see it.
5. **Compare with the quiet day**: turn on *Δ vs quiet day*.

## Controls

| Where | What |
| --- | --- |
| Globe | drag to rotate, scroll to zoom, click to select a location; the navigation pad has north-up, zoom, reset and auto-rotate |
| Top bar | event and dataset, UTC time, Kp, Dst and F10.7, 3D / 2D view, PNG and CSV export, share link, Türkçe / English |
| Layers (left) | VTEC map and its variable (VTEC, σ, background, hmF2, NmF2, foF2), Δ vs quiet day, 3D density, altitude slice, uncertainty, model-filled cells, station and sky, day / night, coastlines, graticule |
| Right panel | readout at the selected location, profile, time series, sky map, dataset sources and biases; every chart has *Show table* |
| Timeline | play / pause, step, speed, scrubber; the arrow keys move the scrubber when it has focus |

The whole view (event, time, layers, camera, selected place, language) is kept in the address bar:
*Share link* copies it, and opening the link restores the same view.

## Exports

- **PNG**: the current globe view.
- **CSV**: the current map with a header that names the variable, time, dataset, sources,
  the attribution of every source and the model-estimate note. Keep the attribution lines when
  you reuse the data, and follow each provider's terms ([data-sources.md](data-sources.md)).

## If something looks wrong

| You see | Why, and what to do |
| --- | --- |
| "API offline" in the top bar | The server is not running or not reachable; start it with `ionolander serve` |
| "No processed datasets yet" | Press *Build demo data*, or process an event (`ionolander process --event <id>`) |
| A 2D map and a WebGL notice | The browser has no WebGL 2 (or hardware acceleration is off); turn it on or use another browser |
| Slow animation | Turn off the 3D density or lower the window size; the 3D layer is the expensive one |
| "The paired quiet day has no dataset of this kind yet" | Process the quiet day too (`ionolander process --event quiet-2024-05`) |

## Data credits

Global ionosphere maps: International GNSS Service (IGS) and its analysis centres (CODE, UPC),
via NASA CDDIS and the ESA GSSC. Kp, ap and F10.7: GFZ Potsdam (CC BY 4.0). Dst: WDC for
Geomagnetism, Kyoto (non-commercial use). The full list with licences is in
[data-sources.md](data-sources.md); the client shows each dataset's sources in the right panel.
