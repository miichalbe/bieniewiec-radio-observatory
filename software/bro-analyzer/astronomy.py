"""Reproducible, offline astronomical context; UTC remains the primary clock."""
import warnings

import astropy
import astropy.units as u
import astropy_iers_data
import erfa
import numpy as np
from astropy.coordinates import AltAz, EarthLocation, get_sun
from astropy.time import Time
from astropy.utils import iers

# Rounded public village coordinates, not the antenna's private location.
LATITUDE = 52.02
LONGITUDE = 20.62
METHOD = "astropy/mean-lst-IAU2006-geometric-sun/1"


def context_metadata(latitude=LATITUDE, longitude=LONGITUDE):
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError("Invalid geographic coordinates")
    return dict(method=METHOD, latitude_deg=latitude, longitude_deg=longitude,
                altitude_m=0, astropy_version=astropy.__version__,
                erfa_version=erfa.__version__, iers_data_version=astropy_iers_data.__version__,
                iers_policy="bundled offline; warnings reported; update data periodically",
                time_reference="midpoint of acquisition interval")


def astronomy(starts, ends, latitude=LATITUDE, longitude=LONGITUDE):
    context_metadata(latitude, longitude)
    location = EarthLocation.from_geodetic(longitude*u.deg, latitude*u.deg, 0*u.m)
    midpoint = (starts + (ends-starts)/2) / 1e6
    with warnings.catch_warnings(record=True) as caught, iers.conf.set_temp("auto_download", False), \
            iers.conf.set_temp("auto_max_age", None), iers.conf.set_temp("iers_degraded_accuracy", "warn"):
        warnings.simplefilter("always")
        t = Time(midpoint, format="unix", scale="utc", location=location)
        lst = t.sidereal_time("mean", model="IAU2006").hour
        altitude = get_sun(t).transform_to(AltAz(obstime=t, location=location,
                                                  pressure=0*u.hPa)).alt.deg
    if not np.all(np.isfinite(lst)) or not np.all(np.isfinite(altitude)):
        raise ValueError("Invalid astronomical context")
    return lst, altitude, sorted({str(w.message) for w in caught})
