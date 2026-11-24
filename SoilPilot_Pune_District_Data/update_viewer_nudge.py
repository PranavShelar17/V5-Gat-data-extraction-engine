import re

html_path = r'SoilPilot_Pune_District_Data/view_cadastral_map.html'
with open(html_path, 'r', encoding='utf-8') as f:
    content = f.read()

# 1. Add CSS for nudge buttons
css_addition = """
    .nudge-btn {
      background: #2a2f3d;
      color: #fff;
      border: 1px solid #444c5f;
      padding: 5px 6px;
      border-radius: 4px;
      font-size: 11px;
      cursor: pointer;
      font-weight: 500;
      transition: background 0.15s, border-color 0.15s;
    }
    .nudge-btn:hover {
      background: #3a4254;
      border-color: #FFD700;
      color: #FFD700;
    }
"""
content = content.replace("/* Custom Leaflet Tooltip & Popup */", css_addition + "\n    /* Custom Leaflet Tooltip & Popup */")

# 2. Add Alignment Panel HTML
calib_html = """
    <!-- Satellite Ground Alignment & Calibration Tool -->
    <div style="margin-top: 12px; border-top: 1px solid rgba(255,215,0,0.3); padding-top: 10px;">
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
        <span style="font-size: 12px; font-weight: bold; color: #FFD700;">🎯 Satellite Ground Alignment</span>
        <span id="calibReadout" style="font-size: 11px; color: #4af; font-family: monospace;">dx: 0m, dy: 0m, rot: 0°</span>
      </div>
      <div style="font-size: 11px; color: #aaa; margin-bottom: 6px;">Nudge boundaries until they snap to farm bunds & roads:</div>
      <div style="display: grid; grid-template-columns: repeat(4, 1fr); gap: 4px; margin-bottom: 4px;">
        <button class="nudge-btn" onclick="nudge(0, 5)">▲ N (+5m)</button>
        <button class="nudge-btn" onclick="nudge(0, -5)">▼ S (-5m)</button>
        <button class="nudge-btn" onclick="nudge(-5, 0)">◄ W (-5m)</button>
        <button class="nudge-btn" onclick="nudge(5, 0)">► E (+5m)</button>
      </div>
      <div style="display: grid; grid-template-columns: repeat(4, 1fr); gap: 4px; margin-bottom: 6px;">
        <button class="nudge-btn" onclick="nudge(0, 1)">▲ N (+1m)</button>
        <button class="nudge-btn" onclick="nudge(0, -1)">▼ S (-1m)</button>
        <button class="nudge-btn" onclick="nudge(-1, 0)">◄ W (-1m)</button>
        <button class="nudge-btn" onclick="nudge(1, 0)">► E (+1m)</button>
      </div>
      <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 4px; margin-bottom: 8px;">
        <button class="nudge-btn" onclick="rotate(-0.2)">↺ -0.2°</button>
        <button class="nudge-btn" onclick="rotate(0.2)">↻ +0.2°</button>
        <button class="nudge-btn" style="background:#552;" onclick="resetCalibration()">Reset</button>
      </div>
      <button class="nudge-btn" style="background:#1b4d2e; color:#fff; width:100%; font-weight:bold; padding:7px; border-color:#2a7e4b;" onclick="copyCliCommand()">📋 Copy Permanent Calibration Parameters</button>
    </div>
"""
content = content.replace('<div class="info-box" id="infoText">', calib_html + '\n    <div class="info-box" id="infoText">')

