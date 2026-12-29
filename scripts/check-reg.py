"""Check the REG.RU virtual host before, during and after DNS propagation."""
from subprocess import check_output
from urllib.parse import quote

IP = "31.31.198.142"
DOMAIN = "timestable.ru"
paths = ("/", "/train/", "/factor/1/", "/robots.txt", "/sitemap-index.xml",
         "/images/0/logo/logo-timestable.svg", "/train", "/index.html", "/factor/1/index.html")
canonical = {"/train": "/train/", "/index.html": "/", "/factor/1/index.html": "/factor/1/"}
count = 0
for prefix in ("https://", "http://", "http://www.", "https://www."):
    host = prefix.split("//")[1] + DOMAIN
    port = 443 if prefix.startswith("https") else 80
    for path in paths:
        query = "?check=1&check=2&q=" + quote("я")
        address = prefix + DOMAIN + path + query
        target = "https://" + DOMAIN + canonical.get(path, path) + query
        expected = "200" if address == target else "301 " + target
        response = check_output([
            "curl", "-q", "-sS", "--retry", "2", "--retry-all-errors", "--connect-timeout", "8",
            "--max-time", "15", "--resolve", f"{host}:{port}:{IP}", "-o", "/dev/null",
            "-w", "%{http_code} %{redirect_url}", address,
        ], text=True).strip()
        if response != expected:
            raise RuntimeError(f"{address} returned {response}, expected {expected}")
        count += 1
print(f"{count} origin checks passed")
