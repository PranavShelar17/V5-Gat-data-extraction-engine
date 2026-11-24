import requests
import urllib3
urllib3.disable_warnings()

s = requests.Session()
s.headers.update({
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Referer': 'https://mahabhunakasha.mahabhumi.gov.in/27/index.html',
    'Origin': 'https://mahabhunakasha.mahabhumi.gov.in',
    'X-Requested-With': 'XMLHttpRequest'
})

# First initialize session
init_r = s.get('https://mahabhunakasha.mahabhumi.gov.in/27/index.html', verify=False)
print("Init session status:", init_r.status_code)

# 1. Test getVisitorStats
stats_url = 'https://mahabhunakasha.mahabhumi.gov.in/rest/user/getVisitorStats/'
r_stats = s.post(stats_url, data={'state': '27'}, verify=False)
print("getVisitorStats status:", r_stats.status_code)
print("getVisitorStats response:", r_stats.text)

# 2. Test getPlotInfo with data (form-urlencoded)
plot_url = 'https://mahabhunakasha.mahabhumi.gov.in/rest/MapInfo/getPlotInfo'
params = {
    'state': '27',
    'giscode': 'RVM2513272500130317880000',
    'plotno': '1',
    'srs': '4326'
}

r_plot_form = s.post(plot_url, data=params, verify=False)
print("\ngetPlotInfo (form-urlencoded) status:", r_plot_form.status_code)
print("Content-Type:", r_plot_form.headers.get('Content-Type'))
print("Response preview (first 500 chars):", r_plot_form.text[:500])

# 3. Test getPlotInfo with json (to see what happens - e.g. the Colab 405)
r_plot_json = s.post(plot_url, json=params, verify=False)
print("\ngetPlotInfo (json body) status:", r_plot_json.status_code)
print("Response preview:", r_plot_json.text[:300])

# 4. Test GET method on getPlotInfo
r_plot_get = s.get(plot_url, params=params, verify=False)
print("\ngetPlotInfo (GET method) status:", r_plot_get.status_code)
print("Response preview:", r_plot_get.text[:300])