# 3. Add JS Functions
js_addition = """
    let origData = null;
    let currDx = 0;
    let currDy = 0;
    let currRot = 0;
    let currentVillagePath = 'Baramati/Ambi_Budruk';

    function getMetersToDeg(lat) {
      const rad = lat * Math.PI / 180;
      const mLat = 111132.954 - 559.822 * Math.cos(2 * rad);
      const mLon = 111412.84 * Math.cos(rad);
      return { dLon: 1.0 / mLon, dLat: 1.0 / mLat };
    }

    function transformCoord(lon, lat, cLon, cLat, dx, dy, rot) {
      const { dLon, dLat } = getMetersToDeg(cLat);
      if (rot !== 0) {
        const rad = rot * Math.PI / 180;
        const cosA = Math.cos(rad);
        const sinA = Math.sin(rad);
        const relX = (lon - cLon) / dLon;
        const relY = (lat - cLat) / dLat;
        const rotX = relX * cosA - relY * sinA;
        const rotY = relX * sinA + relY * cosA;
        lon = cLon + rotX * dLon;
        lat = cLat + rotY * dLat;
      }
      lon += dx * dLon;
      lat += dy * dLat;
      return [lon, lat];
    }

    function renderTransformed() {
      if (!origData) return;
      let allLons = [], allLats = [];
      origData.features.forEach(f => {
        if (f.geometry && f.geometry.coordinates) {
          f.geometry.coordinates.forEach(ring => {
            ring.forEach(pt => { allLons.push(pt[0]); allLats.push(pt[1]); });
          });
        }
      });
      if (allLons.length === 0) return;
      const cLon = allLons.reduce((a,b)=>a+b,0) / allLons.length;
      const cLat = allLats.reduce((a,b)=>a+b,0) / allLats.length;

      const transformed = JSON.parse(JSON.stringify(origData));
      transformed.features.forEach(f => {
        if (f.geometry && f.geometry.coordinates) {
          f.geometry.coordinates = f.geometry.coordinates.map(ring => {
            return ring.map(pt => transformCoord(pt[0], pt[1], cLon, cLat, currDx, currDy, currRot));
          });
        }
      });

      if (geojsonLayer) map.removeLayer(geojsonLayer);
      geojsonLayer = L.geoJSON(transformed, {
        style: yellowBoundaryStyle,
        onEachFeature: function(feature, layer) {
          const p = feature.properties || {};
          const gat = p.gat_no || "N/A";
          const area = p.area ? `${p.area} m² (${(p.area/10000).toFixed(4)} Ha)` : "N/A";
          layer.on({
            mouseover: function() {
              layer.setStyle(highlightStyle);
              document.getElementById('infoText').innerHTML = `<b>Hovered:</b> Gat No. <b>${gat}</b> | Area: <b>${area}</b> | Village: <b>${p.village_name || ''}</b>`;
            },
            mouseout: function() {
              geojsonLayer.resetStyle(layer);
            }
          });
          layer.bindPopup(`<div class="popup-title">Gat / Survey: ${gat}</div><b>Area:</b> ${area}<br/><b>Village:</b> ${p.village_name} (${p.taluka_name})`);
        }
      }).addTo(map);

      document.getElementById('calibReadout').innerText = `dx: ${currDx > 0 ? '+' : ''}${currDx}m, dy: ${currDy > 0 ? '+' : ''}${currDy}m, rot: ${currRot > 0 ? '+' : ''}${currRot.toFixed(1)}°`;
    }

    function nudge(dx, dy) {
      currDx += dx;
      currDy += dy;
      renderTransformed();
    }

    function rotate(dr) {
      currRot += dr;
      renderTransformed();
    }

    function resetCalibration() {
      currDx = 0;
      currDy = 0;
      currRot = 0;
      renderTransformed();
    }

    function copyCliCommand() {
      const vName = currentVillagePath.split('/')[1];
      const cmd = `python SoilPilot_Pune_District_Data/calibrate_village_kml.py "kml of baramati/${vName}.kml" --dx ${currDx} --dy ${currDy} --rot ${currRot.toFixed(2)}`;
      navigator.clipboard.writeText(cmd).then(() => {
        alert("Copied calibration command to clipboard!\\n\\n" + cmd + "\\n\\nRun this command in terminal to permanently calibrate this KML file!");
      });
    }
"""

# Store origData on loadVillage
content = content.replace("allFeatures = data.features || [];", "allFeatures = data.features || [];\n          origData = JSON.parse(JSON.stringify(data));\n          currDx = 0; currDy = 0; currRot = 0;\n          currentVillagePath = villageRelPath;")

content = content.replace("function searchGat(query) {", js_addition + "\n    function searchGat(query) {")

with open(html_path, 'w', encoding='utf-8') as f:
    f.write(content)

print("Successfully injected interactive Ground Alignment Nudge tool into view_cadastral_map.html!")
