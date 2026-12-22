# WeatherApp

Weather history and ice estimates for ice climbing in Kjós and Hvalfjörður.

```
python -m iceweather
```

This fetches the weather, saves it, and writes `report.html`, which opens in any browser.
It needs Python 3.10 or newer and nothing else. `python -m iceweather update` only saves,
and `python -m iceweather report` only rebuilds the page.

For each climb the page shows the last 10 days and the next 5:

- warmest and coldest temperature each day
- hours in each temperature zone: −10 or colder, −10 to −3, −3 to 0, 0 to +3, above +3 °C
- rain and new snow, and the strongest gust
- hours of possible sun, with the surrounding mountains in the way
- an ice estimate, with the reasons for it
- how airy, brittle and thin the ice may be, from the hours it spent forming and thawing

Two maps show where the climbs and the weather stations are.

Each run fetches the whole 10 days again, so there is no gap if you have not run it for a week.
Older hours stay in `data/weather.db`.

## Where the numbers come from

| What | Source |
|---|---|
| Temperature | Veðurstofa Íslands, `api.vedur.is`: Þyrill (62 m), Skrauthólar (20 m), Skálafell (771 m) |
| Rain and snow at the climb, gusts, cloud, forecast | Open-Meteo, a weather model |
| Rain gauges for comparison | Veðurstofa Íslands: Þingvellir and Skrauthólar |
| Mountain skyline and cliff direction | Copernicus GLO-30 terrain, 30 m grid |

Þyrill and Skálafell do not report precipitation, so rain and snow at the climbs are modelled, not measured.
The temperature at each climb is worked out hour by hour between a low and a high station, which
also handles days when the valley is colder than the mountain. If stations are missing, the model fills in,
and if the model is missing, the gauge at Þingvellir or Skrauthólar stands in for past rain and snow.

## The ice estimate

From research:

- Air temperature is the main control on how icefalls grow and melt, and summed frost follows the
  growth with a delay of about 10 days. Winter sun matters little on north faces.
  ([Gauthier and others, Journal of Glaciology](https://www.cambridge.org/core/journals/journal-of-glaciology/article/ice-cascade-growth-and-decay-a-thermodynamic-approach/271F447D2A799666FAE9A272ECC3D58F))
- Fast, large cooling can crack or collapse free-standing pillars, ice below −10 °C is more brittle, and three
  days above freezing with warm nights destabilise ice.
  ([Waterfall ice: mechanical stability of vertical structures, Journal of Glaciology](https://www.cambridge.org/core/journals/journal-of-glaciology/article/waterfall-ice-mechanical-stability-of-vertical-structures/BA97B8E2B265C97A5EE9531506CE4F58))

- Snow that sticks to wet ice, and freezing episodes, give ice full of small bubbles. Collapse often follows rapid cooling.
  ([Montagnat and others, Waterfall ice: formation, structure and evolution](https://core-prod.cambridgecore.org/core/product/40B6A986541E1A24626192F68A5EED2F/core-reader))

Rules of thumb that have not been checked against real ice, all at the top of `iceweather/analysis.py`
or in its `assess` function:

- The freeze balance adds frost degree days and takes away thaw at double rate.
- Below 10 is too little frost, 10 to 30 is building, above 30 is a good freeze.
- 12 thawing hours in a day means thawing. 5 mm of rain in 48 hours counts against the ice.
- A 7 °C drop within 24 hours gives a cooling warning.
- Airy: 5 cm of snow while the ice formed, a thaw of 6 hours that froze again, or 12 thawing hours in the last
  72 each raise the level by one, and 15 cm of snow by two.
- Brittle: likely below −10 °C or after that 7 °C drop, some if the last 24 hours averaged −5 °C or colder.
- Thin: from the freeze balance, one level higher when it is thawing.
- Precipitation is all snow at 0 °C and all rain at +2 °C.

What it does not know: whether water is running, how much ice there was 10 days ago, wind chill on the ice,
or ice thickness. Sun is not part of the estimate, only shown beside it.
It never says that a climb is safe. Check the avalanche forecast at vedur.is.

## Climbs

Positions were picked from the terrain data and may be off. To add or move one, edit `tools/climbs.json` and run
`tools/build_sites.py`, which explains what it needs.

The page needs every climb to be inside the maps in `iceweather/maps.json`. After changing their bounds, run
`tools/build_map.py`.

## Tests

```
python -m unittest
```

Weather data by Veðurstofa Íslands and Open-Meteo (CC BY 4.0). Terrain: Copernicus GLO-30 DEM.
