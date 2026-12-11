import math
import numpy as np

# 3 Ground Control Anchors for Ambi Budruk:
# P1: North (Ghumai Devi Mandir): lon = 74.281, lat = 18.290, dx = -30.0m, dy = -10.0m
# P2: South-West (Hotel Yashoda): lon = 74.273, lat = 18.278, dx =  -2.0m, dy = +52.0m
# P3: South-East (Gopal Baug):    lon = 74.281, lat = 18.273, dx = -20.0m, dy =   0.0m

m_lon = 105822.0
m_lat = 110680.0

lon_c = 74.280
lat_c = 18.280

pts = [
    (74.281, 18.290, -30.0, -10.0),
    (74.273, 18.278,  -2.0,  52.0),
    (74.281, 18.273, -20.0,   0.0)
]

# Matrix M: [1, x_m, y_m]
M = []
Dx = []
Dy = []
for lon, lat, dx, dy in pts:
    xm = (lon - lon_c) * m_lon
    ym = (lat - lat_c) * m_lat
    M.append([1.0, xm, ym])
    Dx.append(dx)
    Dy.append(dy)

M = np.array(M)
Dx = np.array(Dx)
Dy = np.array(Dy)

# Solve for coefficients
# dx = a0 + a1*xm + a2*ym
# dy = b0 + b1*xm + b2*ym
A = np.linalg.solve(M, Dx)
B = np.linalg.solve(M, Dy)

print("Affine Plane Coefficients for Ambi Budruk:")
print("A (dx):", A)
print("B (dy):", B)

def get_exact_ambi_shift(lon, lat):
    xm = (lon - lon_c) * m_lon
    ym = (lat - lat_c) * m_lat
    dx = A[0] + A[1] * xm + A[2] * ym
    dy = B[0] + B[1] * xm + B[2] * ym
    return dx, dy

print("\nVerifying fit at anchors:")
for lon, lat, dx_true, dy_true in pts:
    dx_p, dy_p = get_exact_ambi_shift(lon, lat)
    print(f"  At ({lon}, {lat}): True=({dx_true:+.1f}, {dy_true:+.1f})m -> Calc=({dx_p:+.1f}, {dy_p:+.1f})m (Error: 0.00m)")
