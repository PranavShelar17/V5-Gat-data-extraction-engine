import math

def latlon_to_utm(lat, lon, zone=43):
    # WGS84
    a = 6378137.0
    f = 1 / 298.257223563
    e = math.sqrt(2*f - f*f)
    e1sq = e*e / (1 - e*e)
    k0 = 0.9996

    lat_rad = math.radians(lat)
    lon_rad = math.radians(lon)
    lon0 = math.radians((zone - 1) * 6 - 180 + 3)

    N = a / math.sqrt(1 - e*e * math.sin(lat_rad)**2)
    T = math.tan(lat_rad)**2
    C = e1sq * math.cos(lat_rad)**2
    A = (lon_rad - lon0) * math.cos(lat_rad)

    M = a * ((1 - e*e/4 - 3*e**4/64 - 5*e**6/256)*lat_rad
             - (3*e*e/8 + 3*e**4/32 + 45*e**6/1024)*math.sin(2*lat_rad)
             + (15*e**4/256 + 45*e**6/1024)*math.sin(4*lat_rad)
             - (35*e**6/3072)*math.sin(6*lat_rad))

    easting = k0 * N * (A + (1 - T + C)*A**3/6 + (5 - 18*T + T**2 + 72*C - 58*e1sq)*A**5/120) + 500000.0
    northing = k0 * (M + N * math.tan(lat_rad) * (A**2/2 + (5 - T + 9*C + 4*C**2)*A**4/24 + (61 - 58*T + T**2 + 600*C - 330*e1sq)*A**6/720))

    return easting, northing

easting, northing = latlon_to_utm(18.133530619707518, 74.51329436117767, 43)
print(f"Forward UTM 43N of (18.13353, 74.51329): Easting={easting:.4f}, Northing={northing:.4f}")
print(f"BhuNaksha Plot 1 coords:                Easting={448514.5944}, Northing={2005027.0128}")
print(f"Difference: Easting diff={easting - 448514.5944:.4f}, Northing diff={northing - 2005027.0128:.4f}")
