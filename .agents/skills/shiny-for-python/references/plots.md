# Rendering plots and images in Shiny for Python

## Overview

Return a figure from a `@render.plot`-decorated function paired with a
`ui.output_plot(id)` placeholder; return an `ImgData` dict from `@render.image`
paired with `ui.output_image(id)` for static image files. Do **not** call
`fig.savefig(tmp.png)` and serve the file yourself — `@render.plot` encodes the
figure for you. Do **not** poll or add JS listeners to detect clicks — instead, enable
`click`/`hover`/`brush` on `output_plot` and read the resulting reactive inputs.

## Render a plot

`@render.plot` accepts a matplotlib `Figure`/`Axes`, a seaborn object (return
its `.figure`), or a plotnine `ggplot`. You may also draw with the pyplot global
interface and return nothing (sync functions only).

```python
import matplotlib.pyplot as plt
import numpy as np
from shiny import App, render, ui

app_ui = ui.page_fluid(
    ui.input_slider("n", "Bins", 5, 50, 20),
    ui.output_plot("hist", width="600px", height="400px"),
)

def server(input, output, session):
    @render.plot(alt="A histogram")
    def hist():
        fig, ax = plt.subplots()
        ax.hist(np.random.randn(500), bins=input.n())
        return fig

app = App(app_ui, server)
```

Set the display size on `ui.output_plot(width=, height=)` (CSS units; the plot
auto-fits). `@render.plot(alt=...)` sets screen-reader text; `@render.plot(width=,
height=)` forces a pixel size and is rarely needed. Extra kwargs pass through to
the backend's save method (e.g. matplotlib `savefig`). In Express, the same
decorator works inline with no `output_plot` call — see `references/express.md`.

## Render a static image

Return an `ImgData` dict (`src` required; optional `width`/`height`/`alt`).
Use `@render.image(delete_file=True)` to remove a generated temp file after
sending.

```python
from pathlib import Path
from shiny import render, ui
from shiny.types import ImgData

# ui: ui.output_image("logo")
@render.image
def logo() -> ImgData:
    return {"src": str(Path(__file__).parent / "logo.png"), "width": "200px"}
```

## Read plot interactions

Enable interaction on the output container. Each enabled event exposes a reactive
input named `input.<id>_<event>()`:

```python
ui.output_plot("scatter", click=True, brush=True)
```

- `input.scatter_click()` → `{"x": ..., "y": ...}` in data coordinates (also
  `dblclick`, `hover`).
- `input.scatter_brush()` → `{"xmin", "xmax", "ymin", "ymax", ...}`.

Both are `None` until the user acts. Pass `ui.click_opts()`, `ui.hover_opts()`,
`ui.dblclick_opts()`, or `ui.brush_opts(direction="x")` instead of `True` to tune
behavior.

## Map interactions back to data rows

Filter the `polars.DataFrame` directly with the coordinates from
`input.<id>_brush()` or `input.<id>_click()`.

> **Note:** `shiny.plotutils.near_points` and `brushed_points` import `pandas`
> internally and only accept `pandas.DataFrame`s. In a pure Polars project,
> filter with Polars expressions as shown below (only call
> `plotutils.*(df.to_pandas(), ...)` if `pandas` is installed and you need
> plotnine mapping auto-inference).

```python
import matplotlib.pyplot as plt
import polars as pl
from shiny import App, render, ui

df = pl.DataFrame({"wt": [2.0, 3.0, 4.0, 5.0], "mpg": [30.0, 25.0, 20.0, 15.0]})

app_ui = ui.page_fluid(
    ui.output_plot("p", click=True, brush=True),
    ui.output_data_frame("selected"),
)

def server(input, output, session):
    @render.plot
    def p():
        fig, ax = plt.subplots()
        ax.scatter(df["wt"], df["mpg"])
        return fig

    @render.data_frame
    def selected():
        brush = input.p_brush()
        if brush is not None:
            return df.filter(
                pl.col("wt").is_between(brush["xmin"], brush["xmax"])
                & pl.col("mpg").is_between(brush["ymin"], brush["ymax"])
            )
        click = input.p_click()
        if click is not None:
            dist = (
                (pl.col("wt") - click["x"]) ** 2
                + (pl.col("mpg") - click["y"]) ** 2
            )
            return df.with_columns(dist.alias("_dist")).sort("_dist").head(1).drop("_dist")
        return df.clear()

app = App(app_ui, server)
```

## Quick reference

| Item | Value |
|---|---|
| Renderers | `@render.plot(alt=, width=, height=, **savefig_kwargs)`, `@render.image(delete_file=)` |
| Containers | `ui.output_plot(id, width=, height=, click=, dblclick=, hover=, brush=)`, `ui.output_image(...)` |
| Supported figures | matplotlib `Figure`/`Axes`, seaborn (`.figure`), plotnine `ggplot`, PIL `Image` |
| Interaction inputs | `input.<id>_click()`, `_dblclick()`, `_hover()` → `{x, y}`; `_brush()` → `{xmin, xmax, ymin, ymax}` |
| Option builders | `ui.click_opts()`, `ui.dblclick_opts()`, `ui.hover_opts()`, `ui.brush_opts(direction=, delay=, ...)` |
| Row selection | `df.filter(...)` with `input.<id>_brush()` / `_click()` (note: `plotutils.near_points` / `brushed_points` require `pandas`) |
| `ImgData` keys | `src` (required), `width`, `height`, `alt`, `coordmap` |

## Common mistakes

- Saving to a temp PNG and serving it → return the `Figure` from `@render.plot`;
  it encodes the image itself. Only static files on disk need `@render.image`.
- Interaction input always `None` → you did not enable it on `output_plot`
  (`click=True`, `brush=True`, ...); the flag lives on the container, not the renderer.
- Wrong input name → it is `input.<id>_brush()` / `_click()`, not `input.<id>()`.
- `near_points`/`brushed_points` failing with `ModuleNotFoundError: No module named 'pandas'` → those helpers require `pandas`; filter your `polars.DataFrame` directly with `.filter(...)` instead.
- `near_points`/`brushed_points` raising "not able to infer `xvar`" (when using `pandas`) → for matplotlib/seaborn pass `xvar=`/`yvar=` explicitly (only plotnine auto-infers).
- Async `@render.plot` erroring on pyplot → the global pyplot interface is unsafe
  in async functions; build and return a `Figure` object instead.
- Reaching for `@render.plot` to get zoom/tooltips/pan → those are static images;
  use shinywidgets with Plotly/Altair/ipywidgets for client-side interactivity.
