"""Глубокий поиск контактов на публичных страницах сайта компании."""
import re, requests, socket, ipaddress
from urllib.parse import urljoin, urlparse
from .contacts import extract_from_text, PHONE_RE, normalize_phone
HEADERS={"User-Agent":"Mozilla/5.0 (compatible; NeoStudio/2.0)","Accept-Language":"ru-RU,ru;q=0.9"}
_HINT=re.compile(r'href=["\']([^"\']*(?:contact|kontakt|about|o-nas|svyaz)[^"\']*)["\']',re.I)
def _public_url(url):
    try:
        parsed=urlparse(url)
        if parsed.scheme not in ("http","https") or not parsed.hostname:return False
        host=parsed.hostname.lower()
        if host in ("localhost","localhost.localdomain") or host.endswith(".local") or host.endswith(".internal"):return False
        infos=socket.getaddrinfo(host,parsed.port or (443 if parsed.scheme=="https" else 80),type=socket.SOCK_STREAM)
        return bool(infos) and all(ipaddress.ip_address(x[4][0]).is_global for x in infos)
    except (OSError,ValueError):return False

def _get(url,timeout=8):
    current=url
    try:
        for _ in range(6):
            if not _public_url(current):return ""
            r=requests.get(current,headers=HEADERS,timeout=timeout,allow_redirects=False)
            if r.status_code in (301,302,303,307,308):
                location=r.headers.get("Location")
                if not location:return ""
                current=urljoin(current,location)
                continue
            if r.status_code<400 and "text" in r.headers.get("content-type","text/html"):
                r.encoding=r.encoding or r.apparent_encoding
                return r.text[:600000]
            return ""
    except requests.RequestException:pass
    return ""
def scan_site(site):
    html=_get(site)
    if not html:return {}
    pages=[html]
    for href in list(dict.fromkeys(_HINT.findall(html)))[:2]:
        extra=_get(urljoin(site,href))
        if extra:pages.append(extra)
    blob="\n".join(pages); res=extract_from_text(blob); phones=[]
    for m in PHONE_RE.findall(blob):
        p=normalize_phone(m)
        if p and p not in phones:phones.append(p)
    res["phones"]=phones[:3];return res
