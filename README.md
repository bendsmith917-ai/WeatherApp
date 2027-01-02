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

Three maps show where the climbs and the weather stations are.

Each run fetches the whole 10 days again, so there is no gap if you have not run it for a week.
Older hours stay in `data/weather.db`.

## Where the numbers come from

| What | Source |
|---|---|
| Temperature | Veðurstofa Íslands, `api.vedur.is`: Þyrill (62 m), Skrauthólar (20 m), Skálafell (771 m) |
| Rain and snow at the climb, gusts, cloud, forecast | Open-Meteo, a weather model |
| Backup forecast when Open-Meteo does not answer, without gusts | MET Norway, `api.met.no` |
| Rain gauges for comparison | Veðurstofa Íslands: Þingvellir and Skrauthólar |
| Mountain skyline and cliff direction | Copernicus GLO-30 terrain, 30 m grid |

Þyrill and Skálafell do not report precipitation, so rain and snow at the climbs are modelled, not measured.
The temperature at each climb is worked out hour by hour between a low and a high station, which
also handles days when the valley is colder than the mountain. If stations are missing, the model fills in,
and if the model is missing, the gauge at Þingvellir or Skrauthólar stands in for past rain and snow.
MET Norway was several degrees too cold at these climbs in late December 2026, so after 48 hours of its forecasts have been
saved, new ones are corrected by how the old ones compared with the stations. A new climb uses the
correction from the climb closest in height until it has its own. MET Norway asks callers to say who they are. Set `ICEWEATHER_CONTACT` to your address to do that.

## The ice estimate

Every statement on the page is marked **Paper**, **Calculated** or **Guess**. The studies are listed on the page and in
`iceweather/papers.json`, and the physics is in `iceweather/physics.py`. They were read through automated page extracts.
None of them was done in Iceland.

| Part | What it uses | Behind it |
|---|---|---|
| Thickness range | Heat carried out through the ice, hour by hour, from no ice at the start of the history | Calculated from Gauthier 2013 and Oerlemans 2023. The heat loss to the air, 10 to 40 W/m² per °C, is a guess |
| Thin | Likely if the middle of the range is under 5 cm, low if all of it is above 10 cm | Guesses |
| Airy: snow | 5 cm of snow while the ice formed, 15 cm counts double | The cause is from Montagnat 2010, the amounts are guesses |
| Airy: fast freezing | Growth above 1.5 µm per second | Bari and Hallett 1974, measured in water tanks |
| Airy: refreezing | A thaw of 6 hours that froze again | Guess |
| Airy: gaps | 12 thawing hours in the last 72 | The cause is from Gauthier 2013, the hours are a guess |
| Brittle | Temperature in the ice, following the air with an 8 hour delay: −10 °C likely, −5 °C some | Weiss 2011 for the delay (one pillar) and for −10 °C (a working definition). The −5 °C is a guess |
| Pillar warning | Air cooling 7 °C within 24 hours, stronger above 10 °C | Cracks and collapses in Weiss 2011 and Montagnat 2010 |
| Falling apart | 72 hours above freezing | Weiss 2011 |
| Thawing | 12 of the last 24 hours above freezing | Guess |
| Rain or snow | All snow at 0 °C, all rain at +2 °C | Guess |

Summed frost runs about 10 days behind the measured ice in Gauthier 2013, so early ice can arrive sooner than the cold suggests.

What it does not know: whether water is running, how much ice there was when the history starts, or the real thickness.
Sun is shown but not used in the estimate. Air temperature matters most on north faces, and sun matters more on
south faces (Gauthier 2015, summary only). It never says that a climb is safe. Check the avalanche forecast at vedur.is.

## Climbs

Grades, routes and hazards in the notes come from Ísalp, and each climb links to its page there.
Positions were picked from the terrain data and may be off. Digri and the four Kjós sectors follow the descriptions in the
[Hvalfjörður](https://www.isalp.is/en/crag/hvalfjordur) and [Kjós](https://www.isalp.is/en/crag/kjos) guides by Ísalp, which
give few coordinates: Spori has a published position, Digri is on the sea cliff by the turn-off in the guide, and the other
three are rough. To add or move one, edit `tools/climbs.json` and run
`tools/build_sites.py`, which explains what it needs.

The page needs every climb to be inside the maps in `iceweather/maps.json`. After changing their bounds, run
`tools/build_map.py`.

To keep a route guide with a climb, save it as `data/guides/<climb id>.pdf` and make its pages with
`pdftoppm -r 130 -jpeg <file>.pdf data/guides/<climb id>`. They are built into your page, so they open without a signal.
That folder is not in git, because guides usually belong to someone else.

## Tests

```
python -m unittest
```

Weather data by Veðurstofa Íslands, Open-Meteo and MET Norway (CC BY 4.0). Terrain: Copernicus GLO-30 DEM.
