"""Ice growth, bubbles and cooling, using published relations where there are any.

Each number is tagged:
  [paper]    stated in the source named beside it
  [derived]  worked out here from numbers in papers
  [guess]    chosen here, not backed by a measurement on climbing ice

Sources
  Montagnat 2010   Waterfall ice: formation, structure and evolution, J. Glaciol.
  Weiss 2011       Waterfall ice: mechanical stability of vertical structures, J. Glaciol. 57(203)
  Gauthier 2013    Ice cascade growth and decay, J. Glaciol. 59(215)
  Bari 1974        Bari and Hallett, bubbles at an ice-water interface, J. Glaciol. 13(69)
  Oerlemans 2023   Simple model for ice growth, Lake St. Moritz, J. Glaciol. 69(276)

Temperatures are hourly, in °C, oldest first. Nothing here says that a climb is safe.
"""
from math import exp

CONDUCTIVITY = 2.22  # W/m/K, ice at 0 °C [paper: Gauthier 2013]
DENSITY = 880.0      # kg/m³, icefall ice [paper: Gauthier 2013]
LATENT = 334_000.0   # J/kg [paper: Oerlemans 2023]
WATER_HEAT = 4186.0  # J/kg/K, standard value for water
HOUR = 3600

# Heat lost from the ice surface to the air, W/m²/K, in calm and in windy air [guess].
# Real values change with wind, humidity and clear skies.
CALM, WINDY = 10.0, 40.0

CLEAR_RATE = 1.5     # µm/s, no bubbles formed at or below this [paper: Bari 1974]
BUBBLY_RATE = 5.0    # µm/s, egg-shaped bubbles stop below about this [paper: Bari 1974]

EXPANSION = 5.3e-5            # 1/K [paper: Weiss 2011]
BRITTLE_STRAIN_RATE = 1e-7    # 1/s at −10 °C, below this ice creeps instead of cracking [paper: Weiss 2011]
BRITTLE_COOLING = BRITTLE_STRAIN_RATE / EXPANSION * HOUR  # about 6.8 °C per hour in the ice [derived]
CRACK_DROP = 7.0      # °C in one night: smallest drop after which a crack was seen [paper: Weiss 2011]
COLLAPSE_DROP = 10.0  # °C: collapse seen during cooling larger than this [paper: Montagnat 2010]
ICE_LAG = 8.0         # hours the ice trails the air in early winter [paper: Weiss 2011, one pillar]


def _rate(t, thickness, exchange):
    """Growth in m/s of a sheet with water behind it. Heat crosses the ice, then the air at its surface."""
    return -t / (DENSITY * LATENT * (thickness / CONDUCTIVITY + 1 / exchange))


def sheet(temps, exchange, start=0.0):
    """Thickness in metres of ice with water behind it and cold air in front, after the last hour.

    Growth slows as the ice thickens. Thaw melts the front at the rate the air can bring heat,
    so sun, rain and running water are not counted. Assumes water never runs out.
    """
    thickness = start
    for t in temps:
        if t < 0:
            # Exact step for a constant hour, so thin ice does not overshoot.
            film = CONDUCTIVITY / exchange
            gain = 2 * CONDUCTIVITY * -t * HOUR / (DENSITY * LATENT)
            thickness = ((thickness + film) ** 2 + gain) ** 0.5 - film
        else:
            thickness = max(0.0, thickness - exchange * t * HOUR / (DENSITY * LATENT))
    return thickness


def wet_surface(temps, exchange, start=0.0):
    """Thickness in metres where water keeps running over the front of the ice.

    New ice forms in contact with the air, so growth does not slow down. This is a ceiling.
    """
    thickness = start
    for t in temps:
        thickness = max(0.0, thickness - exchange * t * HOUR / (DENSITY * LATENT))
    return thickness


def thickness_range(temps):
    """Centimetres of ice the cold could have made: a likely range and a ceiling.

    The ceiling needs water running over the ice in windy air the whole time. No water means no ice,
    so real ice can be thinner than the range.
    """
    low, high = sheet(temps, CALM), sheet(temps, WINDY)
    return {"low": 100 * min(low, high), "high": 100 * max(low, high), "ceiling": 100 * wet_surface(temps, WINDY)}


def thaw_weight(thickness, exchange):
    """How many degree days of frost one degree day of thaw undoes, for ice this thick in metres [derived]."""
    return 1 + exchange * thickness / CONDUCTIVITY


def bubbles(t, thickness, exchange):
    """'clear', 'mixed' or 'bubbly' from the growth rate, or None when nothing is freezing.

    The limits were measured in tanks of water, not in films on a cliff. Snow frozen into the ice
    is a separate cause of white ice that this does not see.
    """
    if t >= 0:
        return None
    rate = 1e6 * _rate(t, thickness, exchange)
    return "clear" if rate <= CLEAR_RATE else "mixed" if rate <= BUBBLY_RATE else "bubbly"


def ice_temperature(temps, lag=ICE_LAG):
    """Hourly temperature some way inside the ice: the air, smoothed and delayed, never above 0 °C."""
    keep = exp(-1 / lag)
    inside, out = min(0.0, temps[0]), []
    for t in temps:
        inside = keep * inside + (1 - keep) * min(0.0, t)
        out.append(inside)
    return out


def cooling(temps, hours=24, ending=None):
    """Largest fall from a peak to a later low within `hours`, and what followed such falls in the studies.

    With `ending`, only falls that reach their low within the last `ending` hours count.
    'crack' and 'collapse' mean this was seen on a free-standing pillar, not that it will happen.
    """
    drop = max((max(temps[max(0, i - hours + 1):i + 1]) - t for i, t in enumerate(temps)
                if ending is None or i >= len(temps) - ending), default=0.0)
    seen = "collapse" if drop > COLLAPSE_DROP else "crack" if drop >= CRACK_DROP else None
    return {"drop": drop, "seen": seen}


def rain_melt(mm, t):
    """Millimetres of ice melted by the warmth of `mm` of rain at `t` °C landing on it [derived].

    Counts only the heat in the rain itself, not the extra water it sends down the climb.
    """
    return mm * 1000 * WATER_HEAT * max(0.0, t) / (LATENT * DENSITY)
