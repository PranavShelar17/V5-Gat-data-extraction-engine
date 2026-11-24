import math

def utm43n_to_latlon(easting, northing):
    """
    Exact inverse projection from WGS84 UTM Zone 43N (EPSG:32643) to WGS84 Geographic (EPSG:4326).
    """
    a = 6378137.0
    f = 1 / 298.257223563
    b = a * (1 - f)
    e = math.sqrt((a**2 - b**2) / a**2)
    e_prime_sq = (a**2 - b**2) / b**2
    k0 = 0.9996

    x = easting - 500000.0
    y = northing

    M = y / k0
    # Iterative solution for footpoint latitude phi1
    # M = a * ( (1 - e^2/4 - 3*e^4/64 - 5*e^6/256)*phi - (3*e^2/8 + 3*e^4/32 + 45*e^6/1024)*sin(2*phi) + ... )
    A0 = 1 - (e**2)/4 - 3*(e**4)/64 - 5*(e**6)/256
    A2 = 3*(e**2)/8 + 3*(e**4)/32 + 45*(e**6)/1024
    A4 = 15*(e**4)/256 + 45*(e**6)/1024
    A6 = 35*(e**6)/3072

    phi = M / (a * A0)
    for _ in range(10):
        m_est = a * (A0 * phi - A2 * math.sin(2 * phi) + A4 * math.sin(4 * phi) - A6 * math.sin(6 * phi))
        dm_dphi = a * (A0 - 2 * A2 * math.cos(2 * phi) + 4 * A4 * math.cos(4 * phi) - 6 * A6 * math.cos(6 * phi))
        diff = (m_est - M) / dm_dphi
        phi -= diff
        if abs(diff) < 1e-12:
            break

    phi1 = phi
    sin_phi1 = math.sin(phi1)
    cos_phi1 = math.cos(phi1)
    tan_phi1 = math.tan(phi1)

    N1 = a / math.sqrt(1 - (e**2) * (sin_phi1**2))
    R1 = a * (1 - e**2) / ((1 - (e**2) * (sin_phi1**2))**1.5)
    D = x / (N1 * k0)

    # Latitude
    lat = phi1 - (N1 * tan_phi1 / R1) * (
        (D**2)/2 - 
        (5 + 3*(tan_phi1**2) + 10*e_prime_sq*(cos_phi1**2) - 4*(e_prime_sq**2)*(cos_phi1**4) - 9*e_prime_sq)* (D**4)/24 +
        (61 + 90*(tan_phi1**2) + 298*e_prime_sq*(cos_phi1**2) + 45*(tan_phi1**4) - 252*e_prime_sq - 3*(e_prime_sq**2)*(cos_phi1**4))* (D**6)/720
    )

    # Longitude
    lon0 = math.radians((43 - 1) * 6 - 180 + 3) # 75 deg E for Zone 43
    lon = lon0 + (
        D - 
        (1 + 2*(tan_phi1**2) + e_prime_sq*(cos_phi1**2))* (D**3)/6 +
        (5 - 2*e_prime_sq*(cos_phi1**2) + 28*(tan_phi1**2) - 3*(e_prime_sq**2)*(cos_phi1**4) + 8*e_prime_sq + 24*(tan_phi1**4))* (D**5)/120
    ) / cos_phi1

    return math.degrees(lat), math.degrees(lon)

lat, lon = utm43n_to_latlon(448514.5943999998, 2005027.0128000006)
print(f"Calculated Lat, Lon: {lat:.7f}, {lon:.7f}")
print(f"BhuNaksha extent:   18.1335306, 74.5132944")
print(f"Diff Lat: {lat - 18.1335306:.8f}")
print(f"Diff Lon: {lon - 74.5132944:.8f}")
